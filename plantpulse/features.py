"""Shared feature definitions for training (batch) AND live scoring (streaming). Phase 2.

This is the fix for v1's training-serving skew: v1 computed features twice (JavaScript in
Node-RED, Python in training) with different standard deviations (ddof). v2 has ONE
definition here; the batch path (pandas, whole history) and the streaming path (numpy, one
reading at a time) are tested to give identical numbers (tests/test_features_parity.py).

Features per reading at event time t (CLAUDE.md section 5):
  <sensor>_mean_<w>h, <sensor>_std_<w>h  over the event-time window (t - w, t], std with ddof=0
  <errorX>_count_24h                     errors in (t - 24h, t]
  hours_since_<comp>                     hours since that component's last replacement STRICTLY
                                         before t (a replacement logged at the failure moment must
                                         not leak into that row), capped at 8760
  age, is_model1..4                      machine metadata
The v1 ablation set uses windows [3, 24] and no error/maintenance features.
All timestamps are UTC, handled internally as int64 nanoseconds.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HOUR_NS = 3_600_000_000_000  # one hour in nanoseconds


def to_ns(values) -> np.ndarray:
    """Timestamps (strings, datetimes, naive or tz-aware) -> int64 ns since epoch, UTC.
    Naive timestamps are treated as UTC (the Azure CSVs have no timezone)."""
    s = pd.to_datetime(pd.Series(values), utc=True)
    return s.dt.tz_localize(None).to_numpy(dtype="datetime64[ns]").astype(np.int64)


class FeatureSpec:
    """Which features exist and in what order. Order = FeatureSpec.columns(), everywhere."""

    def __init__(self, cfg: dict, feature_set: str = "v2"):
        if feature_set not in ("v1", "v2"):
            raise ValueError(f"feature_set must be 'v1' or 'v2', got {feature_set!r}")
        f = cfg["features"]
        self.feature_set = feature_set
        self.sensors = list(f["sensors"])
        self.windows_h = [int(w) for w in (f["windows_h"] if feature_set == "v2" else f["v1_windows_h"])]
        self.use_events = feature_set == "v2"  # error counts + hours since maintenance
        self.error_ids = list(f["error_ids"])
        self.error_window_h = int(f["error_window_h"])
        self.components = list(f["components"])
        self.machine_models = list(f["machine_models"])
        self.hours_since_cap = float(f["hours_since_cap"])
        self.history_h = int(f["history_h"])
        self.z_window_h = int(cfg["anomaly"]["z_window_h"])
        if max(self.windows_h) > self.history_h:
            raise ValueError("history_h must cover the largest window")

    def window_columns(self) -> list[str]:
        return [f"{s}_{stat}_{w}h" for s in self.sensors for w in self.windows_h for stat in ("mean", "std")]

    def event_columns(self) -> list[str]:
        if not self.use_events:
            return []
        return ([f"{e}_count_{self.error_window_h}h" for e in self.error_ids]
                + [f"hours_since_{c}" for c in self.components])

    def static_columns(self) -> list[str]:
        return ["age"] + [f"is_{m}" for m in self.machine_models]

    def columns(self) -> list[str]:
        return self.window_columns() + self.event_columns() + self.static_columns()

    def monotone_for(self, comp: str) -> list[int]:
        """LightGBM monotone constraints for one component's model, aligned with columns().
        +1 = risk may only go UP as the feature goes up: every vibration feature, every error
        count, and hours since THIS component was replaced. 0 = unconstrained.
        Security + physics: making degradation signals look worse can never lower the risk."""
        out = []
        for c in self.columns():
            up = (c.startswith("vibration_")
                  or (c.startswith("error") and "_count_" in c)
                  or c == f"hours_since_{comp}")
            out.append(1 if up else 0)
        return out


class RefData:
    """Reference data (machines, maintenance, errors) as sorted int64-ns arrays per
    (machine, key). Batch and streaming call the SAME methods, so they cannot drift apart."""

    def __init__(self, machines: pd.DataFrame, maintenance: pd.DataFrame, errors: pd.DataFrame):
        """Expects database column names:
        machines(machine_id, model, age), maintenance(event_time, machine_id, comp),
        errors(event_time, machine_id, error_id)."""
        self.machines = {int(r.machine_id): (str(r.model), float(r.age))
                         for r in machines.itertuples(index=False)}
        self._maint = self._index(maintenance, "comp")
        self._errors = self._index(errors, "error_id")

    @staticmethod
    def _index(df: pd.DataFrame, key: str) -> dict[tuple[int, str], np.ndarray]:
        out: dict[tuple[int, str], np.ndarray] = {}
        if df.empty:
            return out
        ts = to_ns(df["event_time"])
        for (mid, k), idx in df.groupby(["machine_id", key]).indices.items():
            out[(int(mid), str(k))] = np.sort(ts[idx])
        return out

    @classmethod
    def from_pdm_frames(cls, machines, maint, errors) -> "RefData":
        """Build from DataFrames with the Azure PdM CSV column names."""
        return cls(
            machines.rename(columns={"machineID": "machine_id"}),
            maint.rename(columns={"datetime": "event_time", "machineID": "machine_id"}),
            errors.rename(columns={"datetime": "event_time", "machineID": "machine_id", "errorID": "error_id"}),
        )

    @classmethod
    def from_pdm_csv(cls, data_dir: str | Path) -> "RefData":
        d = Path(data_dir)
        return cls.from_pdm_frames(pd.read_csv(d / "PdM_machines.csv"), pd.read_csv(d / "PdM_maint.csv"),
                                   pd.read_csv(d / "PdM_errors.csv"))

    def knows(self, machine_id: int) -> bool:
        return int(machine_id) in self.machines

    def event_features(self, machine_id: int, t_ns: np.ndarray, spec: FeatureSpec) -> dict[str, np.ndarray]:
        """Error counts and hours-since-maintenance for one machine at times t_ns (array)."""
        t = np.asarray(t_ns, dtype=np.int64)
        out: dict[str, np.ndarray] = {}
        w = spec.error_window_h * HOUR_NS
        empty = np.empty(0, dtype=np.int64)
        for e in spec.error_ids:
            arr = self._errors.get((int(machine_id), e), empty)
            # count of errors with t - w < e_time <= t
            n = np.searchsorted(arr, t, side="right") - np.searchsorted(arr, t - w, side="right")
            out[f"{e}_count_{spec.error_window_h}h"] = n.astype(float)
        for c in spec.components:
            arr = self._maint.get((int(machine_id), c), empty)
            if len(arr) == 0:
                out[f"hours_since_{c}"] = np.full(len(t), spec.hours_since_cap)
                continue
            idx = np.searchsorted(arr, t, side="left") - 1  # last replacement strictly before t
            last = arr[np.clip(idx, 0, None)]
            hours = np.minimum((t - last) / HOUR_NS, spec.hours_since_cap)
            out[f"hours_since_{c}"] = np.where(idx >= 0, hours, spec.hours_since_cap)
        return out

    def last_maintenance_ns(self, machine_id: int, t_ns: int) -> int | None:
        """Most recent maintenance (any component) at or before t, or None. Used for alert
        suppression (Phase 3), not as a model feature."""
        latest = None
        for (mid, _), arr in self._maint.items():
            if mid == int(machine_id):
                i = np.searchsorted(arr, t_ns, side="right") - 1
                if i >= 0 and (latest is None or arr[i] > latest):
                    latest = int(arr[i])
        return latest

    def counts(self) -> dict[str, int]:
        """How much reference data is loaded (shown by GET /ready)."""
        return {"machines": len(self.machines),
                "maintenance": int(sum(len(a) for a in self._maint.values())),
                "errors": int(sum(len(a) for a in self._errors.values()))}

    def static_features(self, machine_id: int, spec: FeatureSpec) -> dict[str, float]:
        """Age + one-hot machine model. Unknown machine: age NaN, all one-hots 0."""
        model, age = self.machines.get(int(machine_id), (None, float("nan")))
        out = {"age": float(age)}
        for m in spec.machine_models:
            out[f"is_{m}"] = 1.0 if model == m else 0.0
        return out


def batch_features(telemetry: pd.DataFrame, ref: RefData, spec: FeatureSpec) -> pd.DataFrame:
    """Features for every telemetry row (training). telemetry has PdM columns:
    datetime, machineID, volt, rotate, pressure, vibration.
    Returns datetime, machineID + spec.columns(), sorted by machine then time."""
    frames = []
    for mid, g in telemetry.groupby("machineID", sort=True):
        g = g.sort_values("datetime", kind="stable")
        when = pd.DatetimeIndex(pd.to_datetime(g["datetime"]))
        vals = g[spec.sensors].astype(float).set_axis(when)
        cols: dict[str, np.ndarray] = {}
        for w in spec.windows_h:
            roll = vals.rolling(f"{w}h")  # time-based window (t - w, t]
            mean, std = roll.mean(), roll.std(ddof=0)
            for s in spec.sensors:
                cols[f"{s}_mean_{w}h"] = mean[s].to_numpy()
                cols[f"{s}_std_{w}h"] = std[s].to_numpy()
        if spec.use_events:
            cols.update(ref.event_features(int(mid), to_ns(g["datetime"]), spec))
        for k, v in ref.static_features(int(mid), spec).items():
            cols[k] = np.full(len(g), v)
        out = pd.DataFrame(cols)[spec.columns()]
        out.insert(0, "machineID", int(mid))
        out.insert(0, "datetime", when.to_numpy())
        frames.append(out)
    return pd.concat(frames, ignore_index=True)


def stream_features(machine_id: int, t_ns: int, hist_t_ns, hist_values, ref: RefData,
                    spec: FeatureSpec) -> dict[str, float]:
    """Features for ONE reading (live scoring).
    hist_t_ns / hist_values = this machine's accepted readings up to and including t
    (values shape (n, len(spec.sensors)), oldest first)."""
    hist_t = np.asarray(hist_t_ns, dtype=np.int64)
    vals = np.asarray(hist_values, dtype=float).reshape(len(hist_t), len(spec.sensors))
    feats: dict[str, float] = {}
    upto = hist_t <= t_ns
    for w in spec.windows_h:
        win = vals[upto & (hist_t > t_ns - w * HOUR_NS)]
        for i, s in enumerate(spec.sensors):
            feats[f"{s}_mean_{w}h"] = float(np.mean(win[:, i])) if len(win) else float("nan")
            feats[f"{s}_std_{w}h"] = float(np.std(win[:, i])) if len(win) else float("nan")  # ddof=0
    if spec.use_events:
        for k, v in ref.event_features(machine_id, np.array([t_ns], dtype=np.int64), spec).items():
            feats[k] = float(v[0])
    feats.update(ref.static_features(machine_id, spec))
    return {c: feats[c] for c in spec.columns()}


def vibration_zscore(hist_t_ns, hist_vibration, t_ns: int, current: float, window_h: int) -> float:
    """How unusual the newest vibration is versus readings in (t - window, t), current excluded.
    0 if fewer than 3 past readings or their std is 0. Std uses ddof=0, like every feature."""
    hist_t = np.asarray(hist_t_ns, dtype=np.int64)
    vib = np.asarray(hist_vibration, dtype=float)
    past = vib[(hist_t > t_ns - window_h * HOUR_NS) & (hist_t < t_ns)]
    if len(past) < 3:
        return 0.0
    sd = float(np.std(past))
    if sd == 0.0:
        return 0.0
    return float((current - float(np.mean(past))) / sd)
