"""Verify a signed model bundle; optionally demonstrate tamper detection. Phase 2.

Run from the repo root:
    python scripts/verify_model.py                    # verify the production model
    python scripts/verify_model.py --version <v>      # verify a specific version
    python scripts/verify_model.py --demo-tamper      # also show that tampering is refused

--demo-tamper copies the bundle to a temporary folder, changes ONE character in comp1.txt and
tries to load it (must be REFUSED), then tries the original with a wrong key (must be REFUSED).
The real model folder is never modified. Exit code 1 if anything that should be refused loads.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow "import plantpulse"
from plantpulse.config import ROOT, get_secret  # noqa: E402
from plantpulse.model import ModelBundle, load_registry  # noqa: E402
from plantpulse.security import ManifestError  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Verify a signed PlantPulse model bundle.")
    ap.add_argument("--version", help="model version (default: production)")
    ap.add_argument("--demo-tamper", action="store_true")
    ap.add_argument("--models-dir", default=str(ROOT / "models"))
    args = ap.parse_args()

    key = get_secret("PP_MODEL_SIGNING_KEY").encode()
    version = args.version or load_registry(args.models_dir)["production"]
    if not version:
        sys.exit("No production model yet - run: python -m ml.train_v2")
    bundle_dir = Path(args.models_dir) / version

    try:
        bundle = ModelBundle.load(bundle_dir, key)
    except ManifestError as exc:
        sys.exit(f"REFUSED {version}: {exc}")
    print(f"VERIFIED {version}: signature OK, {len(bundle.metadata['features'])} features, "
          f"components {bundle.components}, mean PR-AUC {bundle.metadata['summary']['mean_pr_auc']:.4f}")
    if not args.demo_tamper:
        return

    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / version
        shutil.copytree(bundle_dir, copy)
        target = copy / "comp1.txt"
        text = target.read_text(encoding="utf-8")
        i = text.index("leaf_value=") + len("leaf_value=")   # first leaf value of the first tree
        changed = text[:i] + ("9" if text[i] != "9" else "8") + text[i + 1:]
        target.write_text(changed, encoding="utf-8", newline="")
        print(f"\nTamper demo: changed 1 character in a copy of comp1.txt ({text[i]!r} -> {changed[i]!r}, "
              "a leaf value of the first tree)")
        try:
            ModelBundle.load(copy, key)
            print("FAIL: tampered copy LOADED - this must never happen")
            ok = False
        except ManifestError as exc:
            print(f"REFUSED tampered copy: {exc}")

    try:
        ModelBundle.load(bundle_dir, b"not-the-real-signing-key")
        print("FAIL: bundle loaded with the WRONG key")
        ok = False
    except ManifestError as exc:
        print(f"REFUSED wrong key: {exc}")
    print("\nOriginal model folder was not modified.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
