"""Load PlantPulse v2 settings and secrets. Phase 1.

- Settings Jane CHOSE come from config/plantpulse.yaml (safe to commit).
- Secrets come from environment variables, filled from .env (git-ignored).
Code never contains secrets: it asks this module for them by name.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

# Repo root = the folder that contains this "plantpulse" package.
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "config" / "plantpulse.yaml"


def load_config(path: str | Path | None = None) -> dict:
    """Read the YAML settings file and return it as a dict."""
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)  # safe_load: YAML cannot run code


def load_env() -> None:
    """Load .env into os.environ (values already set in the environment win)."""
    load_dotenv(ROOT / ".env", override=False)


def get_secret(name: str) -> str:
    """Return a required secret, or stop with a clear message if it is missing."""
    load_env()
    value = os.environ.get(name, "")
    if not value or value == "CHANGE_ME":
        raise RuntimeError(f"{name} is not set. Run: python scripts/gen_secrets.py")
    return value


def db_params(user: str, password_env: str) -> dict:
    """Connection settings for psycopg2.connect() as one database role."""
    load_env()
    return {
        "host": os.environ.get("PP_DB_HOST", "127.0.0.1"),
        "port": int(os.environ.get("PP_DB_PORT", "5432")),
        "dbname": os.environ.get("POSTGRES_DB", "plantpulse"),
        "user": user,
        "password": get_secret(password_env),
        "connect_timeout": 5,
    }


def admin_db_params() -> dict:
    """Superuser connection (only for setup scripts: loading reference data, checks)."""
    load_env()
    return db_params(os.environ.get("POSTGRES_USER", "pp_admin"), "POSTGRES_PASSWORD")
