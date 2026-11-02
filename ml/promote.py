"""Promote a trained model version to production. Phase 2.

Run from the repo root:   python -m ml.promote <version> [--force]
Refuses if the version's signed manifest does not verify, or if its mean PR-AUC is more than
0.01 below the current production model (override with --force; recorded in the registry).
"""

from __future__ import annotations

import argparse
import sys

from plantpulse.config import ROOT, get_secret
from plantpulse.model import PromotionError, promote
from plantpulse.security import ManifestError


def main() -> None:
    ap = argparse.ArgumentParser(description="Promote a model version to production.")
    ap.add_argument("version")
    ap.add_argument("--force", action="store_true", help="promote even if mean PR-AUC drops more than 0.01")
    ap.add_argument("--models-dir", default=str(ROOT / "models"))
    args = ap.parse_args()
    try:
        print(promote(args.models_dir, args.version, get_secret("PP_MODEL_SIGNING_KEY").encode(), force=args.force))
    except (PromotionError, ManifestError, FileNotFoundError) as exc:
        sys.exit(f"REFUSED: {exc}")


if __name__ == "__main__":
    main()
