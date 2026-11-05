"""Draw the ablation comparison and the machine 37 alert timeline for chapter 5.

Thesis figures: fig_5_3_ablation.png (left: test PR-AUC per component; right: false-alarm episodes per
machine-month per component; for the three trained runs) and fig_5_5_m037_timeline.png (M037 comp4
risk around the 2015-12-15 comp4 failure, warning threshold, alert opened time, failure time, lead time).
Report material (thesis), not part of the running system.

Sources: models/20261102-005351-v2, 20261102-005437-v1 and 20261102-005515-v2-nomono /metadata.json
(metrics_test.<comp>.pr_auc and .false_alarms_per_machine_month - the numbers in each report.md);
docs/report/data/m037_alert.json (exported from TimescaleDB by export_m037_alert.py) and the production
metadata.json thresholds. The M037 alert drawn is the one created during the same replay as the stored
predictions (alerts.created_at inside the predictions' ingested_at range); earlier replays opened
the same alert again and are listed in m037_alert.json.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fig_5_results.py
"""

from __future__ import annotations

import json

import matplotlib.dates as mdates
import numpy as np
import pandas as pd

from _style import BAD, BLUE, COMP_STYLE, DATA, GREY, INK, MUTED, NAVY, ORANGE, PROD, ROOT, WARN, plt, save

RUNS = [("20261102-005351-v2", "v2 monotone (production)", BLUE, "", "o"),
        ("20261102-005515-v2-nomono", "v2 unconstrained", ORANGE, "///", "s"),
        ("20261102-005437-v1", "v1 features (ablation)", GREY, "...", "^")]
COMPS = ["comp1", "comp2", "comp3", "comp4"]


def ablation() -> dict:
    metas = {v: json.loads((ROOT / "models" / v / "metadata.json").read_text(encoding="utf-8")) for v, *_ in RUNS}
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 3.4))
    x = np.arange(len(COMPS))
    w = 0.26
    used = {}
    for k, (v, label, col, hatch, _) in enumerate(RUNS):
        mt = metas[v]["metrics_test"]
        pr = [mt[c]["pr_auc"] for c in COMPS]
        fa = [mt[c]["false_alarms_per_machine_month"] for c in COMPS]
        used[v] = {"pr_auc": dict(zip(COMPS, pr)), "false_alarms_per_machine_month": dict(zip(COMPS, fa))}
        for ax, vals, fmt in ((axes[0], pr, "{:.2f}"), (axes[1], fa, "{:.2f}")):
            ax.bar(x + (k - 1) * w, vals, w * 0.92, color=col, hatch=hatch, edgecolor="white", linewidth=0.6,
                   label=label)
            for xi, val in zip(x + (k - 1) * w, vals):
                ax.text(xi, val, fmt.format(val), ha="center", va="bottom", fontsize=6, color=INK, rotation=90)
    axes[0].set(ylabel="PR-AUC (test)", ylim=(0, 1.18), title="Ranking quality")
    axes[1].set(ylabel="False-alarm episodes per machine-month", title="False alarms (test)")
    axes[1].set_ylim(0, max(max(u["false_alarms_per_machine_month"].values()) for u in used.values()) * 1.3)
    for ax in axes:
        ax.set_xticks(x, COMPS)
        ax.grid(axis="x", visible=False)
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, ncol=3, loc="lower center", bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    save(fig, "fig_5_3_ablation.png")
    return used


def m037() -> dict:
    d = json.loads((DATA / "m037_alert.json").read_text(encoding="utf-8"))
    meta = json.loads((ROOT / "models" / PROD / "metadata.json").read_text(encoding="utf-8"))
    p = pd.DataFrame(d["predictions"])
    p["t"] = pd.to_datetime(p["event_time"], utc=True).dt.tz_localize(None)
    ing = pd.to_datetime(p["ingested_at"], utc=True)
    same = [a for a in d["alerts"] if a["component"] == "comp4"
            and ing.min() <= pd.Timestamp(a["created_at"]) <= ing.max() + pd.Timedelta(minutes=5)]
    assert len(same) == 1, f"expected one comp4 alert from the exported replay, found {len(same)}"
    alert = same[0]
    opened = pd.Timestamp(alert["opened_at"]).tz_convert(None)
    fail = pd.Timestamp(next(f["event_time"] for f in d["failures"] if f["failure"] == "comp4")).tz_convert(None)
    warn = meta["thresholds"]["comp4"]["warning"]
    crit = meta["thresholds"]["comp4"]["critical"]
    first_warn = p.loc[p["risk_comp4"] >= warn, "t"].min()
    lead = (fail - opened) / pd.Timedelta(hours=1)
    lead_first = (fail - first_warn) / pd.Timedelta(hours=1)

    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    for c in ["comp1", "comp2", "comp3"]:
        st = COMP_STYLE[c]
        ax.plot(p["t"], p[f"risk_{c}"], color=st["color"], ls=st["ls"], lw=1.0, alpha=0.45, label=f"{c} risk")
    ax.plot(p["t"], p["risk_comp4"], color=NAVY, lw=2.0, marker="o", ms=3, label="comp4 risk")
    ax.axhline(warn, color=WARN, ls="--", lw=1.1)
    ax.text(p["t"].min(), warn + 0.02, f"comp4 warning threshold {warn:g}"
            + (f" (= critical {crit:g})" if crit == warn else ""), fontsize=7.5, color=WARN, va="bottom")
    ax.axvline(opened, color=ORANGE, lw=1.4, ls="-.")
    ax.axvline(fail, color=BAD, lw=1.6)
    ax.text(opened, 1.11, f"alert opened\n{opened:%d %b %H:%M}", ha="right", va="bottom", fontsize=7.5,
            color=INK)
    ax.text(fail, 1.11, f"comp4 failure\n{fail:%d %b %H:%M}", ha="left", va="bottom", fontsize=7.5, color=INK)
    ax.annotate("", xy=(fail, 0.55), xytext=(opened, 0.55),
                arrowprops=dict(arrowstyle="<->", color=INK, lw=1.0))
    ax.text(opened + (fail - opened) / 2, 0.58, f"lead time {lead:g} h", ha="center", va="bottom", fontsize=8.5,
            color=INK, bbox=dict(fc="white", ec="none", pad=1))
    ax.set_ylim(-0.03, 1.1)
    ax.set_ylabel("Calibrated failure probability (24 h)")
    ax.set_xlabel("Event time (UTC), December 2015")
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0, 12]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b\n%H:%M"))
    ax.legend(loc="center left", fontsize=7.5, handlelength=2.6)
    save(fig, "fig_5_5_m037_timeline.png")
    return {"alert_id": alert["alert_id"], "alert_opened": str(opened), "alert_closed": alert["closed_at"],
            "alert_severity": alert["severity"], "failure_time": str(fail), "lead_time_h": lead,
            "first_reading_at_warning": str(first_warn), "lead_from_first_warning_reading_h": lead_first,
            "warning_threshold": warn, "critical_threshold": crit}


if __name__ == "__main__":
    print(json.dumps(ablation(), indent=1))
    print(json.dumps(m037(), indent=1))
