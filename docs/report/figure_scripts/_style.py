"""Shared matplotlib style, palette and helpers for the thesis figure scripts.

Thesis material: imported by every fig_*.py script in this folder (no figure of its own).
Report material (thesis), not part of the running system.

Palette (fixed by Jane's report template). Every series also gets its own line style / marker so the
figures stay readable in greyscale print (NAVY and GREY are low-chroma, so colour alone is not enough).
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
FIG = ROOT / "docs" / "report" / "figures"
DATA = ROOT / "docs" / "report" / "data"
PROD = "20261102-005351-v2"

BLUE, NAVY, ORANGE, GREY = "#2A78D6", "#12263F", "#EB6834", "#A8A7A1"
GOOD, WARN, BAD = "#008300", "#B77900", "#D03B3A"
INK, MUTED, GRID = "#1F1F1F", "#5A5A5A", "#E3E2DE"

# one fixed identity per component (colour + line style + marker), used in every figure
COMP_STYLE = {
    "comp1": dict(color=BLUE, ls="-", marker="o"),
    "comp2": dict(color=ORANGE, ls="--", marker="s"),
    "comp3": dict(color=NAVY, ls="-.", marker="^"),
    "comp4": dict(color=GREY, ls=":", marker="D"),
}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
    "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.5, "legend.frameon": False,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "axes.titlecolor": INK,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "lines.linewidth": 1.6, "savefig.dpi": 300, "savefig.bbox": "tight", "savefig.pad_inches": 0.05,
    "figure.dpi": 100,
})


def save(fig, name: str) -> Path:
    path = FIG / name
    fig.savefig(path, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"wrote {path}")
    return path
