"""Generate random secrets into .env and config/nodered.env. Phase 1 (Node-RED Phase 4, broker 5, Prometheus 6).

Run from the repo root:   python scripts/gen_secrets.py
- Every secret is secrets.token_urlsafe(32) (256 bits of randomness).
- Safe to re-run: existing values are KEPT, only missing keys are added
  (so later phases can add new secrets without breaking the running database).
- --force regenerates every secret. Warning: the database only reads its passwords
  the first time its volume is created, so after --force you must also run
  `docker compose down -v` (this deletes the v2 database) and start again.
- config/nodered.env gets only the values Node-RED needs (least privilege).
- SMTP settings are your real e-mail account details, so they are left blank for you
  to fill in by hand in config/nodered.env.
Both files are git-ignored.
"""

from __future__ import annotations

import argparse
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
NODERED_ENV_FILE = ROOT / "config" / "nodered.env"
METRICS_TOKEN_FILE = ROOT / "monitoring" / "metrics_token"   # Prometheus reads its bearer token from a file

RANDOM = object()      # marker: "generate a random value for this key"
RANDOM_HEX = object()  # random hex (MQTT passwords: never start with "-", which the HiveMQ
                       # password tool would read as an option)

# Everything the project needs. Order = order in the file.
ENV_KEYS: dict[str, object] = {
    # Database (TimescaleDB). pp_admin is the superuser, used only by setup scripts.
    "POSTGRES_DB": "plantpulse",
    "POSTGRES_USER": "pp_admin",
    "POSTGRES_PASSWORD": RANDOM,
    "PP_DB_HOST": "127.0.0.1",
    "PP_DB_PORT": "5432",
    "PP_INGEST_PASSWORD": RANDOM,
    "PP_API_PASSWORD": RANDOM,
    "PP_READONLY_PASSWORD": RANDOM,
    # Grafana
    "GRAFANA_ADMIN_PASSWORD": RANDOM,
    # Decision service (FastAPI)
    "PP_API_URL": "http://127.0.0.1:8000",
    "PP_API_KEY": RANDOM,
    "PP_ADMIN_KEY": RANDOM,
    "PP_METRICS_TOKEN": RANDOM,
    "PP_FEEDBACK_KEY": RANDOM,
    "PP_MODEL_SIGNING_KEY": RANDOM,
    # MQTT / edge message signing
    "PP_MQTT_HOST": "127.0.0.1",
    "PP_MQTT_PORT": "1883",
    "PP_HMAC_MASTER": RANDOM,
    "PP_MAX_SKEW_S": "300",
    "PP_MAX_SEQ_JUMP": "1000",
    # Secured broker (Phase 5): TLS on 8883 + one MQTT identity per role (HiveMQ File RBAC).
    # The passwords are typed into the Node-RED broker nodes (stored encrypted), so they are NOT
    # copied to config/nodered.env.
    "PP_MQTT_EDGE_USER": "edge-gw",
    "PP_MQTT_EDGE_PASSWORD": RANDOM_HEX,
    "PP_MQTT_INGEST_USER": "ingest",
    "PP_MQTT_INGEST_PASSWORD": RANDOM_HEX,
    "PP_BROKER_KEYSTORE_PASSWORD": RANDOM_HEX,
    "PP_MQTT_CA": (ROOT / "broker" / "certs" / "ca.crt").as_posix(),
    # Node-RED (encrypts credentials stored in the flow file)
    "NODE_RED_CREDENTIAL_SECRET": RANDOM,
    # Node-RED editor login (Phase 4). Only its bcrypt HASH goes to config/nodered.env.
    "NODE_RED_ADMIN_PASSWORD": RANDOM,
}

# Node-RED gets only these (no superuser password, no model-signing key, no pp_api role).
NODERED_KEYS: dict[str, object] = {
    "PP_MQTT_HOST": None,          # None = copy the value from .env
    "PP_MQTT_PORT": None,
    "PP_MQTT_CA": None,            # CA certificate only (public) - no broker passwords
    "PP_HMAC_MASTER": None,
    "PP_MAX_SKEW_S": None,
    "PP_MAX_SEQ_JUMP": None,
    "PP_API_URL": None,
    "PP_API_KEY": None,
    "PP_ADMIN_KEY": None,          # only to call POST /admin/reset before a replay
    "PP_DB_HOST": None,
    "PP_DB_PORT": None,
    "PP_DB_NAME": "plantpulse",
    "PP_INGEST_USER": "pp_ingest",
    "PP_INGEST_PASSWORD": None,
    "PP_READONLY_USER": "pp_readonly",
    "PP_READONLY_PASSWORD": None,
    "NODE_RED_CREDENTIAL_SECRET": None,
    "NODE_RED_ADMIN_HASH": "",     # computed: bcrypt hash of NODE_RED_ADMIN_PASSWORD (see bcrypt_hash)
    "PP_REPLAY_FILE": (ROOT / "data" / "telemetry_replay.csv").as_posix(),
    "PP_FALLBACK_VIBRATION": "60",
    # Filled in by hand (left blank on purpose); kept on every re-run.
    "PP_SMTP_HOST": "",
    "PP_SMTP_PORT": "",
    "PP_SMTP_USER": "",
    "PP_SMTP_PASSWORD": "",
    "PP_ALERT_TO": "",
    "PP_POWER_AUTOMATE_URL": "",
}
USER_KEYS = ("PP_SMTP_", "PP_ALERT_", "PP_POWER_AUTOMATE_")


def bcrypt_hash(password: str) -> str | None:
    """bcrypt hash for Node-RED adminAuth, made with the bcryptjs library that ships with Node-RED.
    The password goes to node via stdin (not the command line, where other programs could see it).
    Returns None if Node.js / Node-RED cannot be found (then use: node-red admin hash-pw)."""
    import shutil
    import subprocess
    npm, node = shutil.which("npm"), shutil.which("node")
    if not npm or not node:
        return None
    try:
        groot = subprocess.run([npm, "root", "-g"], capture_output=True, text=True, timeout=60).stdout.strip()
        lib = Path(groot) / "node-red" / "node_modules" / "bcryptjs"
        if not lib.exists():
            return None
        script = ("let s='';process.stdin.on('data',d=>s+=d);process.stdin.on('end',()=>"
                  "process.stdout.write(require(process.argv[1]).hashSync(s,8)))")
        out = subprocess.run([node, "-e", script, str(lib)], input=password, capture_output=True, text=True,
                             timeout=60)
        h = out.stdout.strip()
        return h if h.startswith("$2") else None
    except (OSError, subprocess.SubprocessError):
        return None


def read_env(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE file (comments and blank lines ignored)."""
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def write_env(path: Path, header: str, values: dict[str, str]) -> None:
    """Write KEY=VALUE lines with LF endings (Docker and Node-RED both read them)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# {header}", "# Generated by scripts/gen_secrets.py - git-ignored, never commit.", ""]
    lines += [f"{k}={v}" for k, v in values.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="regenerate ALL secrets (see warning above)")
    args = parser.parse_args()

    # ---- .env ----
    old = {} if args.force else read_env(ENV_FILE)
    env: dict[str, str] = {}
    added = []
    for key, default in ENV_KEYS.items():
        if old.get(key) and old[key] != "CHANGE_ME":
            env[key] = old[key]                       # keep existing value
        else:
            if default is RANDOM:
                env[key] = secrets.token_urlsafe(32)
            elif default is RANDOM_HEX:
                env[key] = secrets.token_hex(24)
            else:
                env[key] = str(default)
            added.append(key)
    for key, value in old.items():                    # keep any extra keys Jane added
        env.setdefault(key, value)
    write_env(ENV_FILE, "PlantPulse v2 secrets (all components)", env)

    # ---- config/nodered.env ----
    old_nr = read_env(NODERED_ENV_FILE)               # SMTP values typed by hand are kept, even with --force
    nr: dict[str, str] = {}
    for key, default in NODERED_KEYS.items():
        if default is None:
            nr[key] = env[key]                        # always in sync with .env
        elif key.startswith(USER_KEYS):
            nr[key] = old_nr.get(key, "")
        else:
            nr[key] = old_nr.get(key) or str(default)
    hash_note = ""
    if "NODE_RED_ADMIN_PASSWORD" in added or not nr["NODE_RED_ADMIN_HASH"]:
        h = bcrypt_hash(env["NODE_RED_ADMIN_PASSWORD"])
        if h:
            nr["NODE_RED_ADMIN_HASH"] = h
            hash_note = "  NODE_RED_ADMIN_HASH computed from NODE_RED_ADMIN_PASSWORD (bcrypt)."
        else:
            hash_note = ("  NOTE: could not compute NODE_RED_ADMIN_HASH automatically. Run `node-red admin hash-pw`,\n"
                         "        enter NODE_RED_ADMIN_PASSWORD from .env, paste the hash into config/nodered.env.")
    write_env(NODERED_ENV_FILE, "PlantPulse v2 - Node-RED environment (least privilege subset)", nr)

    METRICS_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    METRICS_TOKEN_FILE.write_text(env["PP_METRICS_TOKEN"], encoding="utf-8")

    print(f"Wrote {ENV_FILE.relative_to(ROOT)} ({len(env)} keys; newly generated: {len(added)})")
    if added:
        print("  new: " + ", ".join(added))
    print(f"Wrote {NODERED_ENV_FILE.relative_to(ROOT).as_posix()} ({len(nr)} keys)")
    if hash_note:
        print(hash_note)
    if not all(nr[k] for k in nr if k.startswith(("PP_SMTP_", "PP_ALERT_"))):
        print("  NOTE: fill in PP_SMTP_HOST/PORT/USER/PASSWORD and PP_ALERT_TO by hand before Phase 4.")
    print(f"Wrote {METRICS_TOKEN_FILE.relative_to(ROOT).as_posix()} (PP_METRICS_TOKEN for Prometheus)")
    print("Secret values are not printed. All three files are git-ignored.")


if __name__ == "__main__":
    main()
