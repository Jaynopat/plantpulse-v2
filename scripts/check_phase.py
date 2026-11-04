"""Automated "done when" checks for each PlantPulse v2 phase. Phases 1-8.
Phase 3 needs the API running:  uvicorn api.app:app --host 127.0.0.1 --port 8000
Phase 4 also needs Node-RED (scripts/start-nodered.ps1) and a replay started. [INFO] lines are
information, not pass/fail.

Run from the repo root:   python scripts/check_phase.py 1
Prints one PASS/FAIL line per check and exits with code 1 if anything failed.
Permission checks really TRY the forbidden action and expect the database to refuse it;
writes that are expected to succeed run in a transaction that is rolled back.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psycopg2
from psycopg2 import errors as pg_errors

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow "import plantpulse"
from plantpulse.config import ROOT, admin_db_params, db_params, load_env  # noqa: E402

RESULTS: list[tuple[bool, str, str]] = []


def check(name: str):
    """Decorator: run a check function, record PASS/FAIL. The function returns a detail string."""
    def wrap(fn):
        def run():
            try:
                detail = fn() or ""
                RESULTS.append((True, name, detail))
            except Exception as exc:  # any error = FAIL, with the reason shown
                RESULTS.append((False, name, f"{type(exc).__name__}: {exc}".strip()))
        run.__name__ = fn.__name__
        return run
    return wrap


def connect(role: str):
    """Connect as one of the runtime roles (or 'admin')."""
    if role == "admin":
        return psycopg2.connect(**admin_db_params())
    password_env = {"pp_ingest": "PP_INGEST_PASSWORD", "pp_api": "PP_API_PASSWORD",
                    "pp_readonly": "PP_READONLY_PASSWORD"}[role]
    return psycopg2.connect(**db_params(role, password_env))


def expect_denied(role: str, sql: str) -> str:
    """Run sql as role; succeed only if Postgres answers 'permission denied'."""
    conn = connect(role)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
        raise AssertionError(f"{role} was ALLOWED to run: {sql}")
    except pg_errors.InsufficientPrivilege as exc:
        return f"refused as expected: {str(exc).strip().splitlines()[0]}"
    finally:
        conn.rollback()
        conn.close()


def expect_allowed(role: str, sql: str) -> str:
    """Run sql as role inside a transaction that is rolled back (no data left behind)."""
    conn = connect(role)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
        return "allowed (rolled back)"
    finally:
        conn.rollback()
        conn.close()


# =========================================================================== Phase 1
TABLES = ["machines", "maintenance", "errors", "failures", "telemetry", "predictions",
          "alerts", "alert_feedback", "rejected_messages", "audit_log", "drift_metrics"]
SECRET_KEYS = ["POSTGRES_PASSWORD", "PP_INGEST_PASSWORD", "PP_API_PASSWORD", "PP_READONLY_PASSWORD",
               "GRAFANA_ADMIN_PASSWORD", "PP_API_KEY", "PP_ADMIN_KEY", "PP_METRICS_TOKEN",
               "PP_FEEDBACK_KEY", "PP_MODEL_SIGNING_KEY", "PP_HMAC_MASTER", "NODE_RED_CREDENTIAL_SECRET"]


@check(".env has every secret, all random (no CHANGE_ME)")
def p1_env():
    text = (ROOT / ".env").read_text(encoding="utf-8")
    assert "CHANGE_ME" not in text, "found CHANGE_ME"
    load_env()
    short = [k for k in SECRET_KEYS if len(os.environ.get(k, "")) < 32]
    assert not short, f"missing/too short: {short}"
    assert len({os.environ[k] for k in SECRET_KEYS}) == len(SECRET_KEYS), "two secrets are identical"
    return f"{len(SECRET_KEYS)} secrets, each >= 32 chars and unique"


@check("config/nodered.env exists and has no admin/model-signing secrets")
def p1_nodered_env():
    text = (ROOT / "config" / "nodered.env").read_text(encoding="utf-8")
    load_env()
    for k in ["POSTGRES_PASSWORD", "PP_API_PASSWORD", "PP_MODEL_SIGNING_KEY", "PP_FEEDBACK_KEY",
              "NODE_RED_ADMIN_PASSWORD"]:
        if k in os.environ:
            assert os.environ[k] not in text, f"{k} value leaked into nodered.env"
    return "least-privilege subset only"


@check("secrets and data are git-ignored")
def p1_gitignore():
    paths = [".env", "config/nodered.env", "data/PdM_telemetry.csv"]
    for p in paths:
        r = subprocess.run(["git", "check-ignore", "-q", p], cwd=ROOT)
        assert r.returncode == 0, f"{p} is NOT ignored by git"
    return ", ".join(paths)


@check("Docker ports bound to 127.0.0.1 only")
def p1_ports_local():
    out = []
    for c in ["pp2-hivemq", "pp2-tsdb", "pp2-grafana"]:
        r = subprocess.run(["docker", "port", c], capture_output=True, text=True, check=True)
        lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
        assert lines, f"{c} publishes no ports (is it running?)"
        bad = [ln for ln in lines if "-> 127.0.0.1:" not in ln]
        assert not bad, f"{c} exposed beyond localhost: {bad}"
        out += [ln.split("-> ")[1] for ln in lines]
    return ", ".join(out)


@check("all 11 tables exist")
def p1_tables():
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        found = {r[0] for r in cur.fetchall()}
    conn.close()
    missing = [t for t in TABLES if t not in found]
    assert not missing, f"missing: {missing}"
    return f"{len(TABLES)} tables"


@check("telemetry and predictions are hypertables")
def p1_hypertables():
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT hypertable_name FROM timescaledb_information.hypertables")
        found = {r[0] for r in cur.fetchall()}
    conn.close()
    assert {"telemetry", "predictions"} <= found, f"hypertables found: {sorted(found)}"
    return ", ".join(sorted(found))


@check("roles pp_ingest, pp_api, pp_readonly can log in")
def p1_roles_login():
    for role in ["pp_ingest", "pp_api", "pp_readonly"]:
        connect(role).close()
    return "3 roles"


@check("PUBLIC has no table privileges")
def p1_public():
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT table_name, privilege_type FROM information_schema.role_table_grants "
                    "WHERE grantee = 'PUBLIC' AND table_schema = 'public'")
        rows = cur.fetchall()
    conn.close()
    assert not rows, f"PUBLIC grants: {rows}"
    return "none"


@check("pp_ingest is denied SELECT on alerts")
def p1_ingest_no_alerts():
    return expect_denied("pp_ingest", "SELECT * FROM alerts LIMIT 1")


@check("pp_ingest can INSERT into rejected_messages")
def p1_ingest_insert():
    return expect_allowed("pp_ingest", "INSERT INTO rejected_messages (reason, detail) "
                                       "VALUES ('CHECK_PHASE', 'rolled back')")


@check("pp_api is denied SELECT on failures (no ground truth at serving time)")
def p1_api_no_failures():
    return expect_denied("pp_api", "SELECT * FROM failures LIMIT 1")


@check("pp_api is denied DELETE on telemetry")
def p1_api_no_delete():
    return expect_denied("pp_api", "DELETE FROM telemetry")


@check("pp_readonly is denied INSERT on telemetry")
def p1_readonly_no_insert():
    return expect_denied("pp_readonly", "INSERT INTO telemetry (event_time, machine_id) VALUES (now(), 1)")


@check("reference data loaded (counts > 0)")
def p1_reference_counts():
    counts = {}
    with connect("admin") as conn, conn.cursor() as cur:
        for t in ["machines", "maintenance", "errors", "failures"]:
            cur.execute(f"SELECT count(*) FROM {t}")  # nosec B608 - table names are constants
            counts[t] = cur.fetchone()[0]
    conn.close()
    empty = [t for t, n in counts.items() if n == 0]
    assert not empty, f"empty: {empty} - run python scripts/load_reference.py"
    return ", ".join(f"{t}={n}" for t, n in counts.items())


@check("Grafana is up (http://127.0.0.1:3000/api/health)")
def p1_grafana():
    with urllib.request.urlopen("http://127.0.0.1:3000/api/health", timeout=5) as r:  # nosec B310 - fixed local URL
        body = r.read().decode()
        assert r.status == 200, f"HTTP {r.status}"
    return body.replace("\n", " ").replace("  ", "")[:80]


@check("HiveMQ accepts an MQTT connection (1883 plain; after Phase 5: 8883 TLS + login)")
def p1_mqtt():
    import paho.mqtt.client as mqtt

    if _port_open(8883) and not _port_open(1883):     # Phase 5 secured broker: plain 1883 is closed on purpose
        with MqttProbe("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD", "pp2-check-phase1") as p:
            assert p.events.get("connack") == 0, f"CONNACK rc={p.events.get('connack')}"
        return "CONNACK rc=0 on 8883 (TLS, user ingest) - secured broker from Phase 5"
    result = {}
    client = mqtt.Client(client_id="pp2-check-phase1")
    client.on_connect = lambda c, u, flags, rc: result.setdefault("rc", rc)
    client.connect("127.0.0.1", 1883, keepalive=10)
    client.loop_start()
    deadline = time.time() + 5
    while "rc" not in result and time.time() < deadline:
        time.sleep(0.1)
    client.loop_stop()
    client.disconnect()
    assert result.get("rc") == 0, f"CONNACK rc={result.get('rc')} (none = no reply)"
    return "CONNACK rc=0 (no auth yet - TLS + auth arrive in Phase 5)"


# =========================================================================== Phase 2
MODELS = ROOT / "models"
BUNDLE_FILES = ["comp1.txt", "comp2.txt", "comp3.txt", "comp4.txt", "calibration.json", "metadata.json",
                "report.md", "evaluation.png", "manifest.json"]


def _signing_key() -> bytes:
    from plantpulse.config import get_secret
    return get_secret("PP_MODEL_SIGNING_KEY").encode()


def _production():
    from plantpulse.model import ModelBundle, production_dir
    return ModelBundle.load(production_dir(MODELS), _signing_key())


@check("production model is a v2 monotone model and its signed manifest verifies")
def p2_production():
    b = _production()
    assert b.metadata["feature_set"] == "v2" and b.metadata["monotone_enabled"], "production is an ablation run"
    return f"{b.version}, mean PR-AUC {b.metadata['summary']['mean_pr_auc']:.4f}"


@check("three runs exist (v2, v1 ablation, v2 no-monotone), each with all artifacts")
def p2_three_runs():
    from plantpulse.model import load_registry
    found = {}
    for h in load_registry(MODELS)["history"]:
        missing = [f for f in BUNDLE_FILES if not (MODELS / h["version"] / f).is_file()]
        assert not missing, f"{h['version']} missing {missing}"
        found[(h["feature_set"], h["monotone"])] = h["version"]
    want = {("v2", True): "v2", ("v1", True): "v1", ("v2", False): "v2 no-monotone"}
    absent = [label for k, label in want.items() if k not in found]
    assert not absent, f"no run for: {absent}"
    return ", ".join(found[k] for k in want)


@check("every run verifies with the signing key")
def p2_all_verify():
    from plantpulse.model import load_registry
    from plantpulse.security import verify_bundle
    versions = [h["version"] for h in load_registry(MODELS)["history"]]
    for v in versions:
        verify_bundle(MODELS / v, _signing_key())
    return f"{len(versions)} bundles"


@check("no pickle/joblib files under models/")
def p2_no_pickle():
    bad = [p.name for p in MODELS.rglob("*") if p.suffix in {".pkl", ".pickle", ".joblib"}]
    assert not bad, bad
    return "none"


@check("tampered copy of the production model is refused")
def p2_tamper():
    import shutil
    import tempfile
    from plantpulse.model import ModelBundle, production_dir
    from plantpulse.security import ManifestError
    src = production_dir(MODELS)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / src.name
        shutil.copytree(src, copy)
        with open(copy / "comp3.txt", "a", encoding="utf-8") as f:
            f.write("\n")
        try:
            ModelBundle.load(copy, _signing_key())
        except ManifestError as exc:
            return f"refused: {exc}"
    raise AssertionError("tampered model LOADED")


@check("production metadata: thresholds (critical >= warning), quality limits, drift reference")
def p2_metadata():
    m = _production().metadata
    for c, t in m["thresholds"].items():
        assert 0 < t["warning"] <= t["critical"] <= 0.99, f"{c}: {t}"
    assert set(m["quality_limits"]["sensors"]) == {"volt", "rotate", "pressure", "vibration"}
    missing = [f for f in m["features"] if f not in m["drift_reference"]]
    assert not missing, f"no drift reference for {missing}"
    fb = [c for c, t in m["thresholds"].items() if t["critical_fallback"]]
    return f"{len(m['thresholds'])} components, {len(m['drift_reference'])} drift features, fallback used: {fb or 'none'}"


@check("production report has maintenance-level metrics")
def p2_maintenance_metrics():
    m = _production().metadata["metrics_test"]
    for c in ["comp1", "comp2", "comp3", "comp4"]:
        for k in ["pr_auc", "roc_auc", "precision_at_warning", "recall_at_warning", "recall_at_precision_0_6",
                  "failures", "detected", "median_lead_time_h", "false_alarms_per_machine_month"]:
            assert k in m[c], f"{c} missing {k}"
    s = _production().metadata["summary"]
    return f"{s['failures_detected']}/{s['failures_total']} test failures detected"


@check("replay file built from the test period (+168 h warm-up)")
def p2_replay():
    import pandas as pd
    from plantpulse.config import load_config
    cfg = load_config()
    path = ROOT / cfg["data"]["dir"] / "telemetry_replay.csv"
    df = pd.read_csv(path)
    cols = ["datetime", "machineID", "volt", "rotate", "pressure", "vibration", "model", "age"]
    assert list(df.columns) == cols, f"columns {list(df.columns)}"
    assert df["datetime"].str.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$").all(), "datetime not ISO"
    first = pd.Timestamp(df["datetime"].min())
    expected = pd.Timestamp(cfg["data"]["val_end"]) - pd.Timedelta(hours=cfg["features"]["history_h"])
    assert first == expected, f"starts {first}, expected {expected}"
    return f"{len(df)} rows, machines {sorted(df['machineID'].unique().tolist())}, from {first:%Y-%m-%d %H:%M}"


# =========================================================================== Phase 3
API = "http://127.0.0.1:8000"


def http(method: str, path: str, body: dict | None = None, headers: dict | None = None,
         form: dict | None = None) -> tuple[int, str]:
    """Call the running API. Returns (status code, response text) - 4xx/5xx included."""
    import json
    import urllib.error
    import urllib.parse
    data, hdrs = None, dict(headers or {})
    if body is not None:
        data, hdrs["Content-Type"] = json.dumps(body).encode(), "application/json"
    elif form is not None:
        data, hdrs["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    req = urllib.request.Request(API + path, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # nosec B310 - fixed local URL
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def _key(name: str) -> str:
    from plantpulse.config import get_secret
    return get_secret(name)


def _reading(msg_id: str, **change) -> dict:
    body = {"asset_id": "M001", "machine_id": 1, "msg_id": msg_id, "event_time": "2015-11-01T06:00:00",
            "values": {"volt": 170.0, "rotate": 450.0, "pressure": 100.0, "vibration": 40.0}}
    body.update(change)
    return body


@check("API /health and /ready answer; production model and reference data loaded")
def p3_ready():
    import json
    code, text = http("GET", "/health")
    assert code == 200, f"/health HTTP {code} - is uvicorn running?"
    r = json.loads(http("GET", "/ready")[1])
    from plantpulse.model import load_registry
    prod = load_registry(MODELS)["production"]
    assert r["model_version"] == prod, f"serving {r['model_version']}, production is {prod}"
    assert r["reference_data"]["machines"] > 0, "no reference data (database down at startup?)"
    assert r["db"] is True, "API cannot reach the database"
    return f"model {r['model_version']}, {r['reference_data']['machines']} machines, db connected"


@check("POST /score without / with a wrong X-API-Key -> 401")
def p3_401():
    a = http("POST", "/score", _reading("chk-401"))[0]
    b = http("POST", "/score", _reading("chk-401"), {"X-API-Key": "wrong"})[0]
    assert a == 401 and b == 401, f"got {a}, {b}"
    return "401, 401"


@check("bad input -> 422 (extra field, bad asset_id, missing field)")
def p3_422():
    h = {"X-API-Key": _key("PP_API_KEY")}
    extra = _reading("chk-422a", injected="x")
    bad_asset = _reading("chk-422b", asset_id="M001;DROP TABLE")
    missing = _reading("chk-422c")
    del missing["values"]["vibration"]
    codes = [http("POST", "/score", b, h)[0] for b in (extra, bad_asset, missing)]
    assert codes == [422, 422, 422], f"got {codes}"
    return "422, 422, 422"


@check("valid reading -> 200 with production model_version; duplicate msg_id not scored")
def p3_200():
    import json
    from plantpulse.model import load_registry
    admin = {"X-Admin-Key": _key("PP_ADMIN_KEY")}
    h = {"X-API-Key": _key("PP_API_KEY")}
    assert http("POST", "/admin/reset", headers=admin)[0] == 200
    code, text = http("POST", "/score", _reading("chk-200"), h)
    assert code == 200, f"HTTP {code}: {text[:200]}"
    out = json.loads(text)
    assert out["model_version"] == load_registry(MODELS)["production"]
    assert out["scored"] is True and len(out["features"]) > 0
    dup = json.loads(http("POST", "/score", _reading("chk-200", event_time="2015-11-01T07:00:00"), h)[1])
    assert dup["scored"] is False and "DUPLICATE_MSG_ID" in dup["data_quality"]["flags"], dup["data_quality"]
    return (f"200, {out['model_version']}, quality {out['data_quality']['status']}, "
            f"risk {out['failure_risk']}, severity {out['severity']}; duplicate -> {dup['data_quality']['flags']}")


@check("admin endpoints need X-Admin-Key (API key is not enough)")
def p3_admin():
    codes = [http("POST", p, headers=h)[0] for p in ("/admin/reset", "/admin/reload-model")
             for h in ({}, {"X-Admin-Key": _key("PP_API_KEY")})]
    assert codes == [401] * 4, f"got {codes}"
    return "401 x 4"


@check("/metrics needs the bearer token")
def p3_metrics():
    a = http("GET", "/metrics")[0]
    b = http("GET", "/metrics", headers={"Authorization": "Bearer wrong"})[0]
    code, text = http("GET", "/metrics", headers={"Authorization": f"Bearer {_key('PP_METRICS_TOKEN')}"})
    assert (a, b, code) == (401, 401, 200), f"got {a}, {b}, {code}"
    assert "pp_model_info" in text and "pp_scored_total" in text
    return "401, 401, 200 with pp_* metrics"


@check("feedback links with a bad token are refused (GET and POST)")
def p3_feedback():
    fake = "00000000-0000-4000-8000-000000000000"
    a = http("GET", f"/feedback/{fake}?action=confirm&token=bad")[0]
    b = http("POST", "/feedback", form={"alert_id": fake, "action": "dismiss", "token": "bad"})[0]
    assert (a, b) == (403, 403), f"got {a}, {b}"
    return "403, 403"


@check("startup recorded in audit_log; state reset for Phase 4")
def p3_audit():
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*), max(at) FROM audit_log WHERE action = 'startup'")
        n, at = cur.fetchone()
    conn.close()
    assert n > 0, "no startup entry in audit_log"
    assert http("POST", "/admin/reset", headers={"X-Admin-Key": _key("PP_ADMIN_KEY")})[0] == 200
    return f"{n} startup entr{'y' if n == 1 else 'ies'}, latest {at:%Y-%m-%d %H:%M:%S %Z}"


# =========================================================================== Phase 4
FLOW_JSON = ROOT / "nodered" / "plantpulse_v2_flows.json"
V1_BACKUP = Path.home() / "plantpulse_v1_backup_2026-11-01"


def info(name: str, detail: str) -> None:
    """An information line (not a pass/fail check)."""
    RESULTS.append((None, name, detail))


def _flow_nodes() -> list[dict]:
    import json
    return json.loads(FLOW_JSON.read_text(encoding="utf-8"))


def _flow_sql(name: str) -> str:
    return next(n["query"] for n in _flow_nodes() if n.get("type") == "postgresql" and n.get("name") == name)


def _since_reset() -> str:
    """Timestamp of the last /admin/reset (start of the current replay)."""
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT COALESCE(max(at), now() - interval '1 hour') FROM audit_log WHERE action = 'reset'")
        at = cur.fetchone()[0]
    conn.close()
    return at


@check("flow file is up to date with nodered/functions/*.js and contains no secrets")
def p4_flow_file():
    import importlib.util
    spec = importlib.util.spec_from_file_location("bf", ROOT / "scripts" / "build_nodered_flow.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.render() == FLOW_JSON.read_text(encoding="utf-8"), "stale - run python scripts/build_nodered_flow.py"
    text = FLOW_JSON.read_text(encoding="utf-8")
    load_env()
    for k, v in os.environ.items():
        if k.startswith(("PP_", "POSTGRES_", "GRAFANA_", "NODE_RED_")) and len(v) >= 20:
            assert v not in text, f"value of {k} found in the flow file"
    funcs = sum(1 for n in _flow_nodes() if n["type"] == "function")
    return f"{funcs} function nodes, no secret values, DB settings via env"


@check("store / rejection SQL runs as pp_ingest, feeds as pp_readonly (pre-flight, rolled back)")
def p4_sql_preflight():
    import json
    store = _flow_sql("Store telemetry + prediction (pp_ingest)")
    reject = _flow_sql("Store rejected_messages (pp_ingest)")
    scored = ["2015-11-01T06:00:00+00:00", 7, 171.5, 452.2, 99.7, 40.5, "chk-M007-1", "OK", "", True, 0.12,
              "none", 0.01, 0.02, 0.03, 0.04, "NONE", 0.5, False, "chk", json.dumps([]), json.dumps({"a": 1})]
    unscored = scored[:7] + ["UNSCORED", "API_UNAVAILABLE", False] + [None] * 12
    conn = connect("pp_ingest")
    try:
        with conn.cursor() as cur:
            cur.execute("PREPARE pp_store AS " + store)
            for params in (scored, unscored):
                cur.execute("EXECUTE pp_store (" + ", ".join(["%s"] * 22) + ")", params)
            cur.execute("PREPARE pp_reject AS " + reject)
            cur.execute("EXECUTE pp_reject (%s, %s, %s, %s, %s)", ["t", "M007", "x", "CHECK", "rolled back"])
    finally:
        conn.rollback()
        conn.close()
    conn = connect("pp_readonly")
    try:
        with conn.cursor() as cur:
            for name in ("Feed: latest per machine (table)", "Feed: fleet max risk (gauge)", "Feed: open alerts (table)"):
                cur.execute(_flow_sql(name))
    finally:
        conn.rollback()
        conn.close()
    return "store (scored + unscored), rejection insert, 3 dashboard feeds OK"


@check("v1 Node-RED untouched (flows identical to the Phase 0 backup); v2 uses its own userDir")
def p4_v1_untouched():
    v1 = Path.home() / ".node-red"
    for name, backup in (("flows.json", "v1_flows_backup.json"), ("flows_cred.json", "flows_cred.json")):
        assert (v1 / name).read_bytes() == (V1_BACKUP / backup).read_bytes(), f"v1 {name} differs from backup"
    assert (ROOT / "nodered" / "userdir").is_dir(), "nodered/userdir missing - run scripts/start-nodered.ps1"
    return f"{v1} unchanged; v2 in nodered/userdir"


@check("Node-RED editor requires a login (adminAuth)")
def p4_editor_auth():
    import urllib.error
    try:
        with urllib.request.urlopen("http://127.0.0.1:1880/flows", timeout=5) as r:  # nosec B310 - local
            raise AssertionError(f"/flows answered {r.status} WITHOUT login")
    except urllib.error.HTTPError as e:
        assert e.code == 401, f"HTTP {e.code}"
    return "GET /flows without login -> 401"


@check("Node-RED (1880) and API (8000) not reachable from the network address")
def p4_local_only():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))      # no packet is sent; just picks the outgoing interface
        lan_ip = probe.getsockname()[0]
    finally:
        probe.close()
    if lan_ip.startswith("127."):
        return "no network interface - nothing to expose"
    for port in (1880, 8000):
        s = socket.socket()
        s.settimeout(2)
        try:
            assert s.connect_ex((lan_ip, port)) != 0, f"port {port} is reachable on {lan_ip}"
        finally:
            s.close()
    return f"{lan_ip}:1880 and {lan_ip}:8000 refused"


@check("deployed e-mail node: server/port exactly ${PP_SMTP_HOST}/${PP_SMTP_PORT}, credentials saved")
def p4_email_node():
    import json
    userdir = ROOT / "nodered" / "userdir"
    flows = json.loads((userdir / "flows.json").read_text(encoding="utf-8"))
    mail = [n for n in flows if n.get("type") == "e-mail" and not n.get("d")]
    assert mail, "no enabled e-mail node deployed"
    for m in mail:
        # Node-RED only substitutes an env variable when the field is EXACTLY "${NAME}" (no spaces)
        assert m["server"] == "${PP_SMTP_HOST}", f"server field is {m['server']!r} (stray space or typo?)"
        assert m["port"] == "${PP_SMTP_PORT}", f"port field is {m['port']!r}"
        assert m.get("name", "") == "", "the node's To field must be empty so PP_ALERT_TO is used"
    assert (userdir / "flows_cred.json").exists(), "no credentials saved - enter SMTP user/password in the node"
    return f"{len(mail)} e-mail node(s) OK; credentials file present (encrypted)"


@check("telemetry arriving since the replay started")
def p4_telemetry():
    since = _since_reset()
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*), max(event_time), max(ingested_at) FROM telemetry WHERE ingested_at >= %s",
                    (since,))
        n, max_et, last = cur.fetchone()
    conn.close()
    assert n > 0, "no telemetry since the last reset - click 'Start replay v2' in Node-RED"
    return f"{n} rows since {since:%H:%M:%S}, replay clock at {max_et:%Y-%m-%d %H:%M}, last insert {last:%H:%M:%S}"


@check("predictions carry the production model_version, msg_id and features")
def p4_predictions():
    from plantpulse.model import load_registry
    prod = load_registry(MODELS)["production"]
    n_feat = len(_production().features)
    since = _since_reset()
    with connect("admin") as conn, conn.cursor() as cur:
        # LATERAL join instead of a sub-query inside FILTER: TimescaleDB's parallel workers fail on the
        # latter ("subplan was not initialized") once the table is large enough to be scanned in parallel.
        cur.execute("SELECT count(*), count(*) FILTER (WHERE p.model_version = %s AND p.msg_id IS NOT NULL "
                    "AND k.n = %s) "
                    "FROM predictions p CROSS JOIN LATERAL "
                    "(SELECT count(*) AS n FROM jsonb_object_keys(COALESCE(p.features, '{}'::jsonb))) k "
                    "WHERE p.ingested_at >= %s", (prod, n_feat, since))
        total, good = cur.fetchone()
    conn.close()
    assert total > 0, "no predictions since the last reset"
    assert good == total, f"{total - good} of {total} predictions lack model_version/msg_id/{n_feat} features"
    return f"{total} predictions, all model {prod}, msg_id set, {n_feat} features each"


@check("API restart resumes the current replay (warm start ignores earlier replays; no OUT_OF_ORDER)")
def p4_resume():
    # The replay clock only moves forward per machine, so an OUT_OF_ORDER reading in this replay means
    # a restarted API reloaded history from an EARLIER replay of the same 2015 period (Phase 4 bug).
    from plantpulse.config import db_params
    from plantpulse.db import Database
    since = _since_reset()
    rows = Database(db_params("pp_api", "PP_API_PASSWORD")).recent_telemetry(168)
    assert rows is not None, "warm-start query failed as pp_api (needs SELECT on audit_log)"
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT machine_id, max(event_time) FROM telemetry WHERE ingested_at >= %s "
                    "AND data_quality IN ('OK', 'SUSPECT') GROUP BY 1", (since,))
        session_newest = dict(cur.fetchall())
        cur.execute("SELECT count(*) FROM telemetry WHERE ingested_at >= %s AND quality_flags LIKE %s",
                    (since, "%OUT_OF_ORDER%"))
        out_of_order = cur.fetchone()[0]
    conn.close()
    ahead = sorted({int(m) for m, et, *_ in rows if et > session_newest.get(m, et)})
    assert not ahead, f"warm start would load readings newer than this replay for machines {ahead}"
    assert out_of_order == 0, (f"{out_of_order} readings rejected OUT_OF_ORDER since the replay started "
                               "(restart uvicorn with the fixed code, then press Start replay v2 again)")
    return f"warm start loads {len(rows)} readings from this replay only; 0 OUT_OF_ORDER"


def p4_info():
    since = _since_reset()
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT data_quality, count(*) FROM telemetry WHERE ingested_at >= %s GROUP BY 1 ORDER BY 2 DESC",
                    (since,))
        dq = cur.fetchall()
        cur.execute("SELECT quality_flags, count(*) FROM telemetry WHERE ingested_at >= %s "
                    "AND quality_flags IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 5", (since,))
        flags = cur.fetchall()
        cur.execute("SELECT severity, count(*) FROM predictions WHERE ingested_at >= %s GROUP BY 1 ORDER BY 2 DESC",
                    (since,))
        sev = cur.fetchall()
        cur.execute("SELECT machine_id, component, severity, status, opened_at FROM alerts WHERE created_at >= %s "
                    "ORDER BY opened_at", (since,))
        alerts = cur.fetchall()
        cur.execute("SELECT reason, count(*) FROM rejected_messages WHERE received_at >= %s GROUP BY 1 ORDER BY 2 DESC",
                    (since,))
        rej = cur.fetchall()
        cur.execute("SELECT action, count(*) FROM alert_feedback WHERE created_at >= %s GROUP BY 1", (since,))
        fb = cur.fetchall()
    conn.close()
    info("data quality since replay start", ", ".join(f"{k}={v}" for k, v in dq) or "none yet")
    info("most common quality flags", ", ".join(f"{k}={v}" for k, v in flags) or "none")
    info("prediction severities", ", ".join(f"{k}={v}" for k, v in sev) or "none yet")
    info(f"alerts opened since replay start: {len(alerts)}",
         "\n       ".join(f"M{m:03d} {c} {s} {st} at {o:%Y-%m-%d %H:%M}" for m, c, s, st, o in alerts) or "none yet")
    info("rejected MQTT messages", ", ".join(f"{k}={v}" for k, v in rej) or "none (no attacks / no bad messages)")
    info("technician feedback", ", ".join(f"{k}={v}" for k, v in fb) or "none yet")


# =========================================================================== Phase 5
CERTS = ROOT / "broker" / "certs"
RBAC_DIR = ROOT / "broker" / "extensions" / "hivemq-file-rbac-extension"
MQTT_HOST, MQTT_TLS_PORT = "127.0.0.1", 8883
TELEMETRY_FILTER = "plantpulse/+/+/+/+/telemetry"


def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    s = socket.socket()
    s.settimeout(2)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def _env(name: str) -> str:
    load_env()
    return os.environ.get(name, "")


class MqttProbe:
    """One short MQTT 3.1.1 session over TLS (paho-mqtt 1.6.1), used by the checks and by
    experiments/attack_spoof.py. user_env / password_env are .env key NAMES (None = anonymous).
    ca=None -> trust only the operating system's public CAs (must FAIL against our private CA).
    Records CONNACK, SUBACK and DISCONNECT codes and received messages in self.events."""

    def __init__(self, user_env: str | None, password_env: str | None, client_id: str, ca: Path | None = None,
                 use_system_ca: bool = False, password: str | None = None, port: int = MQTT_TLS_PORT,
                 tls: bool = True, user: str | None = None):
        import paho.mqtt.client as mqtt
        self.events: dict = {"messages": []}
        c = mqtt.Client(client_id=client_id, clean_session=True)
        if not tls:
            pass                                          # plain MQTT (Phase 7 baseline broker only)
        elif use_system_ca:
            c.tls_set()                                   # public CAs only
        else:
            c.tls_set(ca_certs=str(ca or CERTS / "ca.crt"))   # verifies the chain AND the host name (SAN)
        if user_env or user:
            c.username_pw_set(user or _env(user_env), password if password is not None else _env(password_env))
        c.on_connect = lambda _c, _u, _f, rc: self.events.setdefault("connack", rc)
        c.on_subscribe = lambda _c, _u, _mid, granted: self.events.setdefault("suback", list(granted))
        c.on_disconnect = lambda _c, _u, rc: self.events.setdefault("disconnect", rc)
        c.on_message = lambda _c, _u, m: self.events["messages"].append((m.topic, m.payload))
        self.client = c
        c.connect(MQTT_HOST, port, keepalive=10)    # TLS handshake happens here (raises on bad cert)
        c.loop_start()
        self.wait("connack")

    def wait(self, key: str, timeout: float = 5.0) -> None:
        deadline = time.time() + timeout
        while key not in self.events and "disconnect" not in self.events and time.time() < deadline:
            time.sleep(0.05)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.client.loop_stop()
        self.client.disconnect()


def _nodered_credentials() -> dict:
    """Decrypt nodered/userdir/flows_cred.json (aes-256-ctr, key = sha256(credentialSecret)) - for
    COMPARING typed credentials with .env only; values are never printed."""
    import base64
    import hashlib
    import json
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    raw = json.loads((ROOT / "nodered" / "userdir" / "flows_cred.json").read_text(encoding="utf-8"))
    if "$" in raw:
        key = hashlib.sha256(_env("NODE_RED_CREDENTIAL_SECRET").encode()).digest()
        blob = raw["$"]
        dec = Cipher(algorithms.AES(key), modes.CTR(bytes.fromhex(blob[:32]))).decryptor()
        raw = json.loads((dec.update(base64.b64decode(blob[32:])) + dec.finalize()).decode())
    return raw


@check("private CA + broker certificate: EC P-256, SAN localhost/127.0.0.1/hivemq/pp2-hivemq, signed by the CA")
def p5_certs():
    import datetime as dt
    import ipaddress
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import ec
    ca = x509.load_pem_x509_certificate((CERTS / "ca.crt").read_bytes())
    br = x509.load_pem_x509_certificate((CERTS / "broker.crt").read_bytes())
    for c in (ca, br):
        assert isinstance(c.public_key(), ec.EllipticCurvePublicKey) and c.public_key().curve.name == "secp256r1"
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca, "CA certificate is not a CA"
    ca.public_key().verify(br.signature, br.tbs_certificate_bytes, ec.ECDSA(br.signature_hash_algorithm))
    san = br.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    names = set(san.get_values_for_type(x509.DNSName)) | {str(i) for i in san.get_values_for_type(x509.IPAddress)}
    want = {"localhost", "127.0.0.1", "hivemq", "pp2-hivemq"}
    assert want <= names, f"SAN missing {want - names}"
    assert br.not_valid_after_utc > dt.datetime.now(dt.timezone.utc), "broker certificate expired"
    assert ipaddress.ip_address("127.0.0.1")
    return f"broker cert valid until {br.not_valid_after_utc:%Y-%m-%d}; SAN {', '.join(sorted(names))}"


@check("RBAC users: only edge-gw (PUBLISH) and ingest (SUBSCRIBE), hashed; sample users and allow-all removed")
def p5_rbac_file():
    import xml.etree.ElementTree as ET  # nosec B405 - our own generated file
    root = ET.parse(RBAC_DIR / "conf" / "credentials.xml").getroot()  # nosec B314
    users = {u.findtext("name"): (u.findtext("password"), [r.text for r in u.iter("id")])
             for u in root.iter("user")}
    assert set(users) == {"edge-gw", "ingest"}, f"users in credentials.xml: {sorted(users)}"
    roles = {r.findtext("id"): [(p.findtext("topic"), p.findtext("activity")) for p in r.iter("permission")]
             for r in root.find("roles")}
    assert roles[users["edge-gw"][1][0]] == [(TELEMETRY_FILTER, "PUBLISH")], roles
    assert roles[users["ingest"][1][0]] == [(TELEMETRY_FILTER, "SUBSCRIBE")], roles
    text = (RBAC_DIR / "conf" / "credentials.xml").read_text(encoding="utf-8")
    for key in ("PP_MQTT_EDGE_PASSWORD", "PP_MQTT_INGEST_PASSWORD"):
        assert _env(key) and _env(key) not in text, f"{key} appears in plain text"
    assert all(pw.count(":") == 2 for pw, _ in users.values()), "passwords are not salt:iterations:hash"
    ext = subprocess.run(["docker", "exec", "pp2-hivemq", "ls", "/opt/hivemq/extensions"], capture_output=True,
                         text=True, timeout=30).stdout.split()
    assert ext == ["hivemq-file-rbac-extension"], f"extensions in the broker: {ext}"
    return "2 users, hashed (salted SHA-512); broker extensions: hivemq-file-rbac-extension only"


@check("plain MQTT 1883 is closed; 8883 is bound to 127.0.0.1 only")
def p5_ports():
    assert not _port_open(1883), "port 1883 is still open"
    assert _port_open(8883), "nothing listening on 127.0.0.1:8883 - start docker-compose.secure.yml"
    out = subprocess.run(["docker", "port", "pp2-hivemq"], capture_output=True, text=True, timeout=30).stdout
    assert out.strip() and all("127.0.0.1:" in ln for ln in out.strip().splitlines()), out
    return out.strip().replace("\n", "; ")


@check("TLS on 8883 verifies with the private CA (TLS 1.2+), and is refused with only public CAs")
def p5_tls():
    import ssl
    ctx = ssl.create_default_context(cafile=str(CERTS / "ca.crt"))      # verifies chain + host name
    with socket.create_connection((MQTT_HOST, MQTT_TLS_PORT), timeout=5) as raw:
        with ctx.wrap_socket(raw, server_hostname=MQTT_HOST) as tls:
            version, cipher = tls.version(), tls.cipher()[0]
    assert version in ("TLSv1.3", "TLSv1.2"), version
    try:
        with socket.create_connection((MQTT_HOST, MQTT_TLS_PORT), timeout=5) as raw:
            ssl.create_default_context().wrap_socket(raw, server_hostname=MQTT_HOST).close()
        raise AssertionError("broker certificate was accepted WITHOUT our CA")
    except ssl.SSLCertVerificationError:
        pass
    return f"{version} {cipher}; public-CA-only client refused (certificate verify failed)"


@check("anonymous and wrong-password connections are refused")
def p5_auth():
    with MqttProbe(None, None, "pp2-check-anon") as p:
        anon = p.events.get("connack")
    with MqttProbe("PP_MQTT_EDGE_USER", None, "pp2-check-badpw", password="wrong-password") as p:
        bad = p.events.get("connack")
    assert anon not in (None, 0), f"anonymous CONNACK rc={anon}"
    assert bad not in (None, 0), f"wrong password CONNACK rc={bad}"
    return f"anonymous -> CONNACK rc={anon}, wrong password -> CONNACK rc={bad} (0 would be accepted)"


@check("edge-gw: connects but SUBSCRIBE refused; ingest: SUBSCRIBE granted but PUBLISH not delivered")
def p5_rbac_live():
    with MqttProbe("PP_MQTT_EDGE_USER", "PP_MQTT_EDGE_PASSWORD", "pp2-check-edge") as p:
        assert p.events.get("connack") == 0, f"edge-gw CONNACK rc={p.events.get('connack')}"
        p.client.subscribe(TELEMETRY_FILTER, qos=1)
        p.wait("suback")
        edge_sub = p.events.get("suback") or p.events.get("disconnect")
    assert edge_sub == [128], f"edge-gw SUBSCRIBE result {edge_sub} (128 = refused)"
    topic = "plantpulse/site1/assembly/line1/M999/telemetry"
    with MqttProbe("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD", "pp2-check-listen") as listener:
        assert listener.events.get("connack") == 0, f"ingest CONNACK rc={listener.events.get('connack')}"
        listener.client.subscribe(topic, qos=1)
        listener.wait("suback")
        granted = listener.events.get("suback")
        assert granted in ([0], [1]), f"ingest SUBSCRIBE result {granted}"
        with MqttProbe("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD", "pp2-check-ingpub") as pub:
            pub.client.publish(topic, b"phase5-check: ingest must not be able to publish", qos=1)
            time.sleep(3)
            dropped_how = "disconnected by broker" if "disconnect" in pub.events else "dropped"
        assert not listener.events["messages"], "a message published by ingest was DELIVERED"
    return f"edge-gw SUBACK [128]; ingest SUBACK {granted}; ingest PUBLISH {dropped_how}, not delivered"


@check("Node-RED broker nodes: TLS on, server certificate verified, CA = broker/certs/ca.crt, logins match .env")
def p5_nodered_tls():
    import json
    nr = {k: v for k, v in (ln.split("=", 1) for ln in (ROOT / "config" / "nodered.env").read_text(
        encoding="utf-8").splitlines() if "=" in ln and not ln.startswith("#"))}
    assert nr.get("PP_MQTT_PORT") == "8883", (f"config/nodered.env PP_MQTT_PORT={nr.get('PP_MQTT_PORT')} - set "
                                              "PP_MQTT_PORT=8883 in .env and run python scripts/gen_secrets.py")
    flows = json.loads((ROOT / "nodered" / "userdir" / "flows.json").read_text(encoding="utf-8"))
    by_id = {n["id"]: n for n in flows}
    brokers = [n for n in flows if n.get("type") == "mqtt-broker" and n.get("clientid") in ("pp2-edge-gw", "pp2-ingest")]
    assert len(brokers) == 2, f"found {len(brokers)} v2 broker nodes"
    creds = _nodered_credentials()
    expect = {"pp2-edge-gw": ("PP_MQTT_EDGE_USER", "PP_MQTT_EDGE_PASSWORD"),
              "pp2-ingest": ("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD")}
    for b in brokers:
        who = b["clientid"]
        assert b.get("usetls") is True, f"{who}: 'Use TLS' is not ticked"
        assert b.get("port") in ("${PP_MQTT_PORT}", "8883"), f"{who}: port field is {b.get('port')!r}"
        tls = by_id.get(b.get("tls"), {})
        assert tls.get("verifyservercert") is True, f"{who}: 'Verify server certificate' is not ticked"
        ca = tls.get("ca", "")
        assert ca == "${PP_MQTT_CA}" or Path(ca).resolve() == (CERTS / "ca.crt").resolve(), \
            f"{who}: CA field is {ca!r} (stray space or wrong path?)"
        user_env, pw_env = expect[who]
        c = creds.get(b["id"], {})
        assert c.get("user") == _env(user_env), f"{who}: username is not {_env(user_env)}"
        assert c.get("password") == _env(pw_env), f"{who}: password does not match {pw_env} in .env"
    return "edge identity = edge-gw, ingest identity = ingest; TLS + verify on; passwords match .env"


@check("replay data arrives over the secured broker (telemetry stored since the TLS broker started)")
def p5_replay_tls():
    import datetime as dt
    started = subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", "pp2-hivemq"], capture_output=True,
                             text=True, timeout=30).stdout.strip()
    since = dt.datetime.fromisoformat(started[:26].rstrip("Z") + "+00:00")
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*), max(ingested_at) FROM telemetry WHERE ingested_at >= %s", (since,))
        n, last = cur.fetchone()
        cur.execute("SELECT reason, count(*) FROM rejected_messages WHERE received_at >= %s GROUP BY 1", (since,))
        rej = cur.fetchall()
    conn.close()
    assert n > 0, "no telemetry since the TLS broker started - click 'Start replay v2' in Node-RED"
    extra = (", rejected: " + ", ".join(f"{r}={c}" for r, c in rej)) if rej else ", 0 rejected"
    return f"{n} readings since broker start {since:%H:%M:%S} UTC, last {last:%H:%M:%S}{extra}"


# =========================================================================== Phase 6
GRAFANA = "http://127.0.0.1:3000"
PROMETHEUS = "http://127.0.0.1:9090"
DASHBOARD_UID = "pp2-main"
REQUIRED_PANELS = ["Failure risk per machine", "Vibration per machine", "Alerts", "Rejected MQTT messages by reason",
                   "Did we warn in time? (real failures vs first alert)", "Feature drift (PSI vs validation reference)"]


def _grafana(method: str, path: str, body: dict | None = None):
    """Grafana HTTP API as the admin user (password from .env, never printed)."""
    import base64
    import json
    auth = base64.b64encode(f"admin:{_env('GRAFANA_ADMIN_PASSWORD')}".encode()).decode()
    req = urllib.request.Request(GRAFANA + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Basic {auth}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:  # nosec B310 - fixed local URL
        return json.loads(r.read().decode())


def _dashboard() -> dict:
    return _grafana("GET", f"/api/dashboards/uid/{DASHBOARD_UID}")


def _panel_query(panel: dict, dash: dict) -> dict:
    """Run one panel's SQL through Grafana itself (same macros, datasource and role as the browser)."""
    import datetime as dt
    ms = lambda s: str(int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000))  # noqa: E731
    t = dash["dashboard"]["time"]
    q = dict(panel["targets"][0], datasource={"uid": panel["targets"][0]["datasource"]["uid"]})
    res = _grafana("POST", "/api/ds/query", {"from": ms(t["from"]), "to": ms(t["to"]), "queries": [q]})
    return res["results"][q["refId"]]


def _frame_rows(result: dict) -> list[list]:
    """Rows of the first data frame as lists (Grafana returns columns)."""
    frames = result.get("frames") or []
    if not frames or not frames[0]["data"]["values"]:
        return []
    return [list(r) for r in zip(*frames[0]["data"]["values"])]


@check("Grafana datasources provisioned: TimescaleDB as pp_readonly (health OK) + Prometheus")
def p6_datasources():
    ds = {d["uid"]: d for d in _grafana("GET", "/api/datasources")}
    assert "pp2-tsdb" in ds and "pp2-prom" in ds, f"datasources: {sorted(ds)}"
    assert ds["pp2-tsdb"]["user"] == "pp_readonly", f"TimescaleDB datasource user is {ds['pp2-tsdb']['user']}"
    health = _grafana("GET", "/api/datasources/uid/pp2-tsdb/health")
    assert health.get("status") == "OK", health
    return f"pp2-tsdb ({ds['pp2-tsdb']['type']}, user pp_readonly): {health.get('message')}; pp2-prom provisioned"


@check("dashboard 'PlantPulse v2' in folder PlantPulse, range 2015-10-25..2016-01-01, required panels present")
def p6_dashboard():
    dash = _dashboard()
    assert dash["meta"].get("folderTitle") == "PlantPulse", f"folder: {dash['meta'].get('folderTitle')}"
    t = dash["dashboard"]["time"]
    assert t["from"].startswith("2015-10-25") and t["to"].startswith("2016-01-01"), t
    titles = {p["title"] for p in dash["dashboard"]["panels"]}
    missing = [p for p in REQUIRED_PANELS if p not in titles]
    assert not missing, f"missing panels: {missing}"
    return f"{len(titles)} panels incl. {', '.join(REQUIRED_PANELS[:4])}, 'Did we warn in time?', drift"


@check("every SQL panel runs through Grafana without error; risk/vibration/alerts/warn panels return data")
def p6_panel_queries():
    dash = _dashboard()
    sql_panels = [p for p in dash["dashboard"]["panels"]
                  if p.get("targets") and p["targets"][0]["datasource"]["uid"] == "pp2-tsdb"]
    errors, empty, warn = [], [], None
    for p in sql_panels:
        res = _panel_query(p, dash)
        if res.get("error"):
            errors.append(f"{p['title']}: {res['error'][:120]}")
            continue
        rows = _frame_rows(res)
        if p["title"] in REQUIRED_PANELS[:3] + [REQUIRED_PANELS[4]] and not rows:
            empty.append(p["title"])
        if p["title"] == REQUIRED_PANELS[4]:
            warn = rows
    assert not errors, "; ".join(errors)
    assert not empty, f"no data in: {empty} - run a replay first"
    result_col = [r for r in warn if "WARNED" in r or "MISSED" in r]
    warned = sum("WARNED" in r for r in result_col)
    return f"{len(sql_panels)} SQL panels OK; 'Did we warn in time?': {warned} of {len(result_col)} failures warned"


@check("Prometheus ready and the decision-service target is UP (scraped with the bearer token)")
def p6_prometheus():
    import json
    with urllib.request.urlopen(PROMETHEUS + "/-/ready", timeout=5) as r:  # nosec B310 - fixed local URL
        assert r.status == 200, f"/-/ready HTTP {r.status}"
    with urllib.request.urlopen(PROMETHEUS + "/api/v1/targets", timeout=5) as r:  # nosec B310
        targets = json.loads(r.read().decode())["data"]["activeTargets"]
    api = [t for t in targets if t["labels"].get("job") == "plantpulse-api"]
    assert api, "no plantpulse-api target - start: docker compose --profile monitoring up -d"
    assert api[0]["health"] == "up", f"API target {api[0]['health']}: {api[0].get('lastError')}"
    with urllib.request.urlopen(PROMETHEUS + "/api/v1/query?query=pp_model_info", timeout=5) as r:  # nosec B310
        series = json.loads(r.read().decode())["data"]["result"]
    versions = sorted({s["metric"].get("version") for s in series})
    from plantpulse.model import load_registry
    prod = load_registry(MODELS)["production"]
    assert prod in versions, f"pp_model_info versions {versions}, production is {prod}"
    return f"target {api[0]['scrapeUrl']} up; pp_model_info version {prod}"


@check("drift metrics recorded for every model feature (latest scripts/drift_report.py run)")
def p6_drift():
    prod = _production()
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT max(computed_at) FROM drift_metrics WHERE model_version = %s", (prod.version,))
        last = cur.fetchone()[0]
        assert last is not None, "no drift_metrics rows - run: python scripts/drift_report.py"
        cur.execute("SELECT status, count(*) FROM drift_metrics WHERE model_version = %s AND computed_at = %s "
                    "GROUP BY 1 ORDER BY 1", (prod.version, last))
        by_status = dict(cur.fetchall())
    conn.close()
    n = sum(by_status.values())
    assert n == len(prod.features), f"{n} features in the latest run, model has {len(prod.features)}"
    return f"{n} features at {last:%Y-%m-%d %H:%M} UTC: " + ", ".join(f"{k}={v}" for k, v in by_status.items())


@check("CI workflow has secret check, pytest, bandit and pip-audit; its secret-check step passes locally")
def p6_ci():
    import shutil
    import yaml
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert wf.get("permissions") == {"contents": "read"}, "workflow permissions must be contents: read"
    steps = wf["jobs"]["checks"]["steps"]
    runs = {s.get("name", ""): s.get("run", "") for s in steps}
    for needed in ("pytest", "bandit", "pip_audit"):
        assert any(needed in r for r in runs.values()), f"no CI step runs {needed}"
    secret_step = next(r for n, r in runs.items() if n.startswith("Secret check"))
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    bash = str(git_bash) if git_bash.exists() else shutil.which("bash")
    assert bash, "bash not found (Git for Windows provides it)"
    out = subprocess.run([bash, "-c", secret_step], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, (out.stdout + out.stderr).strip()[-300:]
    return f"{len(steps)} steps; secret check (the CI step itself, run locally): {out.stdout.strip()}"


@check("secured broker still in place (1883 closed, 8883 open) after starting the monitoring profile")
def p6_broker_still_secure():
    assert not _port_open(1883), ("port 1883 is open again - start with BOTH files: docker compose -f "
                                  "docker-compose.yml -f docker-compose.secure.yml --profile monitoring up -d")
    assert _port_open(8883), "8883 not listening"
    return "1883 closed, 8883 TLS open"


# =========================================================================== Phase 7
RESULTS_DIR = ROOT / "experiments" / "results"
RESULT_FILES = ["attack_spoof_baseline.csv", "attack_spoof_secured.csv", "attack_spoof_stolen_key.csv",
                "poisoning.csv", "poisoning.png", "evasion.csv", "evasion.png", "resilience.csv"]
NUMBER_RE = r"(?<![\w.\-/])-?\d+(?:\.\d+)?(?![\w.%/-]*[A-Za-z])"


def _numbers(text: str) -> set[str]:
    """Numeric tokens in text, normalised (0.50 == 0.5, 13 == 13.0). Tokens glued to letters (A12, M013,
    comp1, v2) are names, not numbers, and are skipped by the regex."""
    import re
    out = set()
    for tok in re.findall(NUMBER_RE, text):
        try:
            out.add(repr(float(tok)))
        except ValueError:
            pass
    return out


@check("every experiment produced its CSV / PNG in experiments/results")
def p7_files():
    import csv
    missing = [f for f in RESULT_FILES if not (RESULTS_DIR / f).exists()]
    assert not missing, f"missing: {missing}"
    sizes = {f: sum(1 for _ in csv.DictReader((RESULTS_DIR / f).open(encoding="utf-8")))
             for f in RESULT_FILES if f.endswith(".csv")}
    assert all(sizes.values()), f"empty CSV: {[f for f, n in sizes.items() if not n]}"
    return ", ".join(f"{f} ({n} rows)" for f, n in sizes.items()) + "; 2 PNG"


@check("docs/results_security.md: every number appears in experiments/results/*.csv (no invented numbers)")
def p7_traceable():
    import re
    doc = (ROOT / "docs" / "results_security.md").read_text(encoding="utf-8")
    body = re.sub(r"`[^`]*`", "", doc)                                        # code spans = names / commands
    body = "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("#"))   # headings
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    csv_numbers = set()
    for f in RESULTS_DIR.glob("*.csv"):
        csv_numbers |= _numbers(f.read_text(encoding="utf-8"))
    doc_numbers = _numbers(body)
    untraced = sorted(doc_numbers - csv_numbers, key=float)
    assert not untraced, f"numbers not found in any results CSV: {untraced[:15]}"
    return f"{len(doc_numbers)} distinct numbers, all found in experiments/results/*.csv"


@check("resilience tests R1-R6 all have an observed result (none pending)")
def p7_resilience():
    import csv
    rows = list(csv.DictReader((RESULTS_DIR / "resilience.csv").open(encoding="utf-8")))
    pending = [r["id"] for r in rows if r["result"].strip().lower() in ("", "pending")]
    assert not pending, f"still pending (do them by hand, see experiments/RESILIENCE_TESTS.md): {pending}"
    return ", ".join(f"{r['id']} {r['result']}" for r in rows)


# =========================================================================== Phase 8
API_CONTAINER = "pp2-api"
API_IMAGE = "plantpulse-v2-api:phase8"
API_ENV_ALLOWED = {"PP_MODEL_SIGNING_KEY", "PP_API_KEY", "PP_ADMIN_KEY", "PP_METRICS_TOKEN", "PP_FEEDBACK_KEY",
                   "PP_API_PASSWORD", "PP_API_URL", "PP_DB_HOST", "PP_DB_PORT", "POSTGRES_DB"}
IMAGE_ENV = {"PATH", "LANG", "GPG_KEY", "PYTHON_VERSION", "PYTHON_SHA256", "PYTHONDONTWRITEBYTECODE",
             "PYTHONUNBUFFERED", "PIP_NO_CACHE_DIR", "MPLCONFIGDIR", "HOSTNAME", "HOME"}


def _inspect(name: str) -> dict:
    import json
    out = subprocess.run(["docker", "inspect", name], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, (f"{name} not found - start: docker compose -f docker-compose.yml -f "
                                 "docker-compose.secure.yml --profile container up -d --build")
    return json.loads(out.stdout)[0]


@check("API runs in the container: healthy, uid 10001, read-only filesystem, no capabilities, 127.0.0.1 only")
def p8_container():
    c = _inspect(API_CONTAINER)
    st, hc = c["State"], c["HostConfig"]
    assert st["Running"], f"container state: {st['Status']}"
    assert st.get("Health", {}).get("Status") == "healthy", f"health: {st.get('Health', {}).get('Status')}"
    assert c["Config"]["User"] == "10001", f"user: {c['Config']['User']!r}"
    assert hc["ReadonlyRootfs"] is True, "root filesystem is writable"
    assert hc["CapDrop"] == ["ALL"], f"cap_drop: {hc['CapDrop']}"
    assert any("no-new-privileges" in o for o in hc.get("SecurityOpt") or []), "no-new-privileges missing"
    binds = [b["HostIp"] for b in hc["PortBindings"].get("8000/tcp", [])]
    assert binds == ["127.0.0.1"], f"port 8000 bound to {binds}"
    mounts = {m["Destination"]: m["RW"] for m in c["Mounts"]}
    assert mounts.get("/app/models") is False, f"models mount: {mounts}"
    return "healthy; user 10001; read-only rootfs; cap_drop ALL; no-new-privileges; 127.0.0.1:8000; models mounted ro"


@check("inside the container: cannot write files, runs as uid 10001")
def p8_enforced():
    code = ("import os\ntry:\n    open('/app/x', 'w')\n    print('WRITABLE')\nexcept OSError as e:\n"
            "    print('refused:', e.strerror)\nprint('uid', os.getuid())")
    out = subprocess.run(["docker", "exec", API_CONTAINER, "python", "-c", code], capture_output=True, text=True,
                         timeout=60).stdout.strip().splitlines()
    assert out and out[0].startswith("refused"), f"write test: {out}"
    assert out[-1] == "uid 10001", f"process uid: {out[-1]}"
    return f"write to /app {out[0]}; {out[-1]}"


@check("container gets ONLY the 10 variables the API needs (no superuser password, no HMAC master)")
def p8_env_minimal():
    names = {e.split("=", 1)[0] for e in _inspect(API_CONTAINER)["Config"]["Env"]}
    extra = sorted(names - API_ENV_ALLOWED - IMAGE_ENV)
    missing = sorted(API_ENV_ALLOWED - names)
    assert not extra, f"unexpected variables in the container: {extra}"
    assert not missing, f"missing variables: {missing}"
    for forbidden in ("POSTGRES_PASSWORD", "PP_HMAC_MASTER", "PP_INGEST_PASSWORD", "PP_READONLY_PASSWORD",
                      "NODE_RED_CREDENTIAL_SECRET", "PP_MQTT_EDGE_PASSWORD", "PP_BROKER_KEYSTORE_PASSWORD"):
        assert forbidden not in names, f"{forbidden} reached the container"
    return f"{len(API_ENV_ALLOWED)} API variables (names only checked, values not printed), nothing else from .env"


@check("image contains no secrets and no model files (.dockerignore)")
def p8_image_clean():
    code = ("import os\nbad = []\nfor root, dirs, files in os.walk('/app'):\n    for f in files:\n"
            "        p = os.path.join(root, f)\n"
            "        if f in ('.env', 'nodered.env', 'metrics_token') or f.endswith(('.key', '.p12', '.pem')) "
            "or '/models' in p:\n            bad.append(p)\nprint(len(bad), bad[:5])")
    out = subprocess.run(["docker", "run", "--rm", "--entrypoint", "python", API_IMAGE, "-c", code],
                         capture_output=True, text=True, timeout=120).stdout.strip()
    assert out.startswith("0 "), f"found in the image: {out}"
    return "0 secret / model files under /app in the image"


@check("decision service answering on 127.0.0.1:8000 is the container (model verified at its startup)")
def p8_serving():
    import datetime as dt
    import json
    c = _inspect(API_CONTAINER)
    started = dt.datetime.fromisoformat(c["State"]["StartedAt"][:26].rstrip("Z") + "+00:00")
    with urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=5) as r:  # nosec B310 - fixed local URL
        ready = json.loads(r.read().decode())
    from plantpulse.model import load_registry
    assert ready["model_version"] == load_registry(MODELS)["production"], ready
    assert ready["db"] is True, f"API in the container cannot reach the database: {ready}"
    logs = subprocess.run(["docker", "logs", API_CONTAINER], capture_output=True, text=True, timeout=30)
    text = logs.stdout + logs.stderr
    assert "Application startup complete" in text, "no uvicorn startup line in the container log"
    with connect("admin") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM audit_log WHERE action = 'startup' AND at >= %s", (started,))
        n = cur.fetchone()[0]
    conn.close()
    assert n >= 1, "no startup audit entry since the container started"
    return f"model {ready['model_version']}, db connected, startup audited at container start {started:%H:%M:%S} UTC"


PHASES = {
    1: [p1_env, p1_nodered_env, p1_gitignore, p1_ports_local, p1_tables, p1_hypertables,
        p1_roles_login, p1_public, p1_ingest_no_alerts, p1_ingest_insert, p1_api_no_failures,
        p1_api_no_delete, p1_readonly_no_insert, p1_reference_counts, p1_grafana, p1_mqtt],
    2: [p2_production, p2_three_runs, p2_all_verify, p2_no_pickle, p2_tamper, p2_metadata,
        p2_maintenance_metrics, p2_replay],
    3: [p3_ready, p3_401, p3_422, p3_200, p3_admin, p3_metrics, p3_feedback, p3_audit],
    4: [p4_flow_file, p4_sql_preflight, p4_v1_untouched, p4_editor_auth, p4_local_only, p4_email_node, p4_telemetry,
        p4_predictions, p4_resume, p4_info],
    5: [p5_certs, p5_rbac_file, p5_ports, p5_tls, p5_auth, p5_rbac_live, p5_nodered_tls, p5_replay_tls],
    6: [p6_datasources, p6_dashboard, p6_panel_queries, p6_prometheus, p6_drift, p6_ci, p6_broker_still_secure],
    7: [p7_files, p7_traceable, p7_resilience],
    8: [p8_container, p8_enforced, p8_env_minimal, p8_image_clean, p8_serving],
}


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit() or int(sys.argv[1]) not in PHASES:
        sys.exit(f"Usage: python scripts/check_phase.py N   (available: {sorted(PHASES)})")
    phase = int(sys.argv[1])
    print(f"PlantPulse v2 - Phase {phase} checks\n")
    for fn in PHASES[phase]:
        try:
            fn()
        except Exception as exc:  # an info block failing must not hide the check results
            info(fn.__name__, f"could not collect: {type(exc).__name__}: {exc}")
    for ok, name, detail in RESULTS:
        tag = "INFO" if ok is None else ("PASS" if ok else "FAIL")
        print(f"[{tag}] {name}" + (f"\n       {detail}" if detail else ""))
    checks = [ok for ok, _, _ in RESULTS if ok is not None]
    failed = sum(not ok for ok in checks)
    print(f"\n{len(checks) - failed}/{len(checks)} PASS" + (f", {failed} FAIL" if failed else " - phase complete"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
