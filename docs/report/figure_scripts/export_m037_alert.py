"""Export the machine 37 (M037) comp4 alert episode from TimescaleDB to docs/report/data/m037_alert.json.

Thesis figure: data source for fig_5_5_m037_timeline.png (made by fig_5_5_m037_timeline.py).
Report material (thesis), not part of the running system.

What it does:
- connects as the READ-ONLY role pp_readonly (password from .env via plantpulse.config, never printed)
- predictions for machine 37 with event_time in [2015-12-12 00:00, 2015-12-15 12:00] UTC and
  model_version = '20261102-005351-v2'. Several replays may have stored the same event_time more
  than once, so per event_time only the row with the LATEST ingested_at is kept.
- alerts rows for machine 37 opened in that window, and failures for machine 37 in that window.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\export_m037_alert.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

import psycopg2  # noqa: E402

from plantpulse.config import db_params  # noqa: E402

OUT = ROOT / "docs" / "report" / "data" / "m037_alert.json"
MACHINE = 37
T_FROM, T_TO = "2015-12-12 00:00:00+00", "2015-12-15 12:00:00+00"
VERSION = "20261102-005351-v2"


def iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def main() -> None:
    conn = psycopg2.connect(**db_params("pp_readonly", "PP_READONLY_PASSWORD"))
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor() as cur:
        cur.execute("SET TIME ZONE 'UTC'")
        cur.execute(
            "SELECT count(*) FROM predictions WHERE machine_id = %s AND event_time BETWEEN %s AND %s "
            "AND model_version = %s", (MACHINE, T_FROM, T_TO, VERSION))
        n_raw = cur.fetchone()[0]
        cur.execute(
            "SELECT DISTINCT ON (event_time) event_time, failure_risk, risk_comp1, risk_comp2, risk_comp3, "
            "risk_comp4, severity, top_drivers, ingested_at "
            "FROM predictions WHERE machine_id = %s AND event_time BETWEEN %s AND %s AND model_version = %s "
            "ORDER BY event_time, ingested_at DESC", (MACHINE, T_FROM, T_TO, VERSION))
        preds = [{"event_time": iso(r[0]), "failure_risk": r[1], "risk_comp1": r[2], "risk_comp2": r[3],
                  "risk_comp3": r[4], "risk_comp4": r[5], "severity": r[6], "top_drivers": r[7],
                  "ingested_at": iso(r[8])} for r in cur.fetchall()]
        cur.execute(
            "SELECT alert_id, machine_id, component, severity, status, opened_at, closed_at, peak_risk, "
            "model_version, reason, last_event, created_at, updated_at FROM alerts "
            "WHERE machine_id = %s AND opened_at BETWEEN %s AND %s ORDER BY created_at", (MACHINE, T_FROM, T_TO))
        cols = [d[0] for d in cur.description]
        alerts = [{k: iso(v) if k != "alert_id" else str(v) for k, v in zip(cols, r)} for r in cur.fetchall()]
        cur.execute("SELECT event_time, machine_id, failure FROM failures WHERE machine_id = %s "
                    "AND event_time BETWEEN %s AND %s ORDER BY event_time", (MACHINE, T_FROM, T_TO))
        failures = [{"event_time": iso(r[0]), "machine_id": r[1], "failure": r[2]} for r in cur.fetchall()]
    conn.close()
    out = {
        "source": "TimescaleDB (role pp_readonly), exported by docs/report/figure_scripts/export_m037_alert.py",
        "machine_id": MACHINE, "window_utc": [T_FROM, T_TO], "model_version": VERSION,
        "dedup_rule": "per event_time keep the row with the latest ingested_at",
        "prediction_rows_before_dedup": n_raw, "prediction_rows": len(preds),
        "predictions": preds, "alerts": alerts, "failures": failures,
    }
    OUT.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(f"wrote {OUT}: {len(preds)} predictions ({n_raw} before dedup), {len(alerts)} alerts, "
          f"{len(failures)} failures")
    for a in alerts:
        print(f"  alert {a['component']} {a['severity']} {a['status']} opened {a['opened_at']} closed {a['closed_at']}")
    for f in failures:
        print(f"  failure {f['failure']} at {f['event_time']}")


if __name__ == "__main__":
    main()
