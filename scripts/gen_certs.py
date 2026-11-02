"""Create the broker's TLS certificates, HiveMQ config and RBAC users. Phase 5 (CLAUDE.md section 7).

Run from the repo root (after python scripts/gen_secrets.py):   python scripts/gen_certs.py
Writes (all git-ignored):
  broker/certs/ca.crt, ca.key       private certificate authority (EC P-256). ca.crt is public and is
                                    what clients use to verify the broker; ca.key must stay private.
  broker/certs/broker.crt           broker certificate signed by the CA, SAN localhost, 127.0.0.1,
                                    hivemq, pp2-hivemq
  broker/certs/broker.p12           PKCS#12 keystore for HiveMQ (Java-compatible legacy encryption:
                                    PBESv1SHA1And3KeyTripleDESCBC + SHA1 MAC), password
                                    PP_BROKER_KEYSTORE_PASSWORD from .env
  broker/conf/config.xml            HiveMQ config: ONLY a TLS listener on 8883 (TLSv1.3 / TLSv1.2)
  broker/extensions/hivemq-file-rbac-extension/conf/credentials.xml
                                    the ONLY two MQTT users (replaces the sample users shipped in the zip):
                                      edge-gw  PUBLISH   plantpulse/+/+/+/+/telemetry (not retained)
                                      ingest   SUBSCRIBE plantpulse/+/+/+/+/telemetry
Password hashes are made by the extension's own generator (java -jar <extension jar> -q -p ...), run
in a throwaway HiveMQ container, so we do not re-implement its hashing. The password is passed as a
command-line argument to that short-lived local container only; it is never printed or written to disk.
An existing CA and broker certificate are kept (so clients keep trusting the broker) unless --force.
"""

from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plantpulse.config import ROOT  # noqa: E402

CERTS = ROOT / "broker" / "certs"
CONF = ROOT / "broker" / "conf"
EXT = ROOT / "broker" / "extensions" / "hivemq-file-rbac-extension"
HIVEMQ_IMAGE = "hivemq/hivemq-ce:2024.9"
SAN_DNS = ["localhost", "hivemq", "pp2-hivemq"]
SAN_IP = ["127.0.0.1"]
TOPIC = "plantpulse/+/+/+/+/telemetry"


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "PlantPulse v2 (capstone demo)"),
                      x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_ca() -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(_name("PlantPulse v2 private CA")).issuer_name(_name("PlantPulse v2 private CA"))
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=5 * 365))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                         crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    return key, cert


def make_broker_cert(ca_key, ca_cert) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key = ec.generate_private_key(ec.SECP256R1())
    now = dt.datetime.now(dt.timezone.utc)
    san = [x509.DNSName(d) for d in SAN_DNS] + [x509.IPAddress(ipaddress.ip_address(i)) for i in SAN_IP]
    cert = (x509.CertificateBuilder()
            .subject_name(_name("pp2-hivemq")).issuer_name(ca_cert.subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=825))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=True, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    return key, cert


def write_pem_key(path: Path, key) -> None:
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))


def write_keystore(path: Path, key, cert, ca_cert, password: str) -> None:
    """PKCS#12 that Java (HiveMQ) can read: legacy 3DES + SHA1 MAC (modern AES-PBES2 files fail on some JDKs)."""
    enc = (serialization.PrivateFormat.PKCS12.encryption_builder().kdf_rounds(50000)
           .key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC)
           .hmac_hash(hashes.SHA1())  # nosec B303 - keystore MAC for Java compatibility (CLAUDE.md s.7), not TLS
           .build(password.encode()))
    path.write_bytes(pkcs12.serialize_key_and_certificates(b"pp2-hivemq", key, cert, [ca_cert], enc))


def hivemq_config(keystore_password: str) -> str:
    pw = escape(keystore_password)
    return f"""<?xml version="1.0"?>
<!-- PlantPulse v2 HiveMQ config (Phase 5) - generated by scripts/gen_certs.py, git-ignored (contains the
     keystore password). ONLY a TLS listener: no plain 1883, no websocket listener. -->
<hivemq>
    <listeners>
        <tls-tcp-listener>
            <port>8883</port>
            <bind-address>0.0.0.0</bind-address>
            <name>pp2-tls</name>
            <tls>
                <keystore>
                    <path>/opt/hivemq/certs/broker.p12</path>
                    <password>{pw}</password>
                    <private-key-password>{pw}</private-key-password>
                </keystore>
                <protocols>
                    <protocol>TLSv1.3</protocol>
                    <protocol>TLSv1.2</protocol>
                </protocols>
                <client-authentication-mode>NONE</client-authentication-mode>
            </tls>
        </tls-tcp-listener>
    </listeners>
    <anonymous-usage-statistics>
        <enabled>false</enabled>
    </anonymous-usage-statistics>
</hivemq>
"""


def password_hash(jar: Path, password: str) -> str:
    """Hash with the extension's own generator (-q = print only the hash)."""
    cmd = ["docker", "run", "--rm", "--entrypoint", "java", "-v", f"{jar.parent.as_posix()}:/ext:ro",
           HIVEMQ_IMAGE, "-jar", f"/ext/{jar.name}", "-q", "-p", password]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    lines = [ln.strip() for ln in out.stdout.splitlines() if ln.count(":") == 2]
    if out.returncode != 0 or not lines:
        sys.exit("password generator failed (is Docker running?): " + out.stderr.strip()[-300:])
    return lines[-1]


def credentials_xml(edge_user: str, edge_hash: str, ingest_user: str, ingest_hash: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<!-- PlantPulse v2 MQTT users (Phase 5) - generated by scripts/gen_certs.py. Replaces the sample users of
     the extension zip (which include an admin-user with access to every topic). Passwords are salted
     SHA-512 hashes made by the extension's own generator; the passwords themselves are in .env. -->
<file-rbac>
    <users>
        <user>
            <name>{escape(edge_user)}</name>
            <password>{escape(edge_hash)}</password>
            <roles><id>edge-publisher</id></roles>
        </user>
        <user>
            <name>{escape(ingest_user)}</name>
            <password>{escape(ingest_hash)}</password>
            <roles><id>ingest-subscriber</id></roles>
        </user>
    </users>
    <roles>
        <role>
            <!-- simulated edge gateway: may only PUBLISH telemetry, never retained (an attacker cannot
                 leave a poisoned retained message), and may not subscribe to anything -->
            <id>edge-publisher</id>
            <permissions>
                <permission>
                    <topic>{TOPIC}</topic>
                    <activity>PUBLISH</activity>
                    <retain>NOT_RETAINED</retain>
                </permission>
            </permissions>
        </role>
        <role>
            <!-- ingest service: may only SUBSCRIBE to telemetry, and may not publish anything -->
            <id>ingest-subscriber</id>
            <permissions>
                <permission>
                    <topic>{TOPIC}</topic>
                    <activity>SUBSCRIBE</activity>
                </permission>
            </permissions>
        </role>
    </roles>
</file-rbac>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="make a NEW CA + broker certificate "
                                                             "(clients must then use the new ca.crt)")
    args = parser.parse_args()
    env = dotenv_values(ROOT / ".env")
    need = ["PP_BROKER_KEYSTORE_PASSWORD", "PP_MQTT_EDGE_USER", "PP_MQTT_EDGE_PASSWORD",
            "PP_MQTT_INGEST_USER", "PP_MQTT_INGEST_PASSWORD"]
    missing = [k for k in need if not env.get(k)]
    if missing:
        sys.exit(f"missing in .env: {', '.join(missing)} - run python scripts/gen_secrets.py first")
    jars = sorted(EXT.glob("hivemq-file-rbac-extension-*.jar"))
    if not jars:
        sys.exit(f"RBAC extension not found in {EXT} - download and unzip it first (Phase 5 pre-step)")

    CERTS.mkdir(parents=True, exist_ok=True)
    CONF.mkdir(parents=True, exist_ok=True)
    ca_crt, ca_key_f, br_crt, br_key_f = (CERTS / "ca.crt", CERTS / "ca.key", CERTS / "broker.crt",
                                          CERTS / "broker.key")
    if args.force or not (ca_crt.exists() and ca_key_f.exists() and br_crt.exists() and br_key_f.exists()):
        ca_key, ca_cert = make_ca()
        br_key, br_cert = make_broker_cert(ca_key, ca_cert)
        ca_crt.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
        write_pem_key(ca_key_f, ca_key)
        br_crt.write_bytes(br_cert.public_bytes(serialization.Encoding.PEM))
        write_pem_key(br_key_f, br_key)
        print("created new private CA (EC P-256) and broker certificate")
    else:
        ca_cert = x509.load_pem_x509_certificate(ca_crt.read_bytes())
        br_cert = x509.load_pem_x509_certificate(br_crt.read_bytes())
        br_key = serialization.load_pem_private_key(br_key_f.read_bytes(), password=None)
        print("kept existing CA and broker certificate (use --force for new ones)")
    # The keystore is always rebuilt, so it always matches the current PP_BROKER_KEYSTORE_PASSWORD.
    write_keystore(CERTS / "broker.p12", br_key, br_cert, ca_cert, env["PP_BROKER_KEYSTORE_PASSWORD"])
    (CONF / "config.xml").write_text(hivemq_config(env["PP_BROKER_KEYSTORE_PASSWORD"]), encoding="utf-8",
                                     newline="\n")
    print(f"broker certificate valid until {br_cert.not_valid_after_utc:%Y-%m-%d}, "
          f"SAN: {', '.join(SAN_DNS + SAN_IP)}")
    print("wrote broker/certs/broker.p12 (PKCS#12, PBESv1SHA1And3KeyTripleDESCBC + SHA1 MAC)")
    print("wrote broker/conf/config.xml (TLS listener 8883 only, TLSv1.3/1.2)")

    print(f"hashing MQTT passwords with {jars[-1].name} (runs a throwaway HiveMQ container) ...")
    edge_hash = password_hash(jars[-1], env["PP_MQTT_EDGE_PASSWORD"])
    ingest_hash = password_hash(jars[-1], env["PP_MQTT_INGEST_PASSWORD"])
    cred = EXT / "conf" / "credentials.xml"
    cred.write_text(credentials_xml(env["PP_MQTT_EDGE_USER"], edge_hash, env["PP_MQTT_INGEST_USER"], ingest_hash),
                    encoding="utf-8", newline="\n")
    print(f"wrote {cred.relative_to(ROOT).as_posix()}: users {env['PP_MQTT_EDGE_USER']} (PUBLISH) and "
          f"{env['PP_MQTT_INGEST_USER']} (SUBSCRIBE) on {TOPIC}; sample users removed")
    print("No secret values printed. Next: docker compose -f docker-compose.yml -f docker-compose.secure.yml up -d")


if __name__ == "__main__":
    main()
