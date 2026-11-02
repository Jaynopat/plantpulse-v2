"""Security helpers: signed model manifests (Phase 2), feedback tokens (Phase 3),
MQTT message envelopes (Phase 4 - Python twin of the Node-RED edge/ingest code).

Why: v1 loaded its model with joblib (pickle), and loading a pickle can run arbitrary code.
v2 stores models as plain-text LightGBM files plus JSON, and every file in a model folder is
listed in manifest.json with its SHA-256 hash. The manifest is signed with HMAC-SHA256 using
PP_MODEL_SIGNING_KEY. Loading verifies the signature and every hash BEFORE using any file,
and returns the verified bytes, so the file cannot be swapped between check and use.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone
from pathlib import Path

MANIFEST = "manifest.json"
KID = "hmac-sha256-v1"


class ManifestError(Exception):
    """The model folder failed verification: do not load it."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(version: str, files: dict[str, str]) -> bytes:
    """The exact bytes that are signed: version + file hashes, keys sorted, no spaces."""
    return json.dumps({"version": version, "files": files}, sort_keys=True, separators=(",", ":")).encode()


def sign_bundle(bundle_dir: str | Path, key: bytes, version: str) -> dict:
    """Hash every file in bundle_dir (except the manifest) and write a signed manifest.json."""
    d = Path(bundle_dir)
    files = {p.name: sha256_bytes(p.read_bytes())
             for p in sorted(d.iterdir()) if p.is_file() and p.name != MANIFEST}
    manifest = {
        "version": version,
        "kid": KID,
        "algorithm": "sha256",
        "signed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": files,
        "signature": hmac.new(key, _canonical(version, files), hashlib.sha256).hexdigest(),
    }
    (d / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def verify_bundle(bundle_dir: str | Path, key: bytes) -> tuple[dict[str, bytes], dict]:
    """Check signature + every hash. Returns ({file name: verified bytes}, manifest).
    Raises ManifestError with a plain-English reason on any problem."""
    d = Path(bundle_dir)
    mpath = d / MANIFEST
    if not mpath.is_file():
        raise ManifestError(f"{MANIFEST} missing in {d}")
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        version, files, signature = manifest["version"], manifest["files"], manifest["signature"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ManifestError(f"{MANIFEST} is malformed: {exc}") from exc
    expected = hmac.new(key, _canonical(version, files), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(signature)):
        raise ManifestError("bad signature (wrong signing key, or manifest.json was edited)")
    verified: dict[str, bytes] = {}
    for name, digest in files.items():
        if Path(name).name != name or name.startswith("."):
            raise ManifestError(f"illegal file name in manifest: {name!r}")
        p = d / name
        if not p.is_file():
            raise ManifestError(f"{name} is listed in the manifest but missing")
        data = p.read_bytes()
        if not hmac.compare_digest(sha256_bytes(data), digest):
            raise ManifestError(f"{name} has been modified (SHA-256 does not match the manifest)")
        verified[name] = data
    return verified, manifest


# ------------------------------------------------------------------------------- feedback links
# The confirm/dismiss links in alert e-mails carry token = HMAC(PP_FEEDBACK_KEY, "alert_id:action")[:40].
# Nobody can forge a link for another alert or flip confirm<->dismiss without the key.
def feedback_token(key: bytes, alert_id: str, action: str) -> str:
    return hmac.new(key, f"{alert_id}:{action}".encode(), hashlib.sha256).hexdigest()[:40]


def verify_feedback_token(key: bytes, alert_id: str, action: str, token: str | None) -> bool:
    return hmac.compare_digest(feedback_token(key, alert_id, action), str(token or ""))


# ------------------------------------------------------------------------------- MQTT envelopes
# Same algorithm as nodered/functions/03_edge_build_sign.js and 04_ingest_verify.js (CLAUDE.md s.7):
#   device_key = hex(HMAC-SHA256(PP_HMAC_MASTER, asset_id))    -> the hex TEXT is the key
#   sig        = base64(HMAC-SHA256(device_key, body))           -> body is the exact JSON string
# Each machine gets its own key, so a key stolen from one gateway cannot sign for another asset.
ENVELOPE_KID = "hmac-sha256-v1"


def device_key(master: str, asset_id: str) -> str:
    return hmac.new(master.encode(), asset_id.encode(), hashlib.sha256).hexdigest()


def sign_body(master: str, asset_id: str, body: str) -> str:
    mac = hmac.new(device_key(master, asset_id).encode(), body.encode(), hashlib.sha256).digest()
    return base64.b64encode(mac).decode()


def make_envelope(master: str, body_obj: dict, sign_as: str | None = None) -> dict:
    """Signed envelope for body_obj. sign_as = asset whose key signs (default: body asset_id);
    tests and attack experiments use it to simulate a stolen key from another device."""
    body = json.dumps(body_obj, separators=(",", ":"))
    return {"v": 2, "kid": ENVELOPE_KID, "body": body,
            "sig": sign_body(master, sign_as or body_obj["asset_id"], body)}
