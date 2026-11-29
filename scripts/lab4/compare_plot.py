"""Порівняльні графіки та таблиці за результатами Locust (той самий профіль ЛР4).

    python3 scripts/lab4/compare_plot.py docs/lab4

«ПІСЛЯ» / «3 репліки» — docs/lab4/summary.json (основний тест ЛР4);
«ДО» — docs/lab4/compare/baseline/summary.json; «1 репліка» — compare/single/summary.json.
Вихід: compare/lab7_before_after.png, compare/lab6_single_vs_multi.png, compare/compare.md
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/lab4")
OUT = ROOT / "compare"
INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
BLUE, ORANGE = "#2a78d6", "#eb6834"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})


def load(path: Path):
    return json.loads(path.read_text()) if path.exists() else None


after = load(ROOT / "summary.json")
pairs = [
    (
        "lab7_before_after",
        "ЛР7: ДО і ПІСЛЯ оптимізації",
        load(OUT / "baseline/summary.json"),
        "ДО (lab7-baseline)",
        after,
        "ПІСЛЯ (поточна версія)",
    ),
    (
        "lab6_single_vs_multi",
        "ЛР6: одна репліка і три репліки",
        load(OUT / "single/summary.json"),
        "1 репліка",
        after,
        "3 репліки (round robin)",
    ),
]


def style(ax, title):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=10.5)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)


md = ["# Порівняння (Locust, профіль ЛР4)\n"]
for fname, title, a, a_lbl, b, b_lbl in pairs:
    if not (a and b):
        continue
    sa = {s["users"]: s for s in a["steps"]}
    sb = {s["users"]: s for s in b["steps"]}
    users = sorted(set(sa) | set(sb))
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
    fig.patch.set_facecolor("white")
    style(ax1, "RPS на ступені")
    style(ax2, "Час відповіді p95, мс (лог. шкала)")
    for data, lbl, color in ((sa, a_lbl, ORANGE), (sb, b_lbl, BLUE)):
        xs = [u for u in users if u in data]
        ax1.plot(xs, [data[u]["rps"] for u in xs], color=color, lw=2, marker="o", ms=6, label=lbl)
        ax2.plot(
            xs, [data[u]["lat_p95_ms"] for u in xs], color=color, lw=2, marker="o", ms=6, label=lbl
        )
    ax2.set_yscale("log")
    ax1.set_ylim(bottom=0)
    for ax in (ax1, ax2):
        ax.set_xlabel("VUsers", color=MUTED)
        ax.legend(frameon=False, loc="upper left", fontsize=9)
    fig.suptitle(title, x=0.01, ha="left", fontsize=11.5, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / f"{fname}.png", dpi=150)
    plt.close(fig)

    oa, ob = a["overall"], b["overall"]
    ra, rb = a["resources"].get("server", {}), b["resources"].get("server", {})
    peak_a = max(a["steps"], key=lambda s: s["rps"])
    peak_b = max(b["steps"], key=lambda s: s["rps"])
    md += [
        f"## {title}\n",
        f"| Метрика | {a_lbl} | {b_lbl} |",
        "|---|---|---|",
        f"| Запитів за тест | {oa['requests']} | {ob['requests']} |",
        f"| RPS середній | {oa['rps_avg']} | {ob['rps_avg']} |",
        f"| RPS піковий (VUsers) | {peak_a['rps']} ({peak_a['users']}) | "
        f"{peak_b['rps']} ({peak_b['users']}) |",
        f"| Latency середня, мс | {oa['lat_avg_ms']} | {ob['lat_avg_ms']} |",
        f"| Latency p50 / p95 / p99, мс | {oa['lat_p50_ms']} / {oa['lat_p95_ms']} / "
        f"{oa['lat_p99_ms']} | {ob['lat_p50_ms']} / {ob['lat_p95_ms']} / {ob['lat_p99_ms']} |",
        f"| Latency max, мс | {oa['lat_max_ms']} | {ob['lat_max_ms']} |",
        f"| Error Rate | {oa['error_rate_pct']}% | {ob['error_rate_pct']}% |",
        f"| CPU сервера сер. / пік | {ra.get('cpu_avg_pct')}% / {ra.get('cpu_max_pct')}% | "
        f"{rb.get('cpu_avg_pct')}% / {rb.get('cpu_max_pct')}% |",
        f"| RAM сервера пік, МБ | {ra.get('mem_max_mb')} | {rb.get('mem_max_mb')} |",
        "",
        "| VUsers | " + " | ".join(f"{lbl}: RPS / p95 / помилки" for lbl in (a_lbl, b_lbl)) + " |",
        "|---|---|---|",
    ]
    for u in users:
        cells = []
        for d in (sa, sb):
            s = d.get(u)
            cells.append(
                f"{s['rps']} / {s['lat_p95_ms']} мс / {s['error_rate_pct']}%" if s else "—"
            )
        md.append(f"| {u} | " + " | ".join(cells) + " |")
    md.append("")

(OUT / "compare.md").write_text("\n".join(md) + "\n")
print("\n".join(md))
