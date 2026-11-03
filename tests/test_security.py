"""Security tests. Phase 2: signed model manifests. Phase 3: feedback tokens.
Phase 4: Node-RED function nodes (run from the GENERATED flow JSON via tests/js_harness.js):
edge signature verifies in Python, ingest accepts Python-signed messages and blocks replay,
tampering, wrong topics, malformed input, SEQ_JUMP and stale messages; assemble strips headers
and builds 22 params; every other function node runs; the flow file holds no secrets.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from helpers import FLOW_JSON, NODE, ROOT, TEST_KEY, run_js
from plantpulse.security import (ManifestError, feedback_token, make_envelope, sign_body, sign_bundle,
                                 verify_bundle, verify_feedback_token)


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


# ================================================================ Node-RED function nodes (Phase 4)
MASTER = "test-hmac-master"
NR_ENV = {"PP_HMAC_MASTER": MASTER, "PP_API_URL": "http://127.0.0.1:8000", "PP_API_KEY": "k-api",
          "PP_ADMIN_KEY": "k-admin", "PP_REPLAY_FILE": "C:/x/telemetry_replay.csv", "PP_ALERT_TO": "ops@example.com",
          "PP_MAX_SKEW_S": "300", "PP_MAX_SEQ_JUMP": "1000"}
TOPIC7 = "plantpulse/site1/assembly/line1/M007/telemetry"
CSV_LINE = "2015-11-01T06:00:00,7,171.5,452.25,99.75,40.5,model3,14"

needs_node = pytest.mark.skipif(not NODE, reason="Node.js not installed")


def body(seq=1, asset="M007", machine=7, sent_at=None, **change):
    b = {"schema": "plantpulse.telemetry.v2", "asset_id": asset, "machine_id": machine, "seq": seq,
         "msg_id": f"{asset}-{seq}", "event_time": "2015-11-01T06:00:00",
         "sent_at": sent_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
         "values": {"volt": 171.5, "rotate": 452.25, "pressure": 99.75, "vibration": 40.5},
         "meta": {"model": "model3", "age": 14}}
    b.update(change)
    return b


def ingest(payload, topic=TOPIC7, flow=None):
    out = run_js("Ingest: verify + replay guard", {"topic": topic, "payload": payload}, NR_ENV, flow)
    accepted, rejected = out["result"]
    return accepted, rejected, out["flow"]


def signed(b, sign_as=None) -> str:
    return json.dumps(make_envelope(MASTER, b, sign_as=sign_as))


def reason(payload, topic=TOPIC7, flow=None) -> str | None:
    accepted, rejected, _ = ingest(payload, topic, flow)
    return None if rejected is None else rejected["reject"]["reason"]


@needs_node
def test_nodered_edge_signature_verifies_in_python():
    out = run_js("Edge: build + sign", {"payload": CSV_LINE}, NR_ENV)
    msg = out["result"]
    assert msg["topic"] == TOPIC7
    env_ = json.loads(msg["payload"])
    assert env_["v"] == 2 and env_["kid"] == "hmac-sha256-v1"
    assert env_["sig"] == sign_body(MASTER, "M007", env_["body"])          # same bytes, same key -> same sig
    b = json.loads(env_["body"])
    assert b["seq"] == 1 and b["msg_id"] == "M007-1" and b["values"]["vibration"] == 40.5
    second = run_js("Edge: build + sign", {"payload": CSV_LINE}, NR_ENV, out["flow"])["result"]
    assert json.loads(json.loads(second["payload"])["body"])["seq"] == 2   # seq kept in flow context
    assert run_js("Edge: build + sign", {"payload": "datetime,machineID,volt"}, NR_ENV)["result"] is None


@needs_node
def test_nodered_edge_output_accepted_by_ingest():
    msg = run_js("Edge: build + sign", {"payload": CSV_LINE}, NR_ENV)["result"]
    accepted, rejected, _ = ingest(msg["payload"], msg["topic"])
    assert rejected is None and accepted["telemetry"]["asset_id"] == "M007"


@needs_node
def test_ingest_accepts_python_signed_message():
    accepted, rejected, flow = ingest(signed(body()))
    assert rejected is None
    assert accepted["telemetry"]["msg_id"] == "M007-1"
    assert flow["ingest_last_seq"] == {"M007": 1}


@needs_node
def test_ingest_blocks_replay_and_out_of_order():
    _, _, flow = ingest(signed(body(seq=5)))
    assert reason(signed(body(seq=5)), flow=flow) == "REPLAY_OR_OUT_OF_ORDER"     # exact replay
    assert reason(signed(body(seq=4)), flow=flow) == "REPLAY_OR_OUT_OF_ORDER"     # older message
    assert reason(signed(body(seq=6)), flow=flow) is None                         # next one is fine


@needs_node
def test_ingest_blocks_tampered_body():
    env_ = make_envelope(MASTER, body())
    env_["body"] = env_["body"].replace("40.5", "4.5")                           # attacker lowers vibration
    assert reason(json.dumps(env_)) == "BAD_SIGNATURE"


@needs_node
def test_ingest_blocks_wrong_key_and_wrong_topic():
    assert reason(json.dumps(make_envelope("other-master", body()))) == "BAD_SIGNATURE"
    assert reason(signed(body()), topic="plantpulse/site1/line1/M007/telemetry") == "BAD_TOPIC"
    assert reason(signed(body()), topic="plantpulse/site1/assembly/line1/M007/commands") == "BAD_TOPIC"
    assert reason(signed(body()), topic="plantpulse/site1/assembly/line1/X7/telemetry") == "BAD_ASSET_ID"
    # signed for M007 but published on M008's topic: key is derived from the TOPIC -> bad signature
    assert reason(signed(body()), topic="plantpulse/site1/assembly/line1/M008/telemetry") == "BAD_SIGNATURE"
    # stolen M008 key used to send data claiming to be M007
    assert reason(signed(body(), sign_as="M008"),
                  topic="plantpulse/site1/assembly/line1/M008/telemetry") == "TOPIC_ASSET_MISMATCH"


@needs_node
def test_ingest_blocks_malformed_input():
    assert reason("not json at all") == "MALFORMED_ENVELOPE"
    assert reason(json.dumps({"v": 2, "kid": "hmac-sha256-v1", "body": "{}"})) == "MALFORMED_ENVELOPE"
    big = make_envelope(MASTER, body(pad="x" * 5000))
    assert reason(json.dumps(big)) == "MALFORMED_ENVELOPE"
    not_json_body = {"v": 2, "kid": "hmac-sha256-v1", "body": "oops", "sig": sign_body(MASTER, "M007", "oops")}
    assert reason(json.dumps(not_json_body)) == "MALFORMED_BODY"
    assert reason(signed(body(schema="something.else"))) == "BAD_SCHEMA"
    assert reason(signed(body(machine=8))) == "BAD_SCHEMA"                       # machine 8 != M007


@needs_node
def test_ingest_blocks_seq_jump_and_stale():
    _, _, flow = ingest(signed(body(seq=1)))
    assert reason(signed(body(seq=5000)), flow=flow) == "SEQ_JUMP"
    old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert reason(signed(body(sent_at=old))) == "STALE_OR_FUTURE"
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    assert reason(signed(body(sent_at=future))) == "STALE_OR_FUTURE"


def api_response(notify=False, scored=True):
    alert = None
    if notify:
        alert = {"action": "open", "notify": True, "alert_id": ALERT, "severity": "CRITICAL", "component": "comp2",
                 "status": "open", "peak_risk": 0.91, "reason": "3 consecutive", "drivers": [],
                 "confirm_url": "http://127.0.0.1:8000/feedback/x?action=confirm&token=t1",
                 "dismiss_url": "http://127.0.0.1:8000/feedback/x?action=dismiss&token=t2"}
    return {"machine_id": 7, "asset_id": "M007", "msg_id": "M007-1", "event_time": "2015-11-01T06:00:00+00:00",
            "model_version": "v-test", "data_quality": {"status": "SUSPECT", "flags": ["GAP", "STEP_volt"]},
            "scored": scored, "failure_risk": 0.91, "predicted_component": "comp2", "severity": "CRITICAL",
            "reasons": ["comp2 risk 0.910 >= critical 0.055"],
            "risk": {"comp1": 0.01, "comp2": 0.9, "comp3": 0.0, "comp4": 0.0},
            "anomaly": {"vibration_z": 1.2, "flag": False},
            "top_drivers": [{"feature": "rotate_mean_24h", "value": 401.2, "impact": 2.1}], "alert": alert,
            "features": {"volt_mean_3h": 170.1}}


@needs_node
def test_assemble_strips_headers_and_builds_22_params():
    msg = {"headers": {"X-API-Key": "k-api"}, "statusCode": 200, "payload": api_response(notify=True),
           "telemetry": body()}
    out1, out2, out3 = run_js("Assemble record v2", msg, NR_ENV)["result"]
    assert "headers" not in out1 and out3 is None
    p = out1["params"]
    assert len(p) == 22
    assert p[0] == "2015-11-01T06:00:00+00:00" and p[1] == 7 and p[6] == "M007-1"
    assert p[7] == "SUSPECT" and p[8] == "GAP,STEP_volt" and p[9] is True and p[13] == 0.9
    assert p[16] == "CRITICAL" and p[19] == "v-test"
    assert json.loads(p[20])[0]["feature"] == "rotate_mean_24h" and json.loads(p[21]) == {"volt_mean_3h": 170.1}
    assert set(out1["ui"]) == {"machine_id", "event_time", "vibration", "risk", "component", "z", "is_anomaly",
                               "severity", "data_quality"}
    assert out2["alert"]["notify"] is True
    no_alert = dict(msg, payload=api_response(notify=False))
    assert run_js("Assemble record v2", no_alert, NR_ENV)["result"][1] is None   # no e-mail without notify


@needs_node
def test_assemble_routes_api_failure_to_fallback():
    for status in ("ECONNREFUSED", 500, 401):
        msg = {"headers": {"X-API-Key": "k-api"}, "statusCode": status, "payload": "error", "telemetry": body()}
        out1, out2, out3 = run_js("Assemble record v2", msg, NR_ENV)["result"]
        assert out1 is None and out2 is None and "headers" not in out3


@needs_node
def test_fallback_stores_unscored_and_rate_limits_notice():
    msg = {"statusCode": "ECONNREFUSED", "telemetry": body(), "fallback": {"reason": "API ECONNREFUSED"}}
    first = run_js("Fallback: rules only", msg, NR_ENV)
    store, notice = first["result"]
    assert len(store["params"]) == 22 and store["params"][7] == "UNSCORED" and store["params"][9] is False
    assert store["params"][0].endswith("Z")                                     # stored as UTC
    assert "DEGRADED" in notice["topic"] and notice["to"] == "ops@example.com"
    again = run_js("Fallback: rules only", msg, NR_ENV, first["flow"])["result"]
    assert again[1] is None                                                     # at most 1 notice / 10 min
    rejected = run_js("Fallback: rules only", dict(msg, statusCode=422), NR_ENV)["result"]
    assert rejected[1] is None                                                  # a 422 is not an outage


@needs_node
def test_other_function_nodes_run():
    clear, r = run_js("Prepare reset", {}, NR_ENV)["result"]
    assert clear == {"reset": True}                        # empties the 5 msg/s queue before a new replay
    assert r["url"].endswith("/admin/reset") and r["headers"] == {"X-Admin-Key": "k-admin"}
    r = run_js("After reset: open replay file", {"statusCode": 200, "headers": {"X-Admin-Key": "k"}}, NR_ENV)["result"]
    assert "headers" not in r and r["filename"] == "C:/x/telemetry_replay.csv"
    failed = run_js("After reset: open replay file", {"statusCode": 401}, NR_ENV)
    assert failed["result"] is None and failed["log"]["error"]
    r = run_js("Prepare /score", {"telemetry": body()}, NR_ENV)["result"]
    assert r["url"].endswith("/score") and r["headers"]["X-API-Key"] == "k-api"
    assert set(r["payload"]) == {"asset_id", "machine_id", "msg_id", "event_time", "values"}
    n = run_js("Build notification", {"payload": api_response(notify=True),
                                      "alert": api_response(notify=True)["alert"]}, NR_ENV)["result"]
    assert n["to"] == "ops@example.com" and "CRITICAL" in n["topic"] and "action=confirm" in n["payload"]
    rej = run_js("Format rejection", {"reject": {"reason": "BAD_SIGNATURE", "detail": "x" * 999, "topic": "t",
                                                 "asset_id": "M007", "msg_id": None}}, NR_ENV)["result"]
    assert len(rej["params"]) == 5 and len(rej["params"][4]) == 200
    assert run_js("Prepare /ready", {}, NR_ENV)["result"]["url"].endswith("/ready")
    h = run_js("Decision service status", {"statusCode": 200, "payload": {"status": "ready", "db": True,
                                                                         "model_version": "v-test"}}, NR_ENV)
    assert h["log"]["status"][-1]["fill"] == "green" and "v-test" in h["log"]["status"][-1]["text"]
    down = run_js("Decision service status", {"statusCode": "ECONNREFUSED", "payload": "x"}, NR_ENV)
    assert down["log"]["status"][-1]["fill"] == "red"
    assert run_js("to gauge", {"payload": [{"risk": "0.4567"}]}, NR_ENV)["result"]["payload"] == 0.457
    pa = run_js("Prepare Power Automate (optional)", {"topic": "s", "payload": "b"},
                dict(NR_ENV, PP_POWER_AUTOMATE_URL="https://example.invalid/hook"))["result"]
    assert pa["url"] == "https://example.invalid/hook"


def test_flow_json_is_up_to_date_with_function_sources():
    """The shipped flow must contain exactly the code in nodered/functions/*.js."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_flow", ROOT / "scripts" / "build_nodered_flow.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.render() == FLOW_JSON.read_text(encoding="utf-8"), \
        "flow JSON is stale - run: python scripts/build_nodered_flow.py"


def test_flow_json_contains_no_secrets():
    nodes = json.loads(FLOW_JSON.read_text(encoding="utf-8"))
    for n in nodes:
        if n["type"] == "postgreSQLConfig":
            for f in ("host", "port", "database", "user", "password"):
                assert n[f + "FieldType"] == "env", f"{n['name']} {f} must come from an env variable"
        if n["type"] == "mqtt-broker":
            assert n["broker"] == "${PP_MQTT_HOST}" and n["port"] == "${PP_MQTT_PORT}"
        assert "credentials" not in n
    text = FLOW_JSON.read_text(encoding="utf-8")
    env_file = ROOT / ".env"
    if env_file.exists():                                 # real secrets must never appear in the flow
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.startswith("#"):
                value = line.split("=", 1)[1].strip()
                if len(value) >= 20:
                    assert value not in text, f"value of {line.split('=')[0]} found in the flow file"
