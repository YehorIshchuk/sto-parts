"""Графік порівняння сценаріїв навантажувального тесту (docs/lab6/loadtest/results.csv)."""

import csv
import sys
from pathlib import Path

import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
CSV = ROOT / "docs/lab6/loadtest/results.csv"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs/lab6/loadtest/comparison.png"

SCENARIOS = {  # сценарій -> (підпис, колір категоріального слота 1..3)
    "direct": ("1 репліка напряму", "#2a78d6"),
    "nginx-1": ("Nginx → 1 репліка", "#eb6834"),
    "nginx-3": ("Nginx → 3 репліки (RR)", "#1baf7a"),
}
ENDPOINTS = {"tree": "GET /warehouses/tree (запит до БД)", "health": "GET /health (легкий)"}
METRICS = {"rps": "Пропускна здатність, RPS ↑", "lat_p99_ms": "Затримка p99, мс ↓"}
INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"

rows = list(csv.DictReader(CSV.open()))
data = {(r["endpoint"], r["scenario"]): r for r in rows}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
fig, axes = plt.subplots(2, 2, figsize=(11, 7.2), facecolor=SURFACE)
for col, (ep, ep_title) in enumerate(ENDPOINTS.items()):
    for row, (metric, m_title) in enumerate(METRICS.items()):
        ax = axes[row][col]
        ax.set_facecolor(SURFACE)
        values = [float(data[(ep, s)][metric]) for s in SCENARIOS]
        bars = ax.bar(
            range(3),
            values,
            width=0.62,
            color=[c for _, c in SCENARIOS.values()],
            edgecolor=SURFACE,
            linewidth=2,
        )
        base = values[0]
        for i, (bar, v) in enumerate(zip(bars, values, strict=True)):
            label = f"{v:,.0f}".replace(",", " ")
            if i:
                label += f"\n({(v / base - 1) * 100:+.0f}%)"
            ax.annotate(
                label,
                (bar.get_x() + bar.get_width() / 2, v),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                color=INK,
                fontsize=9,
            )
        ax.set_ylim(0, max(values) * 1.28)
        ax.set_xticks([])
        ax.set_title(
            f"{ep_title}\n{m_title}" if row == 0 else m_title, loc="left", color=INK, fontsize=10
        )
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
        ax.tick_params(axis="y", colors=MUTED, length=0)

handles = [plt.Rectangle((0, 0), 1, 1, color=c) for _, c in SCENARIOS.values()]
fig.legend(
    handles,
    [n for n, _ in SCENARIOS.values()],
    loc="upper center",
    ncol=3,
    frameon=False,
    bbox_to_anchor=(0.5, 0.995),
    labelcolor=INK,
)
fig.text(
    0.01,
    0.005,
    "wrk: 2 потоки, 50 з'єднань, 20 с; хост 2 vCPU. "
    "У дужках — зміна відносно «1 репліка напряму».",
    color=MUTED,
    fontsize=8.5,
)
fig.tight_layout(rect=(0, 0.02, 1, 0.95))
fig.savefig(OUT, dpi=150, facecolor=SURFACE)
print(OUT)
