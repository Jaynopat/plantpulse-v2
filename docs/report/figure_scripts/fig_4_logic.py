"""Draw the alert state machine and the data-quality gate decision flow for chapter 4.

Thesis figures: fig_4_3_alert_state_machine.png (per-machine alert lifecycle as implemented in
plantpulse/alerting.py AlertManager.process() / feedback()) and fig_4_4_dq_gate.png (the
OK / SUSPECT / BAD decision of plantpulse/dataquality.py DataQualityGate.check(), flag names exactly as
in the code).
Report material (thesis), not part of the running system.

Parameter values are read from config/plantpulse.yaml (alerting, api.recent_msg_ids) and from the
production model's metadata.json quality_limits (stuck_n, max_gap_h), so the figure matches the running
configuration. Where the code is more specific than the CLAUDE.md description, the code is drawn (see the
notes in docs/report/figures/FIGURES.md). Drawn with matplotlib patches because no Mermaid renderer was
available.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fig_4_logic.py
"""

from __future__ import annotations

import json

from matplotlib.patches import Polygon

from _diagram import LIGHT, arrow, box, canvas
from _style import BAD, BLUE, GOOD, INK, MUTED, NAVY, PROD, ROOT, WARN, save

from plantpulse.config import load_config  # noqa: E402

FS = 7.2


def state_machine() -> None:
    a = load_config()["alerting"]
    pn, cn, hr = a["persistence_n"], a["close_n"], a["hysteresis_ratio"]
    sm, sd, ud = a["suppress_after_maintenance_h"], a["dismiss_suppress_h"], a["update_min_risk_delta"]
    W, H = 6.5, 5.1
    fig, ax = canvas(W, H)
    st = dict(fc="white", fs=8, bold_first=True)
    no = box(ax, 0.15, 4.1, 1.55, 0.8, "NO ALERT\nstreak = 0", ec=MUTED, **st)
    pe = box(ax, 2.55, 4.1, 1.7, 0.8, f"PENDING\nstreak 1..{pn - 1} of {pn}", ec=WARN, **st)
    su = box(ax, 4.85, 4.0, 1.55, 1.0, "SUPPRESSED\nno alert opened;\nstreak kept, re-checked\non the next reading",
             ec=MUTED, ls="--", fc=LIGHT["grey"], fs=7.5, bold_first=True)
    op = box(ax, 2.55, 1.75, 1.7, 0.85, "OPEN\none per machine", ec=BAD, **st)
    co = box(ax, 4.85, 1.75, 1.55, 0.85, "CONFIRMED\nby technician,\nstill open", ec=NAVY, **st)
    cl = box(ax, 0.15, 1.75, 1.55, 0.85, "CLOSED\nalert ends;\nmachine resets", ec=GOOD, **st)

    # NO <-> PENDING
    arrow(ax, (no[0] + no[2], 4.65), (pe[0], 4.65))
    ax.text(2.12, 4.69, ">= WARNING\nand data OK", ha="center", va="bottom", fontsize=FS, linespacing=1.05)
    arrow(ax, (pe[0], 4.35), (no[0] + no[2], 4.35))
    ax.text(2.12, 4.31, "below WARNING\nor SUSPECT", ha="center", va="top", fontsize=FS, linespacing=1.05)
    # PENDING -> SUPPRESSED
    arrow(ax, (pe[0] + pe[2], 4.5), (su[0], 4.5))
    ax.text(4.55, 4.54, f"reading {pn},\nbut ...", ha="center", va="bottom", fontsize=FS, linespacing=1.05)
    ax.text(5.62, 3.93, f"... dismissed < {sd:g} event-h ago,\nor maintenance < {sm:g} h ago", ha="center", va="top",
            fontsize=FS, linespacing=1.05)
    # PENDING -> OPEN
    arrow(ax, (3.4, pe[1]), (3.4, op[1] + op[3]), color=BAD, lw=1.3)
    ax.text(3.47, 3.4, f"reading {pn} in a row at >= WARNING\nwith data OK, not suppressed:\nopen, NOTIFY (e-mail)",
            ha="left", va="center", fontsize=FS, linespacing=1.05)
    # self loops on OPEN / CONFIRMED (drawn below the boxes)
    for b in (op, co):
        arrow(ax, (b[0] + 0.35, b[1]), (b[0] + b[2] - 0.35, b[1]), rad=0.9, lw=0.9)
    ax.text(op[0] + op[2] / 2, op[1] - 0.5, f"escalate: severity rises -> NOTIFY\nupdate: risk >= peak + {ud:g}\n"
            "otherwise: no action", ha="center", va="top", fontsize=FS, linespacing=1.1)
    ax.text(co[0] + co[2] / 2, co[1] - 0.5, "escalate / update\nas for OPEN", ha="center", va="top", fontsize=FS,
            linespacing=1.1)
    # OPEN -> CONFIRMED
    arrow(ax, (op[0] + op[2], 2.17), (co[0], 2.17), color=NAVY)
    ax.text(4.55, 2.21, "technician\nconfirms", ha="center", va="bottom", fontsize=FS, linespacing=1.05)
    # OPEN -> CLOSED
    arrow(ax, (op[0], 2.3), (cl[0] + cl[2], 2.3), color=GOOD, lw=1.3)
    ax.text(2.12, 2.34, f"{cn} cool\nreadings", ha="center", va="bottom", fontsize=FS, linespacing=1.05)
    arrow(ax, (op[0], 1.95), (cl[0] + cl[2], 1.95), color=GOOD, ls="--")
    ax.text(2.12, 1.91, "technician\ndismisses", ha="center", va="top", fontsize=FS, linespacing=1.05)
    # CONFIRMED -> CLOSED, routed along the top of the boxes
    ax.plot([co[0] + co[2] / 2, co[0] + co[2] / 2, 0.92], [co[1] + co[3], 3.05, 3.05], color=GOOD, lw=1.0)
    arrow(ax, (0.92, 3.05), (0.92, cl[1] + cl[3]), color=GOOD)
    ax.text(1.0, 3.09, f"{cn} cool readings, or dismiss (from CONFIRMED)", ha="left", va="bottom", fontsize=FS)
    # CLOSED -> NO ALERT
    arrow(ax, (0.5, cl[1] + cl[3]), (0.5, no[1]), color=MUTED)
    ax.text(0.43, 3.55, "streak 0", ha="right", va="center", fontsize=FS, rotation=90)
    ax.text(0.15, 0.12,
            f"cool reading = every component risk < {hr:g} x its warning threshold AND no vibration anomaly (|z| < 3);\n"
            f"one non-cool reading resets the cool count.  Dismiss also blocks new alerts for {sd:g} event-hours.\n"
            "BAD readings never reach the alert logic; SUSPECT readings reset the opening streak but count as cool.\n"
            "Values from config/plantpulse.yaml; logic from plantpulse/alerting.py.",
            ha="left", va="bottom", fontsize=6.8, color=MUTED, linespacing=1.15)
    save(fig, "fig_4_3_alert_state_machine.png")


def diamond(ax, cx, cy, w, h, text, ec=INK):
    ax.add_patch(Polygon([(cx - w / 2, cy), (cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2)], closed=True,
                         fc="white", ec=ec, lw=1.0, zorder=3))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=FS, zorder=4)


def table(ax, x, y, w, h, title, rows, fc, ec):
    """Box with a bold title and a two-column (flag name | meaning) list."""
    box(ax, x, y, w, h, "", fc=fc, ec=ec)
    ax.text(x + 0.12, y + h - 0.13, title, ha="left", va="top", fontsize=7.5, fontweight="bold", zorder=5)
    yy = y + h - 0.4
    for name, desc in rows:
        ax.text(x + 0.12, yy, name, ha="left", va="top", fontsize=6.9, family="DejaVu Sans Mono", zorder=5)
        ax.text(x + 1.45, yy, desc, ha="left", va="top", fontsize=7.0, zorder=5, linespacing=1.1)
        yy -= 0.125 * (desc.count("\n") + 1) + 0.12
    return (x, y, w, h)


def dq_gate() -> None:
    cfg = load_config()
    q = json.loads((ROOT / "models" / PROD / "metadata.json").read_text(encoding="utf-8"))["quality_limits"]
    n_ids = cfg["api"]["recent_msg_ids"]
    dqc = cfg["data_quality"]
    W, H = 6.5, 6.5
    fig, ax = canvas(W, H)
    inp = box(ax, 0.3, 5.85, 3.9, 0.5, "Reading\nmachine_id, msg_id, event_time, volt / rotate / pressure / vibration",
              fc="white", fs=7.5, bold_first=True)
    s1 = table(ax, 0.3, 4.05, 3.9, 1.45, "BAD checks (all evaluated; every hit adds a flag)", [
        ("MISSING_<sensor>", "value missing or not a finite number"),
        ("DUPLICATE_MSG_ID", f"msg_id among this machine's last {n_ids}"),
        ("OUT_OF_ORDER", "event_time <= last accepted reading"),
        ("RANGE_<sensor>", "outside learned lo / hi: train 0.1th-99.9th\n"
                           f"percentile, widened by {dqc['range_margin']:.0%} of the range")], LIGHT["red"], BAD)
    diamond(ax, 2.25, 3.55, 1.5, 0.62, "any BAD flag?")
    s2 = table(ax, 0.3, 1.55, 3.9, 1.45, "SUSPECT checks (only if no BAD flag)", [
        ("GAP", f"more than {q['max_gap_h']:g} h since the last accepted reading"),
        ("STEP_<sensor>", "|change| > learned max_step (99.9th pct of\n"
                          f"hourly change x {dqc['step_multiplier']:g}); skipped after a GAP"),
        ("STUCK_<sensor>", f"same value {q['stuck_n']} readings in a row"),
        ("UNKNOWN_MACHINE", "no machine metadata in reference data")], LIGHT["warn"], WARN)
    diamond(ax, 2.25, 1.05, 1.6, 0.62, "any SUSPECT flag?")
    bad = box(ax, 4.6, 3.15, 1.8, 0.8, "BAD\nnot scored, not added to\nhistory, gate memory\nunchanged", fc="white",
              ec=BAD, fs=7.2, bold_first=True, lw=1.4)
    sus = box(ax, 4.6, 0.65, 1.8, 0.8, "SUSPECT\nscored, but can never\ncount toward opening\nan alert", fc="white",
              ec=WARN, fs=7.2, bold_first=True, lw=1.4)
    ok = box(ax, 0.55, 0.12, 1.25, 0.55, "OK\nscored; counts\ntoward alerts", fc="white", ec=GOOD, fs=7.2,
             bold_first=True, lw=1.4)
    arrow(ax, (2.25, inp[1]), (2.25, s1[1] + s1[3]))
    arrow(ax, (2.25, s1[1]), (2.25, 3.55 + 0.31))
    arrow(ax, (3.0, 3.55), (bad[0], 3.55), color=BAD)
    ax.text(3.8, 3.59, "yes", ha="center", va="bottom", fontsize=FS)
    arrow(ax, (2.25, 3.55 - 0.31), (2.25, s2[1] + s2[3]))
    ax.text(2.32, 3.13, "no", ha="left", va="center", fontsize=FS)
    arrow(ax, (2.25, s2[1]), (2.25, 1.05 + 0.31))
    arrow(ax, (3.05, 1.05), (sus[0], 1.05), color=WARN)
    ax.text(3.8, 1.09, "yes", ha="center", va="bottom", fontsize=FS)
    ax.plot([1.45, 1.17], [1.05, 1.05], color=INK, lw=1.0)
    arrow(ax, (1.17, 1.05), (1.17, ok[1] + ok[3]), color=GOOD)
    ax.text(1.3, 1.09, "no", ha="center", va="bottom", fontsize=FS)
    ax.text(2.0, 0.4, "OK and SUSPECT readings update the gate memory\n(last time, last values, stuck counts, "
            f"last {n_ids} msg_ids)", ha="left", va="center", fontsize=6.8, color=MUTED, linespacing=1.1)
    _ = BLUE
    save(fig, "fig_4_4_dq_gate.png")


if __name__ == "__main__":
    state_machine()
    dq_gate()
