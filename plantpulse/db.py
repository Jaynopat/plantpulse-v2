"""Database access for the decision service, as the least-privilege role pp_api. Phase 3.

Rules (CLAUDE.md section 6):
- autocommit, SET TIME ZONE 'UTC';
- NEVER crash the service on a database error: log it, drop the connection, and try to
  reconnect on the next call. Scoring keeps working while the database is down.
pp_api can read reference data (not failures), telemetry, predictions, alerts and audit_log, and write
alerts, alert_feedback, audit_log and drift_metrics - nothing else (db/init/002_roles.sh).
"""

from __future__ import annotations

import json
import logging

import pandas as pd
import psycopg2

from plantpulse.alerting import Alert
from plantpulse.features import RefData, to_ns

log = logging.getLogger("plantpulse.db")


def _ts(ns: int | None):
    """int64 ns -> timezone-aware datetime (psycopg2 stores it as timestamptz)."""
    return None if ns is None else pd.Timestamp(int(ns), tz="UTC").to_pydatetime()


class Database:
    def __init__(self, params: dict):
        self.params = params
        self._conn = None

    def _connection(self):
        if self._conn is None or self._conn.closed:
            self._conn = psycopg2.connect(**self.params)
            self._conn.autocommit = True
            with self._conn.cursor() as cur:
                cur.execute("SET TIME ZONE 'UTC'")
        return self._conn

    def run(self, sql: str, args=(), fetch: bool = False):
        """Execute one statement. Returns rows if fetch, True on success, None on any DB error."""
        try:
            with self._connection().cursor() as cur:
                cur.execute(sql, args)
                return cur.fetchall() if fetch else True
        except psycopg2.Error as exc:
            log.warning("database error (service continues): %s", str(exc).strip().splitlines()[0])
            try:
                if self._conn is not None:
                    self._conn.close()
            except psycopg2.Error:
                pass
            self._conn = None
            return None

    def ping(self) -> bool:
        return self.run("SELECT 1", fetch=True) is not None

    # ---------------------------------------------------------------- reads
    def load_reference(self) -> RefData | None:
        machines = self.run("SELECT machine_id, model, age FROM machines", fetch=True)
        maint = self.run("SELECT event_time, machine_id, comp FROM maintenance", fetch=True)
        errors = self.run("SELECT event_time, machine_id, error_id FROM errors", fetch=True)
        if machines is None or maint is None or errors is None:
            return None
        return RefData(pd.DataFrame(machines, columns=["machine_id", "model", "age"]),
                       pd.DataFrame(maint, columns=["event_time", "machine_id", "comp"]),
                       pd.DataFrame(errors, columns=["event_time", "machine_id", "error_id"]))

    def recent_telemetry(self, hours: int) -> list[tuple]:
        """Accepted readings from the last `hours` before each machine's NEWEST reading
        (the replay clock is 2015, so 'recent' cannot mean now()).
        Only readings stored since the last /admin/reset count: each reset starts a new replay of
        the same 2015 period, so rows from earlier replays would otherwise look 'newer' than the
        live data and every new reading would be rejected as OUT_OF_ORDER."""
        rows = self.run(
            "WITH session AS (SELECT * FROM telemetry WHERE data_quality IN ('OK', 'SUSPECT') AND ingested_at >= "
            "  COALESCE((SELECT max(at) FROM audit_log WHERE action = 'reset'), '-infinity'::timestamptz)) "
            "SELECT t.machine_id, t.event_time, t.msg_id, t.volt, t.rotate, t.pressure, t.vibration "
            "FROM session t JOIN (SELECT machine_id, max(event_time) AS newest FROM session "
            "GROUP BY machine_id) m USING (machine_id) "
            "WHERE t.event_time > m.newest - make_interval(hours => %s) "
            "ORDER BY t.machine_id, t.event_time", (int(hours),), fetch=True)
        return rows or []

    def open_alerts(self) -> list[Alert]:
        rows = self.run("SELECT alert_id, machine_id, component, severity, status, opened_at, peak_risk, "
                        "model_version, reason, last_event FROM alerts WHERE status IN ('open', 'confirmed')",
                        fetch=True) or []
        out = []
        for r in rows:
            opened, last = to_ns([r[5], r[9] or r[5]])
            out.append(Alert(alert_id=str(r[0]), machine_id=int(r[1]), component=r[2], severity=r[3], status=r[4],
                             opened_at=int(opened), peak_risk=float(r[6] or 0), model_version=r[7] or "",
                             reason=r[8] or "", last_event=int(last)))
        return out

    # ---------------------------------------------------------------- writes
    def insert_alert(self, a: Alert) -> None:
        self.run("INSERT INTO alerts (alert_id, machine_id, component, severity, status, opened_at, peak_risk, "
                 "model_version, reason, last_event) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                 (a.alert_id, a.machine_id, a.component, a.severity, a.status, _ts(a.opened_at), a.peak_risk,
                  a.model_version, a.reason, _ts(a.last_event)))

    def update_alert(self, a: Alert) -> None:
        self.run("UPDATE alerts SET component=%s, severity=%s, status=%s, peak_risk=%s, reason=%s, last_event=%s, "
                 "closed_at=%s, updated_at=now() WHERE alert_id=%s",
                 (a.component, a.severity, a.status, a.peak_risk, a.reason, _ts(a.last_event), _ts(a.closed_at),
                  a.alert_id))

    def close_open_alerts(self, reason: str) -> None:
        self.run("UPDATE alerts SET status='closed', closed_at=last_event, reason=%s, updated_at=now() "
                 "WHERE status IN ('open', 'confirmed')", (reason,))

    def insert_feedback(self, alert_id: str, action: str, actor: str, comment: str | None) -> None:
        self.run("INSERT INTO alert_feedback (alert_id, action, actor, comment) VALUES (%s,%s,%s,%s)",
                 (alert_id, action, actor, comment))

    def audit(self, actor: str, action: str, detail: dict) -> None:
        self.run("INSERT INTO audit_log (actor, action, detail) VALUES (%s,%s,%s::jsonb)",
                 (actor, action, json.dumps(detail, default=str)))
