"""Security tests. Phase 2: signed model manifests. Phase 3: feedback tokens.
(Node-RED message signing tests are added in Phase 4.)
"""

from __future__ import annotations

import json

import pytest

from helpers import TEST_KEY
from plantpulse.security import (ManifestError, feedback_token, sign_bundle, verify_bundle,
                                 verify_feedback_token)


@pytest.fixture
def bundle(tmp_path):
    d = tmp_path / "v-test"
    d.mkdir()
    (d / "comp1.txt").write_text("tree\nleaf_value=0.5\n")
    (d / "metadata.json").write_text(json.dumps({"version": "v-test"}))
    sign_bundle(d, TEST_KEY, "v-test")
    return d


def test_valid_bundle_verifies(bundle):
    files, manifest = verify_bundle(bundle, TEST_KEY)
    assert set(files) == {"comp1.txt", "metadata.json"}
    assert manifest["kid"] == "hmac-sha256-v1"


def test_tampered_file_is_detected(bundle):
    (bundle / "comp1.txt").write_text("tree\nleaf_value=9.5\n")
    with pytest.raises(ManifestError, match="modified"):
        verify_bundle(bundle, TEST_KEY)


def test_wrong_key_is_detected(bundle):
    with pytest.raises(ManifestError, match="bad signature"):
        verify_bundle(bundle, b"some-other-key")


def test_missing_file_is_detected(bundle):
    (bundle / "comp1.txt").unlink()
    with pytest.raises(ManifestError, match="missing"):
        verify_bundle(bundle, TEST_KEY)


def test_edited_manifest_is_detected(bundle):
    """An attacker who changes a file AND updates its hash in the manifest still fails: no key."""
    (bundle / "comp1.txt").write_text("evil")
    m = json.loads((bundle / "manifest.json").read_text())
    import hashlib
    m["files"]["comp1.txt"] = hashlib.sha256(b"evil").hexdigest()
    (bundle / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(ManifestError, match="bad signature"):
        verify_bundle(bundle, TEST_KEY)


def test_missing_manifest_is_detected(bundle):
    (bundle / "manifest.json").unlink()
    with pytest.raises(ManifestError, match="missing"):
        verify_bundle(bundle, TEST_KEY)


# ---------------------------------------------------------------- feedback tokens (Phase 3)
ALERT = "3f2b1c9e-0000-4000-8000-000000000001"


def test_feedback_token_valid():
    t = feedback_token(b"fb-key", ALERT, "confirm")
    assert len(t) == 40 and verify_feedback_token(b"fb-key", ALERT, "confirm", t)


def test_feedback_token_bound_to_action_alert_and_key():
    t = feedback_token(b"fb-key", ALERT, "confirm")
    assert not verify_feedback_token(b"fb-key", ALERT, "dismiss", t)            # can't flip the action
    assert not verify_feedback_token(b"fb-key", ALERT.replace("1", "2"), "confirm", t)  # other alert
    assert not verify_feedback_token(b"other-key", ALERT, "confirm", t)         # forged without key
    assert not verify_feedback_token(b"fb-key", ALERT, "confirm", None)
    assert not verify_feedback_token(b"fb-key", ALERT, "confirm", "")
