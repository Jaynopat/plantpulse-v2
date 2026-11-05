"""Feature-group ablation of the v2 model, trained IN MEMORY with the training.py functions.

Writes docs/report/data/ablation_no_errors.json. Variants (all monotone, same rule restricted to kept columns):
  full_v2_reproduction  all 38 v2 features - must reproduce models/<PROD> (checked against report.md
                        and metadata.json, and raw test predictions compared with the shipped comp*.txt)
  no_error_counts       v2 minus the five <errorX>_count_24h features (33 features)
  no_hours_since        v2 minus the four hours_since_<comp> features (34 features)
  errors_and_static     ONLY the five error counts + age + is_model1..4 (10 features)
Same split (split_masks, 24 h embargo), same down-sampling draw (default_rng(42) over all rows, 20 % of
healthy TRAIN rows), same LightGBM parameters and scale_pos_weight rule (fit_component), same isotonic
calibration on validation (fit_calibration), same thresholds (choose_thresholds) and the same test metrics
(ranking_metrics, maintenance_metrics). Nothing is written to models/; no registry entry is made.
Report material (thesis), not part of the running system.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\ablation_no_errors.py
"""

from __future__ import annotations

import json
import time

import numpy as np

from _style import DATA, PROD
from _pipeline import BUNDLE, Context, strip_private

REPORT_MD_PR_AUC = {"comp1": 0.9808, "comp2": 0.9914, "comp3": 0.9902, "comp4": 0.9961}  # report.md
REPORT_MD_MEAN_PR_AUC = 0.9896


def reproduction_check(ctx: Context, res: dict) -> dict:
    import lightgbm as lgb
    X = ctx.feat.loc[ctx.te, ctx.spec.columns()].to_numpy(dtype=float)
    out = {}
    for c in ctx.comps:
        shipped = lgb.Booster(model_file=str(BUNDLE / f"{c}.txt")).predict(X)
        m = res["metrics_test"][c]
        out[c] = {
            "pr_auc_in_memory": m["pr_auc"], "pr_auc_report_md": REPORT_MD_PR_AUC[c],
            "pr_auc_metadata": ctx.meta["metrics_test"][c]["pr_auc"],
            "match_3dp": round(m["pr_auc"], 3) == round(REPORT_MD_PR_AUC[c], 3),
            "match_4dp": round(m["pr_auc"], 4) == REPORT_MD_PR_AUC[c],
            "abs_diff_vs_metadata": abs(m["pr_auc"] - ctx.meta["metrics_test"][c]["pr_auc"]),
            "warning_in_memory": res["thresholds"][c]["warning"],
            "warning_production": ctx.meta["thresholds"][c]["warning"],
            "max_abs_diff_raw_test_prediction_vs_shipped_model": float(np.max(np.abs(res["_raw_test"][c] - shipped))),
        }
    mean = res["summary"]["mean_pr_auc"]
    return {"components": out, "mean_pr_auc_in_memory": mean, "mean_pr_auc_report_md": REPORT_MD_MEAN_PR_AUC,
            "mean_match_3dp": round(mean, 3) == round(REPORT_MD_MEAN_PR_AUC, 3),
            "all_match_3dp": all(v["match_3dp"] for v in out.values()),
            "all_match_4dp": all(v["match_4dp"] for v in out.values()),
            "thresholds_identical": all(v["warning_in_memory"] == v["warning_production"] for v in out.values())}


def main() -> None:
    t0 = time.time()
    ctx = Context()
    cols = ctx.spec.columns()
    err = [c for c in cols if c.startswith("error") and "_count_" in c]
    hrs = [c for c in cols if c.startswith("hours_since_")]
    static = ctx.spec.static_columns()
    variants = {
        "full_v2_reproduction": cols,
        "no_error_counts": [c for c in cols if c not in err],
        "no_hours_since": [c for c in cols if c not in hrs],
        "errors_and_static": err + static,
    }
    results = {}
    for name, vc in variants.items():
        print(f"== {name} ({len(vc)} features)", flush=True)
        results[name] = ctx.train_variant(vc, monotone=True)
        s = results[name]["summary"]
        print(f"   mean PR-AUC {s['mean_pr_auc']:.4f}  detected {s['failures_detected']}/{s['failures_total']}  "
              f"FA/mm {s['false_alarms_per_machine_month_total']:.3f}  ({results[name]['seconds']}s)", flush=True)
    check = reproduction_check(ctx, results["full_v2_reproduction"])
    print("reproduction:", json.dumps({k: v for k, v in check.items() if k != "components"}))
    for c, v in check["components"].items():
        print(f"  {c}: {v['pr_auc_in_memory']:.6f} vs {v['pr_auc_metadata']:.6f}  "
              f"max raw diff {v['max_abs_diff_raw_test_prediction_vs_shipped_model']:.2e}")
    out = {"script": "docs/report/figure_scripts/ablation_no_errors.py", "production_model_version": PROD,
           "config_source": f"models/{PROD}/metadata.json config snapshot",
           "test_rows": int(ctx.te.sum()), "machine_months": ctx.machine_months,
           "reproduction_check": check,
           "variants": {k: strip_private(v) for k, v in results.items()},
           "seconds_feature_build": round(ctx.seconds_to_build, 1),
           "seconds_total": round(time.time() - t0, 1)}
    (DATA / "ablation_no_errors.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"total {out['seconds_total']}s")


if __name__ == "__main__":
    main()
