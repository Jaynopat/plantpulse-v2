"""Training-data poisoning (label flips) and an out-of-fold screening defence. Phase 7.

Run from the repo root:   python -m experiments.poisoning          (full: 7 rates, 400 trees, 5 folds)
                          python -m experiments.poisoning --fast   (4 rates, 150 trees, 3 folds)
Writes experiments/results/poisoning.csv and poisoning.png.

Threat: the attacker can edit TRAINING labels (e.g. the maintenance / failure log the labels come from).
Attack at flip rate p, per component, on the train rows only:
  - p% of the positive rows (failure within 24 h) are relabelled healthy  -> hides failures
  - the SAME number of healthy rows are relabelled failing                 -> label counts unchanged (stealthy)
Validation and test labels stay clean, so all metrics measure damage to the REAL task.
Defence - out-of-fold (OOF) screening: split the train rows into k folds GROUPED BY MACHINE, train on
k-1 folds and score the held-out fold, so no row is scored by a model that saw that machine. A row is
dropped when its label disagrees with how the held-out model scores it: labelled failing but scored at
or below the median score of rows labelled healthy, or labelled healthy but scored at or above the
median score of rows labelled failing. The model is then retrained on the remaining rows.
Metrics (clean test, summed / averaged over the 4 components): mean PR-AUC, failures detected,
false-alarm episodes per machine-month; for the defence also how many flipped rows it caught and how many
clean rows it dropped by mistake.
"""

from __future__ import annotations

import argparse
import csv
import time

import numpy as np

from experiments.common import RESULTS, build_dataset, fast_config, train_eval_component
from plantpulse.training import MONTH_H, fit_component


def poison(y: np.ndarray, rate: float, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Return (poisoned labels, boolean mask of flipped rows)."""
    y = y.copy()
    pos, neg = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
    n = int(round(rate * len(pos)))
    flip_pos = rng.choice(pos, size=n, replace=False) if n else np.empty(0, int)
    flip_neg = rng.choice(neg, size=n, replace=False) if n else np.empty(0, int)
    y[flip_pos], y[flip_neg] = 0, 1
    flipped = np.zeros(len(y), dtype=bool)
    flipped[flip_pos] = flipped[flip_neg] = True
    return y, flipped


def oof_screen(X, y: np.ndarray, machines: np.ndarray, comp_monotone, cfg: dict, folds: int,
               rng: np.random.Generator) -> np.ndarray:
    """Boolean mask of rows to KEEP after out-of-fold screening (folds grouped by machine)."""
    uniq = rng.permutation(np.unique(machines))
    fold_of_machine = {m: i % folds for i, m in enumerate(uniq)}
    fold = np.array([fold_of_machine[m] for m in machines])
    score = np.zeros(len(y))
    for k in range(folds):
        held = fold == k
        if y[~held].sum() == 0:
            continue
        clf, _ = fit_component(X[~held], y[~held], comp_monotone, cfg)
        score[held] = clf.booster_.predict(X[held].to_numpy())
    if y.sum() == 0 or (y == 0).sum() == 0:
        return np.ones(len(y), dtype=bool)
    med_healthy = np.median(score[y == 0])
    med_failing = np.median(score[y == 1])
    suspicious = ((y == 1) & (score <= med_healthy)) | ((y == 0) & (score >= med_failing))
    return ~suspicious


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fast", action="store_true", help="4 rates, 150 trees, 3 folds")
    args = parser.parse_args()
    rates = [0.0, 0.1, 0.3, 0.5] if args.fast else [0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5]
    folds = 3 if args.fast else 5
    t0 = time.time()
    ds = build_dataset()
    cfg = fast_config(ds.cfg, 150) if args.fast else ds.cfg
    tr_idx = np.flatnonzero(ds.tr)
    X_tr, m_tr = ds.X.iloc[tr_idx], ds.machine[tr_idx]
    machine_months = float(ds.te.sum() / MONTH_H)   # as in train_and_save
    rows = []
    for rate in rates:
        for defence in ("none", "oof_screening"):
            pr, det, fails, false_eps = [], 0, 0, 0
            flipped_total = caught = clean_dropped = kept_total = 0
            for ci, comp in enumerate(ds.spec.components):
                rng = np.random.default_rng(1000 + int(rate * 100) * 10 + ci)   # same flips for both arms
                y_clean = ds.Y[f"y_{comp}"].to_numpy()[tr_idx]
                y_pois, flipped = poison(y_clean, rate, rng)
                keep = np.ones(len(y_pois), dtype=bool)
                if defence == "oof_screening":
                    keep = oof_screen(X_tr, y_pois, m_tr, ds.spec.monotone_for(comp), cfg, folds,
                                      np.random.default_rng(7 + ci))
                mask = np.zeros(len(ds.X), dtype=bool)
                mask[tr_idx[keep]] = True
                r = train_eval_component(ds, comp, y_pois[keep], mask, cfg)
                pr.append(r["pr_auc"])
                det += r["detected"]
                fails += r["failures"]
                false_eps += r["false_alarm_episodes"]
                flipped_total += int(flipped.sum())
                caught += int((flipped & ~keep).sum())
                clean_dropped += int((~flipped & ~keep).sum())
                kept_total += int(keep.sum())
            row = {"flip_rate": rate, "defence": defence, "mean_pr_auc": round(float(np.mean(pr)), 4),
                   "failures_detected": det, "failures": fails,
                   "false_alarms_per_machine_month": round(false_eps / machine_months, 3),
                   "flipped_rows": flipped_total,
                   "flipped_rows_removed": caught if defence != "none" else "",
                   "clean_rows_removed": clean_dropped if defence != "none" else "",
                   "train_rows_used": kept_total, "trees": cfg["training"]["lgbm"]["n_estimators"],
                   "folds": folds if defence != "none" else ""}
            rows.append(row)
            print(f"rate {rate:.2f} {defence:14} PR-AUC {row['mean_pr_auc']:.4f}  detected {det}/{fails}  "
                  f"false alarms/machine-month {row['false_alarms_per_machine_month']}"
                  + (f"  caught {caught}/{flipped_total} flipped, dropped {clean_dropped} clean"
                     if defence != "none" else ""), flush=True)

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / "poisoning.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    plot(rows)
    print(f"\nwrote {out.relative_to(RESULTS.parents[1]).as_posix()} and poisoning.png "
          f"({'fast' if args.fast else 'full'} run, {time.time() - t0:.0f} s)")


def plot(rows: list[dict]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for defence, style in (("none", "o-"), ("oof_screening", "s--")):
        r = [x for x in rows if x["defence"] == defence]
        rates = [x["flip_rate"] * 100 for x in r]
        axes[0].plot(rates, [x["mean_pr_auc"] for x in r], style, label=defence)
        axes[1].plot(rates, [x["failures_detected"] / max(x["failures"], 1) for x in r], style, label=defence)
    axes[0].set(title="Mean PR-AUC on clean test data", xlabel="label flip rate (%)", ylabel="PR-AUC", ylim=(0, 1.02))
    axes[1].set(title="Share of test failures detected", xlabel="label flip rate (%)", ylabel="detected", ylim=(0, 1.02))
    for a in axes:
        a.grid(alpha=0.3)
        a.legend()
    fig.suptitle("PlantPulse v2 - training-label poisoning vs out-of-fold screening")
    fig.tight_layout()
    fig.savefig(RESULTS / "poisoning.png", dpi=130)


if __name__ == "__main__":
    main()
