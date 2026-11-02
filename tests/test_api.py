"""API tests (needs fastapi + httpx + lightgbm): authentication, strict validation, scoring,
duplicates, admin/metrics/feedback protection, rate limit. Runs on the synthetic model,
without a database. Phase 3."""

from __future__ import annotations

import copy

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("lightgbm")

from fastapi.testclient import TestClient  # noqa: E402

from helpers import TEST_KEY, make_test_config  # noqa: E402
from plantpulse.features import HOUR_NS, RefData, to_ns  # noqa: E402

API_KEY, ADMIN_KEY, METRICS = "test-api-key", "test-admin-key", "test-metrics-token"
KEY = {"X-API-Key": API_KEY}


def make_client(trained, synth_dir, cfg=None):
    from api.app import Settings, create_app
    s = Settings(models_dir=trained.models, signing_key=TEST_KEY, api_key=API_KEY, admin_key=ADMIN_KEY,
                 metrics_token=METRICS, feedback_key=b"test-feedback-key", public_url="http://testserver",
                 cfg=cfg or make_test_config(), db_params=None, ref_override=RefData.from_pdm_csv(synth_dir))
    return TestClient(create_app(s))


@pytest.fixture(scope="module")
def client(trained, synth_dir):
    with make_client(trained, synth_dir) as c:
        yield c


def reading(msg_id="M003-1", hour=0, **values):
    vals = {"volt": 170.0, "rotate": 450.0, "pressure": 100.0, "vibration": 40.0}
    vals.update(values)
    return {"asset_id": "M003", "machine_id": 3, "msg_id": msg_id,
            "event_time": f"2015-04-10T{hour:02d}:00:00", "values": vals}


# ---------------------------------------------------------------- open endpoints
def test_health_and_ready_are_open(client):
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready").json()
    assert r["model_version"] == "test-v2" and r["reference_data"]["machines"] == 6


# ---------------------------------------------------------------- authentication
def test_score_requires_api_key(client):
    assert client.post("/score", json=reading()).status_code == 401
    assert client.post("/score", json=reading(), headers={"X-API-Key": "wrong"}).status_code == 401


# ---------------------------------------------------------------- validation (422)
def test_extra_field_rejected(client):
    body = reading()
    body["admin"] = True
    assert client.post("/score", json=body, headers=KEY).status_code == 422
    body = reading()
    body["values"]["temperature"] = 20.0
    assert client.post("/score", json=body, headers=KEY).status_code == 422


@pytest.mark.parametrize("asset", ["M 003", "M003;DROP TABLE", "", "M" * 40])
def test_bad_asset_id_rejected(client, asset):
    body = reading()
    body["asset_id"] = asset
    assert client.post("/score", json=body, headers=KEY).status_code == 422


def test_asset_must_match_machine(client):
    body = reading()
    body["asset_id"] = "M004"
    assert client.post("/score", json=body, headers=KEY).status_code == 422


def test_missing_field_rejected(client):
    body = reading()
    del body["values"]["vibration"]
    assert client.post("/score", json=body, headers=KEY).status_code == 422
    body = reading()
    del body["msg_id"]
    assert client.post("/score", json=body, headers=KEY).status_code == 422


def test_bad_msg_id_rejected(client):
    assert client.post("/score", json=reading(msg_id="x' OR 1=1 --"), headers=KEY).status_code == 422


# ---------------------------------------------------------------- scoring
def test_valid_reading_scored_with_model_version(client):
    client.post("/admin/reset", headers={"X-Admin-Key": ADMIN_KEY})
    r = client.post("/score", json=reading("ok-1", hour=1), headers=KEY)
    assert r.status_code == 200
    out = r.json()
    assert out["model_version"] == "test-v2" and out["scored"] is True
    assert out["data_quality"]["status"] in ("OK", "SUSPECT")
    assert set(out["risk"]) == {"comp1", "comp2", "comp3", "comp4"}
    assert 0.0 <= out["failure_risk"] <= 1.0
    assert out["severity"] in ("NONE", "INFO", "WARNING", "CRITICAL")
    assert {"machine_id", "asset_id", "msg_id", "event_time", "predicted_component", "reasons", "anomaly",
            "top_drivers", "alert", "features"} <= set(out)


def test_duplicate_msg_id_not_scored(client):
    client.post("/admin/reset", headers={"X-Admin-Key": ADMIN_KEY})
    assert client.post("/score", json=reading("dup-1", hour=1), headers=KEY).json()["scored"] is True
    out = client.post("/score", json=reading("dup-1", hour=2), headers=KEY).json()
    assert out["scored"] is False and "DUPLICATE_MSG_ID" in out["data_quality"]["flags"]


def test_null_value_is_bad_not_scored(client):
    client.post("/admin/reset", headers={"X-Admin-Key": ADMIN_KEY})
    out = client.post("/score", json=reading("null-1", hour=1, volt=None), headers=KEY).json()
    assert out["scored"] is False and out["data_quality"] == {"status": "BAD", "flags": ["MISSING_volt"]}


# ---------------------------------------------------------------- admin / metrics / alerts protected
def test_admin_endpoints_protected(client):
    for path in ["/admin/reset", "/admin/reload-model"]:
        assert client.post(path).status_code == 401
        assert client.post(path, headers={"X-Admin-Key": API_KEY}).status_code == 401   # API key is not admin
    assert client.post("/admin/reset", headers={"X-Admin-Key": ADMIN_KEY}).json() == {"status": "reset"}
    r = client.post("/admin/reload-model", headers={"X-Admin-Key": ADMIN_KEY})
    assert r.status_code == 200 and r.json()["model_version"] == "test-v2"


def test_metrics_protected(client):
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = client.get("/metrics", headers={"Authorization": f"Bearer {METRICS}"})
    assert r.status_code == 200
    assert 'pp_model_info{version="test-v2"} 1.0' in r.text
    assert "pp_api_rejected_total" in r.text and "pp_scored_total" in r.text


def test_alerts_open_protected(client):
    assert client.get("/alerts/open").status_code == 401
    assert isinstance(client.get("/alerts/open", headers=KEY).json(), list)


# ---------------------------------------------------------------- feedback links
def _open_alert(client) -> str:
    svc = client.app.state.service
    svc.reset()
    t0 = int(to_ns(["2015-04-20"])[0])
    for h in range(3):
        d = svc.alerts.process(machine_id=3, t_ns=t0 + h * HOUR_NS, severity="WARNING", component="comp1",
                               failure_risk=0.5, risks={c: 0.5 for c in svc.bundle.components},
                               warnings={c: 0.1 for c in svc.bundle.components}, anomaly=False, dq_status="OK",
                               drivers=[], model_version="test-v2", reason="test", last_maintenance_ns=None)
    return d["alert_id"]


def test_feedback_rejects_bad_token(client):
    alert_id = _open_alert(client)
    assert client.get(f"/feedback/{alert_id}?action=confirm&token=bad").status_code == 403
    assert client.get("/feedback/not-a-uuid?action=confirm&token=x").status_code == 403
    r = client.post("/feedback", data={"alert_id": alert_id, "action": "confirm", "token": "bad"})
    assert r.status_code == 403
    # a valid CONFIRM token does not work for DISMISS
    url = client.app.state.service.feedback_url(alert_id, "confirm")
    token = url.split("token=")[1]
    r = client.post("/feedback", data={"alert_id": alert_id, "action": "dismiss", "token": token})
    assert r.status_code == 403


def test_feedback_get_only_shows_page_post_acts(client):
    alert_id = _open_alert(client)
    url = client.app.state.service.feedback_url(alert_id, "confirm").replace("http://testserver", "")
    r = client.get(url)
    assert r.status_code == 200 and "<form method='post'" in r.text
    assert client.app.state.service.alerts.alerts[alert_id].status == "open"       # GET changed nothing
    token = url.split("token=")[1]
    r = client.post("/feedback", data={"alert_id": alert_id, "action": "confirm", "token": token})
    assert r.status_code == 200 and "confirmed" in r.text
    assert client.app.state.service.alerts.alerts[alert_id].status == "confirmed"


# ---------------------------------------------------------------- rate limit
def test_rate_limit_returns_429(trained, synth_dir):
    cfg = copy.deepcopy(make_test_config())
    cfg["api"].update(rate_limit_per_s=0.001, rate_limit_burst=3)
    with make_client(trained, synth_dir, cfg) as c:
        codes = [c.post("/score", json=reading(f"rl-{i}", hour=i), headers=KEY).status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_bad_model_refuses_to_start(trained, synth_dir, tmp_path):
    """Startup must abort if the production model does not verify."""
    import shutil
    from api.app import Settings, create_app
    models = tmp_path / "models"
    shutil.copytree(trained.models, models)
    prod = models / "test-v2" / "comp1.txt"
    prod.write_text(prod.read_text().replace("leaf_value=", "leaf_value=9", 1))
    s = Settings(models_dir=models, signing_key=TEST_KEY, api_key=API_KEY, admin_key=ADMIN_KEY,
                 metrics_token=METRICS, feedback_key=b"k", public_url="http://t", cfg=make_test_config())
    with pytest.raises(RuntimeError, match="model verification failed"):
        with TestClient(create_app(s)):
            pass
