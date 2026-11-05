"""Recompute the production model's TEST-period predictions in memory and draw the model figures.

Thesis figures: fig_5_1_pr_curves.png (precision-recall per component, warning threshold marked),
fig_5_2_calibration.png (reliability diagrams with bin counts) and fig_5_4_feature_contrib.png (top 12
features per component by mean |LightGBM pred_contrib| on test rows at or above that component's warning
threshold). Also writes docs/report/data/recomputed_test_metrics.json (sanity check against
models/20261102-005351-v2/report.md) and docs/report/data/feature_contrib.json.
Report material (thesis), not part of the running system.

How the test predictions are rebuilt - exactly as plantpulse/training.py train_and_save() does:
  load_pdm(data/) -> RefData.from_pdm_frames -> batch_features(all telemetry, FeatureSpec(metadata
  config, 'v2')) -> make_labels(horizon 24 h) -> split_masks()['test'] (t >= val_end, no down-sampling)
  -> booster.predict(X_test) for models/<version>/comp*.txt -> np.interp with calibration.json.
  PR-AUC uses plantpulse.training.ranking_metrics (sklearn average_precision_score), the same function
  training used. Nothing is written to models/; the model files are only read.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fig_5_ml_test.py
"""

from __future__ import annotations

import json

import numpy as np

from _style import COMP_STYLE, DATA, GOOD, INK, MUTED, PROD, ROOT, plt, save

from plantpulse.features import FeatureSpec, RefData, batch_features, to_ns  # noqa: E402
from plantpulse.training import load_pdm, make_labels, ranking_metrics, split_masks  # noqa: E402

BUNDLE = ROOT / "models" / PROD
REPORT_PR_AUC = {"comp1": 0.9808, "comp2": 0.9914, "comp3": 0.9902, "comp4": 0.9961}  # from report.md


def rebuild():
    import lightgbm as lgb

    meta = json.loads((BUNDLE / "metadata.json").read_text(encoding="utf-8"))
    cal = json.loads((BUNDLE / "calibration.json").read_text(encoding="utf-8"))
    cfg = meta["config"]
    spec = FeatureSpec(cfg, meta["feature_set"])
    assert spec.columns() == meta["features"], "feature order differs from metadata"
    raw = load_pdm(ROOT / cfg["data"]["dir"])
    ref = RefData.from_pdm_frames(raw["machines"], raw["maint"], raw["errors"])
    print("building features for", len(raw["telemetry"]), "rows ...", flush=True)
    feat = batch_features(raw["telemetry"], ref, spec)
    Y = make_labels(feat, raw["failures"], spec.components, cfg["labels"]["horizon_h"])
    te = split_masks(to_ns(feat["datetime"]), cfg)["test"]
    X = feat.loc[te, spec.columns()].to_numpy(dtype=float)
    out = {}
    for c in spec.components:
        booster = lgb.Booster(model_file=str(BUNDLE / f"{c}.txt"))
        rawp = booster.predict(X)
        p = np.interp(rawp, cal[c]["x"], cal[c]["y"])
        out[c] = {"y": Y[f"y_{c}"].to_numpy()[te], "p": p, "booster": booster}
    return meta, spec, X, out


def fig_pr(meta, res):
    from sklearn.metrics import precision_recall_curve
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 3.3))
    for ax, zoom in zip(axes, (False, True)):
        for c, r in res.items():
            st = COMP_STYLE[c]
            prec, rec, _ = precision_recall_curve(r["y"], r["p"])
            ax.plot(rec, prec, color=st["color"], ls=st["ls"], lw=1.6,
                    label=f"{c} (PR-AUC {r['metrics']['pr_auc']:.4f})")
            w = meta["thresholds"][c]["warning"]
            ax.plot(r["metrics"]["recall_at_warning"], r["metrics"]["precision_at_warning"], marker=st["marker"],
                    ms=7, mfc=st["color"], mec="white", mew=1.0, ls="none", zorder=5)
        if zoom:
            ax.set(xlim=(0.85, 1.005), ylim=(0.85, 1.005), title="Zoom: recall and precision 0.85-1")
        else:
            ax.set(xlim=(0, 1.02), ylim=(0, 1.03), title="Full range")
        ax.set(xlabel="Recall", ylabel="Precision")
    axes[0].legend(loc="lower left", handlelength=2.6)
    axes[1].text(0.86, 0.857, "markers = operating point at the\ncomponent's warning threshold",
                 fontsize=8, color=MUTED, va="bottom")
    fig.tight_layout()
    save(fig, "fig_5_1_pr_curves.png")


def fig_calibration(res, n_bins=10):
    fig = plt.figure(figsize=(6.5, 7.2))
    gs = fig.add_gridspec(5, 2, height_ratios=[3, 1.1, 0.45, 3, 1.1], hspace=0.12, wspace=0.28)
    bins_out = {}
    edges = np.linspace(0, 1, n_bins + 1)
    for k, (c, r) in enumerate(res.items()):
        row, col = 3 * (k // 2), k % 2
        ax = fig.add_subplot(gs[row, col])
        axh = fig.add_subplot(gs[row + 1, col], sharex=ax)
        st = COMP_STYLE[c]
        idx = np.clip(np.digitize(r["p"], edges[1:-1]), 0, n_bins - 1)
        rows = []
        for b in range(n_bins):
            m = idx == b
            if m.sum():
                rows.append((float(r["p"][m].mean()), float(r["y"][m].mean()), int(m.sum()), b))
        bins_out[c] = [{"bin": f"[{edges[b]:.1f}, {edges[b + 1]:.1f}{']' if b == n_bins - 1 else ')'}",
                        "mean_predicted": mp, "observed_frequency": of, "rows": n} for mp, of, n, b in rows]
        ax.plot([0, 1], [0, 1], color=MUTED, lw=0.9, ls=(0, (4, 3)), label="perfect calibration")
        ax.plot([x[0] for x in rows], [x[1] for x in rows], color=st["color"], ls=st["ls"], marker=st["marker"],
                ms=6, mec="white", mew=0.8, label=c)
        ax.set_title(c, loc="left")
        ax.set(xlim=(-0.02, 1.02), ylim=(-0.03, 1.05))
        ax.tick_params(labelbottom=False)
        if col == 0:
            ax.set_ylabel("Observed failure\nfrequency")
            axh.set_ylabel("Rows\n(log)")
        if k == 0:
            ax.legend(loc="lower right", fontsize=7.5)
        # bin counts: one bar per 0.1-wide bin, log scale (most test rows sit in the lowest bin)
        counts = np.bincount(idx, minlength=n_bins)
        axh.bar(edges[:-1] + 0.05, np.where(counts > 0, counts, np.nan), width=0.09, color=st["color"],
                edgecolor="white", linewidth=0.6)
        axh.set_yscale("log")
        axh.set_ylim(0.5, 10 ** 8)
        axh.set_yticks([1, 1e3, 1e6], ["1", "1e3", "1e6"])
        axh.grid(axis="x", visible=False)
        for b in range(n_bins):
            if counts[b]:
                axh.text(edges[b] + 0.05, counts[b] * 1.6, f"{counts[b]}", ha="center", va="bottom", fontsize=6,
                         color=INK)
        if row == 3:
            axh.set_xlabel("Calibrated probability")
        else:
            axh.tick_params(labelbottom=False)
    save(fig, "fig_5_2_calibration.png")
    return bins_out


def fig_contrib(meta, spec, X, res, top=12):
    out = {}
    fig, axes = plt.subplots(2, 2, figsize=(6.5, 7.0))
    for ax, (c, r) in zip(axes.flat, res.items()):
        w = meta["thresholds"][c]["warning"]
        sel = r["p"] >= w
        contrib = r["booster"].predict(X[sel], pred_contrib=True)[:, :-1]  # last column = bias
        mean_abs = np.abs(contrib).mean(axis=0)
        order = np.argsort(mean_abs)[::-1][:top]
        out[c] = {"rows_used": int(sel.sum()), "warning_threshold": w,
                  "top_features": [{"feature": spec.columns()[i], "mean_abs_contribution": float(mean_abs[i])}
                                   for i in order]}
        names = [spec.columns()[i] for i in order][::-1]
        vals = mean_abs[order][::-1]
        ax.barh(names, vals, color=COMP_STYLE[c]["color"], height=0.65, edgecolor="white", linewidth=0.6)
        ax.set_title(f"{c}: {sel.sum()} test rows >= warning", loc="right", fontsize=8.5)
        ax.tick_params(axis="y", labelsize=7.5, length=0)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Mean |contribution| (log-odds)", fontsize=8)
    fig.tight_layout(w_pad=1.5)
    save(fig, "fig_5_4_feature_contrib.png")
    return out


def main() -> None:
    meta, spec, X, res = rebuild()
    checks = {}
    for c, r in res.items():
        m = ranking_metrics(r["y"], r["p"], meta["thresholds"][c]["warning"])
        r["metrics"] = m
        rounded = round(m["pr_auc"], 4)
        checks[c] = {"pr_auc_recomputed": m["pr_auc"], "pr_auc_recomputed_4dp": rounded,
                     "pr_auc_report_md": REPORT_PR_AUC[c], "pr_auc_metadata": meta["metrics_test"][c]["pr_auc"],
                     "match_4dp": rounded == REPORT_PR_AUC[c],
                     "roc_auc": m["roc_auc"], "precision_at_warning": m["precision_at_warning"],
                     "recall_at_warning": m["recall_at_warning"], "test_rows": m["test_rows"],
                     "test_positive_rows": m["test_positive_rows"]}
        print(f"{c}: PR-AUC {m['pr_auc']:.6f} (report {REPORT_PR_AUC[c]}) -> "
              f"{'MATCH' if checks[c]['match_4dp'] else '*** MISMATCH ***'}")
    all_match = all(v["match_4dp"] for v in checks.values())
    if not all_match:
        print("!!!!! RECOMPUTED PR-AUC DOES NOT MATCH report.md - figures may not reflect the shipped model !!!!!")
    (DATA / "recomputed_test_metrics.json").write_text(json.dumps({
        "model_version": PROD, "method": __doc__.split("How the test predictions")[1].strip(),
        "all_match_report_md_4dp": all_match, "components": checks}, indent=2), encoding="utf-8")
    fig_pr(meta, res)
    bins = fig_calibration(res)
    contrib = fig_contrib(meta, spec, X, res)
    (DATA / "feature_contrib.json").write_text(json.dumps({
        "model_version": PROD, "rows": "TEST rows (t >= 2015-11-01) whose calibrated probability for that "
        "component is >= its warning threshold", "measure": "mean |LightGBM pred_contrib| (log-odds), bias excluded",
        "components": contrib, "calibration_bins_test": bins}, indent=2), encoding="utf-8")
    _ = GOOD


if __name__ == "__main__":
    main()
