"""Train a PlantPulse v2 model version. Phase 2.

Run from the repo root:
    python -m ml.train_v2                    # main model: v2 features, monotone (becomes production if first)
    python -m ml.train_v2 --feature-set v1   # ablation: v1 features (never auto-production)
    python -m ml.train_v2 --no-monotone      # ablation: no monotone constraints (never auto-production)

Writes models/<version>/ (comp1..4.txt, calibration.json, metadata.json, report.md,
evaluation.png, manifest.json) and records it in models/registry.json.
The pipeline itself lives in plantpulse/training.py.
"""

from __future__ import annotations

import argparse
import time

from plantpulse.config import ROOT, get_secret, load_config
from plantpulse.training import train_and_save


def main() -> None:
    ap = argparse.ArgumentParser(description="Train a PlantPulse v2 model version.")
    ap.add_argument("--feature-set", choices=["v2", "v1"], default="v2")
    ap.add_argument("--no-monotone", action="store_true", help="train without monotone constraints (ablation)")
    ap.add_argument("--config", default=str(ROOT / "config" / "plantpulse.yaml"))
    ap.add_argument("--models-dir", default=str(ROOT / "models"))
    args = ap.parse_args()

    cfg = load_config(args.config)
    key = get_secret("PP_MODEL_SIGNING_KEY").encode()
    start = time.time()
    version, bundle, meta = train_and_save(cfg, ROOT / cfg["data"]["dir"], args.models_dir, key,
                                           feature_set=args.feature_set, monotone=not args.no_monotone)
    s = meta["summary"]
    print(f"\nDone in {time.time() - start:.0f} s: {bundle}")
    print(f"Mean PR-AUC {s['mean_pr_auc']:.4f} | failures detected {s['failures_detected']}/{s['failures_total']}")
    print(f"Report: {bundle / 'report.md'}")


if __name__ == "__main__":
    main()
