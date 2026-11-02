"""Data-quality gate tests: OK, BAD (range, duplicate, out-of-order, NaN/missing), SUSPECT
(step, gap, stuck, unknown machine). Phase 3."""

from __future__ import annotations

import math

from plantpulse.dataquality import BAD, OK, SUSPECT, DataQualityGate
from plantpulse.features import HOUR_NS, to_ns

LIMITS = {
    "sensors": {"volt": {"lo": 100.0, "hi": 250.0, "max_step": 30.0},
                "rotate": {"lo": 200.0, "hi": 700.0, "max_step": 150.0},
                "pressure": {"lo": 50.0, "hi": 150.0, "max_step": 30.0},
                "vibration": {"lo": 10.0, "hi": 80.0, "max_step": 15.0}},
    "stuck_n": 6,
    "max_gap_h": 2,
}
T0 = int(to_ns(["2015-01-01 00:00"])[0])


def v(i: int = 0, **override) -> dict:
    """Normal values that change a little every reading (so nothing looks stuck)."""
    base = {"volt": 170.0 + i * 0.5, "rotate": 450.0 + i, "pressure": 100.0 + i * 0.3, "vibration": 40.0 + i * 0.2}
    base.update(override)
    return base


def gate(**kw) -> DataQualityGate:
    return DataQualityGate(LIMITS, **kw)


def test_normal_reading_is_ok():
    g = gate()
    assert g.check(1, "a", T0, v()) == (OK, [])
    assert g.check(1, "b", T0 + HOUR_NS, v(1)) == (OK, [])


def test_out_of_range_is_bad_and_not_remembered():
    g = gate()
    g.check(1, "a", T0, v())
    status, flags = g.check(1, "b", T0 + HOUR_NS, v(1, volt=400.0))
    assert status == BAD and flags == ["RANGE_volt"]
    # the BAD reading did not move the clock: the next hour is not a gap and not out of order
    assert g.check(1, "c", T0 + 2 * HOUR_NS, v(2)) == (OK, [])


def test_duplicate_msg_id_is_bad():
    g = gate()
    g.check(1, "a", T0, v())
    status, flags = g.check(1, "a", T0 + HOUR_NS, v(1))
    assert status == BAD and "DUPLICATE_MSG_ID" in flags


def test_out_of_order_and_same_time_are_bad():
    g = gate()
    g.check(1, "a", T0 + 5 * HOUR_NS, v())
    assert g.check(1, "b", T0 + 4 * HOUR_NS, v(1)) == (BAD, ["OUT_OF_ORDER"])
    assert g.check(1, "c", T0 + 5 * HOUR_NS, v(1)) == (BAD, ["OUT_OF_ORDER"])


def test_nan_and_missing_are_bad():
    g = gate()
    assert g.check(1, "a", T0, v(vibration=math.nan)) == (BAD, ["MISSING_vibration"])
    assert g.check(1, "b", T0, v(volt=None)) == (BAD, ["MISSING_volt"])
    assert g.check(1, "c", T0, v(pressure=math.inf)) == (BAD, ["MISSING_pressure"])


def test_big_step_is_suspect():
    g = gate()
    g.check(1, "a", T0, v())
    status, flags = g.check(1, "b", T0 + HOUR_NS, v(1, volt=210.0))   # +39.5 > max_step 30
    assert status == SUSPECT and flags == ["STEP_volt"]


def test_gap_is_suspect_and_step_not_judged_across_a_gap():
    g = gate()
    g.check(1, "a", T0, v())
    status, flags = g.check(1, "b", T0 + 3 * HOUR_NS, v(1, volt=210.0))   # 3 h > max_gap 2 h
    assert status == SUSPECT and flags == ["GAP"]


def test_stuck_sensor_is_suspect():
    g = gate()
    results = [g.check(1, f"m{i}", T0 + i * HOUR_NS, v(i, vibration=42.0)) for i in range(6)]
    assert [r[0] for r in results[:5]] == [OK] * 5
    assert results[5] == (SUSPECT, ["STUCK_vibration"])


def test_unknown_machine_is_suspect():
    assert gate().check(99, "a", T0, v(), known_machine=False) == (SUSPECT, ["UNKNOWN_MACHINE"])


def test_msg_id_memory_is_bounded_per_machine():
    g = gate(recent_msg_ids=3)
    for i in range(4):
        g.check(1, f"m{i}", T0 + i * HOUR_NS, v(i))
    assert g.check(1, "m0", T0 + 4 * HOUR_NS, v(4))[0] == OK     # forgotten (only last 3 kept)
    assert g.check(1, "m3", T0 + 5 * HOUR_NS, v(5))[0] == BAD    # still remembered
    assert g.check(2, "m3", T0, v())[0] == OK                    # other machine, own memory
