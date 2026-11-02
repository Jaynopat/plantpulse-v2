"""End-to-end smoke test (needs LightGBM): train tiny model -> signed bundle -> streaming scoring
reproduces batch calibrated probabilities; tampering refused; registry/promotion rules (Phase 2).
DecisionService streams one machine, reproduces batch probabilities and opens an alert (Phase 3).
"""

from __future__ import annotations

import json
import shutil

import numpy as np
import pytest

pytest.importorskip("lightgbm")

from helpers import TEST_KEY, stream_machine  # noqa: E402
from plantpulse.features import RefData, batch_features, to_ns  # noqa: E402
from plantpulse.model import (ModelBundle, PromotionError, load_registry, promote,  # noqa: E402
                              register_version)
from plantpulse.security import ManifestError, sign_bundle  # noqa: E402


def test_bundle_has_all_artifacts_and_no_pickle(trained):
    names = {p.name for p in trained.dir.iterdir()}
    assert {"comp1.txt", "comp2.txt", "comp3.txt", "comp4.txt", "calibration.json", "metadata.json",
            "report.md", "evaluation.png", "manifest.json"} <= names
    assert not [n for n in names if n.endswith((".pkl", ".pickle", ".joblib"))]
    meta = trained.meta
    for key in ["version", "feature_set", "features", "components", "monotone", "thresholds", "quality_limits",
                "drift_reference", "metrics_test", "summary", "data_sha256", "git_commit", "config"]:
        assert key in meta, key
    for c, t in meta["thresholds"].items():
        assert 0 < t["warning"] <= t["critical"] <= 0.99, c
    assert set(meta["quality_limits"]["sensors"]) == {"volt", "rotate", "pressure", "vibration"}
    assert "Mean PR-AUC" in (trained.dir / "report.md").read_text()


def test_model_learned_something(trained):
    """Sanity check on the synthetic signal (not a performance claim)."""
    assert trained.meta["summary"]["mean_pr_auc"] > 0.3


def test_streaming_reproduces_batch_probabilities(trained, telemetry, synth_dir):
    bundle = ModelBundle.load(trained.dir, TEST_KEY)
    spec = bundle.feature_spec()
    ref = RefData.from_pdm_csv(synth_dir)
    val_end = to_ns([trained.meta["config"]["data"]["val_end"]])[0]
    tel_m = telemetry[telemetry["machineID"] == 3]

    batch = batch_features(tel_m, ref, spec)
    test_rows = to_ns(batch["datetime"]) >= val_end
    p_batch = bundle.predict(batch[spec.columns()].to_numpy()[test_rows])

    stream = stream_machine(tel_m, ref, spec)          # one reading at a time, 168 h history
    p_stream = bundle.predict(stream.to_numpy()[test_rows])
    assert test_rows.sum() > 500
    for c in bundle.components:
        np.testing.assert_allclose(p_stream[c], p_batch[c], atol=2e-4, err_msg=c)
        assert 0.0 <= p_stream[c].min() and p_stream[c].max() <= 1.0


def test_decision_service_streams_machine_and_opens_alert(trained, telemetry, synth_dir, cfg):
    """The full live path (gate -> history -> shared features -> model -> severity -> alerts)
    gives the same calibrated probabilities as batch scoring, and opens an alert."""
    from plantpulse.service import DecisionService

    bundle = ModelBundle.load(trained.dir, TEST_KEY)
    spec = bundle.feature_spec()
    ref = RefData.from_pdm_csv(synth_dir)
    svc = DecisionService(bundle, ref, cfg, b"feedback-key", "http://test")
    tel_m = telemetry[telemetry["machineID"] == 3].sort_values("datetime")

    outs = [svc.score({"asset_id": "M003", "machine_id": 3, "msg_id": f"M003-{i}", "event_time": r.datetime,
                       "values": {"volt": r.volt, "rotate": r.rotate, "pressure": r.pressure,
                                  "vibration": r.vibration}})
            for i, r in enumerate(tel_m.itertuples(index=False))]
    # The gate drops BAD readings by design (genuine extremes beyond the learned 0.1-99.9th percentile
    # range +10%), so compare with batch features over the SAME accepted readings.
    scored = np.array([o["scored"] for o in outs])
    assert scored.mean() > 0.99, f"{(~scored).sum()} of {len(outs)} readings labelled BAD"
    outs = [o for o in outs if o["scored"]]
    tel_m = tel_m[scored]

    batch = batch_features(tel_m, ref, spec)
    test_rows = to_ns(batch["datetime"]) >= to_ns([cfg["data"]["val_end"]])[0]
    p_batch = bundle.predict(batch[spec.columns()].to_numpy()[test_rows])
    test_outs = [o for o, keep in zip(outs, test_rows) if keep]
    for c in bundle.components:
        p_stream = np.array([o["risk"][c] for o in test_outs])         # rounded to 4 decimals in the API JSON
        np.testing.assert_allclose(p_stream, p_batch[c], atol=2e-4, err_msg=c)

    actions = [o["alert"]["action"] for o in outs if o["alert"]]
    assert "open" in actions
    opened = next(o for o in outs if o["alert"] and o["alert"]["action"] == "open")
    assert opened["alert"]["notify"] is True and opened["alert"]["confirm_url"].startswith("http://test/feedback/")
    assert opened["top_drivers"] and opened["severity"] in ("WARNING", "CRITICAL")
    json.dumps(outs)                                                     # everything JSON-serialisable


def test_tampered_model_refuses_to_load(trained, tmp_path):
    copy = tmp_path / trained.version
    shutil.copytree(trained.dir, copy)
    text = (copy / "comp2.txt").read_text()
    (copy / "comp2.txt").write_text(text.replace("leaf_value=", "leaf_value=9", 1))
    with pytest.raises(ManifestError):
        ModelBundle.load(copy, TEST_KEY)
    with pytest.raises(ManifestError):
        ModelBundle.load(trained.dir, b"wrong-key")


def test_first_default_model_is_production_and_ablation_is_not(trained, synth_dir, cfg):
    from plantpulse.training import train_and_save

    assert load_registry(trained.models)["production"] == "test-v2"
    train_and_save(cfg, synth_dir, trained.models, TEST_KEY, feature_set="v1", version="test-v1",
                   log=lambda *a: None)
    train_and_save(cfg, synth_dir, trained.models, TEST_KEY, monotone=False, version="test-v2-nomono",
                   log=lambda *a: None)
    reg = load_registry(trained.models)
    assert reg["production"] == "test-v2"
    assert [h["version"] for h in reg["history"]] == ["test-v2", "test-v1", "test-v2-nomono"]


def _fake_bundle(models, version, mean_pr_auc):
    d = models / version
    d.mkdir()
    meta = {"version": version, "feature_set": "v2", "monotone_enabled": True,
            "summary": {"mean_pr_auc": mean_pr_auc}}
    (d / "metadata.json").write_text(json.dumps(meta))
    sign_bundle(d, TEST_KEY, version)
    return meta


def test_promotion_rules(tmp_path):
    register_version(tmp_path, _fake_bundle(tmp_path, "good", 0.50), eligible_for_production=True)
    register_version(tmp_path, _fake_bundle(tmp_path, "worse", 0.45), eligible_for_production=True)
    register_version(tmp_path, _fake_bundle(tmp_path, "close", 0.495), eligible_for_production=True)
    assert load_registry(tmp_path)["production"] == "good"       # only the first auto-promotes

    with pytest.raises(PromotionError, match="refused"):
        promote(tmp_path, "worse", TEST_KEY)                      # drop 0.05 > 0.01
    assert load_registry(tmp_path)["production"] == "good"

    promote(tmp_path, "close", TEST_KEY)                          # drop 0.005 <= 0.01
    assert load_registry(tmp_path)["production"] == "close"

    promote(tmp_path, "worse", TEST_KEY, force=True)
    reg = load_registry(tmp_path)
    assert reg["production"] == "worse" and reg["promotions"][-1]["forced"] is True

    (tmp_path / "good" / "metadata.json").write_text('{"summary": {"mean_pr_auc": 0.99}}')
    with pytest.raises(ManifestError):
        promote(tmp_path, "good", TEST_KEY)                       # tampered bundle never promoted
