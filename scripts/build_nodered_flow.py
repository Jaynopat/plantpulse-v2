"""Generate the importable Node-RED flow nodered/plantpulse_v2_flows.json. Phase 4 (TLS: Phase 5).

Run from the repo root:   python scripts/build_nodered_flow.py

The JavaScript of every function node lives in nodered/functions/NN_name.js (readable,
reviewable, tested by tests/js_harness.js). This script puts that code into the flow JSON
together with the wiring, so the flow you import is exactly the code that was tested.
The flow contains NO secrets: brokers use ${PP_MQTT_HOST}/${PP_MQTT_PORT} over TLS (Phase 5: CA file
${PP_MQTT_CA}, server certificate verified; the MQTT usernames/passwords are typed into the two broker
nodes and stored encrypted, never in this file), database configs use
field type "env" (the value is the NAME of an environment variable), function nodes use env.get().

Sections on tab "PlantPulse v2" (CLAUDE.md section 2):
  A. EDGE      Start -> /admin/reset -> read replay CSV -> 5 msg/s -> build + sign -> MQTT (edge identity)
  B. INGEST    MQTT (ingest identity) -> verify + replay guard -> /score -> assemble ->
               store / notify / fallback;  rejected -> rejected_messages
  D. HEALTH    every 30 s GET /ready -> node status shows the model version
  E. FEEDS     every 5 s read-only queries for the Dashboard 2.0 table / gauge
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FUNCS = ROOT / "nodered" / "functions"
OUT = ROOT / "nodered" / "plantpulse_v2_flows.json"
TAB = "pp2_tab"

STORE_SQL = """WITH t AS (
  INSERT INTO telemetry (event_time, machine_id, volt, rotate, pressure, vibration, msg_id, data_quality, quality_flags)
  VALUES ($1::timestamptz, $2::int, $3::float8, $4::float8, $5::float8, $6::float8, $7::text, $8::text, NULLIF($9::text, ''))
)
INSERT INTO predictions (event_time, machine_id, failure_risk, predicted_component, risk_comp1, risk_comp2,
                         risk_comp3, risk_comp4, severity, vibration_z, is_anomaly, data_quality, model_version,
                         top_drivers, features, msg_id)
SELECT $1::timestamptz, $2::int, $11::float8, $12::text, $13::float8, $14::float8, $15::float8, $16::float8,
       $17::text, $18::float8, $19::boolean, $8::text, $20::text, $21::jsonb, $22::jsonb, $7::text
WHERE $10::boolean;"""

REJECT_SQL = ("INSERT INTO rejected_messages (topic, asset_id, msg_id, reason, detail)\n"
              "VALUES ($1::text, $2::text, $3::text, $4::text, $5::text);")

FEED_LATEST_SQL = """SELECT DISTINCT ON (machine_id)
       machine_id, event_time, failure_risk AS risk, predicted_component AS component,
       severity, data_quality, round(vibration_z::numeric, 2) AS z, model_version
FROM predictions
ORDER BY machine_id, event_time DESC;"""

FEED_GAUGE_SQL = """SELECT COALESCE(max(failure_risk), 0) AS risk
FROM (SELECT DISTINCT ON (machine_id) failure_risk FROM predictions ORDER BY machine_id, event_time DESC) latest;"""

FEED_ALERTS_SQL = """SELECT machine_id, component, severity, status, round(peak_risk::numeric, 3) AS peak_risk,
       opened_at, last_event
FROM alerts WHERE status IN ('open', 'confirmed') ORDER BY opened_at DESC;"""


def js(name: str) -> str:
    return (FUNCS / name).read_text(encoding="utf-8")


def function(id_, name, file, x, y, wires, outputs=1, crypto=False, disabled=False):
    n = {"id": id_, "type": "function", "z": TAB, "name": name, "func": js(file), "outputs": outputs,
         "timeout": 0, "noerr": 0, "initialize": "", "finalize": "",
         "libs": [{"var": "crypto", "module": "crypto"}] if crypto else [], "x": x, "y": y, "wires": wires}
    if disabled:
        n["d"] = True
    return n


def http(id_, name, method, x, y, wires, disabled=False):
    n = {"id": id_, "type": "http request", "z": TAB, "name": name, "method": method, "ret": "obj",
         "paytoqs": "ignore", "url": "", "tls": "", "persist": False, "proxy": "", "insecureHTTPParser": False,
         "authType": "", "senderr": False, "headers": [], "x": x, "y": y, "wires": wires}
    if disabled:
        n["d"] = True
    return n


def postgres(id_, name, config, query, x, y, wires):
    return {"id": id_, "type": "postgresql", "z": TAB, "name": name, "query": query, "postgreSQLConfig": config,
            "split": False, "rowsPerMsg": 1, "outputs": 1, "x": x, "y": y, "wires": wires}


def debug(id_, name, prop, x, y, active=True):
    return {"id": id_, "type": "debug", "z": TAB, "name": name, "active": active, "tosidebar": True,
            "console": False, "tostatus": False, "complete": prop, "targetType": "msg", "x": x, "y": y,
            "wires": []}


def inject(id_, name, x, y, wires, repeat="", once=False):
    return {"id": id_, "type": "inject", "z": TAB, "name": name, "props": [{"p": "payload"}], "repeat": repeat,
            "crontab": "", "once": once, "onceDelay": "2", "topic": "", "payload": "", "payloadType": "date",
            "x": x, "y": y, "wires": wires}


def comment(id_, text, x, y, info=""):
    return {"id": id_, "type": "comment", "z": TAB, "name": text, "info": info, "x": x, "y": y, "wires": []}


def broker(id_, name, clientid):
    """Phase 5: TLS on (port ${PP_MQTT_PORT} = 8883), using the shared TLS config node below."""
    return {"id": id_, "type": "mqtt-broker", "name": name, "broker": "${PP_MQTT_HOST}", "port": "${PP_MQTT_PORT}",
            "clientid": clientid, "autoConnect": True, "usetls": True, "tls": "pp2_tls", "protocolVersion": "4",
            "keepalive": "60",
            "cleansession": False, "autoUnsubscribe": True, "birthTopic": "", "birthQos": "0", "birthPayload": "",
            "birthMsg": {}, "closeTopic": "", "closePayload": "", "closeMsg": {}, "willTopic": "", "willQos": "0",
            "willPayload": "", "willMsg": {}, "userProps": "", "sessionExpiry": ""}


def tls_config():
    """Trust ONLY the PlantPulse private CA (broker/certs/ca.crt) and verify the broker certificate."""
    return {"id": "pp2_tls", "type": "tls-config", "name": "PlantPulse private CA", "cert": "", "key": "",
            "ca": "${PP_MQTT_CA}", "certname": "", "keyname": "", "caname": "", "servername": "",
            "verifyservercert": True, "alpnprotocol": ""}


def pg_config(id_, name, user_env, password_env, app_name):
    """Every connection setting is field type 'env': the flow stores only variable NAMES."""
    return {"id": id_, "type": "postgreSQLConfig", "name": name,
            "host": "PP_DB_HOST", "hostFieldType": "env", "port": "PP_DB_PORT", "portFieldType": "env",
            "database": "PP_DB_NAME", "databaseFieldType": "env", "ssl": "false", "sslFieldType": "bool",
            "applicationName": app_name, "applicationNameType": "str", "max": 10, "maxFieldType": "num",
            "idle": 1000, "idleFieldType": "num", "connectionTimeout": 10000, "connectionTimeoutFieldType": "num",
            "user": user_env, "userFieldType": "env", "password": password_env, "passwordFieldType": "env"}


def build_flow() -> list[dict]:
    tab = {"id": TAB, "type": "tab", "label": "PlantPulse v2", "disabled": False,
           "info": "Generated by scripts/build_nodered_flow.py from nodered/functions/*.js - do not edit the "
                   "function code here; edit the .js files and regenerate."}
    nodes = [
        tab,
        # ---------------------------------------------------------------- config nodes (no secrets)
        broker("pp2_broker_edge", "HiveMQ v2 - edge identity", "pp2-edge-gw"),
        broker("pp2_broker_ingest", "HiveMQ v2 - ingest identity", "pp2-ingest"),
        tls_config(),
        pg_config("pp2_pg_ingest", "pp_ingest (v2 writer)", "PP_INGEST_USER", "PP_INGEST_PASSWORD", "pp2-ingest"),
        pg_config("pp2_pg_readonly", "pp_readonly (v2 dashboards)", "PP_READONLY_USER", "PP_READONLY_PASSWORD",
                  "pp2-dashboard"),

        # ---------------------------------------------------------------- A. EDGE
        comment("pp2_c_a", "A. EDGE (simulated gateway): reset -> replay CSV -> 5 msg/s -> HMAC sign -> MQTT", 330, 40),
        inject("pp2_inj_start", "Start replay v2", 130, 100, [["pp2_fn_reset"]]),
        function("pp2_fn_reset", "Prepare reset", "01_prepare_reset.js", 320, 100,
                 [["pp2_delay"], ["pp2_http_reset"]], outputs=2),   # out1 empties the 5 msg/s queue
        http("pp2_http_reset", "POST /admin/reset", "POST", 510, 100, [["pp2_fn_after_reset"]]),
        function("pp2_fn_after_reset", "After reset: open replay file", "02_after_reset.js", 740, 100,
                 [["pp2_file"]]),
        {"id": "pp2_file", "type": "file in", "z": TAB, "name": "Read replay CSV (one msg per line)",
         "filename": "filename", "filenameType": "msg", "format": "lines", "chunk": False, "sendError": False,
         "encoding": "none", "allProps": False, "x": 200, "y": 160, "wires": [["pp2_delay"]]},
        {"id": "pp2_delay", "type": "delay", "z": TAB, "name": "5 msg/s", "pauseType": "rate", "timeout": "5",
         "timeoutUnits": "seconds", "rate": "5", "nbRateUnits": "1", "rateUnits": "second", "randomFirst": "1",
         "randomLast": "5", "randomUnits": "seconds", "drop": False, "allowrate": False, "outputs": 1,
         "x": 420, "y": 160, "wires": [["pp2_fn_edge"]]},
        function("pp2_fn_edge", "Edge: build + sign", "03_edge_build_sign.js", 590, 160, [["pp2_mqtt_out"]],
                 crypto=True),
        {"id": "pp2_mqtt_out", "type": "mqtt out", "z": TAB, "name": "MQTT publish (edge-gw)", "topic": "",
         "qos": "1", "retain": "false", "respTopic": "", "contentType": "", "userProps": "", "correl": "",
         "expiry": "", "broker": "pp2_broker_edge", "x": 810, "y": 160, "wires": []},

        # ---------------------------------------------------------------- B. INGEST
        comment("pp2_c_b", "B. INGEST: verify signature + replay guard -> /score -> store / notify / fallback",
                340, 240),
        {"id": "pp2_mqtt_in", "type": "mqtt in", "z": TAB, "name": "MQTT subscribe (ingest)",
         "topic": "plantpulse/+/+/+/+/telemetry", "qos": "1", "datatype": "utf8", "broker": "pp2_broker_ingest",
         "nl": False, "rap": True, "rh": 0, "inputs": 0, "x": 160, "y": 300, "wires": [["pp2_fn_ingest"]]},
        function("pp2_fn_ingest", "Ingest: verify + replay guard", "04_ingest_verify.js", 410, 300,
                 [["pp2_fn_prep_score"], ["pp2_fn_reject"]], outputs=2, crypto=True),
        function("pp2_fn_prep_score", "Prepare /score", "05_prepare_score.js", 650, 280, [["pp2_http_score"]]),
        http("pp2_http_score", "POST /score", "POST", 830, 280, [["pp2_fn_assemble"]]),
        function("pp2_fn_assemble", "Assemble record v2", "06_assemble_record.js", 1030, 280,
                 [["pp2_pg_store", "pp2_dbg_scored"], ["pp2_fn_notify"], ["pp2_fn_fallback"]], outputs=3),
        postgres("pp2_pg_store", "Store telemetry + prediction (pp_ingest)", "pp2_pg_ingest", STORE_SQL,
                 1340, 240, [[]]),
        debug("pp2_dbg_scored", "scored records (msg.ui)", "ui", 1310, 200),
        function("pp2_fn_notify", "Build notification", "07_build_notification.js", 1290, 300,
                 [["pp2_email", "pp2_dbg_notify", "pp2_fn_pa"]]),
        {"id": "pp2_email", "type": "e-mail", "z": TAB, "server": "${PP_SMTP_HOST}", "port": "${PP_SMTP_PORT}",
         "authtype": "BASIC", "saslformat": True, "token": "oauth2Response.access_token", "secure": True,
         "tls": True, "name": "", "dname": "Email alert v2", "x": 1510, "y": 300, "wires": []},
        debug("pp2_dbg_notify", "notifications", "payload", 1520, 340),
        function("pp2_fn_pa", "Prepare Power Automate (optional)", "13_prepare_power_automate.js", 1560, 380,
                 [["pp2_http_pa"]], disabled=True),
        http("pp2_http_pa", "POST Power Automate", "POST", 1800, 380, [[]], disabled=True),
        function("pp2_fn_fallback", "Fallback: rules only", "08_fallback_rules.js", 1290, 440,
                 [["pp2_pg_store"], ["pp2_email", "pp2_dbg_fallback"]], outputs=2),
        debug("pp2_dbg_fallback", "DEGRADED notices", "payload", 1530, 460),
        function("pp2_fn_reject", "Format rejection", "09_format_rejection.js", 650, 360,
                 [["pp2_pg_reject", "pp2_dbg_reject"]]),
        postgres("pp2_pg_reject", "Store rejected_messages (pp_ingest)", "pp2_pg_ingest", REJECT_SQL, 900, 360, [[]]),
        debug("pp2_dbg_reject", "rejected messages", "reject", 870, 400),

        # ---------------------------------------------------------------- D. HEALTH
        comment("pp2_c_d", "D. HEALTH: every 30 s GET /ready", 160, 520),
        inject("pp2_inj_health", "every 30 s", 130, 580, [["pp2_fn_prep_ready"]], repeat="30", once=True),
        function("pp2_fn_prep_ready", "Prepare /ready", "10_prepare_ready.js", 310, 580, [["pp2_http_ready"]]),
        http("pp2_http_ready", "GET /ready", "GET", 480, 580, [["pp2_fn_health"]]),
        function("pp2_fn_health", "Decision service status", "11_health_status.js", 680, 580, [], outputs=0),

        # ---------------------------------------------------------------- E. DASHBOARD FEEDS
        comment("pp2_c_e", "E. DASHBOARD FEEDS (read-only, pp_readonly): wire your table / gauge here", 290, 660),
        inject("pp2_inj_feeds", "every 5 s", 120, 720,
               [["pp2_pg_feed_latest", "pp2_pg_feed_gauge", "pp2_pg_feed_alerts"]], repeat="5", once=True),
        postgres("pp2_pg_feed_latest", "Feed: latest per machine (table)", "pp2_pg_readonly", FEED_LATEST_SQL,
                 380, 700, [[]]),
        postgres("pp2_pg_feed_gauge", "Feed: fleet max risk (gauge)", "pp2_pg_readonly", FEED_GAUGE_SQL,
                 370, 760, [["pp2_fn_gauge"]]),
        function("pp2_fn_gauge", "to gauge", "12_feed_to_gauge.js", 590, 760, [[]]),
        postgres("pp2_pg_feed_alerts", "Feed: open alerts (table)", "pp2_pg_readonly", FEED_ALERTS_SQL,
                 360, 820, [[]]),
    ]
    _check_wiring(nodes)
    return nodes


def _check_wiring(nodes: list[dict]) -> None:
    """Fail loudly if a wire points to a node that does not exist."""
    ids = {n["id"] for n in nodes}
    for n in nodes:
        for port in n.get("wires", []):
            for target in port:
                if target not in ids:
                    raise ValueError(f"{n['id']} is wired to missing node {target}")
        refs = {"mqtt in": "broker", "mqtt out": "broker", "postgresql": "postgreSQLConfig", "mqtt-broker": "tls"}
        ref = refs.get(n["type"])
        if ref and n[ref] not in ids:
            raise ValueError(f"{n['id']} uses missing config node {n[ref]}")


def render() -> str:
    return json.dumps(build_flow(), indent=2) + "\n"


def main() -> None:
    text = render()
    OUT.write_text(text, encoding="utf-8", newline="\n")
    nodes = json.loads(text)
    funcs = [n for n in nodes if n["type"] == "function"]
    print(f"Wrote {OUT.relative_to(ROOT).as_posix()}: {len(nodes)} nodes ({len(funcs)} function nodes from "
          f"{FUNCS.relative_to(ROOT).as_posix()}/*.js)")


if __name__ == "__main__":
    main()
