"""Load the Azure PdM reference data into TimescaleDB. Phase 1.

Run from the repo root (Docker stack up):   python scripts/load_reference.py

Loads machines, maintenance, errors and failures from data/PdM_*.csv. Telemetry is NOT
loaded here: it arrives through the streaming pipeline (Node-RED -> MQTT -> API -> DB).
Uses the admin role because loading reference data is a setup task; the runtime roles
(pp_ingest, pp_api) are not allowed to write these tables.
Safe to re-run: all four tables are emptied and reloaded inside ONE transaction, so a
failure halfway leaves the previous data intact.
CSV timestamps have no timezone; they are treated as UTC everywhere in PlantPulse.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import psycopg2
from psycopg2.extras import execute_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow "import plantpulse"
from plantpulse.config import ROOT, admin_db_params, load_config  # noqa: E402

# table -> (csv file, csv columns, db columns). Order matters: machines first (foreign keys).
TABLES = {
    "machines":    ("PdM_machines.csv", ["machineID", "model", "age"], ["machine_id", "model", "age"]),
    "maintenance": ("PdM_maint.csv", ["datetime", "machineID", "comp"], ["event_time", "machine_id", "comp"]),
    "errors":      ("PdM_errors.csv", ["datetime", "machineID", "errorID"], ["event_time", "machine_id", "error_id"]),
    "failures":    ("PdM_failures.csv", ["datetime", "machineID", "failure"], ["event_time", "machine_id", "failure"]),
}


def read_csv(path: Path, columns: list[str]) -> list[tuple]:
    """Read one CSV, check its columns, and return rows as plain Python tuples."""
    if not path.exists():
        sys.exit(f"Missing {path}. Copy the Azure PdM CSVs into the data folder.")
    df = pd.read_csv(path)
    missing = set(columns) - set(df.columns)
    if missing:
        sys.exit(f"{path.name} is missing columns: {sorted(missing)}")
    df = df[columns]
    if "datetime" in columns:
        # Naive CSV timestamps -> UTC, as ISO strings Postgres parses unambiguously.
        df["datetime"] = pd.to_datetime(df["datetime"]).dt.tz_localize("UTC").dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    # astype(object) turns numpy int64 into plain Python int, which psycopg2 understands.
    return list(df.astype(object).itertuples(index=False, name=None))


def main() -> None:
    data_dir = ROOT / load_config()["data"]["dir"]
    rows = {table: read_csv(data_dir / csv, cols) for table, (csv, cols, _) in TABLES.items()}

    conn = psycopg2.connect(**admin_db_params())
    try:
        with conn:  # one transaction: commit on success, roll back on any error
            with conn.cursor() as cur:
                cur.execute("SET TIME ZONE 'UTC'")
                cur.execute("TRUNCATE failures, errors, maintenance, machines")
                for table, (_, _, db_cols) in TABLES.items():
                    sql = f"INSERT INTO {table} ({', '.join(db_cols)}) VALUES %s"  # nosec B608 - names are constants above
                    execute_values(cur, sql, rows[table], page_size=1000)
        with conn.cursor() as cur:
            print("Reference data loaded:")
            for table in TABLES:
                cur.execute(f"SELECT count(*), min(machine_id), max(machine_id) FROM {table}")  # nosec B608 - constant
                n, lo, hi = cur.fetchone()
                print(f"  {table:<12} {n:>6} rows  (machines {lo}-{hi})")
            cur.execute("SELECT min(event_time), max(event_time) FROM failures")
            lo, hi = cur.fetchone()
            print(f"  failures span {lo:%Y-%m-%d} to {hi:%Y-%m-%d} (UTC)")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
