"""Feature parity tests: batch (training) == streaming (live). Phase 2.

This is the evidence that v2 has no training-serving skew (v1 had different std in JS vs Python).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from helpers import assert_frames_close, stream_machine
from plantpulse.features import FeatureSpec, RefData, batch_features, stream_features, to_ns, vibration_zscore


@pytest.mark.parametrize("feature_set", ["v2", "v1"])
@pytest.mark.parametrize("machine", [1, 2])
def test_batch_equals_streaming(telemetry, ref, cfg, feature_set, machine):
    spec = FeatureSpec(cfg, feature_set)
    tel_m = telemetry[telemetry["machineID"] == machine]
    batch = batch_features(tel_m, ref, spec)[spec.columns()].reset_index(drop=True)
    stream = stream_machine(tel_m, ref, spec)
    assert len(batch) == len(stream) > 2000
    assert_frames_close(batch, stream, rtol=1e-6, atol=1e-6)


def test_hours_since_is_positive_at_failure_timestamp(telemetry, ref, cfg, synth):
    """The replacement logged AT the failure moment must not leak into that row (would be 0)."""
    spec = FeatureSpec(cfg, "v2")
    feats = batch_features(telemetry, ref, spec)
    fails = synth["failures"].copy()
    fails["datetime"] = pd.to_datetime(fails["datetime"])
    merged = fails.merge(feats, on=["datetime", "machineID"])
    assert len(merged) == len(fails)
    for comp in spec.components:
        rows = merged[merged["failure"] == comp]
        assert len(rows) > 0
        assert (rows[f"hours_since_{comp}"] > 0).all(), f"hours_since_{comp} leaked the failure-time replacement"


def test_v1_feature_set_has_no_error_or_maintenance_features(cfg):
    cols = FeatureSpec(cfg, "v1").columns()
    assert not [c for c in cols if "error" in c or "hours_since" in c]
    assert not [c for c in cols if c.endswith("_168h")]
    assert {"volt_mean_3h", "vibration_std_24h", "age", "is_model1"} <= set(cols)


def test_std_uses_ddof_zero(cfg):
    spec = FeatureSpec(cfg, "v1")
    ref = RefData(pd.DataFrame({"machine_id": [1], "model": ["model1"], "age": [5]}),
                  pd.DataFrame(columns=["event_time", "machine_id", "comp"]),
                  pd.DataFrame(columns=["event_time", "machine_id", "error_id"]))
    t = to_ns(["2015-01-01 00:00", "2015-01-01 01:00"])
    vals = np.array([[160.0, 400, 90, 30], [180.0, 500, 110, 50]])
    f = stream_features(1, int(t[1]), t, vals, ref, spec)
    assert f["volt_mean_3h"] == pytest.approx(170.0)
    assert f["volt_std_3h"] == pytest.approx(10.0)  # ddof=0; ddof=1 would give 14.14


def test_error_window_is_half_open(cfg):
    """Errors counted in (t - 24h, t]: one exactly 24h earlier is excluded, one at t is included."""
    spec = FeatureSpec(cfg, "v2")
    ref = RefData(pd.DataFrame({"machine_id": [1], "model": ["model1"], "age": [5]}),
                  pd.DataFrame(columns=["event_time", "machine_id", "comp"]),
                  pd.DataFrame({"event_time": ["2015-01-01 00:00", "2015-01-01 12:00", "2015-01-02 00:00"],
                                "machine_id": [1, 1, 1], "error_id": ["error1"] * 3}))
    t = to_ns(["2015-01-02 00:00"])
    out = ref.event_features(1, t, spec)
    assert out["error1_count_24h"][0] == 2
    assert out["hours_since_comp1"][0] == spec.hours_since_cap  # no replacement known -> cap


def test_monotone_constraints(cfg):
    spec = FeatureSpec(cfg, "v2")
    cols = spec.columns()
    mono = dict(zip(cols, spec.monotone_for("comp2")))
    assert all(mono[c] == 1 for c in cols if c.startswith("vibration_"))
    assert all(mono[c] == 1 for c in cols if "_count_" in c)
    assert mono["hours_since_comp2"] == 1
    assert mono["hours_since_comp1"] == 0
    assert mono["volt_mean_3h"] == 0 and mono["age"] == 0


def test_vibration_zscore():
    t = to_ns([f"2015-01-01 {h:02d}:00" for h in range(5)])
    vib = np.array([40.0, 42.0, 38.0, 40.0, 60.0])
    z = vibration_zscore(t, vib, int(t[-1]), 60.0, 24)
    past = vib[:-1]
    assert z == pytest.approx((60.0 - past.mean()) / past.std())
    assert vibration_zscore(t[:3], vib[:3], int(t[2]), 38.0, 24) == 0.0  # only 2 past readings
    assert vibration_zscore(t[:4], np.array([40.0] * 4), int(t[3]), 40.0, 24) == 0.0  # std 0
