"""Draw the security / robustness experiment figures for chapter 7.

Thesis figures: fig_7_1_spoofing.png (blocked or not, per attack ID, on the baseline broker vs the
hardened system vs the stolen-key scenario), fig_7_2_poisoning.png (mean PR-AUC and false alarms per
machine-month vs label-flip rate, with and without OOF screening) and fig_7_3_evasion.png (evasion
success rate vs perturbation budget per attacker type, monotone vs unconstrained model).
Report material (thesis), not part of the running system.

Sources (read only, produced earlier by experiments/*.py): experiments/results/attack_spoof_baseline.csv,
attack_spoof_secured.csv, attack_spoof_stolen_key.csv, poisoning.csv, evasion.csv.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fig_7_experiments.py
"""

from __future__ import annotations

import textwrap

import pandas as pd

from _style import BAD, BLUE, GOOD, GREY, INK, MUTED, NAVY, ORANGE, ROOT, plt, save

RES = ROOT / "experiments" / "results"


def spoofing() -> None:
    cols = [("attack_spoof_baseline.csv", "Baseline\n(plain MQTT,\nno auth)"),
            ("attack_spoof_secured.csv", "Hardened\n(TLS + auth +\nRBAC + signing)"),
            ("attack_spoof_stolen_key.csv", "Hardened,\nHMAC key\nstolen")]
    frames = {f: pd.read_csv(RES / f) for f, _ in cols}
    order = []
    for f, _ in cols:
        for _, r in frames[f].iterrows():
            if r["id"] not in [o[0] for o in order]:
                order.append((r["id"], r["attack"]))
    key = lambda s: (s[0][0] != "A", int("".join(ch for ch in s[0] if ch.isdigit())))  # noqa: E731
    order.sort(key=key)
    fig, ax = plt.subplots(figsize=(6.5, 6.2))
    fig.subplots_adjust(left=0.38, right=0.99, top=0.88, bottom=0.11)
    n = len(order)
    for j, (f, _) in enumerate(cols):
        df = frames[f].set_index("id")
        for i, (aid, _) in enumerate(order):
            y = n - 1 - i
            if aid not in df.index:
                ax.text(j, y, "-", ha="center", va="center", color=GREY, fontsize=9)
                continue
            b = str(df.loc[aid, "blocked"]).strip().lower()
            if b == "yes":
                ax.plot(j, y, marker="o", ms=11, color=GOOD, ls="none")
                ax.text(j, y, "\u2713", ha="center", va="center", color="white", fontsize=8, fontweight="bold")
                txt = "blocked"
            elif b == "no":
                ax.plot(j, y, marker="X", ms=11, color=BAD, ls="none", mec="white", mew=0.5)
                txt = "NOT blocked"
            else:
                ax.plot(j, y, marker="o", ms=10, mfc="white", mec=MUTED, mew=1.2, ls="none")
                txt = "not run"
            ax.text(j + 0.14, y, txt, ha="left", va="center", fontsize=6.8, color=INK)
    ax.set_yticks(range(n), [f"{a}  " + textwrap.fill(t, 36, subsequent_indent="      ") for a, t in order][::-1],
                  fontsize=7.0)
    ax.set_xticks(range(len(cols)), [c[1] for c in cols], fontsize=8)
    ax.xaxis.tick_top()
    ax.set_xlim(-0.4, len(cols) - 0.35)
    ax.set_ylim(-0.6, n - 0.4)
    ax.grid(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_visible(False)
    ax.tick_params(length=0)
    for y in range(n):
        ax.axhline(y - 0.5, color="#EEEDEA", lw=0.6, zorder=0)
    fig.text(0.01, 0.01, "- = attack not part of that run.  L1 = documented limitation: a fully compromised "
             "gateway with the key\nsends validly signed data; not run because it would insert attacker data.",
             fontsize=7, color=MUTED, va="bottom")
    save(fig, "fig_7_1_spoofing.png")


def poisoning() -> None:
    df = pd.read_csv(RES / "poisoning.csv")
    styles = {"none": dict(color=ORANGE, ls="--", marker="s", label="no defence"),
              "oof_screening": dict(color=BLUE, ls="-", marker="o", label="OOF screening")}
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 3.2))
    for d, st in styles.items():
        g = df[df["defence"] == d].sort_values("flip_rate")
        axes[0].plot(g["flip_rate"] * 100, g["mean_pr_auc"], ms=5, mec="white", mew=0.6, **st)
        axes[1].plot(g["flip_rate"] * 100, g["false_alarms_per_machine_month"], ms=5, mec="white", mew=0.6, **st)
    axes[0].set(xlabel="Training labels flipped (%)", ylabel="Mean PR-AUC (test)", title="Ranking quality")
    axes[1].set(xlabel="Training labels flipped (%)", ylabel="False-alarm episodes\nper machine-month",
                title="False alarms (test)")
    axes[1].set_ylim(0, None)
    axes[0].legend(loc="upper right")
    lo, hi, tot = df["failures_detected"].min(), df["failures_detected"].max(), df["failures"].max()
    note = (f"Test failures detected: {lo} of {tot} in every run." if lo == hi
            else f"Test failures detected: {lo}-{hi} of {tot} across runs.")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.text(0.01, 0.005, note, fontsize=7.5, color=MUTED)
    save(fig, "fig_7_2_poisoning.png")


def evasion() -> None:
    df = pd.read_csv(RES / "evasion.csv")
    attackers = list(dict.fromkeys(df["attacker"]))
    styles = {"monotone": dict(color=NAVY, ls="-", marker="o", label="monotone (production)"),
              "unconstrained": dict(color=ORANGE, ls="--", marker="s", label="unconstrained")}
    fig, axes = plt.subplots(1, len(attackers), figsize=(6.5, 2.9), sharey=True)
    for ax, a in zip(axes, attackers):
        for m, st in styles.items():
            g = df[(df["attacker"] == a) & (df["model"] == m)].sort_values("budget_sd")
            ax.plot(g["budget_sd"], g["success_rate"] * 100, ms=5, mec="white", mew=0.6, **st)
        ax.set_title(a, fontsize=9)
        ax.set_xticks(sorted(df["budget_sd"].unique()))
        ax.set_xlabel("Budget (feature std devs)")
    axes[0].set_ylabel(f"Evasion success (% of {int(df['targets'].iloc[0])} targets)")
    axes[0].set_ylim(-3, 100)
    axes[0].legend(loc="upper left", fontsize=7.5)
    fig.tight_layout()
    save(fig, "fig_7_3_evasion.png")


if __name__ == "__main__":
    spoofing()
    poisoning()
    evasion()
    _ = GREY
