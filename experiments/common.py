"""Shared helpers for the Phase 7 ML security experiments (poisoning.py, evasion.py).

build_dataset() repeats steps 1-2 of plantpulse.training.train_and_save EXACTLY (same features, labels,
time split, embargo and 20% down-sampling of healthy TRAIN rows), so the experiments attack the same
pipeline that produced the production model. train_eval_component() repeats step 3 for one component
(fit -> isotonic calibration on clean validation -> cost-based thresholds -> clean test metrics).
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from plantpulse.config import load_config  # noqa: E402
from plantpulse.features import FeatureSpec, RefData, batch_features, to_ns  # noqa: E402
from plantpulse.training import (choose_thresholds, fit_calibration, fit_component, load_pdm,  # noqa: E402
                                 maintenance_metrics, make_labels, ranking_metrics, split_masks)

RESULTS = ROOT / "experiments" / "results"
SENSOR_PREFIXES = ("volt_", "rotate_", "pressure_", "vibration_")


@dataclass
class Dataset:
    cfg: dict
    spec: FeatureSpec
    X: pd.DataFrame
    Y: pd.DataFrame
    t_ns: np.ndarray
    machine: np.ndarray
    tr: np.ndarray           # train rows after down-sampling (what the model is fitted on)
    va: np.ndarray
    te: np.ndarray
    failures: pd.DataFrame


def build_dataset(log=print) -> Dataset:
    cfg = load_config()
    spec = FeatureSpec(cfg, "v2")
    log("building the v2 dataset (same steps as ml.train_v2) ...")
    raw = load_pdm(ROOT / cfg["data"]["dir"])
    ref = RefData.from_pdm_frames(raw["machines"], raw["maint"], raw["errors"])
    feat = batch_features(raw["telemetry"], ref, spec)
    Y = make_labels(feat, raw["failures"], spec.components, cfg["labels"]["horizon_h"])
    t_ns = to_ns(feat["datetime"])
    masks = split_masks(t_ns, cfg)
    rng = np.random.default_rng(cfg["training"]["random_state"])
    healthy = Y.to_numpy().sum(axis=1) == 0
    keep = ~healthy | (rng.random(len(feat)) < cfg["training"]["negative_sample_frac"])
    ds = Dataset(cfg, spec, feat[spec.columns()], Y, t_ns, feat["machineID"].to_numpy(), masks["train"] & keep,
                 masks["val"], masks["test"], raw["failures"])
    log(f"  train {ds.tr.sum()} rows, validation {ds.va.sum()}, test {ds.te.sum()}")
    return ds


def test_failure_times(ds: Dataset, comp: str) -> dict[int, np.ndarray]:
    """Failures of one component inside the test period, per machine (as in train_and_save)."""
    val_end = to_ns([ds.cfg["data"]["val_end"]])[0]
    last = ds.t_ns[ds.te].max()
    f = ds.failures[ds.failures["failure"] == comp]
    f_ns = to_ns(f["datetime"]) if len(f) else np.empty(0, np.int64)
    inside = (f_ns >= val_end) & (f_ns <= last)
    out: dict[int, list] = {}
    for mid, t in zip(f["machineID"].to_numpy()[inside], f_ns[inside]):
        out.setdefault(int(mid), []).append(int(t))
    return {k: np.array(v) for k, v in out.items()}


def train_eval_component(ds: Dataset, comp: str, y_train: np.ndarray, train_mask: np.ndarray,
                         cfg: dict | None = None, monotone: bool = True) -> dict:
    """Fit on (X[train_mask], y_train) -> calibrate + thresholds on CLEAN validation -> CLEAN test metrics."""
    cfg = cfg or ds.cfg
    y_all = ds.Y[f"y_{comp}"].to_numpy()
    clf, _ = fit_component(ds.X[train_mask], y_train, ds.spec.monotone_for(comp) if monotone else None, cfg)
    booster = clf.booster_
    raw_val = booster.predict(ds.X[ds.va].to_numpy())
    cal = fit_calibration(raw_val, y_all[ds.va])
    th = choose_thresholds(np.interp(raw_val, cal["x"], cal["y"]), y_all[ds.va], cfg["thresholds"])
    p_test = np.interp(booster.predict(ds.X[ds.te].to_numpy()), cal["x"], cal["y"])
    r = ranking_metrics(y_all[ds.te], p_test, th["warning"])
    r.update(maintenance_metrics(ds.t_ns[ds.te], ds.machine[ds.te], p_test, y_all[ds.te],
                                 test_failure_times(ds, comp), th["warning"], cfg["labels"]["horizon_h"]))
    r["warning"] = th["warning"]
    return r


def fast_config(cfg: dict, n_estimators: int) -> dict:
    """Same configuration with fewer trees (--fast runs)."""
    import copy
    c = copy.deepcopy(cfg)
    c["training"]["lgbm"]["n_estimators"] = n_estimators
    return c
