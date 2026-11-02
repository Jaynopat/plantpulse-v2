"""Training pipeline: raw CSVs -> signed, calibrated, evaluated model bundle. Phase 2.

Steps (CLAUDE.md section 5):
 1. Features from the shared code (plantpulse/features.py) - the same code used live.
 2. Labels: y_<comp> = 1 if that component fails at f with t <= f < t + 24h.
 3. Time-based split with a 24h embargo (v1's random split leaked the future into training):
      train = before train_end - 24h | val = train_end .. val_end - 24h | test = from val_end
 4. Down-sample healthy rows to 20% in TRAIN only (val/test keep the real class balance).
 5. One LightGBM per component, monotone constraints, scale_pos_weight = min(neg/pos, 50).
 6. Isotonic calibration fitted on validation, stored as JSON points (no pickle).
 7. Thresholds from calibrated validation scores: warning minimises 10*FN + 1*FP; critical is
    the lowest threshold >= warning with precision >= 0.8, else the fallback
    min(0.99, max(warning*1.5, warning+0.1)) (agreed with Jane; recorded as critical_fallback).
 8. Test metrics: PR-AUC, ROC-AUC, precision/recall at warning, recall at precision >= 0.6, and
    maintenance-level metrics (failures detected, median lead time, false-alarm episodes per
    machine-month). All metrics use the calibrated probabilities the live system uses.
 9. Learned data-quality limits (train telemetry) and drift reference (validation features).
10. Write comp*.txt, calibration.json, metadata.json, report.md, evaluation.png; sign manifest.json;
    record in models/registry.json.
"""

from __future__ import annotations

import hashlib
import json
import math
import subprocess
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from plantpulse.config import ROOT
from plantpulse.features import HOUR_NS, FeatureSpec, RefData, batch_features, to_ns
from plantpulse.model import register_version
from plantpulse.security import sign_bundle

PDM_FILES = ["PdM_telemetry.csv", "PdM_machines.csv", "PdM_maint.csv", "PdM_errors.csv", "PdM_failures.csv"]
MONTH_H = 24 * 30.4375  # hours in an average month


# ------------------------------------------------------------------------------- data
def load_pdm(data_dir: str | Path) -> dict[str, pd.DataFrame]:
    """Read the five Azure PdM CSVs (column names unchanged)."""
    d = Path(data_dir)
    out = {name: pd.read_csv(d / f) for name, f in zip(["telemetry", "machines", "maint", "errors", "failures"],
                                                         PDM_FILES)}
    for name in ["telemetry", "maint", "errors", "failures"]:
        out[name]["datetime"] = pd.to_datetime(out[name]["datetime"])
    return out


def make_labels(feat: pd.DataFrame, failures: pd.DataFrame, components: list[str], horizon_h: int) -> pd.DataFrame:
    """y_<comp> = 1 if that component fails at f with t <= f < t + horizon."""
    t_all = to_ns(feat["datetime"])
    machine = feat["machineID"].to_numpy()
    labels = {f"y_{c}": np.zeros(len(feat), dtype=np.int8) for c in components}
    h = horizon_h * HOUR_NS
    for (mid, comp), g in failures.groupby(["machineID", "failure"]):
        if comp not in components:
            continue
        f = np.sort(to_ns(g["datetime"]))
        rows = np.flatnonzero(machine == mid)
        t = t_all[rows]
        i = np.searchsorted(f, t, side="left")              # first failure at or after t
        nxt = np.where(i < len(f), f[np.minimum(i, len(f) - 1)], np.iinfo(np.int64).max)
        labels[f"y_{comp}"][rows] |= (nxt < t + h).astype(np.int8)
    return pd.DataFrame(labels)


def split_masks(t_ns: np.ndarray, cfg: dict) -> dict[str, np.ndarray]:
    d = cfg["data"]
    emb = int(d["embargo_hours"]) * HOUR_NS
    train_end, val_end = to_ns([d["train_end"]])[0], to_ns([d["val_end"]])[0]
    return {
        "train": t_ns < train_end - emb,
        "val": (t_ns >= train_end) & (t_ns < val_end - emb),
        "test": t_ns >= val_end,
    }


# ------------------------------------------------------------------------------- model fitting
def fit_component(X: pd.DataFrame, y: np.ndarray, monotone: list[int] | None, cfg: dict):
    """One binary LightGBM. Returns (fitted classifier, scale_pos_weight used)."""
    import lightgbm as lgb

    t = cfg["training"]
    pos = int(y.sum())
    if pos == 0:
        raise ValueError("no positive examples in the training data for this component")
    spw = float(min((len(y) - pos) / pos, t["max_scale_pos_weight"]))
    clf = lgb.LGBMClassifier(objective="binary", scale_pos_weight=spw, random_state=t["random_state"],
                             monotone_constraints=monotone, verbose=-1, **t["lgbm"])
    clf.fit(X, y)
    return clf, spw


def fit_calibration(raw: np.ndarray, y: np.ndarray) -> dict:
    """Isotonic regression on validation scores, stored as plain JSON points {x, y}."""
    from sklearn.isotonic import IsotonicRegression

    if y.sum() == 0:
        raise ValueError("no positive examples in validation - cannot calibrate this component")
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(raw, y)
    return {"x": [float(v) for v in iso.X_thresholds_], "y": [float(v) for v in iso.y_thresholds_]}


def choose_thresholds(p: np.ndarray, y: np.ndarray, tcfg: dict) -> dict:
    """Warning = grid threshold with the lowest cost (cost_fn*FN + cost_fp*FP; ties -> lowest).
    Critical = lowest threshold >= warning with precision >= critical_precision, else fallback."""
    grid = np.round(np.arange(0.01, 0.9901, 0.005), 3)
    pos = y == 1
    costs = [tcfg["cost_fn"] * np.sum((p < th) & pos) + tcfg["cost_fp"] * np.sum((p >= th) & ~pos) for th in grid]
    warning = float(grid[int(np.argmin(costs))])
    critical = None
    for th in grid[grid >= warning]:
        pred = p >= th
        if not pred.any():
            break  # higher thresholds flag nothing either
        if y[pred].mean() >= tcfg["critical_precision"]:
            critical = float(th)
            break
    fallback = critical is None
    if fallback:
        critical = min(0.99, max(warning * 1.5, warning + 0.1))
    critical = max(float(critical), warning)  # never below warning
    return {"warning": warning, "critical": round(critical, 4), "critical_fallback": fallback,
            "val_cost_at_warning": float(min(costs))}


# ------------------------------------------------------------------------------- metrics
def _nan_to_none(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def ranking_metrics(y: np.ndarray, p: np.ndarray, warning: float) -> dict:
    from sklearn.metrics import average_precision_score, precision_recall_curve, roc_auc_score

    n_pos = int(y.sum())
    out = {"test_positive_rows": n_pos, "test_rows": int(len(y))}
    if n_pos == 0 or n_pos == len(y):
        out.update(pr_auc=None, roc_auc=None, recall_at_precision_0_6=None)
    else:
        prec, rec, _ = precision_recall_curve(y, p)
        ok = prec >= 0.6
        out.update(pr_auc=float(average_precision_score(y, p)), roc_auc=float(roc_auc_score(y, p)),
                   recall_at_precision_0_6=float(rec[ok].max()) if ok.any() else 0.0)
    pred = p >= warning
    tp = int(np.sum(pred & (y == 1)))
    out["precision_at_warning"] = float(tp / pred.sum()) if pred.sum() else 0.0
    out["recall_at_warning"] = float(tp / n_pos) if n_pos else None
    return out


def maintenance_metrics(t_ns: np.ndarray, machine: np.ndarray, p: np.ndarray, y: np.ndarray,
                        failure_times: dict[int, np.ndarray], warning: float, horizon_h: int) -> dict:
    """Metrics a maintenance planner cares about (test period, one component).
    - detected: a failure counts as detected if any reading in the 24h before it (t in (f-24h, f])
      has risk >= warning; lead time = f - first such reading.
    - false-alarm episode: a contiguous run of readings >= warning containing no positive label."""
    h = horizon_h * HOUR_NS
    n_fail, leads = 0, []
    false_eps = 0
    for mid in np.unique(machine):
        rows = np.flatnonzero(machine == mid)
        order = rows[np.argsort(t_ns[rows], kind="stable")]
        tm, pm, ym = t_ns[order], p[order], y[order]
        above = pm >= warning
        for f in failure_times.get(int(mid), []):
            win = (tm > f - h) & (tm <= f)
            if not win.any():
                continue
            n_fail += 1
            hits = np.flatnonzero(win & above)
            if len(hits):
                leads.append((f - tm[hits[0]]) / HOUR_NS)
        a = above.astype(np.int8)
        starts = np.flatnonzero(np.diff(np.concatenate([[0], a])) == 1)
        ends = np.flatnonzero(np.diff(np.concatenate([a, [0]])) == -1) + 1
        false_eps += sum(1 for s, e in zip(starts, ends) if not ym[s:e].any())
    machine_months = len(t_ns) / MONTH_H
    return {
        "failures": n_fail,
        "detected": len(leads),
        "median_lead_time_h": float(np.median(leads)) if leads else None,
        "false_alarm_episodes": int(false_eps),
        "false_alarms_per_machine_month": float(false_eps / machine_months) if machine_months else None,
    }


# ------------------------------------------------------------------------------- learned limits
def quality_limits(tel_train: pd.DataFrame, sensors: list[str], dq: dict) -> dict:
    """Per sensor: lo/hi = 0.1th/99.9th percentile widened by range_margin of the range;
    max_step = 99.9th percentile of per-machine hour-to-hour |change| x step_multiplier."""
    out = {}
    tel = tel_train.sort_values(["machineID", "datetime"])
    for s in sensors:
        q_lo, q_hi = np.percentile(tel[s], [0.1, 99.9])
        margin = dq["range_margin"] * (q_hi - q_lo)
        step = tel.groupby("machineID")[s].diff().abs().dropna()
        out[s] = {"lo": float(q_lo - margin), "hi": float(q_hi + margin),
                  "max_step": float(np.percentile(step, 99.9) * dq["step_multiplier"])}
    return {"sensors": out, "stuck_n": int(dq["stuck_n"]), "max_gap_h": float(dq["max_gap_h"])}


def drift_reference(X_val: pd.DataFrame) -> dict:
    """Per feature: decile edges and the share of validation rows in each bin.
    Bin rule: bin = searchsorted(edges, x, side='right')."""
    out = {}
    for col in X_val.columns:
        v = X_val[col].to_numpy(dtype=float)
        v = v[np.isfinite(v)]
        if len(v) == 0:
            continue
        edges = np.unique(np.quantile(v, np.linspace(0.1, 0.9, 9)))
        counts = np.bincount(np.searchsorted(edges, v, side="right"), minlength=len(edges) + 1)
        out[col] = {"edges": [float(e) for e in edges], "proportions": [float(c) for c in counts / len(v)]}
    return out


# ------------------------------------------------------------------------------- outputs
def _fmt(v, digits: int = 4) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "n/a"
    return f"{v:.{digits}f}" if isinstance(v, float) else str(v)


def write_report(path: Path, meta: dict, split_info: dict) -> None:
    comps = meta["components"]
    m = meta["metrics_test"]
    L = [f"# Model report - {meta['version']}", "",
         f"- Feature set: **{meta['feature_set']}** ({len(meta['features'])} features)",
         f"- Monotone constraints: **{'yes' if meta['monotone_enabled'] else 'no'}**",
         f"- Trained at: {meta['trained_at']}  |  git commit: {meta['git_commit']}",
         f"- Label: component fails within the next {meta['config']['labels']['horizon_h']} h", "",
         "## Data split (time-based, 24 h embargo)", "",
         "| split | from | to | rows | " + " | ".join(f"{c} positive rows" for c in comps) + " |",
         "|---|---|---|---|" + "---|" * len(comps)]
    for name, s in split_info.items():
        L.append(f"| {name} | {s['from']} | {s['to']} | {s['rows']} | "
                 + " | ".join(str(s['positives'][c]) for c in comps) + " |")
    L += ["", "Healthy rows down-sampled to "
          f"{meta['config']['training']['negative_sample_frac']:.0%} in train only.", "",
          "## Thresholds (chosen on validation, calibrated probabilities)", "",
          "| component | warning | critical | critical fallback used | scale_pos_weight |", "|---|---|---|---|---|"]
    for c in comps:
        t = meta["thresholds"][c]
        L.append(f"| {c} | {_fmt(t['warning'], 3)} | {_fmt(t['critical'], 3)} | "
                 f"{'yes' if t['critical_fallback'] else 'no'} | {_fmt(meta['scale_pos_weight'][c], 2)} |")
    L += ["", "## Test metrics (held-out period, from " + meta["config"]["data"]["val_end"] + ")", "",
          "| component | PR-AUC | ROC-AUC | precision@warning | recall@warning | recall@precision>=0.6 | test positive rows |",
          "|---|---|---|---|---|---|---|"]
    for c in comps:
        r = m[c]
        L.append(f"| {c} | {_fmt(r['pr_auc'])} | {_fmt(r['roc_auc'])} | {_fmt(r['precision_at_warning'])} | "
                 f"{_fmt(r['recall_at_warning'])} | {_fmt(r['recall_at_precision_0_6'])} | {r['test_positive_rows']} |")
    L += ["", f"**Mean PR-AUC: {_fmt(meta['summary']['mean_pr_auc'])}**  |  "
          f"Mean ROC-AUC: {_fmt(meta['summary']['mean_roc_auc'])}", "",
          "## Maintenance-level metrics (test)", "",
          f"Test period = {_fmt(m['machine_months'], 1)} machine-months.", "",
          "| component | failures | detected | median lead time (h) | false-alarm episodes | false alarms per machine-month |",
          "|---|---|---|---|---|---|"]
    for c in comps:
        r = m[c]
        L.append(f"| {c} | {r['failures']} | {r['detected']} | {_fmt(r['median_lead_time_h'], 1)} | "
                 f"{r['false_alarm_episodes']} | {_fmt(r['false_alarms_per_machine_month'], 3)} |")
    s = meta["summary"]
    L += ["", f"**Total: {s['failures_detected']} of {s['failures_total']} test failures detected.**", "",
          "## Notes", "",
          "- Dataset: Microsoft Azure Predictive Maintenance - synthetic, hourly; vibration is one averaged value.",
          "- All metrics use the calibrated probabilities the live system uses (ties from isotonic calibration "
          "can lower PR-AUC slightly versus raw scores).",
          "- A failure counts as detected if any reading in the 24 h before it reaches the warning threshold.",
          "- Numbers in this file are produced by code; do not edit by hand."]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def plot_evaluation(path: Path, results: dict, version: str) -> None:
    """Left: precision-recall curves (test). Right: calibration curves (test)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.calibration import calibration_curve
    from sklearn.metrics import precision_recall_curve

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    for c, (y, p) in results.items():
        if 0 < y.sum() < len(y):
            prec, rec, _ = precision_recall_curve(y, p)
            ax1.plot(rec, prec, label=c)
            frac, mean_p = calibration_curve(y, p, n_bins=10, strategy="uniform")
            ax2.plot(mean_p, frac, marker="o", label=c)
    ax1.set(xlabel="Recall", ylabel="Precision", title="Precision-recall (test)", xlim=(0, 1), ylim=(0, 1.02))
    ax2.plot([0, 1], [0, 1], "k--", lw=1, label="perfect")
    ax2.set(xlabel="Predicted probability", ylabel="Observed failure rate", title="Calibration (test)",
            xlim=(0, 1), ylim=(0, 1.02))
    ax1.legend()
    ax2.legend()
    fig.suptitle(f"PlantPulse v2 - {version}")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def _git_commit() -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                           timeout=10)
        return r.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _data_hashes(data_dir: Path) -> dict[str, str]:
    out = {}
    for f in PDM_FILES:
        h = hashlib.sha256()
        with open(data_dir / f, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        out[f] = h.hexdigest()
    return out


def _span(t_ns: np.ndarray) -> tuple[str, str]:
    if len(t_ns) == 0:
        return "-", "-"
    lo, hi = pd.to_datetime([t_ns.min(), t_ns.max()])
    return f"{lo:%Y-%m-%d %H:%M}", f"{hi:%Y-%m-%d %H:%M}"


# ------------------------------------------------------------------------------- main entry
def train_and_save(cfg: dict, data_dir: str | Path, models_dir: str | Path, key: bytes,
                   feature_set: str = "v2", monotone: bool = True, version: str | None = None,
                   log=print) -> tuple[str, Path, dict]:
    """Train, evaluate, write and sign one model version. Returns (version, bundle_dir, metadata)."""
    data_dir, models_dir = Path(data_dir), Path(models_dir)
    spec = FeatureSpec(cfg, feature_set)
    comps = spec.components
    version = version or (datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{feature_set}"
                          + ("" if monotone else "-nomono"))
    bundle = models_dir / version
    if bundle.exists():
        raise FileExistsError(f"{bundle} already exists")

    log(f"[1/7] Loading data from {data_dir} ...")
    raw = load_pdm(data_dir)
    ref = RefData.from_pdm_frames(raw["machines"], raw["maint"], raw["errors"])

    log(f"[2/7] Building {feature_set} features ({len(spec.columns())} columns) for {len(raw['telemetry'])} rows ...")
    feat = batch_features(raw["telemetry"], ref, spec)
    Y = make_labels(feat, raw["failures"], comps, cfg["labels"]["horizon_h"])
    t_ns = to_ns(feat["datetime"])
    masks = split_masks(t_ns, cfg)
    X = feat[spec.columns()]

    rng = np.random.default_rng(cfg["training"]["random_state"])
    healthy = Y.to_numpy().sum(axis=1) == 0
    keep = ~healthy | (rng.random(len(feat)) < cfg["training"]["negative_sample_frac"])
    tr = masks["train"] & keep
    va, te = masks["val"], masks["test"]
    split_info = {}
    for name, mask in [("train (after down-sampling)", tr), ("validation", va), ("test", te)]:
        lo, hi = _span(t_ns[mask])
        split_info[name] = {"from": lo, "to": hi, "rows": int(mask.sum()),
                            "positives": {c: int(Y[f"y_{c}"].to_numpy()[mask].sum()) for c in comps}}
    log(f"      train rows {tr.sum()}, validation rows {va.sum()}, test rows {te.sum()}")

    log(f"[3/7] Training {len(comps)} LightGBM models (monotone={monotone}) ...")
    bundle.mkdir(parents=True)
    calibration, thresholds, spw_used, monotone_map = {}, {}, {}, {}
    metrics, curves = {}, {}
    val_end_ns = to_ns([cfg["data"]["val_end"]])[0]
    test_last_ns = t_ns[te].max() if te.any() else val_end_ns
    for c in comps:
        y_all = Y[f"y_{c}"].to_numpy()
        mono = spec.monotone_for(c)
        monotone_map[c] = mono
        clf, spw = fit_component(X[tr], y_all[tr], mono if monotone else None, cfg)
        spw_used[c] = spw
        booster = clf.booster_
        booster.save_model(str(bundle / f"{c}.txt"))
        # Calibrate + thresholds on validation
        raw_val = booster.predict(X[va].to_numpy())
        calibration[c] = fit_calibration(raw_val, y_all[va])
        p_val = np.interp(raw_val, calibration[c]["x"], calibration[c]["y"])
        thresholds[c] = choose_thresholds(p_val, y_all[va], cfg["thresholds"])
        # Test
        p_test = np.interp(booster.predict(X[te].to_numpy()), calibration[c]["x"], calibration[c]["y"])
        y_test = y_all[te]
        fails = raw["failures"][(raw["failures"]["failure"] == c)]
        f_ns = to_ns(fails["datetime"]) if len(fails) else np.empty(0, np.int64)
        in_test = (f_ns >= val_end_ns) & (f_ns <= test_last_ns)
        f_by_machine: dict[int, list] = {}
        for mid, f in zip(fails["machineID"].to_numpy()[in_test], f_ns[in_test]):
            f_by_machine.setdefault(int(mid), []).append(int(f))
        r = ranking_metrics(y_test, p_test, thresholds[c]["warning"])
        r.update(maintenance_metrics(t_ns[te], feat["machineID"].to_numpy()[te], p_test, y_test,
                                     {k: np.array(v) for k, v in f_by_machine.items()},
                                     thresholds[c]["warning"], cfg["labels"]["horizon_h"]))
        metrics[c] = r
        curves[c] = (y_test, p_test)
        log(f"      {c}: PR-AUC {_fmt(r['pr_auc'])}  warning {thresholds[c]['warning']:.3f}  "
            f"critical {thresholds[c]['critical']:.3f}{' (fallback)' if thresholds[c]['critical_fallback'] else ''}  "
            f"detected {r['detected']}/{r['failures']}")
    metrics["machine_months"] = float(te.sum() / MONTH_H)

    log("[4/7] Learning data-quality limits (train) and drift reference (validation) ...")
    tel = raw["telemetry"]
    tel_ns = to_ns(tel["datetime"])
    tel_train = tel[split_masks(tel_ns, cfg)["train"]]
    limits = quality_limits(tel_train, spec.sensors, cfg["data_quality"])
    drift = drift_reference(X[va])

    pr = [metrics[c]["pr_auc"] for c in comps if metrics[c]["pr_auc"] is not None]
    roc = [metrics[c]["roc_auc"] for c in comps if metrics[c]["roc_auc"] is not None]
    summary = {
        "mean_pr_auc": float(np.mean(pr)) if pr else None,
        "mean_roc_auc": float(np.mean(roc)) if roc else None,
        "failures_total": int(sum(metrics[c]["failures"] for c in comps)),
        "failures_detected": int(sum(metrics[c]["detected"] for c in comps)),
    }
    meta = {
        "version": version,
        "feature_set": feature_set,
        "features": spec.columns(),
        "components": comps,
        "monotone_enabled": bool(monotone),
        "monotone": monotone_map if monotone else {c: [0] * len(spec.columns()) for c in comps},
        "thresholds": thresholds,
        "scale_pos_weight": spw_used,
        "quality_limits": limits,
        "drift_reference": drift,
        "metrics_test": {k: ({kk: _nan_to_none(vv) for kk, vv in v.items()} if isinstance(v, dict) else v)
                         for k, v in metrics.items()},
        "summary": summary,
        "splits": split_info,
        "data_sha256": _data_hashes(data_dir),
        "git_commit": _git_commit(),
        "trained_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "config": cfg,
    }

    log("[5/7] Writing calibration.json, metadata.json, report.md, evaluation.png ...")
    (bundle / "calibration.json").write_text(json.dumps(calibration), encoding="utf-8")
    (bundle / "metadata.json").write_text(json.dumps(meta, indent=2, allow_nan=False), encoding="utf-8")
    write_report(bundle / "report.md", meta, split_info)
    plot_evaluation(bundle / "evaluation.png", curves, version)

    log("[6/7] Signing manifest.json (SHA-256 of every file + HMAC-SHA256) ...")
    sign_bundle(bundle, key, version)

    eligible = feature_set == "v2" and monotone  # ablation runs never auto-become production
    became = register_version(models_dir, meta, eligible)
    log(f"[7/7] Registered {version}" + (" -> PRODUCTION (first default model)" if became else
                                           " (not production)" if not eligible else
                                           " (production unchanged; use ml.promote to switch)"))
    return version, bundle, meta
