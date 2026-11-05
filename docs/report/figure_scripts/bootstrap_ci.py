"""Machine-level bootstrap 95 % intervals for the production model's test metrics and the rule baseline.

Writes docs/report/data/bootstrap_ci.json. Method: the test period (t >= val_end) has one block of rows per
machine. Each resample draws the machines with replacement (same count as the test set; numpy
default_rng(42); 1000 resamples) and stacks the whole row block of every drawn machine (a machine drawn
twice appears twice). Readings of one machine stay together, so within-machine correlation is respected.
Per resample:
  - production model PR-AUC per component (sklearn average_precision_score, as ranking_metrics) and their mean
  - false-alarm episodes per machine-month (total over components and per component), model and rule
  - paired difference model minus rule in false alarms per machine-month (same resample)
Episodes are counted per machine with plantpulse.training.maintenance_metrics (they never span machines,
so the per-machine counts add up exactly to the full-test count). Machine-months = rows / MONTH_H.
Interval = 2.5th and 97.5th percentiles of the 1000 resample values (percentile bootstrap).
Model = models/<PROD> comp*.txt + calibration.json (only read); rule = mapped error count in (t-24h, t] >= 1.
Report material (thesis), not part of the running system.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\bootstrap_ci.py
"""

from __future__ import annotations

import json
import time

import numpy as np
from sklearn.metrics import average_precision_score

from _style import DATA, PROD
from _pipeline import Context
from rule_baseline import rule_scores

from plantpulse.training import MONTH_H, maintenance_metrics  # noqa: E402

N_BOOT, SEED = 1000, 42


def per_machine_false_alarms(ctx: Context, p: np.ndarray, comp: str, warning: float, machines) -> np.ndarray:
    t, mach, y = ctx.t_ns[ctx.te], ctx.machine[ctx.te], ctx.y(comp)[ctx.te]
    fails = ctx.test_failures(comp)
    out = np.zeros(len(machines), dtype=np.int64)
    for k, mid in enumerate(machines):
        sel = mach == mid
        r = maintenance_metrics(t[sel], mach[sel], p[sel], y[sel], {int(mid): fails.get(int(mid), np.empty(0))},
                                warning, ctx.horizon_h)
        out[k] = r["false_alarm_episodes"]
    return out


def ci(vals) -> dict:
    v = np.asarray([x for x in vals if x is not None], dtype=float)
    return {"point_estimate_full_test": None, "ci95_low": float(np.percentile(v, 2.5)),
            "ci95_high": float(np.percentile(v, 97.5)), "bootstrap_mean": float(v.mean()),
            "bootstrap_sd": float(v.std(ddof=1)), "valid_resamples": int(len(v))}


def main() -> None:
    t0 = time.time()
    ctx = Context()
    comps = ctx.comps
    mach_te = ctx.machine[ctx.te]
    machines = np.unique(mach_te)
    rows_of = {int(m): np.flatnonzero(mach_te == m) for m in machines}
    n_rows = np.array([len(rows_of[int(m)]) for m in machines])
    prod = ctx.production_test_predictions()
    rule = rule_scores(ctx)
    warn = {c: ctx.meta["thresholds"][c]["warning"] for c in comps}
    y_te = {c: ctx.y(c)[ctx.te] for c in comps}

    fa_model = {c: per_machine_false_alarms(ctx, prod[c], c, warn[c], machines) for c in comps}
    fa_rule = {c: per_machine_false_alarms(ctx, rule[c], c, 0.5, machines) for c in comps}
    mm_full = n_rows.sum() / MONTH_H
    point = {"model_pr_auc": {c: float(average_precision_score(y_te[c], prod[c])) for c in comps}}
    point["model_mean_pr_auc"] = float(np.mean(list(point["model_pr_auc"].values())))
    point["model_fa_per_mm_total"] = float(sum(fa_model[c].sum() for c in comps) / mm_full)
    point["rule_fa_per_mm_total"] = float(sum(fa_rule[c].sum() for c in comps) / mm_full)
    point["model_fa_per_mm"] = {c: float(fa_model[c].sum() / mm_full) for c in comps}
    point["rule_fa_per_mm"] = {c: float(fa_rule[c].sum() / mm_full) for c in comps}
    print("point estimates:", json.dumps(point), flush=True)

    rng = np.random.default_rng(SEED)
    boot = {"pr": {c: [] for c in comps}, "mean_pr": [], "fa_m": [], "fa_r": [], "diff": [],
            "fa_m_c": {c: [] for c in comps}, "fa_r_c": {c: [] for c in comps}}
    degenerate = 0
    for b in range(N_BOOT):
        pick = rng.integers(0, len(machines), size=len(machines))       # machine positions, with replacement
        idx = np.concatenate([rows_of[int(machines[k])] for k in pick])
        mm = n_rows[pick].sum() / MONTH_H
        prs = []
        for c in comps:
            yb = y_te[c][idx]
            if 0 < yb.sum() < len(yb):
                v = float(average_precision_score(yb, prod[c][idx]))
                prs.append(v)
            else:
                v = None
            boot["pr"][c].append(v)
        if len(prs) == len(comps):
            boot["mean_pr"].append(float(np.mean(prs)))
        else:
            degenerate += 1
        fm = sum(fa_model[c][pick].sum() for c in comps) / mm
        fr = sum(fa_rule[c][pick].sum() for c in comps) / mm
        boot["fa_m"].append(fm)
        boot["fa_r"].append(fr)
        boot["diff"].append(fm - fr)
        for c in comps:
            boot["fa_m_c"][c].append(fa_model[c][pick].sum() / mm)
            boot["fa_r_c"][c].append(fa_rule[c][pick].sum() / mm)
        if (b + 1) % 200 == 0:
            print(f"  {b + 1}/{N_BOOT} resamples ({time.time() - t0:.0f}s)", flush=True)

    def with_point(d, p):
        d["point_estimate_full_test"] = p
        return d

    out = {"script": "docs/report/figure_scripts/bootstrap_ci.py", "production_model_version": PROD,
           "method": "machine-level percentile bootstrap", "resamples": N_BOOT, "seed": SEED,
           "machines_in_test": int(len(machines)), "test_rows": int(ctx.te.sum()),
           "resamples_with_a_component_without_positives": degenerate,
           "production_model": {
               "pr_auc": {c: with_point(ci(boot["pr"][c]), point["model_pr_auc"][c]) for c in comps},
               "mean_pr_auc": with_point(ci(boot["mean_pr"]), point["model_mean_pr_auc"]),
               "false_alarms_per_machine_month_total": with_point(ci(boot["fa_m"]), point["model_fa_per_mm_total"]),
               "false_alarms_per_machine_month": {c: with_point(ci(boot["fa_m_c"][c]), point["model_fa_per_mm"][c])
                                                  for c in comps}},
           "rule_baseline": {
               "false_alarms_per_machine_month_total": with_point(ci(boot["fa_r"]), point["rule_fa_per_mm_total"]),
               "false_alarms_per_machine_month": {c: with_point(ci(boot["fa_r_c"][c]), point["rule_fa_per_mm"][c])
                                                  for c in comps}},
           "paired_difference_model_minus_rule_fa_per_machine_month_total": with_point(
               ci(boot["diff"]), point["model_fa_per_mm_total"] - point["rule_fa_per_mm_total"]),
           "seconds": round(time.time() - t0, 1)}
    (DATA / "bootstrap_ci.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    pm = out["production_model"]
    for c in comps:
        print(c, "PR-AUC", {k: round(v, 4) for k, v in pm["pr_auc"][c].items() if isinstance(v, float)})
    print("mean PR-AUC", pm["mean_pr_auc"])
    print("model FA/mm", pm["false_alarms_per_machine_month_total"])
    print("rule FA/mm", out["rule_baseline"]["false_alarms_per_machine_month_total"])
    print("diff", out["paired_difference_model_minus_rule_fa_per_machine_month_total"], f"({out['seconds']}s)")


if __name__ == "__main__":
    main()
