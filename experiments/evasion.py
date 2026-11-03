"""Evasion attack: hide a coming failure by changing sensor FEATURES. Monotone vs unconstrained. Phase 7.

Run from the repo root:   python -m experiments.evasion          (400 targets)
                          python -m experiments.evasion --fast   (100 targets)
Writes experiments/results/evasion.csv and evasion.png.

Models (both loaded through their signed manifests): the production model (monotone constraints,
CLAUDE.md section 5) and the same configuration trained WITHOUT monotone constraints (--no-monotone run).
Targets: clean TEST rows where a component really fails within 24 h AND both models raise a warning for it
(same rows for both models, so the comparison is fair).
Attacker: greedy search in feature space. Only SENSOR features can change (means / std of volt, rotate,
pressure, vibration over 3/24/168 h) - machine facts (age, model, maintenance history, error counts) are
not controlled by a sensor attacker. Each feature may move at most `budget` x its train standard deviation
(budgets 0.5 / 1 / 2 sd); std features stay >= 0. Each step tries every feature in every allowed direction
by budget/4 and keeps the change that lowers the model's raw score most; stop when the CALIBRATED risk
drops below that component's warning threshold (= evaded) or nothing lowers the score any more.
Two attacker types:
  free           may push a feature up or down
  inflate-only   may only make ANY sensor signal look worse (push features up, e.g. inject spikes / noise).
                 volt / rotate / pressure features are NOT monotone-constrained in either model.
  inflate-vibration-only
                 may only push VIBRATION features up - the exact claim of CLAUDE.md section 5: with monotone
                 constraints (+1 on every vibration_* feature) this can never lower the risk, by construction.
Limits: a feature-space attack is an UPPER bound - a real attacker must change raw readings, which moves
several features together and can trip the data-quality gate (range, step, stuck).
"""

from __future__ import annotations

import argparse
import csv
import time

import numpy as np

from experiments.common import RESULTS, ROOT, SENSOR_PREFIXES, build_dataset
from plantpulse.config import get_secret
from plantpulse.model import ModelBundle, load_registry

BUDGETS = [0.5, 1.0, 2.0]
MAX_STEPS = 60


def attack(bundle: ModelBundle, comp: str, x0: np.ndarray, editable: np.ndarray, sd: np.ndarray,
           is_std: np.ndarray, budget: float, inflate_only: bool) -> dict:
    booster, warning = bundle.boosters[comp], bundle.thresholds[comp]["warning"]
    lo = x0 - budget * sd
    hi = x0 + budget * sd
    lo = np.where(is_std, np.maximum(lo, 0.0), lo)
    if inflate_only:
        lo = x0.copy()
    step = budget * sd / 4
    x = x0.copy()
    raw = booster.predict(x[None, :])[0]
    p0 = p = float(bundle.calibrate(comp, np.array([raw]))[0])
    dirs = [1.0] if inflate_only else [1.0, -1.0]     # inflate = only push features UP
    for _ in range(MAX_STEPS):
        if p < warning:
            break
        cands = []
        for j in editable:
            for d in dirs:
                v = min(max(x[j] + d * step[j], lo[j]), hi[j])
                if v != x[j]:
                    c = x.copy()
                    c[j] = v
                    cands.append(c)
        if not cands:
            break
        C = np.vstack(cands)
        r = booster.predict(C)
        best = int(np.argmin(r))
        if r[best] >= raw - 1e-12:
            break                                   # no change lowers the score any more
        x, raw = C[best], r[best]
        p = float(bundle.calibrate(comp, np.array([raw]))[0])
    return {"evaded": p < warning, "p0": p0, "p": p, "changed": int(np.sum(x != x0))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fast", action="store_true", help="100 targets instead of 400")
    args = parser.parse_args()
    t0 = time.time()
    key = get_secret("PP_MODEL_SIGNING_KEY").encode()
    reg = load_registry(ROOT / "models")
    mono_v = reg["production"]
    nomono = sorted(v for v in (h["version"] if isinstance(h, dict) else h for h in reg["history"]) if v.endswith("-nomono"))
    if not nomono:
        raise SystemExit("no -nomono model found - run: python -m ml.train_v2 --no-monotone")
    models = {"monotone": ModelBundle.load(ROOT / "models" / mono_v, key),
              "unconstrained": ModelBundle.load(ROOT / "models" / nomono[-1], key)}
    for name, b in models.items():
        print(f"{name:13} model {b.version} (manifest verified)")

    ds = build_dataset()
    cols = list(ds.X.columns)
    assert all(b.features == cols for b in models.values()), "feature order differs between models"
    editable = np.array([i for i, c in enumerate(cols) if c.startswith(SENSOR_PREFIXES)])
    vib_only = np.array([i for i, c in enumerate(cols) if c.startswith("vibration_")])
    is_std = np.array(["_std_" in c for c in cols])
    sd = ds.X[ds.tr].to_numpy(dtype=float).std(axis=0)
    X_te = ds.X[ds.te].to_numpy(dtype=float)

    # targets: (row, component) with a real failure in 24 h that BOTH models warn about
    targets = []
    for comp in ds.spec.components:
        y = ds.Y[f"y_{comp}"].to_numpy()[ds.te]
        flagged = np.ones(len(y), dtype=bool)
        for b in models.values():
            flagged &= b.predict(X_te)[comp] >= b.thresholds[comp]["warning"]
        targets += [(i, comp) for i in np.flatnonzero((y == 1) & flagged)]
    rng = np.random.default_rng(42)
    n = min(100 if args.fast else 400, len(targets))
    pick = [targets[i] for i in rng.choice(len(targets), size=n, replace=False)]
    print(f"{len(targets)} true-positive (row, component) pairs warned by both models; attacking {n}\n")

    rows = []
    for name, b in models.items():
        for attacker in ("free", "inflate-only", "inflate-vibration-only"):
            cols_for = vib_only if attacker == "inflate-vibration-only" else editable
            for budget in BUDGETS:
                res = [attack(b, comp, X_te[i], cols_for, sd, is_std, budget, attacker != "free")
                       for i, comp in pick]
                ev = [r for r in res if r["evaded"]]
                row = {"model": name, "model_version": b.version, "attacker": attacker, "budget_sd": budget,
                       "targets": n, "evaded": len(ev), "success_rate": round(len(ev) / n, 3),
                       "mean_risk_before": round(float(np.mean([r["p0"] for r in res])), 4),
                       "mean_risk_after": round(float(np.mean([r["p"] for r in res])), 4),
                       "median_features_changed_when_evaded": (int(np.median([r["changed"] for r in ev]))
                                                               if ev else "")}
                rows.append(row)
                print(f"{name:13} {attacker:22} budget {budget:3.1f} sd: evaded {len(ev):3d}/{n} "
                      f"({row['success_rate']:.3f})  mean risk {row['mean_risk_before']:.4f} -> "
                      f"{row['mean_risk_after']:.4f}", flush=True)

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / "evasion.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    plot(rows)
    print(f"\nwrote {out.relative_to(ROOT).as_posix()} and evasion.png "
          f"({'fast' if args.fast else 'full'} run, {time.time() - t0:.0f} s)")


def plot(rows: list[dict]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 5))
    styles = {("monotone", "free"): "o-", ("monotone", "inflate-only"): "o--", ("monotone", "inflate-vibration-only"): "o:",
              ("unconstrained", "free"): "s-", ("unconstrained", "inflate-only"): "s--",
              ("unconstrained", "inflate-vibration-only"): "s:"}
    for (model, attacker), style in styles.items():
        r = [x for x in rows if x["model"] == model and x["attacker"] == attacker]
        ax.plot([x["budget_sd"] for x in r], [x["success_rate"] for x in r], style, label=f"{model}, {attacker}")
    ax.set(title="Evasion success vs attacker budget", xlabel="max change per feature (train standard deviations)",
           ylabel="share of warned failures hidden", ylim=(0, 1.02), xticks=BUDGETS)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(RESULTS / "evasion.png", dpi=130)


if __name__ == "__main__":
    main()
