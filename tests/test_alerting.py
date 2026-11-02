"""Alert lifecycle tests: persistence + dedup, interrupted streak, escalate, update, close with
hysteresis, SUSPECT can't open, maintenance suppression, dismiss suppression, confirm. Phase 3."""

from __future__ import annotations

import pytest

from plantpulse.alerting import AlertManager
from plantpulse.config import load_config
from plantpulse.features import HOUR_NS, to_ns

COMPS = ["comp1", "comp2", "comp3", "comp4"]
WARN = {c: 0.10 for c in COMPS}            # warning threshold 0.10 -> "cool" below 0.07
T0 = int(to_ns(["2015-06-01 00:00"])[0])


@pytest.fixture
def am() -> AlertManager:
    return AlertManager(load_config()["alerting"])


def step(am, hour, severity="WARNING", p=0.20, dq="OK", anomaly=False, maint=None, mid=1):
    risks = {c: (p if c == "comp1" else 0.0) for c in COMPS}
    return am.process(machine_id=mid, t_ns=T0 + hour * HOUR_NS, severity=severity, component="comp1",
                      failure_risk=p, risks=risks, warnings=WARN, anomaly=anomaly, dq_status=dq, drivers=[],
                      model_version="test", reason="test", last_maintenance_ns=maint)


def test_persistence_opens_exactly_once(am):
    actions = [step(am, h)["action"] for h in range(6)]
    assert actions == ["none", "none", "open", "none", "none", "none"]
    assert len(am.open_alerts()) == 1


def test_open_notifies_and_returns_full_decision(am):
    step(am, 0)
    step(am, 1)
    d = step(am, 2)
    assert d["action"] == "open" and d["notify"] is True
    assert {"alert_id", "severity", "component", "status", "peak_risk", "reason", "drivers"} <= set(d)


def test_interrupted_streak_does_not_open(am):
    actions = [step(am, 0)["action"], step(am, 1)["action"],
               step(am, 2, severity="NONE", p=0.05)["action"],
               step(am, 3)["action"], step(am, 4)["action"]]
    assert "open" not in actions
    assert step(am, 5)["action"] == "open"


def test_escalate_update_and_close_with_hysteresis(am):
    for h in range(3):
        step(am, h)
    d = step(am, 3, severity="CRITICAL", p=0.30)
    assert d["action"] == "escalate" and d["notify"] is True and d["severity"] == "CRITICAL"
    d = step(am, 4, severity="CRITICAL", p=0.33)
    assert d["action"] == "update" and d["notify"] is False and d["peak_risk"] == pytest.approx(0.33)
    # 0.08 is below warning (0.10) but above 0.7 x warning (0.07): NOT cool -> stays open
    assert [step(am, h, severity="NONE", p=0.08)["action"] for h in range(5, 10)] == ["none"] * 5
    # three cool readings close it
    assert [step(am, h, severity="NONE", p=0.05)["action"] for h in range(10, 13)] == ["none", "none", "close"]
    assert am.open_alerts() == []


def test_vibration_anomaly_keeps_alert_open(am):
    for h in range(3):
        step(am, h)
    assert [step(am, h, severity="INFO", p=0.01, anomaly=True)["action"] for h in range(3, 8)] == ["none"] * 5


def test_suspect_readings_never_open(am):
    assert [step(am, h, dq="SUSPECT")["action"] for h in range(6)] == ["none"] * 6
    # SUSPECT resets the streak: OK, SUSPECT, OK, OK -> no alert yet; one more OK -> open
    acts = [step(am, 6)["action"], step(am, 7, dq="SUSPECT")["action"], step(am, 8)["action"], step(am, 9)["action"]]
    assert "open" not in acts
    assert step(am, 10)["action"] == "open"


def test_maintenance_suppresses_for_6_hours(am):
    maint = T0 + 1 * HOUR_NS
    acts = [step(am, h, maint=maint)["action"] for h in range(2, 8)]
    # streak complete at hour 4 (3 h after maintenance) -> suppressed until 6 h have passed (hour 7)
    assert acts == ["none", "none", "suppressed", "suppressed", "suppressed", "open"]


def test_dismiss_closes_and_suppresses_24_event_hours(am):
    for h in range(3):
        step(am, h)
    alert_id = am.open_alerts()[0].alert_id
    a = am.feedback(alert_id, "dismiss")
    assert a.status == "closed" and am.open_alerts() == []
    acts = [step(am, h)["action"] for h in range(3, 26)]          # within 24 h of hour 2
    assert "open" not in acts and acts[-1] == "suppressed"
    assert step(am, 26)["action"] == "open"                      # 24 h after the dismissal


def test_confirm_marks_confirmed_and_alert_still_closes(am):
    for h in range(3):
        step(am, h)
    alert_id = am.open_alerts()[0].alert_id
    assert am.feedback(alert_id, "confirm").status == "confirmed"
    assert step(am, 3)["action"] == "none"                         # still the same open alert
    acts = [step(am, h, severity="NONE", p=0.01)["action"] for h in range(4, 7)]
    assert acts[-1] == "close"


def test_feedback_unknown_alert_returns_none(am):
    assert am.feedback("00000000-0000-0000-0000-000000000000", "confirm") is None


def test_machines_are_independent(am):
    for h in range(3):
        step(am, h, mid=1)
    assert step(am, 3, mid=2)["action"] == "none"
    assert len(am.open_alerts()) == 1
