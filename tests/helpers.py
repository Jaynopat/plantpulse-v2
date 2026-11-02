"""Shared test helpers: test config, test signing key, streaming replay. Phase 2.

Imported by the test files (tests/ is on sys.path when pytest runs).
"""

from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from plantpulse.config import load_config
from plantpulse.features import FeatureSpec, RefData, stream_features, to_ns, HOUR_NS

TEST_KEY = b"test-signing-key-not-a-real-secret"


def make_test_config() -> dict:
    """The real config with dates and model size shrunk to fit the synthetic data (Jan-Apr 2015)."""
    cfg = copy.deepcopy(load_config())
    cfg["data"].update(train_end="2015-03-01", val_end="2015-04-01")
    cfg["training"]["negative_sample_frac"] = 0.5
    cfg["training"]["lgbm"].update(n_estimators=40, num_leaves=7, min_child_samples=10, learning_rate=0.1)
    return cfg


def stream_machine(tel_machine: pd.DataFrame, ref: RefData, spec: FeatureSpec) -> pd.DataFrame:
    """Feed one machine's readings through the STREAMING feature path one at a time,
    keeping only history_h hours of history - exactly like the live service will."""
    tel_machine = tel_machine.sort_values("datetime")
    mid = int(tel_machine["machineID"].iloc[0])
    t_all = to_ns(tel_machine["datetime"])
    vals_all = tel_machine[spec.sensors].to_numpy(dtype=float)
    keep_ns = spec.history_h * HOUR_NS
    rows = []
    start = 0
    for i, t in enumerate(t_all):
        while t_all[start] <= t - keep_ns:  # drop history older than the longest window
            start += 1
        rows.append(stream_features(mid, int(t), t_all[start:i + 1], vals_all[start:i + 1], ref, spec))
    return pd.DataFrame(rows, columns=spec.columns())


def assert_frames_close(a: pd.DataFrame, b: pd.DataFrame, rtol: float, atol: float) -> None:
    for col in a.columns:
        np.testing.assert_allclose(a[col].to_numpy(), b[col].to_numpy(), rtol=rtol, atol=atol,
                                   err_msg=f"column {col} differs")
