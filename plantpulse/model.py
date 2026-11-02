"""Load and use a signed model bundle; manage the model registry. Phase 2.

A bundle is models/<version>/ containing comp1..4.txt (LightGBM text models),
calibration.json, metadata.json, report.md, evaluation.png and manifest.json.
ModelBundle.load() verifies the manifest first and builds everything from the VERIFIED bytes.
No pickle/joblib anywhere.

models/registry.json = {production, history, promotions}:
- the first default model (v2 features, monotone) becomes production automatically;
- ablation runs are recorded in history but never become production automatically;
- later changes go through promote(): refused if mean PR-AUC drops more than 0.01 (unless forced).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from plantpulse.features import FeatureSpec
from plantpulse.security import verify_bundle

REGISTRY = "registry.json"


class ModelBundle:
    """Calibrated per-component LightGBM models + thresholds + learned limits."""

    def __init__(self, metadata: dict, calibration: dict, boosters: dict):
        self.metadata = metadata
        self.version: str = metadata["version"]
        self.features: list[str] = metadata["features"]
        self.components: list[str] = metadata["components"]
        self.thresholds: dict = metadata["thresholds"]
        self.calibration = calibration
        self.boosters = boosters

    @classmethod
    def load(cls, bundle_dir: str | Path, key: bytes) -> "ModelBundle":
        """Verify the signed manifest, then load from the verified bytes (raises ManifestError)."""
        import lightgbm as lgb  # imported here so feature-only code does not need LightGBM

        files, manifest = verify_bundle(bundle_dir, key)
        metadata = json.loads(files["metadata.json"])
        if metadata.get("version") != manifest["version"]:
            raise ValueError("metadata.json version does not match the signed manifest")
        calibration = json.loads(files["calibration.json"])
        boosters = {c: lgb.Booster(model_str=files[f"{c}.txt"].decode("utf-8")) for c in metadata["components"]}
        return cls(metadata, calibration, boosters)

    def feature_spec(self) -> FeatureSpec:
        """The FeatureSpec used at training time (from the config snapshot in metadata)."""
        spec = FeatureSpec(self.metadata["config"], self.metadata["feature_set"])
        if spec.columns() != self.features:
            raise ValueError("feature order in metadata does not match FeatureSpec")
        return spec

    def raw_scores(self, X: np.ndarray) -> dict[str, np.ndarray]:
        X = np.asarray(X, dtype=float).reshape(-1, len(self.features))
        return {c: self.boosters[c].predict(X) for c in self.components}

    def calibrate(self, comp: str, raw: np.ndarray) -> np.ndarray:
        """Isotonic calibration stored as JSON points, applied with linear interpolation."""
        cal = self.calibration[comp]
        return np.interp(raw, cal["x"], cal["y"])

    def predict(self, X: np.ndarray) -> dict[str, np.ndarray]:
        """Calibrated failure probability per component (within the 24h horizon)."""
        return {c: self.calibrate(c, r) for c, r in self.raw_scores(X).items()}

    def contributions(self, comp: str, X: np.ndarray) -> np.ndarray:
        """Per-feature contributions (log-odds) for explanations; last column = bias."""
        X = np.asarray(X, dtype=float).reshape(-1, len(self.features))
        return self.boosters[comp].predict(X, pred_contrib=True)


# ------------------------------------------------------------------------------- registry
class PromotionError(Exception):
    """Promotion refused (e.g. the new model is worse)."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_registry(models_dir: str | Path) -> dict:
    p = Path(models_dir) / REGISTRY
    if not p.exists():
        return {"production": None, "history": [], "promotions": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_registry(models_dir: str | Path, reg: dict) -> None:
    """Write via a temp file + rename, so a crash never leaves a half-written registry."""
    p = Path(models_dir) / REGISTRY
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def register_version(models_dir: str | Path, metadata: dict, eligible_for_production: bool) -> bool:
    """Record a newly trained version. Returns True if it became production."""
    reg = load_registry(models_dir)
    reg["history"].append({
        "version": metadata["version"],
        "feature_set": metadata["feature_set"],
        "monotone": metadata["monotone_enabled"],
        "mean_pr_auc": metadata["summary"]["mean_pr_auc"],
        "registered_at": _now(),
    })
    became = False
    if eligible_for_production and reg["production"] is None:
        reg["production"] = metadata["version"]
        reg["promotions"].append({"version": metadata["version"], "previous": None, "at": _now(),
                                  "forced": False, "reason": "first default model (auto)"})
        became = True
    save_registry(models_dir, reg)
    return became


def read_verified_metadata(bundle_dir: str | Path, key: bytes) -> dict:
    files, _ = verify_bundle(bundle_dir, key)
    return json.loads(files["metadata.json"])


def promote(models_dir: str | Path, version: str, key: bytes, force: bool = False,
            max_drop: float = 0.01) -> str:
    """Make `version` production. Refuses an unsigned/tampered bundle always, and a model whose
    mean PR-AUC is more than max_drop below the current production unless force=True."""
    models_dir = Path(models_dir)
    new_meta = read_verified_metadata(models_dir / version, key)  # raises ManifestError
    reg = load_registry(models_dir)
    current = reg["production"]
    if current == version:
        return f"{version} is already production"
    new_score = new_meta["summary"]["mean_pr_auc"]
    if current:
        cur_score = read_verified_metadata(models_dir / current, key)["summary"]["mean_pr_auc"]
        if new_score < cur_score - max_drop and not force:
            raise PromotionError(f"refused: mean PR-AUC {new_score:.4f} is more than {max_drop} below "
                                 f"production {current} ({cur_score:.4f}). Use --force to override.")
    reg["production"] = version
    reg["promotions"].append({"version": version, "previous": current, "at": _now(), "forced": bool(force),
                              "reason": "manual promotion"})
    save_registry(models_dir, reg)
    return f"{version} is now production (previous: {current})"


def production_dir(models_dir: str | Path) -> Path:
    reg = load_registry(models_dir)
    if not reg["production"]:
        raise FileNotFoundError("no production model yet - run: python -m ml.train_v2")
    return Path(models_dir) / reg["production"]
