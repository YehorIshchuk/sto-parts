"""Графіки ЛР7 «ДО/ПІСЛЯ» з docs/lab7/results/<етап>.json.

    python3 scripts/lab7/plot_results.py [тека_результатів] [тека_графіків]
За замовчуванням: docs/lab7/results -> docs/lab7/charts/{overview,endpoints}.png
"""

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parents[2]
RESULTS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs/lab7/results"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs/lab7/charts"

STAGES = [  # етап, підпис, колір (порядкова шкала одного відтінку: світліший = раніше)
    ("baseline", "ДО\n(базова)", "#86b6ef"),
    ("queries", "+ запити\n(без N+1)", "#3987e5"),
    ("indexes", "+ індекси\n(EXPLAIN)", "#1c5cab"),
    ("cache", "+ кеш\nRedis", "#0d366b"),
]
ENDPOINTS = {
    "availability": "Наявність",
    "stock": "Залишки складу",
    "movements": "Переміщення",
    "tree": "Дерево складів",
    "report": "Звіт дефіциту",
}
INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"

data = {s: json.loads((RESULTS / f"{s}.json").read_text()) for s, _, _ in STAGES}
labels = [lbl for _, lbl, _ in STAGES]
colors = [c for _, _, c in STAGES]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})


def style(ax, title, log=False):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=10.5)
    if log:
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.grid(axis="y", color=GRID, linewidth=0.8, which="major")
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="y", colors=MUTED, length=0)
    ax.tick_params(axis="x", colors=INK, length=0)


def bars(ax, values, fmt, factor_vs_first=None, log=False):
    xs = range(len(values))
    rects = ax.bar(xs, values, width=0.64, color=colors, edgecolor=SURFACE, linewidth=2)
    for i, (rect, v) in enumerate(zip(rects, values, strict=True)):
        text = fmt(v)
        if factor_vs_first and i:
            text += f"\n{factor_vs_first(values[0], v)}"
        ax.annotate(
            text,
            (rect.get_x() + rect.get_width() / 2, v),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            color=INK,
            fontsize=9,
        )
    ax.set_xticks(list(xs), labels)
    top = max(values)
    ax.set_ylim((min(values) / 2, top * 6) if log else (0, top * 1.3))


faster = lambda base, v: f"×{base / v:.0f}" if base / v >= 10 else f"×{base / v:.1f}"  # noqa: E731
more = lambda base, v: f"×{v / base:.0f}" if v / base >= 10 else f"×{v / base:.1f}"  # noqa: E731

# ---------- Огляд: робочий профіль ----------
fig, axes = plt.subplots(2, 2, figsize=(11.5, 8), facecolor=SURFACE)
mixed = [data[s]["mixed"] for s, _, _ in STAGES]
res = [data[s]["resources"] for s, _, _ in STAGES]

bars(axes[0][0], [m["rps"] for m in mixed], lambda v: f"{v:,.0f}".replace(",", " "), more)
style(axes[0][0], "Пропускна здатність, RPS ↑")

bars(
    axes[0][1],
    [m["lat_p95_ms"] for m in mixed],
    lambda v: f"{v:,.0f} мс".replace(",", " "),
    faster,
    log=True,
)
style(axes[0][1], "Затримка p95, мс ↓ (логарифмічна шкала)", log=True)

bars(
    axes[1][0],
    [m["lat_avg_ms"] for m in mixed],
    lambda v: f"{v:,.0f} мс".replace(",", " "),
    faster,
    log=True,
)
style(axes[1][0], "Середня затримка, мс ↓ (логарифмічна шкала)", log=True)

cpu_per_req = [
    r["total"]["cpu_avg_cores"] * 1000 / m["rps"] for r, m in zip(res, mixed, strict=True)
]
bars(axes[1][1], cpu_per_req, lambda v: f"{v:.1f} мс", faster, log=True)
style(axes[1][1], "CPU на один запит, мс процесорного часу ↓ (лог.)", log=True)

fig.suptitle(
    "ЛР7: робочий профіль (8 клієнтів, змішаний сценарій, 60 с)",
    x=0.01,
    ha="left",
    color=INK,
    fontsize=12,
)
fig.text(
    0.01,
    0.005,
    "Під кожним стовпцем — кратність покращення відносно базової версії. "
    "Стенд: 3 репліки API + Nginx + PostgreSQL (+ Redis).",
    color=MUTED,
    fontsize=8.5,
)
fig.tight_layout(rect=(0, 0.02, 1, 0.97))
OUT.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT / "overview.png", dpi=150, facecolor=SURFACE)

# ---------- По ендпоінтах ----------
fig, ax = plt.subplots(figsize=(11.5, 4.8), facecolor=SURFACE)
width = 0.2
for i, (stage, label, color) in enumerate(STAGES):
    vals = [data[stage]["endpoints"][ep]["rps"] for ep in ENDPOINTS]
    xs = [j + (i - 1.5) * width for j in range(len(ENDPOINTS))]
    ax.bar(
        xs,
        vals,
        width=width - 0.02,
        color=color,
        label=label.replace("\n", " "),
        edgecolor=SURFACE,
        linewidth=1,
    )
for j, ep in enumerate(ENDPOINTS):
    base = data["baseline"]["endpoints"][ep]["rps"]
    best = data["cache"]["endpoints"][ep]["rps"]
    ax.annotate(
        f"×{best / base:.0f}" if best / base >= 10 else f"×{best / base:.1f}",
        (j + 1.5 * width, best),
        xytext=(0, 3),
        textcoords="offset points",
        ha="center",
        va="bottom",
        color=INK,
        fontsize=9,
    )
ax.set_xticks(range(len(ENDPOINTS)), list(ENDPOINTS.values()))
style(ax, "RPS кожного типу запиту окремо (8 клієнтів, 15 с), логарифмічна шкала ↑", log=True)
ax.set_ylim(0.8, 6000)
ax.legend(loc="upper left", ncol=4, frameon=False, labelcolor=INK)
fig.tight_layout()
fig.savefig(OUT / "endpoints.png", dpi=150, facecolor=SURFACE)
print("Збережено:", OUT / "overview.png", OUT / "endpoints.png")
