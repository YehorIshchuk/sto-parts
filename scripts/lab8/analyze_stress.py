"""Аналіз стрес- і пікового тесту (ЛР8): точка зламу, час відновлення, графіки.

    python3 scripts/lab8/analyze_stress.py
Результат: docs/lab8/stress/summary.json, docs/lab8/charts/stress_*.png

Критерії «зламу» сходинки (будь-який):
  частка помилок > 1%, p95 > 500 мс (SLO), фактичний RPS < 95% від цільового.
Відновлення: перше 5-секундне вікно, після якого 3 вікна поспіль мають
p95 ≤ поріг і жодної помилки (поріг — 2× p95 до перевантаження, але не менше 100 мс).
"""

import gzip
import json
import re
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parents[2]
STRESS = ROOT / "docs/lab8/stress"
CHARTS = ROOT / "docs/lab8/charts"
SLO_P95_MS = 500
LINE = re.compile(r'^(\d+/\w+/\d+:\d+:\d+:\d+ [+-]\d+) "[^"]*" (\d{3}) .*? rt=([\d.]+)')
INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
C1, C2, CRIT = "#2a78d6", "#eb6834", "#e34948"


def pct(vals, q):
    vals = sorted(vals)
    if not vals:
        return 0.0
    k = (len(vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def read_log(name):
    """[(unix_ts, status, rt_ms)]"""
    rows = []
    with gzip.open(STRESS / f"{name}.log.gz", "rt", errors="replace") as fh:
        for line in fh:
            m = LINE.match(line)
            if m:
                ts = int(datetime.strptime(m.group(1), "%d/%b/%Y:%H:%M:%S %z").timestamp())
                rows.append((ts, int(m.group(2)), float(m.group(3)) * 1000))
    return rows


def windows(rows, start, end, size=5):
    buckets = defaultdict(list)
    errs = defaultdict(int)
    for ts, status, rt in rows:
        if start <= ts < end:
            w = (ts - start) // size
            buckets[w].append(rt)
            if status >= 500:
                errs[w] += 1
    return [
        {
            "t": w * size,
            "requests": len(buckets.get(w, [])),
            "p95_ms": round(pct(buckets.get(w, []), 0.95), 1),
            "errors": errs.get(w, 0),
        }
        for w in range((end - start) // size)
    ]


def recovery_time(wins, threshold_ms, from_t=0):
    """Секунд від from_t до початку стійкої норми (3 вікна поспіль)."""
    for i, w in enumerate(wins):
        if w["t"] < from_t:
            continue
        nxt = wins[i : i + 3]
        if len(nxt) == 3 and all(
            x["requests"] and x["p95_ms"] <= threshold_ms and x["errors"] == 0 for x in nxt
        ):
            return w["t"] - from_t
    return None


def style(ax, title, ylabel=None, log=False):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=10.5)
    if ylabel:
        ax.set_ylabel(ylabel, color=MUTED)
    if log:
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)


def main() -> None:
    phases = json.loads((STRESS / "phases.json").read_text())
    steps = [json.loads(line) for line in (STRESS / "steps.jsonl").read_text().splitlines() if line]
    log_a = read_log("steps_and_recovery")

    # ---- сходинки ----
    table, break_point, max_stable = [], None, None
    for s in steps:
        r = s["result"]
        server = [rt for ts, _, rt in log_a if s["start"] <= ts < s["end"]]
        statuses = defaultdict(int)
        for ts, status, _ in log_a:
            if s["start"] <= ts < s["end"]:
                statuses[status] += 1
        row = {
            "target_rps": s["target_rps"],
            "achieved_rps": r["rps"],
            "ok_rps": r["ok_rps"],
            "p50_ms": r["lat_p50_ms"],
            "p95_ms": r["lat_p95_ms"],
            "p99_ms": r["lat_p99_ms"],
            "max_ms": r["lat_max_ms"],
            "error_rate_pct": r["error_rate_pct"],
            "server_p95_ms": round(pct(server, 0.95), 1),
            "statuses": dict(statuses),
        }
        reasons = []
        if r["error_rate_pct"] > 1:
            reasons.append("помилки > 1%")
        if r["lat_p95_ms"] > SLO_P95_MS:
            reasons.append(f"p95 > {SLO_P95_MS} мс")
        if r["rps"] < 0.95 * s["target_rps"]:
            reasons.append("RPS < 95% цілі")
        row["broken"] = reasons
        if reasons and break_point is None:
            break_point = row
        if not reasons and break_point is None:
            max_stable = row
        table.append(row)

    # ---- відновлення після перевантаження ----
    rec = phases["recovery"]
    work_step = next((r for r in table if r["target_rps"] == rec["rps"]), None)
    threshold = max(100.0, 2 * (work_step["server_p95_ms"] if work_step else 50))
    rec_wins = windows(log_a, rec["start"], rec["end"])
    rec_time = recovery_time(rec_wins, threshold)

    # ---- пік ----
    sp = phases["spike"]
    log_c = read_log("spike")
    spike_wins = windows(log_c, sp["start"], sp["end"])
    t_spike_start = sp["spike_start"] - sp["start"]
    t_spike_end = sp["spike_end"] - sp["start"]
    base_p95 = statistics.median(
        w["p95_ms"] for w in spike_wins if 10 <= w["t"] < t_spike_start and w["requests"]
    )
    spike_threshold = max(100.0, 2 * base_p95)
    spike_rec = recovery_time(spike_wins, spike_threshold, from_t=t_spike_end)
    during = [w for w in spike_wins if t_spike_start <= w["t"] < t_spike_end]

    summary = {
        "criteria": {"slo_p95_ms": SLO_P95_MS, "max_error_rate_pct": 1, "min_rps_share": 0.95},
        "steps": table,
        "max_stable_rps": max_stable["target_rps"] if max_stable else None,
        "break_point_rps": break_point["target_rps"] if break_point else None,
        "break_reasons": break_point["broken"] if break_point else [],
        "recovery_after_overload": {
            "work_rps": rec["rps"],
            "threshold_p95_ms": threshold,
            "recovery_s": rec_time,
            "first_windows": rec_wins[:6],
            "client_result": rec["result"],
        },
        "spike": {
            "base_rps": sp["base_rps"],
            "extra_rps": sp["extra_rps"],
            "base_p95_ms": base_p95,
            "threshold_p95_ms": spike_threshold,
            "peak_p95_ms": max((w["p95_ms"] for w in during), default=0),
            "errors_during_spike": sum(w["errors"] for w in spike_wins),
            "recovery_s_after_spike_end": spike_rec,
            "spike_client": sp["spike_result"],
            "base_client": sp["base_result"],
        },
    }
    (STRESS / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")

    # ---------------- графіки ----------------
    CHARTS.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    targets = [r["target_rps"] for r in table]
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), facecolor=SURFACE)
    axes[0].plot(targets, targets, color=MUTED, linestyle="--", linewidth=1, label="ціль")
    axes[0].plot(
        targets,
        [r["ok_rps"] for r in table],
        color=C1,
        marker="o",
        linewidth=2,
        label="успішні відповіді/с",
    )
    style(axes[0], "Пропускна здатність", "запитів/с")
    axes[0].legend(frameon=False, labelcolor=INK, fontsize=8)
    axes[1].plot(targets, [max(r["p95_ms"], 1) for r in table], color=C1, marker="o", label="p95")
    axes[1].plot(targets, [max(r["p99_ms"], 1) for r in table], color=C2, marker="o", label="p99")
    axes[1].axhline(
        SLO_P95_MS, color=CRIT, linestyle="--", linewidth=1, label=f"SLO {SLO_P95_MS} мс"
    )
    style(axes[1], "Затримка (wrk2, з корекцією CO)", "мс", log=True)
    axes[1].legend(frameon=False, labelcolor=INK, fontsize=8)
    axes[2].plot(targets, [r["error_rate_pct"] for r in table], color=CRIT, marker="o")
    axes[2].axhline(1, color=MUTED, linestyle="--", linewidth=1)
    style(axes[2], "Частка помилок, %")
    for ax in axes:
        ax.set_xlabel("цільова інтенсивність, RPS", color=MUTED)
        if break_point:
            ax.axvline(break_point["target_rps"], color=CRIT, alpha=0.25, linewidth=8)
    fig.tight_layout()
    fig.savefig(CHARTS / "stress_steps.png", dpi=150, facecolor=SURFACE)

    fig, axes = plt.subplots(3, 1, figsize=(11.5, 7), facecolor=SURFACE, sharex=True)
    ts = [w["t"] for w in spike_wins]
    axes[0].plot(ts, [w["requests"] / 5 for w in spike_wins], color=C1, linewidth=1.8)
    style(axes[0], "Запитів/с через Nginx (вікно 5 с)")
    axes[1].plot(ts, [max(w["p95_ms"], 1) for w in spike_wins], color=C1, linewidth=1.8)
    axes[1].axhline(
        spike_threshold,
        color=MUTED,
        linestyle="--",
        linewidth=1,
        label=f"поріг норми {spike_threshold:.0f} мс",
    )
    style(axes[1], "p95 на балансувальнику, мс", log=True)
    axes[1].legend(frameon=False, labelcolor=INK, fontsize=8, loc="upper right")
    axes[2].bar(ts, [w["errors"] for w in spike_wins], width=4, color=CRIT)
    axes[2].set_ylim(0, max(1, max(w["errors"] for w in spike_wins)) * 1.2)
    style(axes[2], f"Помилки 5xx за вікно (усього: {sum(w['errors'] for w in spike_wins)})")
    axes[2].set_xlabel("секунди від початку фази", color=MUTED)
    for ax in axes:
        ax.axvspan(t_spike_start, t_spike_end, color=C2, alpha=0.12)
    fig.tight_layout()
    fig.savefig(CHARTS / "stress_spike.png", dpi=150, facecolor=SURFACE)
    print(
        json.dumps(
            {
                k: summary[k]
                for k in (
                    "max_stable_rps",
                    "break_point_rps",
                    "break_reasons",
                    "recovery_after_overload",
                    "spike",
                )
            },
            ensure_ascii=False,
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
