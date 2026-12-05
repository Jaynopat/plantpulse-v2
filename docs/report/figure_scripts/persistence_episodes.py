"""False-alarm episodes AFTER the three-reading persistence rule (examiner item B2, Dec 2026).

Report material (thesis), not part of the running system. Writes docs/report/data/persistence_episodes.json.

Table 5.10 counts a false-alarm episode as any contiguous run of hourly readings at or above the warning
threshold that contains no positive label, even a run of one reading. The live alert lifecycle
(plantpulse/alerting.py, persistence_n = 3) only opens an alert after 3 consecutive qualifying readings,
so a technician never sees runs of 1 or 2 readings. This script recounts, per component and on the same
test rows and calibrated probabilities of the shipped production model:

  A. persistence only: runs >= warning of length >= persistence_n that contain no positive label;
     detection = a failure f has a reading in (f - 24 h, f] that is the persistence_n-th (or later)
     consecutive reading >= warning; lead time = f - first such reading.
  B. persistence + hysteresis close (closer to the lifecycle): an alert opens at the persistence_n-th
     consecutive reading >= warning and closes after close_n consecutive readings < hysteresis_ratio x
     warning; a false alert is an opened alert whose open interval contains no positive label.

Both are per-component approximations. The real lifecycle is per machine (one open alert per machine),
ignores SUSPECT readings for opening and applies maintenance/dismissal suppression; those are not modelled.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\persistence_episodes.py
"""

from __future__ import annotations

import json

import numpy as np

from _style import DATA, PROD
from _pipeline import Context

HOUR_NS = 3600 * 10**9


def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    a = mask.astype(np.int8)
    starts = np.flatnonzero(np.diff(np.concatenate([[0], a])) == 1)
    ends = np.flatnonzero(np.diff(np.concatenate([a, [0]])) == -1) + 1
    return list(zip(starts, ends))


def per_component(t, m, p, y, fails, warn, n_open, n_close, ratio, horizon_h):
    h = horizon_h * HOUR_NS
    res = {"raw_episodes": 0, "persist_episodes": 0, "hyst_false_alerts": 0, "hyst_alerts": 0,
           "failures": 0, "persist_detected": 0, "persist_leads": []}
    for mid in np.unique(m):
        idx = np.flatnonzero(m == mid)
        idx = idx[np.argsort(t[idx], kind="stable")]
        tm, pm, ym = t[idx], p[idx], y[idx]
        above = pm >= warn
        # consecutive count of readings >= warning ending at each row
        streak = np.zeros(len(pm), dtype=int)
        for i in range(len(pm)):
            streak[i] = (streak[i - 1] + 1 if i else 1) if above[i] else 0
        for s, e in runs(above):
            if not ym[s:e].any():
                res["raw_episodes"] += 1
                if e - s >= n_open:
                    res["persist_episodes"] += 1
        for f in fails.get(int(mid), []):
            win = (tm > f - h) & (tm <= f)
            if not win.any():
                continue
            res["failures"] += 1
            hits = np.flatnonzero(win & (streak >= n_open))
            if len(hits):
                res["persist_detected"] += 1
                res["persist_leads"].append((f - tm[hits[0]]) / HOUR_NS)
        # B: open at n_open-th consecutive reading >= warn, close after n_close readings < ratio*warn
        cool = pm < ratio * warn
        i, n = 0, len(pm)
        while i < n:
            if streak[i] >= n_open:
                start, cool_run, j = i, 0, i
                while j < n:
                    cool_run = cool_run + 1 if cool[j] else 0
                    if cool_run >= n_close:
                        break
                    j += 1
                end = min(j, n - 1)
                res["hyst_alerts"] += 1
                if not ym[start:end + 1].any():
                    res["hyst_false_alerts"] += 1
                i = end + 1
            else:
                i += 1
    leads = res.pop("persist_leads")
    res["persist_median_lead_h"] = float(np.median(leads)) if leads else None
    return res


def main() -> None:
    ctx = Context()
    a = ctx.cfg["alerting"]
    n_open, n_close, ratio = a["persistence_n"], a["close_n"], a["hysteresis_ratio"]
    prod = ctx.production_test_predictions()
    t, m = ctx.t_ns[ctx.te], ctx.machine[ctx.te]
    out = {"script": "docs/report/figure_scripts/persistence_episodes.py", "production_model_version": PROD,
           "persistence_n": n_open, "close_n": n_close, "hysteresis_ratio": ratio,
           "machine_months": ctx.machine_months, "components": {}}
    for c in ctx.comps:
        w = ctx.meta["thresholds"][c]["warning"]
        r = per_component(t, m, prod[c], ctx.y(c)[ctx.te], ctx.test_failures(c), w,
                          n_open, n_close, ratio, ctx.horizon_h)
        r["warning"] = w
        for k in ("raw_episodes", "persist_episodes", "hyst_false_alerts"):
            r[k + "_per_machine_month"] = r[k] / ctx.machine_months
        out["components"][c] = r
        print(c, r, flush=True)
    tot = {k: sum(out["components"][c][k] for c in ctx.comps)
           for k in ("failures", "persist_detected", "raw_episodes", "persist_episodes",
                     "hyst_alerts", "hyst_false_alerts")}
    for k in ("raw_episodes", "persist_episodes", "hyst_false_alerts"):
        tot[k + "_per_machine_month"] = tot[k] / ctx.machine_months
    out["total"] = tot
    print("TOTAL", tot)
    (DATA / "persistence_episodes.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
