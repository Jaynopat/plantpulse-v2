"""Automated "done when" checks for each PlantPulse v2 phase. Phase 1 (later phases add checks).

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


PHASES = {
    1: [p1_env, p1_nodered_env, p1_gitignore, p1_ports_local, p1_tables, p1_hypertables,
        p1_roles_login, p1_public, p1_ingest_no_alerts, p1_ingest_insert, p1_api_no_failures,
        p1_api_no_delete, p1_readonly_no_insert, p1_reference_counts, p1_grafana, p1_mqtt],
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
