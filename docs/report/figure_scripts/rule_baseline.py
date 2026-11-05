"""Rule baseline "warn compX at hour t if its mapped error count in (t-24h, t] >= 1" vs the production model.

Writes docs/report/data/rule_baseline.json. Mapping: error1->comp1, error2|error3->comp2, error4->comp3,
error5->comp4 (measured in dataset_error_pattern.py). The rule's score is binary (1 = warn, 0 = not),
evaluated on the SAME test rows (t >= val_end, no down-sampling), labels and metric functions as
plantpulse/training.py: ranking_metrics(y, score, warning=0.5) and maintenance_metrics(..., warning=0.5).
The error counts are the model's own feature columns (<errorX>_count_24h from plantpulse/features.py).
The production model's numbers are recomputed in memory from models/<PROD>/comp*.txt + calibration.json
(files only read) and checked against report.md.

PR-AUC for a binary score: sklearn average_precision_score sees only two thresholds, so
AP = recall(1) * precision(1) + (1 - recall(1)) * prevalence. It is not a ranking quality measure here; it
is a fixed function of the rule's single precision/recall point. Compare the rule with the model on
precision/recall at the operating point and on the maintenance metrics, not on PR-AUC alone.
Report material (thesis), not part of the running system.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\rule_baseline.py
"""

from __future__ import annotations

import json
import time

import numpy as np

from _style import DATA, PROD
from _pipeline import ERROR_MAP, Context, summarise

REPORT_MD = {  # models/20261102-005351-v2/report.md, copied for the side-by-side check
    "comp1": {"pr_auc": 0.9808, "detected": 30, "false_alarm_episodes": 2},
    "comp2": {"pr_auc": 0.9914, "detected": 45, "false_alarm_episodes": 15},
    "comp3": {"pr_auc": 0.9902, "detected": 20, "false_alarm_episodes": 2},
    "comp4": {"pr_auc": 0.9961, "detected": 26, "false_alarm_episodes": 16},
}


def rule_scores(ctx: Context) -> dict[str, np.ndarray]:
    w = ctx.spec.error_window_h
    out = {}
    for c, errs in ERROR_MAP.items():
        n = sum(ctx.feat.loc[ctx.te, f"{e}_count_{w}h"].to_numpy() for e in errs)
        out[c] = (n >= 1).astype(float)
    return out


def main() -> None:
    t0 = time.time()
    ctx = Context()
    rule = rule_scores(ctx)
    prod_p = ctx.production_test_predictions()
    res = {"rule": {}, "production_model": {}, "check_vs_report_md": {}}
    for c in ctx.comps:
        r = ctx.evaluate(c, rule[c], 0.5)
        y = ctx.y(c)[ctx.te]
        prev = float(y.mean())
        r["binary_ap_formula_check"] = float(r["recall_at_warning"] * r["precision_at_warning"]
                                             + (1 - r["recall_at_warning"]) * prev)
        r["prevalence"] = prev
        r["rows_flagged"] = int(rule[c].sum())
        res["rule"][c] = r
        w = ctx.meta["thresholds"][c]["warning"]
        m = ctx.evaluate(c, prod_p[c], w)
        m["warning_threshold"] = w
        m["rows_flagged"] = int((prod_p[c] >= w).sum())
        res["production_model"][c] = m
        res["check_vs_report_md"][c] = {
            "pr_auc_match_4dp": round(m["pr_auc"], 4) == REPORT_MD[c]["pr_auc"],
            "detected_match": m["detected"] == REPORT_MD[c]["detected"],
            "false_alarm_episodes_match": m["false_alarm_episodes"] == REPORT_MD[c]["false_alarm_episodes"]}
        print(f"{c}: RULE  P {r['precision_at_warning']:.4f} R {r['recall_at_warning']:.4f} AP {r['pr_auc']:.4f} "
              f"det {r['detected']}/{r['failures']} lead {r['median_lead_time_h']} FA {r['false_alarm_episodes']} "
              f"({r['false_alarms_per_machine_month']:.3f}/mm) | MODEL P {m['precision_at_warning']:.4f} "
              f"R {m['recall_at_warning']:.4f} AP {m['pr_auc']:.4f} det {m['detected']} FA {m['false_alarm_episodes']}")
    res["rule_summary"] = summarise(res["rule"], ctx.comps, ctx.machine_months)
    res["production_summary"] = summarise(res["production_model"], ctx.comps, ctx.machine_months)
    res["all_match_report_md"] = all(all(v.values()) for v in res["check_vs_report_md"].values())
    out = {"script": "docs/report/figure_scripts/rule_baseline.py", "production_model_version": PROD,
           "rule": "warn compX at hour t if mapped error count in (t-24h, t] >= 1",
           "error_to_component_map": ERROR_MAP,
           "test_rows": int(ctx.te.sum()), "machine_months": ctx.machine_months,
           "rule_operating_threshold": 0.5,
           "pr_auc_note": ("Binary score: average_precision = recall*precision + (1-recall)*prevalence; "
                           "it reflects one operating point, not a ranking."),
           **res, "seconds": round(time.time() - t0, 1)}
    (DATA / "rule_baseline.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("rule summary:", res["rule_summary"])
    print("model summary:", res["production_summary"])
    print("production recompute matches report.md:", res["all_match_report_md"], f"({out['seconds']}s)")


if __name__ == "__main__":
    main()
