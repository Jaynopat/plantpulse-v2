"""DecisionService: one reading in -> one explainable decision out. Phase 3.

Per reading (thread-safe: one lock around everything):
 1. Data-quality gate -> OK / SUSPECT / BAD. BAD is not scored and not added to history.
 2. Append to the machine's history (last 168 h) and compute features with the SAME code as
    training (plantpulse/features.py) - no training-serving skew.
 3. Calibrated risk per component; failure_risk = 1 - prod(1 - p_k).
 4. Severity: any p_k >= critical -> CRITICAL; any >= warning -> WARNING (CRITICAL if |z| >= 3);
    else |z| >= 4 -> WARNING from the rule layer ("rule:vibration"); else |z| >= 3 -> INFO; else NONE.
    Top component = largest p_k / warning_k.
 5. Explainability: top 3 positive LightGBM contributions for the top component when >= WARNING.
 6. Alert lifecycle (plantpulse/alerting.py), persisted to the database when one is attached.
Returns plain-Python JSON (no numpy types).
"""

from __future__ import annotations

import logging
import math
import threading
from collections import deque

import numpy as np
import pandas as pd

from plantpulse.alerting import SEVERITY_RANK, Alert, AlertManager
from plantpulse.dataquality import BAD, DataQualityGate
from plantpulse.features import HOUR_NS, stream_features, to_ns, vibration_zscore
from plantpulse.model import ModelBundle
from plantpulse.security import feedback_token

log = logging.getLogger("plantpulse.service")


def _r(v, digits: int = 4):
    """Round to a plain float; NaN/inf -> None (JSON has no NaN)."""
    if v is None:
        return None
    v = float(v)
    return round(v, digits) if math.isfinite(v) else None


class DecisionService:
    def __init__(self, bundle: ModelBundle, ref, cfg: dict, feedback_key: bytes, public_url: str, db=None):
        self.lock = threading.RLock()
        self.ref = ref
        self.cfg = cfg
        self.feedback_key = feedback_key
        self.public_url = public_url.rstrip("/")
        self.db = db
        self.alerts = AlertManager(cfg["alerting"])
        self.history: dict[int, deque] = {}       # machine -> deque of (t_ns, (volt, rotate, pressure, vibration))
        self._set_bundle(bundle)

    def _set_bundle(self, bundle: ModelBundle) -> None:
        self.bundle = bundle
        self.spec = bundle.feature_spec()
        self.gate = DataQualityGate(bundle.metadata["quality_limits"], self.cfg["api"]["recent_msg_ids"])

    # ---------------------------------------------------------------- admin
    def reload(self, bundle: ModelBundle) -> None:
        """Swap in a newly verified model. History is kept; the gate restarts with the new limits."""
        with self.lock:
            self._set_bundle(bundle)

    def reset(self) -> None:
        """Forget all state (before a fresh replay). Open alerts in the DB are closed too, otherwise
        the 'one open alert per machine' rule would block new alerts."""
        with self.lock:
            self.history.clear()
            self.gate.reset()
            self.alerts.reset()
            if self.db:
                self.db.close_open_alerts("closed by /admin/reset")

    def warm_start(self) -> dict:
        """Reload recent history and open alerts from the database after a restart."""
        if not self.db:
            return {"readings": 0, "open_alerts": 0}
        with self.lock:
            rows = self.db.recent_telemetry(self.spec.history_h)
            for mid, et, msg_id, *vals in rows:
                t = int(to_ns([et])[0])
                self.history.setdefault(int(mid), deque()).append((t, tuple(float(v) for v in vals)))
                self.gate.seed(int(mid), msg_id, t, dict(zip(self.spec.sensors, vals)))
            alerts = self.db.open_alerts()
            for a in alerts:
                self.alerts.restore(a)
            return {"readings": len(rows), "open_alerts": len(alerts)}

    # ---------------------------------------------------------------- scoring
    def score(self, reading: dict) -> dict:
        mid = int(reading["machine_id"])
        t_ns = int(to_ns([reading["event_time"]])[0])
        values = {s: reading["values"].get(s) for s in self.spec.sensors}
        with self.lock:
            bundle, spec = self.bundle, self.spec
            status, flags = self.gate.check(mid, reading["msg_id"], t_ns, values, self.ref.knows(mid))
            out = {
                "machine_id": mid,
                "asset_id": reading["asset_id"],
                "msg_id": reading["msg_id"],
                "event_time": pd.Timestamp(t_ns, tz="UTC").isoformat(),
                "model_version": bundle.version,
                "data_quality": {"status": status, "flags": flags},
                "scored": False,
                "failure_risk": None,
                "predicted_component": "none",
                "severity": "NONE",
                "reasons": [f"data quality BAD: {', '.join(flags)} - not scored"] if status == BAD else [],
                "risk": {c: None for c in bundle.components},
                "anomaly": {"vibration_z": None, "flag": False},
                "top_drivers": [],
                "alert": None,
                "features": {},
            }
            if status == BAD:
                return out

            # 2. history + shared features
            hist = self.history.setdefault(mid, deque())
            hist.append((t_ns, tuple(float(values[s]) for s in spec.sensors)))
            while hist and hist[0][0] <= t_ns - spec.history_h * HOUR_NS:
                hist.popleft()
            h_t = np.fromiter((h[0] for h in hist), dtype=np.int64, count=len(hist))
            h_v = np.array([h[1] for h in hist], dtype=float)
            feats = stream_features(mid, t_ns, h_t, h_v, self.ref, spec)
            X = np.array([[feats[c] for c in spec.columns()]], dtype=float)

            # 3. calibrated risks
            p = {c: float(v[0]) for c, v in bundle.predict(X).items()}
            failure_risk = 1.0 - float(np.prod([1.0 - v for v in p.values()]))
            vib_i = spec.sensors.index("vibration")
            z = vibration_zscore(h_t, h_v[:, vib_i], t_ns, float(values["vibration"]), spec.z_window_h)

            # 4. severity
            an = self.cfg["anomaly"]
            th = bundle.thresholds
            warn = {c: th[c]["warning"] for c in bundle.components}
            top = max(bundle.components, key=lambda c: p[c] / warn[c])
            crit_hit = [c for c in bundle.components if p[c] >= th[c]["critical"]]
            warn_hit = [c for c in bundle.components if p[c] >= warn[c]]
            reasons = []
            if crit_hit:
                severity, component = "CRITICAL", top
                reasons += [f"{c} risk {p[c]:.3f} >= critical {th[c]['critical']:.3f}" for c in crit_hit]
            elif warn_hit:
                severity, component = "WARNING", top
                reasons += [f"{c} risk {p[c]:.3f} >= warning {warn[c]:.3f}" for c in warn_hit]
                if abs(z) >= an["z_anomaly"]:
                    severity = "CRITICAL"
                    reasons.append(f"vibration z={z:.2f} (|z| >= {an['z_anomaly']}) escalates to CRITICAL")
            elif abs(z) >= an["z_rule_warning"]:
                severity, component = "WARNING", "rule:vibration"
                reasons.append(f"vibration z={z:.2f} (|z| >= {an['z_rule_warning']}) - rule layer")
            elif abs(z) >= an["z_anomaly"]:
                severity, component = "INFO", "none"
                reasons.append(f"vibration z={z:.2f} (|z| >= {an['z_anomaly']})")
            else:
                severity, component = "NONE", "none"
            if flags:
                reasons.append(f"data quality SUSPECT: {', '.join(flags)}")

            # 5. explanations
            drivers = []
            if SEVERITY_RANK[severity] >= SEVERITY_RANK["WARNING"]:
                contrib = bundle.contributions(top, X)[0][:-1]          # last column = bias
                for i in np.argsort(contrib)[::-1][:3]:
                    if contrib[i] > 0:
                        drivers.append({"feature": spec.columns()[i], "value": _r(X[0, i]),
                                        "impact": _r(contrib[i])})

            # 6. alert lifecycle
            decision = self.alerts.process(
                machine_id=mid, t_ns=t_ns, severity=severity, component=component, failure_risk=failure_risk,
                risks=p, warnings=warn, anomaly=abs(z) >= an["z_anomaly"], dq_status=status, drivers=drivers,
                model_version=bundle.version, reason="; ".join(reasons),
                last_maintenance_ns=self.ref.last_maintenance_ns(mid, t_ns))
            alert_out = None
            if decision["alert_id"] is not None:
                alert_out = dict(decision)
                alert_out["confirm_url"] = self.feedback_url(decision["alert_id"], "confirm")
                alert_out["dismiss_url"] = self.feedback_url(decision["alert_id"], "dismiss")
                self._persist(decision)
            elif decision["action"] == "suppressed":
                alert_out = dict(decision)

            out.update({
                "scored": True,
                "failure_risk": _r(failure_risk),
                "predicted_component": component if SEVERITY_RANK[severity] >= SEVERITY_RANK["WARNING"] else "none",
                "severity": severity,
                "reasons": reasons,
                "risk": {c: _r(v) for c, v in p.items()},
                "anomaly": {"vibration_z": _r(z), "flag": bool(abs(z) >= an["z_anomaly"])},
                "top_drivers": drivers,
                "alert": alert_out,
                "features": {k: _r(v) for k, v in feats.items()},
            })
            return out

    def _persist(self, decision: dict) -> None:
        if not self.db or decision["action"] == "none":
            return
        a = self.alerts.alerts[decision["alert_id"]]
        if decision["action"] == "open":
            self.db.insert_alert(a)
        else:
            self.db.update_alert(a)

    # ---------------------------------------------------------------- alerts + feedback
    def feedback_url(self, alert_id: str, action: str) -> str:
        token = feedback_token(self.feedback_key, alert_id, action)
        return f"{self.public_url}/feedback/{alert_id}?action={action}&token={token}"

    def open_alerts(self) -> list[dict]:
        with self.lock:
            return [self._alert_json(a) for a in self.alerts.open_alerts()]

    def feedback(self, alert_id: str, action: str, actor: str, comment: str | None = None) -> Alert | None:
        with self.lock:
            a = self.alerts.feedback(alert_id, action)
            if a is not None and self.db:
                self.db.update_alert(a)
                self.db.insert_feedback(alert_id, action, actor, comment)
            return a

    @staticmethod
    def _alert_json(a: Alert) -> dict:
        return {"alert_id": a.alert_id, "machine_id": a.machine_id, "component": a.component,
                "severity": a.severity, "status": a.status, "peak_risk": _r(a.peak_risk),
                "opened_at": pd.Timestamp(a.opened_at, tz="UTC").isoformat(),
                "last_event": pd.Timestamp(a.last_event, tz="UTC").isoformat(),
                "model_version": a.model_version, "reason": a.reason}
