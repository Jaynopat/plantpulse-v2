"""Spoofing / injection attacks against the RUNNING secured PlantPulse v2 system. Phase 5.

Run from the repo root while Node-RED and the secured broker run, ideally DURING a replay
(some attacks re-use a captured real message):
    python -m experiments.attack_spoof
Writes experiments/results/attack_spoof.csv (one row per attack) and prints a table.

Every attack is aimed so that a working defence REJECTS it, so the live data is not changed:
ingest only updates its replay-guard state for ACCEPTED messages. Attacks that reach the ingest
flow are confirmed by reading the reason code back from rejected_messages (as pp_readonly).
Attacker capabilities simulated (from weakest to strongest):
  network only        knows the broker address and has the public ca.crt
  stolen MQTT login   has the edge-gw or ingest password, but NOT the HMAC master key
  stolen HMAC key     has edge-gw login AND PP_HMAC_MASTER (worst case: a compromised gateway)
Honest limit: an attacker with the HMAC key who sends the NEXT sequence number with fresh
values IS accepted - message signing cannot detect a fully compromised gateway; the data-quality
gate and the monotone model (Phase 7) are the next layers.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import socket
import ssl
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

OUT = ROOT / "experiments" / "results" / "attack_spoof.csv"
TOPIC = "plantpulse/site1/assembly/line1/{}/telemetry"
RESULTS: list[dict] = []


def record(aid, attack, attacker_has, expected, observed, blocked, layer):
    RESULTS.append({"id": aid, "attack": attack, "attacker_has": attacker_has, "expected": expected,
                    "observed": observed, "blocked": "yes" if blocked else "NO", "defence_layer": layer})
    print(f"[{'BLOCKED' if blocked else 'NOT BLOCKED'}] {aid} {attack}: {observed}")


def last_reject_id() -> int:
    with psycopg2.connect(**db_params("pp_readonly", "PP_READONLY_PASSWORD")) as c, c.cursor() as cur:
        cur.execute("SELECT COALESCE(max(id), 0) FROM rejected_messages")
        return cur.fetchone()[0]


def rejects_after(after_id: int) -> list[tuple]:
    time.sleep(2.0)                                   # let Node-RED verify + store the rejection
    with psycopg2.connect(**db_params("pp_readonly", "PP_READONLY_PASSWORD")) as c, c.cursor() as cur:
        cur.execute("SELECT id, reason, asset_id, detail FROM rejected_messages WHERE id > %s ORDER BY id", (after_id,))
        return cur.fetchall()


def send_as_edge(topic: str, payload: str | bytes, retain: bool = False) -> dict:
    """Publish with the STOLEN edge-gw login (own client id, so the real gateway is not kicked off)."""
    with MqttProbe("PP_MQTT_EDGE_USER", "PP_MQTT_EDGE_PASSWORD", "pp2-attacker") as p:
        assert p.events.get("connack") == 0, "edge-gw login failed - is the secured broker running?"
        p.client.publish(topic, payload, qos=1, retain=retain)
        time.sleep(1.0)
        return dict(p.events)


def ingest_attack(aid, attack, attacker_has, topic, payload, expected_reason, layer="ingest verify"):
    before = last_reject_id()
    send_as_edge(topic, payload)
    rows = rejects_after(before)
    reasons = [r[1] for r in rows]
    blocked = expected_reason in reasons
    observed = ("rejected " + ", ".join(reasons)) if reasons else "NOT in rejected_messages (accepted or lost?)"
    record(aid, attack, attacker_has, f"rejected {expected_reason}", observed, blocked, layer)


def capture_real_message(timeout: float = 20.0):
    """Sniff ONE real telemetry message with the stolen ingest login (needs a replay running)."""
    with MqttProbe("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD", "pp2-attacker-sniff") as p:
        p.client.subscribe(TELEMETRY_FILTER, qos=0)
        deadline = time.time() + timeout
        while not p.events["messages"] and time.time() < deadline:
            time.sleep(0.1)
        return p.events["messages"][0] if p.events["messages"] else None


def rogue_broker_test() -> None:
    """A fake broker with its own self-signed certificate: a client trusting only ca.crt must refuse it."""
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
        t = threading.Thread(target=serve, daemon=True)
        t.start()
        client_ctx = ssl.create_default_context(cafile=str(CERTS / "ca.crt"))
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
                client_ctx.wrap_socket(raw, server_hostname="127.0.0.1").close()
            observed, blocked = "client CONNECTED to the rogue broker", False
        except ssl.SSLCertVerificationError as e:
            observed, blocked = f"client refused: {e.verify_message}", True
        srv.close()
    record("A3", "rogue broker (man-in-the-middle) with its own certificate", "network only",
           "client refuses the certificate", observed, blocked, "TLS + private CA")


def main() -> None:
    master = get_secret("PP_HMAC_MASTER")          # used ONLY for the 'stolen HMAC key' attacks
    started = dt.datetime.now(dt.timezone.utc)
    print(f"PlantPulse v2 - spoofing attacks against the secured system ({started:%Y-%m-%d %H:%M:%S} UTC)\n")

    # --- network-only attacker ------------------------------------------------------------------
    with MqttProbe(None, None, "pp2-attacker-anon") as p:
        rc = p.events.get("connack")
    record("A1", "anonymous connect", "network only", "CONNACK refused", f"CONNACK rc={rc}", rc not in (None, 0),
           "broker authentication")
    with MqttProbe("PP_MQTT_EDGE_USER", None, "pp2-attacker-guess", password="password123") as p:
        rc = p.events.get("connack")
    record("A2", "guessed password for edge-gw", "network only", "CONNACK refused", f"CONNACK rc={rc}",
           rc not in (None, 0), "broker authentication")
    rogue_broker_test()

    # --- stolen MQTT logins (no HMAC key) ---------------------------------------------------------
    with MqttProbe("PP_MQTT_EDGE_USER", "PP_MQTT_EDGE_PASSWORD", "pp2-attacker-eaves") as p:
        p.client.subscribe(TELEMETRY_FILTER, qos=1)
        p.wait("suback")
        sub = p.events.get("suback")
    record("A4", "eavesdrop with the edge-gw login (SUBSCRIBE)", "stolen edge-gw login", "SUBACK 128 (refused)",
           f"SUBACK {sub}", sub == [128], "broker RBAC")
    probe_topic = TOPIC.format("M999")
    with MqttProbe("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD", "pp2-attacker-listen") as listener:
        listener.client.subscribe(probe_topic, qos=1)
        listener.wait("suback")
        with MqttProbe("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD", "pp2-attacker-inject") as pub:
            pub.client.publish(probe_topic, b"attack A5", qos=1)
            time.sleep(2.0)
            how = "publisher disconnected by broker" if "disconnect" in pub.events else "no disconnect"
        delivered = bool(listener.events["messages"])
    record("A5", "inject telemetry with the ingest login (PUBLISH)", "stolen ingest login", "not delivered",
           f"{'DELIVERED' if delivered else 'not delivered'}; {how}", not delivered, "broker RBAC")
    with MqttProbe("PP_MQTT_EDGE_USER", "PP_MQTT_EDGE_PASSWORD", "pp2-attacker-retain") as p:
        p.client.publish(probe_topic, b"attack A6 retained", qos=1, retain=True)
        time.sleep(1.0)
    with MqttProbe("PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD", "pp2-attacker-check") as p:
        p.client.subscribe(probe_topic, qos=1)
        time.sleep(2.0)
        got = [m for m in p.events["messages"] if m[1] == b"attack A6 retained"]
    record("A6", "leave a poisoned RETAINED message (edge-gw)", "stolen edge-gw login", "not stored / not delivered",
           "retained message DELIVERED to a new subscriber" if got else "no retained message delivered", not got,
           "broker RBAC (NOT_RETAINED)")

    fake_body = json.dumps({"schema": "plantpulse.telemetry.v2", "asset_id": "M013", "machine_id": 13, "seq": 999999,
                            "msg_id": "ATTACK-A7", "event_time": "2015-12-01T06:00:00",
                            "sent_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                            "values": {"volt": 170.0, "rotate": 450.0, "pressure": 100.0, "vibration": 40.0},
                            "meta": {"model": "model3", "age": 14}})
    forged = json.dumps({"v": 2, "kid": "hmac-sha256-v1", "body": fake_body, "sig": "A" * 43 + "="})
    ingest_attack("A7", "forged reading with a made-up signature", "stolen edge-gw login", TOPIC.format("M013"),
                  forged, "BAD_SIGNATURE")
    ingest_attack("A8", "malformed payload (not JSON)", "stolen edge-gw login", TOPIC.format("M013"),
                  "{not json", "MALFORMED_ENVELOPE")

    real = capture_real_message()
    if real is None:
        for aid, name in [("A9", "tampered real message (vibration changed, signature kept)"),
                          ("A10", "replay a captured real message unchanged"),
                          ("A11", "real M-asset message re-sent on another machine's topic")]:
            record(aid, name, "stolen edge-gw + ingest logins", "rejected", "SKIPPED - no replay running to capture",
                   False, "ingest verify")
    else:
        topic, payload = real[0], real[1].decode()
        env = json.loads(payload)
        body = json.loads(env["body"])
        tampered_body = dict(body, values=dict(body["values"], vibration=round(body["values"]["vibration"] + 25, 2)))
        tampered = json.dumps(dict(env, body=json.dumps(tampered_body, separators=(",", ":"))))
        ingest_attack("A9", "tampered real message (vibration +25, signature kept)", "stolen edge-gw + ingest logins",
                      topic, tampered, "BAD_SIGNATURE")
        ingest_attack("A10", "replay a captured real message unchanged", "stolen edge-gw + ingest logins", topic,
                      payload, "REPLAY_OR_OUT_OF_ORDER")
        other = "M015" if body["asset_id"] != "M015" else "M013"
        ingest_attack("A11", f"real {body['asset_id']} message re-sent on {other}'s topic",
                      "stolen edge-gw + ingest logins", TOPIC.format(other), payload, "BAD_SIGNATURE")

    # --- stolen HMAC master key (compromised gateway) ---------------------------------------------
    stale = dict(json.loads(fake_body), msg_id="ATTACK-A12",
                 sent_at=(dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat())
    ingest_attack("A12", "correctly signed but 1 hour old (delayed replay)", "stolen HMAC key + edge-gw login",
                  TOPIC.format("M013"), json.dumps(make_envelope(master, stale)), "STALE_OR_FUTURE")
    if real is not None:
        jump = dict(body, seq=body["seq"] + 5000, msg_id=f"{body['asset_id']}-{body['seq'] + 5000}",
                    sent_at=dt.datetime.now(dt.timezone.utc).isoformat())
        ingest_attack("A13", "correctly signed, seq jumped +5000 (lock out the real device)",
                      "stolen HMAC key + edge-gw login", topic, json.dumps(make_envelope(master, jump)), "SEQ_JUMP")
    else:
        record("A13", "correctly signed, seq jumped +5000", "stolen HMAC key + edge-gw login", "rejected SEQ_JUMP",
               "SKIPPED - no replay running to learn the current seq", False, "ingest verify")
    record("L1", "correctly signed, NEXT seq, fresh time (fully compromised gateway)", "stolen HMAC key + edge-gw login",
           "ACCEPTED (not detectable by signing)", "not run - would insert attacker data; documented limitation",
           False, "data-quality gate + monotone model (Phase 7)")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(RESULTS[0]))
        w.writeheader()
        w.writerows(RESULTS)
    run = [r for r in RESULTS if not r["observed"].startswith(("SKIPPED", "not run"))]
    blocked = sum(r["blocked"] == "yes" for r in run)
    print(f"\n{blocked}/{len(run)} attacks blocked "
          f"({len(RESULTS) - len(run)} skipped / not run). Results: {OUT.relative_to(ROOT).as_posix()}")
    sys.exit(0 if blocked == len(run) else 1)


if __name__ == "__main__":
    main()
