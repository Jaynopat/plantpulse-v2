r"""Failures that happened soon after the same component's previous replacement (examiner item B3, Dec 2026).

Report material (thesis), not part of the running system. Writes docs/report/data/early_life_failures.json.
For every failure, hours since that machine's last replacement of the SAME component strictly before the
failure (the same "strictly before t" rule as hours_since_<comp> in plantpulse/features.py).
Run from the repo root:  .venv\Scripts\python.exe docs\report\figure_scripts\early_life_failures.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
f = pd.read_csv(ROOT / "data/PdM_failures.csv", parse_dates=["datetime"])
m = pd.read_csv(ROOT / "data/PdM_maint.csv", parse_dates=["datetime"])
hours = []
for _, r in f.iterrows():
    prev = m[(m.machineID == r.machineID) & (m.comp == r.failure) & (m.datetime < r.datetime)]
    hours.append((r.datetime - prev.datetime.max()).total_seconds() / 3600 if len(prev) else np.nan)
f["hours_since_same_comp"] = hours
test = f[f.datetime >= "2015-11-01"]
out = {"script": "docs/report/figure_scripts/early_life_failures.py",
       "failures_all": int(len(f)), "with_previous_replacement": int(f.hours_since_same_comp.notna().sum()),
       "min_hours_all": float(f.hours_since_same_comp.min()),
       "within_7_days_all": int((f.hours_since_same_comp < 7 * 24).sum()),
       "within_30_days_all": int((f.hours_since_same_comp < 30 * 24).sum()),
       "failures_test": int(len(test)), "min_hours_test": float(test.hours_since_same_comp.min()),
       "within_30_days_test": int((test.hours_since_same_comp < 30 * 24).sum())}
print(out)
(ROOT / "docs/report/data/early_life_failures.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
