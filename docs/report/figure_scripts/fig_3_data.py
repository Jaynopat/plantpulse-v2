"""Draw the data-split timeline and the failures-per-month chart for chapter 3.

Thesis figures: fig_3_2_split_timeline.png (2015 timeline: train / validation / test with the 24 h
embargo gaps and row counts per split) and fig_3_3_failures_by_month.png (failures per month per
component for 2015, test period shaded).
Report material (thesis), not part of the running system.

Sources: config/plantpulse.yaml (train_end, val_end, embargo_hours); models/20261102-005351-v2/
metadata.json "splits" (the same numbers training wrote into report.md: from/to/rows/positives per
split); data/PdM_failures.csv.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fig_3_data.py
"""

from __future__ import annotations

import json

import matplotlib.dates as mdates
import pandas as pd

from _style import BLUE, COMP_STYLE, GREY, INK, MUTED, NAVY, ORANGE, PROD, ROOT, plt, save

from plantpulse.config import load_config  # noqa: E402


def split_timeline() -> None:
    cfg = load_config()
    d = cfg["data"]
    meta = json.loads((ROOT / "models" / PROD / "metadata.json").read_text(encoding="utf-8"))
    sp = meta["splits"]
    emb = pd.Timedelta(hours=d["embargo_hours"])
    train_end, val_end = pd.Timestamp(d["train_end"]), pd.Timestamp(d["val_end"])
    t0 = pd.Timestamp(sp["train (after down-sampling)"]["from"])
    t1 = pd.Timestamp(sp["test"]["to"]) + pd.Timedelta(hours=1)
    segs = [
        ("Train", t0, train_end - emb, BLUE, "", sp["train (after down-sampling)"]),
        ("Validation", train_end, val_end - emb, ORANGE, "///", sp["validation"]),
        ("Test", val_end, t1, NAVY, "", sp["test"]),
    ]
    fig, ax = plt.subplots(figsize=(6.5, 2.4))
    for name, a, b, col, hatch, s in segs:
        ax.barh(0, b - a, left=a, height=0.5, color=col, hatch=hatch, edgecolor="white", linewidth=1)
        mid = a + (b - a) / 2
        ax.text(mid, 0, name, ha="center", va="center", fontsize=9.5, fontweight="bold",
                color="white" if col != ORANGE else INK,
                bbox=dict(boxstyle="round,pad=0.15", fc=col, ec="none") if hatch else None)
        extra = "\n(healthy rows down-\nsampled to 20%)" if name == "Train" else ""
        ax.text(mid, -0.34, f"{s['from'][:10]}\nto {s['to'][:10]}\n{s['rows']:,} rows{extra}", ha="center",
                va="top", fontsize=7.5, color=INK, linespacing=1.25)
    for e in (train_end - emb, val_end - emb):
        ax.axvspan(e, e + emb, ymin=0.33, ymax=0.62, color="white", lw=0)
        ax.axvline(e + emb / 2, ymin=0.33, ymax=0.62, color=GREY, lw=2.5)
        ax.annotate(f"{d['embargo_hours']} h\nembargo", xy=(e + emb / 2, 0.27),
                    xytext=(e + emb / 2, 0.8), ha="center", va="bottom", fontsize=7.5, color=MUTED,
                    arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=0.8, mutation_scale=7))
    ax.set_ylim(-1.25, 1.25)
    ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", visible=False)
    ax.set_xlim(pd.Timestamp("2014-12-25"), pd.Timestamp("2016-01-08"))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.set_xlabel("2015 (event time, UTC)")
    save(fig, "fig_3_2_split_timeline.png")


def failures_by_month() -> None:
    cfg = load_config()
    f = pd.read_csv(ROOT / "data" / "PdM_failures.csv", parse_dates=["datetime"])
    f["month"] = f["datetime"].dt.to_period("M")
    tab = f.groupby(["month", "failure"]).size().unstack(fill_value=0)
    months = pd.period_range("2015-01", "2015-12", freq="M")
    tab = tab.reindex(months, fill_value=0)
    x = range(len(months))
    fig, ax = plt.subplots(figsize=(6.5, 3.3))
    val_end = pd.Period(cfg["data"]["val_end"][:7], freq="M")
    i0 = list(months).index(val_end)
    ax.axvspan(i0 - 0.5, len(months) - 0.5, color=GREY, alpha=0.18, lw=0)
    ax.text(i0 + 0.5, 0.985, f"test period\n(from {cfg['data']['val_end']})", transform=ax.get_xaxis_transform(),
            ha="center", va="top", fontsize=8, color=MUTED)
    for c in tab.columns:
        st = COMP_STYLE[c]
        ax.plot(list(x), tab[c].to_numpy(), color=st["color"], ls=st["ls"], marker=st["marker"], ms=5,
                mec="white", mew=0.6, label=f"{c} ({int(tab[c].sum())} in 2015)")
    ax.set_xticks(list(x), [m.strftime("%b") for m in months])
    ax.set_ylabel("Failures per month (100 machines)")
    ax.set_xlabel("2015")
    ax.set_ylim(0, tab.to_numpy().max() * 1.25)
    ax.set_xlim(-0.5, len(months) - 0.5)
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.17), handlelength=2.2, columnspacing=0.9,
              fontsize=7.8)
    save(fig, "fig_3_3_failures_by_month.png")


if __name__ == "__main__":
    split_timeline()
    failures_by_month()
