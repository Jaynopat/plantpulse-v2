"""Spoofing / injection attacks against PlantPulse v2. Phase 5 (tiers + baseline added in Phase 7).

Run from the repo root. Passwords and keys are read from .env (never typed on the command line,
where they would end up in the shell history and the process list).

  python -m experiments.attack_spoof --baseline
      "Before Phase 5": starts a TEMPORARY plain HiveMQ (no TLS, no logins, default allow-all
      extension - exactly the Phases 1-4 broker) on 127.0.0.1:18830, runs the broker-level attacks,
      removes it. The live system is not touched.          -> experiments/results/attack_spoof_baseline.csv
  python -m experiments.attack_spoof
      The secured system (Phase 5) against a network-only attacker and an attacker with stolen MQTT
      logins (but no HMAC key). Best DURING a replay: A9-A11 re-use a captured real message.
                                                            -> experiments/results/attack_spoof_secured.csv
  python -m experiments.attack_spoof --stolen-device-key
      Worst case: edge-gw login AND the HMAC master key (a compromised gateway). Needs a replay running.
                                                            -> experiments/results/attack_spoof_stolen_key.csv

Every attack on the secured system is aimed so that a working defence REJECTS it, so live data is not
changed (ingest only updates its replay-guard state for ACCEPTED messages). Attacks that reach the
ingest flow are confirmed by reading the reason code back from rejected_messages (as pp_readonly).
Honest limit (row L1): with the HMAC key, the NEXT sequence number and fresh values ARE accepted -
signing cannot detect a fully compromised gateway; the data-quality gate and the monotone model
(experiments/evasion.py) are the next layers.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from plantpulse.config import db_params, get_secret  # noqa: E402
from plantpulse.security import make_envelope  # noqa: E402
from scripts.check_phase import CERTS, TELEMETRY_FILTER, MqttProbe  # noqa: E402

RESULTS_DIR = ROOT / "experiments" / "results"
TOPIC = "plantpulse/site1/assembly/line1/{}/telemetry"
PROBE_TOPIC = TOPIC.format("M999")
BASELINE_PORT = 18830
BASELINE_NAME = "pp2-baseline-hivemq"
RESULTS: list[dict] = []


def record(aid, attack, attacker_has, expected, observed, blocked, layer):
    RESULTS.append({"id": aid, "attack": attack, "attacker_has": attacker_has, "expected": expected,
                    "observed": observed, "blocked": blocked, "defence_layer": layer})
    tag = {"yes": "BLOCKED", "NO": "NOT BLOCKED"}.get(blocked, blocked.upper())
    print(f"[{tag}] {aid} {attack}: {observed}")


def save(name: str) -> Path:
    out = RESULTS_DIR / name
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(RESULTS[0]))
        w.writeheader()
        w.writerows(RESULTS)
    return out


# ------------------------------------------------------------------------------- ingest helpers
def last_reject_id() -> int:
    with psycopg2.connect(**db_params("pp_readonly", "PP_READONLY_PASSWORD")) as c, c.cursor() as cur:
        cur.execute("SELECT COALESCE(max(id), 0) FROM rejected_messages")
        return cur.fetchone()[0]


def rejects_after(after_id: int) -> list[tuple]:
    time.sleep(2.0)                                   # let Node-RED verify + store the rejection
    with psycopg2.connect(**db_params("pp_readonly", "PP_READONLY_PASSWORD")) as c, c.cursor() as cur:
        cur.execute("SELECT id, reason, asset_id, detail FROM rejected_messages WHERE id > %s ORDER BY id", (after_id,))
        return cur.fetchall()


def send_as_edge(topic: str, payload: str | bytes) -> None:
    """Publish with the STOLEN edge-gw login (own client id, so the real gateway is not kicked off)."""
    with MqttProbe("PP_MQTT_EDGE_USER", "PP_MQTT_EDGE_PASSWORD", "pp2-attacker") as p:
        assert p.events.get("connack") == 0, "edge-gw login failed - is the secured broker running?"
        p.client.publish(topic, payload, qos=1)
        time.sleep(1.0)


def ingest_attack(aid, attack, attacker_has, topic, payload, expected_reason, layer="ingest verify"):
    before = last_reject_id()
    send_as_edge(topic, payload)
    reasons = [r[1] for r in rejects_after(before)]
    observed = ("rejected " + ", ".join(reasons)) if reasons else "NOT in rejected_messages (accepted or lost?)"
    record(aid, attack, attacker_has, f"rejected {expected_reason}", observed,
           "yes" if expected_reason in reasons else "NO", layer)


def capture_real_message(timeout: float = 20.0):
    """Sniff ONE real telemetry message with the stolen ingest login (needs a replay running)."""
    with MqttProbe("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD", "pp2-attacker-sniff") as p:
        p.client.subscribe(TELEMETRY_FILTER, qos=0)
        deadline = time.time() + timeout
        while not p.events["messages"] and time.time() < deadline:
            time.sleep(0.1)
        return p.events["messages"][0] if p.events["messages"] else None


def fake_body(msg_id: str, sent_at: dt.datetime | None = None) -> dict:
    return {"schema": "plantpulse.telemetry.v2", "asset_id": "M013", "machine_id": 13, "seq": 999999,
            "msg_id": msg_id, "event_time": "2015-12-01T06:00:00",
            "sent_at": (sent_at or dt.datetime.now(dt.timezone.utc)).isoformat(),
            "values": {"volt": 170.0, "rotate": 450.0, "pressure": 100.0, "vibration": 40.0},
            "meta": {"model": "model3", "age": 14}}


# ------------------------------------------------------------------------------- broker-level attacks
def broker_attacks(port: int, tls: bool, edge: dict, ingest: dict, layer_auth: str, layer_rbac: str) -> None:
    """A1, A2, A4, A5, A6 - the same attacks for the baseline (plain) and the secured broker.
    edge / ingest = MqttProbe keyword arguments for the two stolen identities."""
    def probe(client_id, **kw):
        return MqttProbe(kw.pop("user_env", None), kw.pop("password_env", None), client_id, port=port, tls=tls, **kw)

    with probe("pp2-attacker-anon") as p:
        rc = p.events.get("connack")
    record("A1", "anonymous connect", "network only", "CONNACK refused", f"CONNACK rc={rc}",
           "yes" if rc not in (None, 0) else "NO", layer_auth)
    with probe("pp2-attacker-guess", user="edge-gw", password="password123") as p:
        rc = p.events.get("connack")
    record("A2", "guessed password for edge-gw", "network only", "CONNACK refused", f"CONNACK rc={rc}",
           "yes" if rc not in (None, 0) else "NO", layer_auth)
    with probe("pp2-attacker-eaves", **edge) as p:
        p.client.subscribe(TELEMETRY_FILTER, qos=1)
        p.wait("suback")
        sub = p.events.get("suback")
    record("A4", "eavesdrop with the edge-gw login (SUBSCRIBE)", "stolen edge-gw login", "SUBACK 128 (refused)",
           f"SUBACK {sub}", "yes" if sub == [128] else "NO", layer_rbac)
    with probe("pp2-attacker-listen", **ingest) as listener:
        listener.client.subscribe(PROBE_TOPIC, qos=1)
        listener.wait("suback")
        with probe("pp2-attacker-inject", **ingest) as pub:
            pub.client.publish(PROBE_TOPIC, b"attack A5", qos=1)
            time.sleep(2.0)
            how = "publisher disconnected by broker" if "disconnect" in pub.events else "no disconnect"
        delivered = bool(listener.events["messages"])
    record("A5", "inject telemetry with the ingest login (PUBLISH)", "stolen ingest login", "not delivered",
           f"{'DELIVERED' if delivered else 'not delivered'}; {how}", "NO" if delivered else "yes", layer_rbac)
    with probe("pp2-attacker-retain", **edge) as p:
        p.client.publish(PROBE_TOPIC, b"attack A6 retained", qos=1, retain=True)
        time.sleep(1.0)
    with probe("pp2-attacker-check", **ingest) as p:
        p.client.subscribe(PROBE_TOPIC, qos=1)
        time.sleep(2.0)
        got = [m for m in p.events["messages"] if m[1] == b"attack A6 retained"]
    record("A6", "leave a poisoned RETAINED message (edge-gw)", "stolen edge-gw login", "not stored / not delivered",
           "retained message DELIVERED to a new subscriber" if got else "no retained message delivered",
           "NO" if got else "yes", layer_rbac + " (NOT_RETAINED)" if tls else layer_rbac)


def rogue_broker_test(verify_with_ca: bool) -> None:
    """A fake broker with its own self-signed certificate. With TLS + our CA the client must refuse it;
    without TLS (baseline) a client has no way to tell a rogue broker from the real one."""
    if not verify_with_ca:
        record("A3", "rogue broker (man-in-the-middle)", "network only", "client refuses the rogue broker",
               "plain MQTT has no server identity: any broker on the address is accepted", "NO", "none (no TLS)")
        return
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import ipaddress
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pp2-hivemq")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=1))
            .not_valid_after(now + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    with tempfile.TemporaryDirectory() as tmp:
        cf, kf = Path(tmp) / "rogue.crt", Path(tmp) / "rogue.key"
        cf.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        kf.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
        server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_ctx.load_cert_chain(cf, kf)
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def serve():
            conn, _ = srv.accept()
            try:
                server_ctx.wrap_socket(conn, server_side=True).close()
            except (ssl.SSLError, OSError):
                pass
        threading.Thread(target=serve, daemon=True).start()
        client_ctx = ssl.create_default_context(cafile=str(CERTS / "ca.crt"))
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
                client_ctx.wrap_socket(raw, server_hostname="127.0.0.1").close()
            observed, blocked = "client CONNECTED to the rogue broker", "NO"
        except ssl.SSLCertVerificationError as e:
            observed, blocked = f"client refused: {e.verify_message}", "yes"
        srv.close()
    record("A3", "rogue broker (man-in-the-middle) with its own certificate", "network only",
           "client refuses the certificate", observed, blocked, "TLS + private CA")


# ------------------------------------------------------------------------------- the three runs
def run_baseline() -> str:
    print(f"Starting a temporary plain HiveMQ ({BASELINE_NAME}, 127.0.0.1:{BASELINE_PORT}) = the Phases 1-4 broker\n")
    subprocess.run(["docker", "rm", "-f", BASELINE_NAME], capture_output=True)
    subprocess.run(["docker", "run", "-d", "--rm", "--name", BASELINE_NAME, "-p", f"127.0.0.1:{BASELINE_PORT}:1883",
                    "hivemq/hivemq-ce:2024.9"], check=True, capture_output=True)
    try:
        deadline = time.time() + 90
        while time.time() < deadline:
            logs = subprocess.run(["docker", "logs", BASELINE_NAME], capture_output=True, text=True).stdout
            if "Started HiveMQ" in logs:
                break
            time.sleep(1)
        else:
            sys.exit("baseline broker did not start within 90 s")
        # Without logins, the "stolen" identities are simply any username.
        broker_attacks(BASELINE_PORT, False, {"user": "edge-gw", "password": "anything"},
                       {"user": "ingest", "password": "anything"}, "none (no authentication)",
                       "none (allow-all, no topic permissions)")
        rogue_broker_test(verify_with_ca=False)
    finally:
        subprocess.run(["docker", "rm", "-f", BASELINE_NAME], capture_output=True)
        print(f"\nremoved {BASELINE_NAME}")
    return "attack_spoof_baseline.csv"


def run_secured() -> str:
    edge = {"user_env": "PP_MQTT_EDGE_USER", "password_env": "PP_MQTT_EDGE_PASSWORD"}
    ingest = {"user_env": "PP_MQTT_INGEST_USER", "password_env": "PP_MQTT_INGEST_PASSWORD"}
    broker_attacks(8883, True, edge, ingest, "broker authentication", "broker RBAC")
    rogue_broker_test(verify_with_ca=True)

    forged = json.dumps({"v": 2, "kid": "hmac-sha256-v1", "body": json.dumps(fake_body("ATTACK-A7")),
                         "sig": "A" * 43 + "="})
    ingest_attack("A7", "forged reading with a made-up signature", "stolen edge-gw login", TOPIC.format("M013"),
                  forged, "BAD_SIGNATURE")
    ingest_attack("A8", "malformed payload (not JSON)", "stolen edge-gw login", TOPIC.format("M013"),
                  "{not json", "MALFORMED_ENVELOPE")
    real = capture_real_message()
    if real is None:
        for aid, name in [("A9", "tampered real message (vibration +25, signature kept)"),
                          ("A10", "replay a captured real message unchanged"),
                          ("A11", "real message re-sent on another machine's topic")]:
            record(aid, name, "stolen edge-gw + ingest logins", "rejected", "SKIPPED - no replay running to capture",
                   "skipped", "ingest verify")
        return "attack_spoof_secured.csv"
    topic, payload = real[0], real[1].decode()
    env = json.loads(payload)
    body = json.loads(env["body"])
    tampered_body = dict(body, values=dict(body["values"], vibration=round(body["values"]["vibration"] + 25, 2)))
    ingest_attack("A9", "tampered real message (vibration +25, signature kept)", "stolen edge-gw + ingest logins",
                  topic, json.dumps(dict(env, body=json.dumps(tampered_body, separators=(",", ":")))), "BAD_SIGNATURE")
    ingest_attack("A10", "replay a captured real message unchanged", "stolen edge-gw + ingest logins", topic,
                  payload, "REPLAY_OR_OUT_OF_ORDER")
    other = "M015" if body["asset_id"] != "M015" else "M013"
    ingest_attack("A11", "real message re-sent on another machine's topic", "stolen edge-gw + ingest logins",
                  TOPIC.format(other), payload, "BAD_SIGNATURE")
    return "attack_spoof_secured.csv"


def run_stolen_key() -> str:
    master = get_secret("PP_HMAC_MASTER")             # simulated theft of the gateway's key
    stale = fake_body("ATTACK-A12", dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1))
    ingest_attack("A12", "correctly signed but 1 hour old (delayed replay)", "stolen HMAC key + edge-gw login",
                  TOPIC.format("M013"), json.dumps(make_envelope(master, stale)), "STALE_OR_FUTURE")
    real = capture_real_message()
    if real is None:
        record("A13", "correctly signed, seq jumped +5000 (lock out the real device)", "stolen HMAC key + edge-gw login",
               "rejected SEQ_JUMP", "SKIPPED - no replay running to learn the current seq", "skipped", "ingest verify")
    else:
        body = json.loads(json.loads(real[1].decode())["body"])
        jump = dict(body, seq=body["seq"] + 5000, msg_id=f"{body['asset_id']}-{body['seq'] + 5000}",
                    sent_at=dt.datetime.now(dt.timezone.utc).isoformat())
        ingest_attack("A13", "correctly signed, seq jumped +5000 (lock out the real device)",
                      "stolen HMAC key + edge-gw login", real[0], json.dumps(make_envelope(master, jump)), "SEQ_JUMP")
    record("L1", "correctly signed, NEXT seq, fresh time (fully compromised gateway)", "stolen HMAC key + edge-gw login",
           "ACCEPTED (not detectable by signing)", "not run - would insert attacker data; documented limitation",
           "not run", "data-quality gate + monotone model (evasion.py)")
    return "attack_spoof_stolen_key.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--baseline", action="store_true", help="temporary plain broker = before Phase 5")
    mode.add_argument("--stolen-device-key", action="store_true", help="attacker also has the HMAC master key")
    args = parser.parse_args()
    started = dt.datetime.now(dt.timezone.utc)
    label = "baseline (plain broker, before Phase 5)" if args.baseline else (
        "stolen device key" if args.stolen_device_key else "secured system (Phase 5)")
    print(f"PlantPulse v2 - spoofing attacks: {label} ({started:%Y-%m-%d %H:%M:%S} UTC)\n")
    name = run_baseline() if args.baseline else (run_stolen_key() if args.stolen_device_key else run_secured())
    out = save(name)
    run = [r for r in RESULTS if r["blocked"] in ("yes", "NO")]
    blocked = sum(r["blocked"] == "yes" for r in run)
    print(f"\n{blocked}/{len(run)} attacks blocked ({len(RESULTS) - len(run)} skipped / not run). "
          f"Results: {out.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
