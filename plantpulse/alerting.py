"""Alert lifecycle: turn per-reading severities into few, meaningful alerts. Phase 3.

Why: v1 sent an e-mail for every risky reading (and duplicates, because both switch outputs
were wired). v2 keeps ONE alert per machine and only notifies when something changes:

  open      after persistence_n (3) consecutive OK readings at >= WARNING      -> notify
            (SUSPECT data never counts; a SUSPECT or calm reading resets the streak)
  suppress  no opening within 6 h after maintenance on that machine, or within 24 event-hours
            after a technician dismissed an alert for it
  escalate  severity rises (e.g. WARNING -> CRITICAL)                          -> notify
  update    peak risk rises by >= 0.02                                         (no notify)
  close     close_n (3) consecutive "cool" readings: every component below
            hysteresis_ratio (0.7) x its warning threshold AND no vibration anomaly.
            Opening needs >= warning, closing needs < 0.7 x warning: this gap (hysteresis)
            stops an alert flapping open/closed around the threshold.
Feedback: confirm -> status confirmed (still closes normally); dismiss -> closed + suppression.
Times are EVENT times (the replay's 2015 clock), int64 ns.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from plantpulse.features import HOUR_NS

SEVERITY_RANK = {"NONE": 0, "INFO": 1, "WARNING": 2, "CRITICAL": 3}


@dataclass
class Alert:
    alert_id: str
    machine_id: int
    component: str
    severity: str
    status: str                 # open | confirmed | closed
    opened_at: int              # event time, ns
    peak_risk: float
    model_version: str
    reason: str
    last_event: int
    closed_at: int | None = None
    drivers: list = field(default_factory=list)

    @property
    def is_open(self) -> bool:
        return self.status in ("open", "confirmed")


@dataclass
class _MachineState:
    streak: int = 0
    cool: int = 0
    alert: Alert | None = None
    dismiss_until: int | None = None
    last_event: int | None = None


class AlertManager:
    def __init__(self, alerting_cfg: dict):
        a = alerting_cfg
        self.persistence_n = int(a["persistence_n"])
        self.close_n = int(a["close_n"])
        self.hysteresis_ratio = float(a["hysteresis_ratio"])
        self.suppress_maint_ns = float(a["suppress_after_maintenance_h"]) * HOUR_NS
        self.dismiss_ns = float(a["dismiss_suppress_h"]) * HOUR_NS
        self.notify_min = SEVERITY_RANK[a["notify_min_severity"]]
        self.update_delta = float(a["update_min_risk_delta"])
        self._state: dict[int, _MachineState] = {}
        self.alerts: dict[str, Alert] = {}       # every alert seen this session, by id

    def reset(self) -> None:
        self._state.clear()
        self.alerts.clear()

    def open_alerts(self) -> list[Alert]:
        return [s.alert for s in self._state.values() if s.alert and s.alert.is_open]

    def restore(self, alert: Alert) -> None:
        """Warm start: re-attach an open alert loaded from the database."""
        st = self._state.setdefault(alert.machine_id, _MachineState())
        st.alert = alert
        self.alerts[alert.alert_id] = alert

    def process(self, *, machine_id: int, t_ns: int, severity: str, component: str, failure_risk: float,
                risks: dict, warnings: dict, anomaly: bool, dq_status: str, drivers: list,
                model_version: str, reason: str, last_maintenance_ns: int | None) -> dict:
        """Decide what this reading means for the machine's alert. Returns a decision dict."""
        st = self._state.setdefault(int(machine_id), _MachineState())
        st.last_event = t_ns
        rank = SEVERITY_RANK[severity]
        cool = (not anomaly) and all(risks[c] < self.hysteresis_ratio * warnings[c] for c in risks)

        a = st.alert
        if a is not None and a.is_open:
            a.last_event = t_ns
            st.cool = st.cool + 1 if cool else 0
            if st.cool >= self.close_n:
                a.status, a.closed_at = "closed", t_ns
                st.alert, st.streak, st.cool = None, 0, 0
                return self._decision("close", False, a, f"{self.close_n} consecutive readings below "
                                                         f"{self.hysteresis_ratio} x warning")
            if rank > SEVERITY_RANK[a.severity] and rank >= SEVERITY_RANK["WARNING"]:
                a.severity, a.component, a.reason, a.drivers = severity, component, reason, drivers
                a.peak_risk = max(a.peak_risk, failure_risk)
                return self._decision("escalate", rank >= self.notify_min, a, f"severity rose to {severity}")
            if failure_risk >= a.peak_risk + self.update_delta:
                a.peak_risk = failure_risk
                return self._decision("update", False, a, f"peak risk rose to {failure_risk:.3f}")
            return self._decision("none", False, a, "alert already open")

        # No open alert: count the streak (only trustworthy data counts)
        if rank >= SEVERITY_RANK["WARNING"] and dq_status == "OK":
            st.streak += 1
        else:
            st.streak = 0
        if st.streak < self.persistence_n:
            reason_txt = (f"{st.streak}/{self.persistence_n} consecutive readings at >= WARNING" if st.streak
                          else "below alert level")
            return {"action": "none", "notify": False, "alert_id": None, "reason": reason_txt}
        if st.dismiss_until is not None and t_ns < st.dismiss_until:
            return {"action": "suppressed", "notify": False, "alert_id": None,
                    "reason": "technician dismissed an alert for this machine in the last 24 h"}
        if last_maintenance_ns is not None and 0 <= t_ns - last_maintenance_ns < self.suppress_maint_ns:
            return {"action": "suppressed", "notify": False, "alert_id": None,
                    "reason": "maintenance on this machine in the last 6 h"}
        a = Alert(alert_id=str(uuid.uuid4()), machine_id=int(machine_id), component=component, severity=severity,
                  status="open", opened_at=t_ns, peak_risk=float(failure_risk), model_version=model_version,
                  reason=reason, last_event=t_ns, drivers=drivers)
        st.alert, st.cool = a, 0
        self.alerts[a.alert_id] = a
        return self._decision("open", rank >= self.notify_min, a,
                              f"{self.persistence_n} consecutive readings at >= WARNING")

    def feedback(self, alert_id: str, action: str) -> Alert | None:
        """Technician feedback. Returns the alert, or None if unknown."""
        a = self.alerts.get(alert_id)
        if a is None:
            return None
        st = self._state.setdefault(a.machine_id, _MachineState())
        if action == "confirm":
            if a.is_open:
                a.status = "confirmed"
        elif action == "dismiss":
            if a.is_open:
                a.status, a.closed_at = "closed", a.last_event
                if st.alert is a:
                    st.alert, st.streak, st.cool = None, 0, 0
            base = st.last_event if st.last_event is not None else a.last_event
            st.dismiss_until = base + self.dismiss_ns
        else:
            raise ValueError("action must be confirm or dismiss")
        return a

    @staticmethod
    def _decision(action: str, notify: bool, a: Alert, why: str) -> dict:
        return {"action": action, "notify": bool(notify), "alert_id": a.alert_id, "severity": a.severity,
                "component": a.component, "status": a.status, "peak_risk": round(float(a.peak_risk), 4),
                "reason": why, "drivers": a.drivers}
