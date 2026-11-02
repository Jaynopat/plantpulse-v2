"""Automated "done when" checks for each PlantPulse v2 phase. Phases 1-2 (later phases add checks).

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
    for k in ["POSTGRES_PASSWORD", "PP_API_PASSWORD", "PP_MODEL_SIGNING_KEY", "PP_FEEDBACK_KEY"]:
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
            cur.execute(f"SELECT count(*) FROM {t}")  # table names are constants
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


@check("HiveMQ accepts an MQTT connection on 127.0.0.1:1883")
def p1_mqtt():
    import paho.mqtt.client as mqtt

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


PHASES = {
    1: [p1_env, p1_nodered_env, p1_gitignore, p1_ports_local, p1_tables, p1_hypertables,
        p1_roles_login, p1_public, p1_ingest_no_alerts, p1_ingest_insert, p1_api_no_failures,
        p1_api_no_delete, p1_readonly_no_insert, p1_reference_counts, p1_grafana, p1_mqtt],
    2: [p2_production, p2_three_runs, p2_all_verify, p2_no_pickle, p2_tamper, p2_metadata,
        p2_maintenance_metrics, p2_replay],
}


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit() or int(sys.argv[1]) not in PHASES:
        sys.exit(f"Usage: python scripts/check_phase.py N   (available: {sorted(PHASES)})")
    phase = int(sys.argv[1])
    print(f"PlantPulse v2 - Phase {phase} checks\n")
    for fn in PHASES[phase]:
        fn()
    for ok, name, detail in RESULTS:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"\n       {detail}" if detail else ""))
    failed = sum(not ok for ok, _, _ in RESULTS)
    print(f"\n{len(RESULTS) - failed}/{len(RESULTS)} PASS" + (f", {failed} FAIL" if failed else " - phase complete"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
