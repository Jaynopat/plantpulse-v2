"""Data-quality gate: label every reading OK / SUSPECT / BAD before it is scored. Phase 3.

Why: a model scores whatever it is given. Garbage in (a stuck sensor, a replayed message, an
impossible value) means garbage risk out, or an attacker steering the model. The gate uses
limits LEARNED from training data (models/<version>/metadata.json "quality_limits").

BAD (not scored, not added to history):
  MISSING_<sensor>   value missing or not a finite number
  DUPLICATE_MSG_ID   msg_id already seen (last 500 per machine)
  OUT_OF_ORDER       event time not newer than the last accepted reading
  RANGE_<sensor>     outside the learned lo/hi range
SUSPECT (scored, but can never open an alert):
  GAP                more than max_gap_h hours since the last accepted reading
  STEP_<sensor>      jump bigger than the learned max_step (only between consecutive readings)
  STUCK_<sensor>     same value stuck_n readings in a row
  UNKNOWN_MACHINE    no machine metadata
Only accepted (OK / SUSPECT) readings update the gate's memory.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

from plantpulse.features import HOUR_NS

OK, SUSPECT, BAD = "OK", "SUSPECT", "BAD"


@dataclass
class _MachineState:
    last_t: int | None = None
    last_vals: dict | None = None
    same_count: dict = field(default_factory=dict)       # sensor -> consecutive identical readings
    msg_ids: deque = field(default_factory=deque)        # recent msg_ids, oldest first
    msg_set: set = field(default_factory=set)


class DataQualityGate:
    def __init__(self, quality_limits: dict, recent_msg_ids: int = 500):
        self.limits = quality_limits["sensors"]           # {sensor: {lo, hi, max_step}}
        self.sensors = list(self.limits)
        self.stuck_n = int(quality_limits["stuck_n"])
        self.max_gap_ns = float(quality_limits["max_gap_h"]) * HOUR_NS
        self.recent_msg_ids = int(recent_msg_ids)
        self._state: dict[int, _MachineState] = {}

    def reset(self) -> None:
        self._state.clear()

    def check(self, machine_id: int, msg_id: str, t_ns: int, values: dict, known_machine: bool = True
              ) -> tuple[str, list[str]]:
        """Return (status, flags). Updates memory only if the reading is accepted."""
        st = self._state.setdefault(int(machine_id), _MachineState())
        flags: list[str] = []

        # ---- BAD checks
        clean = {}
        for s in self.sensors:
            v = values.get(s)
            if v is None or not isinstance(v, (int, float)) or not math.isfinite(v):
                flags.append(f"MISSING_{s}")
            else:
                clean[s] = float(v)
        if msg_id in st.msg_set:
            flags.append("DUPLICATE_MSG_ID")
        if st.last_t is not None and t_ns <= st.last_t:
            flags.append("OUT_OF_ORDER")
        for s, v in clean.items():
            if not (self.limits[s]["lo"] <= v <= self.limits[s]["hi"]):
                flags.append(f"RANGE_{s}")
        if flags:
            return BAD, flags

        # ---- SUSPECT checks
        gap = st.last_t is not None and (t_ns - st.last_t) > self.max_gap_ns
        if gap:
            flags.append("GAP")
        for s, v in clean.items():
            if st.last_vals is not None and not gap and abs(v - st.last_vals[s]) > self.limits[s]["max_step"]:
                flags.append(f"STEP_{s}")
        new_counts = {s: (st.same_count.get(s, 1) + 1 if st.last_vals is not None and clean[s] == st.last_vals[s]
                          else 1) for s in clean}
        flags += [f"STUCK_{s}" for s, n in new_counts.items() if n >= self.stuck_n]
        if not known_machine:
            flags.append("UNKNOWN_MACHINE")

        self._remember(st, msg_id, t_ns, clean, new_counts)
        return (SUSPECT if flags else OK), flags

    def seed(self, machine_id: int, msg_id: str | None, t_ns: int, values: dict) -> None:
        """Warm start: remember a reading from the database without checking it."""
        st = self._state.setdefault(int(machine_id), _MachineState())
        clean = {s: float(values[s]) for s in self.sensors}
        counts = {s: (st.same_count.get(s, 1) + 1 if st.last_vals is not None and clean[s] == st.last_vals[s]
                      else 1) for s in clean}
        self._remember(st, msg_id, t_ns, clean, counts)

    def _remember(self, st: _MachineState, msg_id, t_ns, clean, counts) -> None:
        st.last_t, st.last_vals, st.same_count = int(t_ns), clean, counts
        if msg_id:
            st.msg_ids.append(msg_id)
            st.msg_set.add(msg_id)
            while len(st.msg_ids) > self.recent_msg_ids:
                st.msg_set.discard(st.msg_ids.popleft())
