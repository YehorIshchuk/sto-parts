"""Аналіз тривалого тесту (ЛР8): підсумковий протокол, тренди, графіки.

    python3 scripts/lab8/analyze_soak.py [PROM_URL]

Джерела:
  docs/lab8/soak/meta.json      — інтенсивність, час початку/кінця
  docs/lab8/soak/access.log.gz  — кожен запит через Nginx (статус, час обробки)
  docs/lab8/soak/loadgen.txt    — підсумок генератора навантаження wrk2 / k6 (клієнт)
  Prometheus (query_range)      — CPU/RAM хоста, пам'ять/CPU реплік, пул БД, з'єднання PG...
Результат: docs/lab8/soak/{summary.json, minutes.csv}, docs/lab8/charts/soak_*.png
"""

import csv
import gzip
import json
import re
import statistics
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
SOAK = ROOT / "docs/lab8/soak"
CHARTS = ROOT / "docs/lab8/charts"
PROM = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:9090"
WARMUP_S = 300  # перші 5 хв — прогрів (холодні кеші, JIT пулів), у тренди не входять

LINE = re.compile(r'^(\d+/\w+/\d+:\d+:\d+:\d+ [+-]\d+) "(\S+) (\S+)[^"]*" (\d{3}) .*? rt=([\d.]+)')
ROUTES = [
    ("/availability", "availability"),
    ("/movements", "movements"),
    ("/stock", "stock"),
    ("/warehouses/tree", "tree"),
    ("/reports/low-stock", "report"),
]

INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
C1, C2, C3, C4 = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"
CRIT = "#e34948"


def label(instance: str) -> str:
    """127.0.0.1:8002 / api-2:8000 -> api-2"""
    m = re.search(r"api-(\d)", instance) or re.search(r":800(\d)$", instance)
    return f"api-{m.group(1)}" if m else instance


def pct(sorted_vals, q):
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def linreg(xs, ys):
    """Нахил і R² лінійної регресії."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    slope = sxy / sxx if sxx else 0.0
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (my + slope * (x - mx))) ** 2 for x, y in zip(xs, ys, strict=True))
    return slope, (1 - ss_res / ss_tot) if ss_tot else 1.0


# ---------------- access-лог Nginx ----------------
def parse_access_log(start: int, end: int):
    per_minute = defaultdict(list)
    per_minute_err = defaultdict(int)
    per_route = defaultdict(list)
    all_rt = []
    errors = 0
    with gzip.open(SOAK / "access.log.gz", "rt", errors="replace") as fh:
        for line in fh:
            m = LINE.match(line)
            if not m:
                continue
            ts = int(datetime.strptime(m.group(1), "%d/%b/%Y:%H:%M:%S %z").timestamp())
            if not start <= ts <= end:
                continue
            rt_ms = float(m.group(5)) * 1000
            status = int(m.group(4))
            minute = (ts - start) // 60
            per_minute[minute].append(rt_ms)
            all_rt.append(rt_ms)
            if status >= 500 or status == 499:
                errors += 1
                per_minute_err[minute] += 1
            path = m.group(3)
            for marker, name in ROUTES:
                if marker in path:
                    per_route[name].append(rt_ms)
                    break
    return per_minute, per_minute_err, per_route, all_rt, errors


# ---------------- Prometheus ----------------
def prom_range(query: str, start: int, end: int, step: int = 15):
    params = urllib.parse.urlencode({"query": query, "start": start, "end": end, "step": step})
    with urllib.request.urlopen(f"{PROM}/api/v1/query_range?{params}", timeout=30) as resp:
        data = json.loads(resp.read())["data"]["result"]
    return {
        label(r["metric"].get("instance", r["metric"].get("state", "value"))): [
            (int(float(t)), float(v)) for t, v in r["values"]
        ]
        for r in data
    }


def prom_series(start, end):
    q = {
        "cpu_pct": '100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[1m])))',
        "ram_pct": "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)",
        "rss_mb": 'process_resident_memory_bytes{job="api"} / 1048576',
        "api_cpu": 'rate(process_cpu_seconds_total{job="api"}[1m])',
        "fds": 'process_open_fds{job="api"}',
        "pool_out": "db_pool_checked_out",
        "pg_conn": 'sum by (state) (pg_stat_activity_count{datname="sto_parts"})',
        "rps_prom": 'sum(rate(http_requests_total{job="api"}[1m]))',
        "p95_prom": "1000 * histogram_quantile(0.95, sum by (le) "
        '(rate(http_request_duration_seconds_bucket{job="api"}[1m])))',
        "redis_mem_mb": "redis_memory_used_bytes / 1048576",
        "disk_free_pct": '100 * node_filesystem_avail_bytes{mountpoint="/"} '
        '/ node_filesystem_size_bytes{mountpoint="/"}',
    }
    return {name: prom_range(expr, start, end) for name, expr in q.items()}


def wrk2_summary():
    path = SOAK / "loadgen.txt"
    text = (path if path.exists() else SOAK / "wrk2.txt").read_text()
    m = re.search(r"^RESULT (\{.*\})$", text, re.M)
    result = json.loads(m.group(1)) if m else {}
    dist = dict(re.findall(r"^\s+([\d.]+)%\s+([\d.]+\w+)", text, re.M))
    result["hdr_percentiles"] = dist
    return result


def trend(points, start, label):
    """Нахил (одиниць/год) після прогріву + значення на початку/в кінці."""
    pts = [(t - start, v) for t, v in points if t - start >= WARMUP_S]
    if len(pts) < 10:
        return {}
    xs = [p[0] / 3600 for p in pts]
    ys = [p[1] for p in pts]
    slope, r2 = linreg(xs, ys)
    head = statistics.mean(ys[: max(len(ys) // 10, 1)])
    tail = statistics.mean(ys[-max(len(ys) // 10, 1) :])
    return {
        "label": label,
        "after_warmup_start": round(head, 2),
        "end": round(tail, 2),
        "max": round(max(ys), 2),
        "slope_per_hour": round(slope, 3),
        "r2": round(r2, 3),
    }


def style(ax, title, ylabel=None):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=10.5)
    if ylabel:
        ax.set_ylabel(ylabel, color=MUTED)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))


def to_dt(points):
    return [datetime.fromtimestamp(t) for t, _ in points], [v for _, v in points]


def main() -> None:
    meta = json.loads((SOAK / "meta.json").read_text())
    start, end = meta["start"], meta["end"]
    duration = end - start
    per_minute, per_minute_err, per_route, all_rt, errors = parse_access_log(start, end)
    prom = prom_series(start, end)
    wrk = wrk2_summary()
    all_sorted = sorted(all_rt)

    # ---- похвилинна таблиця ----
    minutes = []
    for minute in sorted(per_minute):
        vals = sorted(per_minute[minute])
        minutes.append(
            {
                "minute": minute + 1,
                "requests": len(vals),
                "rps": round(len(vals) / 60, 1),
                "avg_ms": round(statistics.mean(vals), 2),
                "p50_ms": round(pct(vals, 0.5), 2),
                "p95_ms": round(pct(vals, 0.95), 2),
                "p99_ms": round(pct(vals, 0.99), 2),
                "max_ms": round(vals[-1], 1),
                "errors": per_minute_err.get(minute, 0),
            }
        )
    full = [m for m in minutes if m["requests"] > 0.9 * meta["rate_rps"] * 60]
    with (SOAK / "minutes.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(minutes[0]))
        writer.writeheader()
        writer.writerows(minutes)

    # ---- стабільність затримки: перші 10 хв після прогріву vs останні 10 хв ----
    stable = [m for m in full if m["minute"] > WARMUP_S // 60]
    first, last = stable[:10], stable[-10:]
    p95_slope, p95_r2 = linreg([m["minute"] / 60 for m in stable], [m["p95_ms"] for m in stable])

    cpu_pts = next(iter(prom["cpu_pct"].values()))
    cpu = [v for _, v in cpu_pts]
    cpu_steady = [v for t, v in cpu_pts if t - start >= WARMUP_S]
    ram = [v for _, v in next(iter(prom["ram_pct"].values()))]
    summary = {
        "profile": {
            "target_rps": meta["rate_rps"],
            "duration_min": round(duration / 60, 1),
            "connections": meta["connections"],
        },
        "throughput": {
            "requests_total": len(all_rt),
            "rps_avg": round(len(all_rt) / duration, 2),
            "rps_wrk2": wrk.get("rps"),
        },
        "latency_nginx_ms": {
            "avg": round(statistics.mean(all_rt), 2),
            "min": round(all_sorted[0], 2),
            "p50": round(pct(all_sorted, 0.5), 2),
            "p95": round(pct(all_sorted, 0.95), 2),
            "p99": round(pct(all_sorted, 0.99), 2),
            "p99_9": round(pct(all_sorted, 0.999), 2),
            "max": round(all_sorted[-1], 2),
        },
        "latency_client_wrk2_ms": {
            k: wrk.get(k)
            for k in ("lat_avg_ms", "lat_p50_ms", "lat_p95_ms", "lat_p99_ms", "lat_max_ms")
        },
        "wrk2_hdr_percentiles": wrk.get("hdr_percentiles"),
        "errors": {
            "nginx_5xx_or_499": errors,
            "wrk2_errors": wrk.get("errors"),
            "error_rate_pct": round(100 * errors / max(len(all_rt), 1), 4),
        },
        "latency_stability": {
            "p95_first10_after_warmup_ms": round(statistics.mean(m["p95_ms"] for m in first), 2),
            "p95_last10_ms": round(statistics.mean(m["p95_ms"] for m in last), 2),
            "avg_first10_ms": round(statistics.mean(m["avg_ms"] for m in first), 2),
            "avg_last10_ms": round(statistics.mean(m["avg_ms"] for m in last), 2),
            "p95_trend_ms_per_hour": round(p95_slope, 2),
            "p95_trend_r2": round(p95_r2, 3),
            "minutes_p95_over_100ms": sum(m["p95_ms"] > 100 for m in stable),
        },
        "resources": {
            "host_cpu_pct_avg": round(statistics.mean(cpu), 1),
            "host_cpu_pct_max": round(max(cpu), 1),
            "host_cpu_pct_avg_after_warmup": round(statistics.mean(cpu_steady), 1),
            "host_cpu_pct_max_after_warmup": round(max(cpu_steady), 1),
            "host_cpu_share_over_80_pct_after_warmup": round(
                100 * sum(v > 80 for v in cpu_steady) / len(cpu_steady), 1
            ),
            "host_ram_pct_avg": round(statistics.mean(ram), 1),
            "host_ram_pct_max": round(max(ram), 1),
        },
        "per_route_ms": {
            name: {
                "requests": len(vals),
                "avg": round(statistics.mean(vals), 2),
                "p95": round(pct(sorted(vals), 0.95), 2),
                "p99": round(pct(sorted(vals), 0.99), 2),
            }
            for name, vals in per_route.items()
        },
        "trends": {
            "replica_rss_mb": {i: trend(p, start, i) for i, p in prom["rss_mb"].items()},
            "replica_open_fds": {i: trend(p, start, i) for i, p in prom["fds"].items()},
            "db_pool_checked_out": {i: trend(p, start, i) for i, p in prom["pool_out"].items()},
            "pg_connections": {s: trend(p, start, s) for s, p in prom["pg_conn"].items()},
            "redis_mem_mb": {i: trend(p, start, i) for i, p in prom["redis_mem_mb"].items()},
        },
        "nginx_log": {
            "bytes": meta.get("nginx_log_bytes", 0),
            "mb_per_hour": round(meta.get("nginx_log_bytes", 0) / 2**20 / (duration / 3600), 1),
        },
    }
    (SOAK / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")

    # ---------------- графіки ----------------
    CHARTS.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    mins_dt = [datetime.fromtimestamp(start + (m["minute"] - 1) * 60 + 30) for m in minutes]

    # 1) Пропускна здатність і помилки
    fig, ax = plt.subplots(figsize=(11.5, 3.6), facecolor=SURFACE)
    x, y = to_dt(next(iter(prom["rps_prom"].values())))
    ax.plot(x, y, color=C1, linewidth=1.6, label="RPS (Prometheus, вікно 1 хв)")
    ax.axhline(
        meta["rate_rps"], color=MUTED, linestyle="--", linewidth=1, label="цільова інтенсивність"
    )
    ax.set_ylim(0, meta["rate_rps"] * 1.3)
    style(ax, f"Пропускна здатність протягом тесту; помилок усього: {errors}", "запитів/с")
    ax.legend(loc="lower right", frameon=False, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(CHARTS / "soak_rps.png", dpi=150, facecolor=SURFACE)

    # 2) Затримка по хвилинах
    fig, ax = plt.subplots(figsize=(11.5, 4.2), facecolor=SURFACE)
    for key, color, label in (("p50_ms", C3, "p50"), ("p95_ms", C1, "p95"), ("p99_ms", C2, "p99")):
        ax.plot(mins_dt, [m[key] for m in minutes], color=color, linewidth=1.8, label=label)
    ax.axvspan(
        datetime.fromtimestamp(start),
        datetime.fromtimestamp(start + WARMUP_S),
        color=GRID,
        alpha=0.5,
        label="прогрів",
    )
    style(ax, "Затримка за хвилинами (access-лог Nginx, кожен запит)", "мс")
    ax.legend(loc="upper right", ncol=4, frameon=False, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(CHARTS / "soak_latency.png", dpi=150, facecolor=SURFACE)

    # 3) CPU / RAM хоста
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 3.6), facecolor=SURFACE)
    for ax, key, title, color in (
        (axes[0], "cpu_pct", "CPU хоста, %", C1),
        (axes[1], "ram_pct", "RAM хоста, %", C3),
    ):
        x, y = to_dt(next(iter(prom[key].values())))
        ax.plot(x, y, color=color, linewidth=1.6)
        ax.axhline(80, color=CRIT, linestyle="--", linewidth=1.2, label="критерій 80%")
        ax.set_ylim(0, 100)
        style(ax, title)
        ax.legend(loc="lower right", frameon=False, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(CHARTS / "soak_cpu_ram.png", dpi=150, facecolor=SURFACE)

    # 4) Пам'ять реплік (пошук витоків)
    fig, ax = plt.subplots(figsize=(11.5, 3.8), facecolor=SURFACE)
    for (inst, pts), color in zip(sorted(prom["rss_mb"].items()), (C1, C2, C3), strict=False):
        x, y = to_dt(pts)
        tr = summary["trends"]["replica_rss_mb"][inst]
        ax.plot(
            x,
            y,
            color=color,
            linewidth=1.6,
            label=f"{inst}: {tr.get('slope_per_hour', 0):+.1f} МБ/год після прогріву",
        )
    style(ax, "Пам'ять реплік API (RSS) — витоку немає, якщо графік виходить на плато", "МБ")
    ax.legend(loc="lower right", frameon=False, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(CHARTS / "soak_memory.png", dpi=150, facecolor=SURFACE)

    # 5) З'єднання і дескриптори
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 3.8), facecolor=SURFACE)
    for (inst, pts), color in zip(sorted(prom["pool_out"].items()), (C1, C2, C3), strict=False):
        axes[0].plot(*to_dt(pts), color=color, linewidth=1.2, label=inst)
    style(axes[0], "Пул БД: видано запитам")
    active_states = {k: v for k, v in prom["pg_conn"].items() if max(x for _, x in v) > 0}
    for (state, pts), color in zip(sorted(active_states.items()), (C1, C2, C3, C4), strict=False):
        axes[1].plot(*to_dt(pts), color=color, linewidth=1.4, label=state)
    style(axes[1], "З'єднання PostgreSQL")
    for (inst, pts), color in zip(sorted(prom["fds"].items()), (C1, C2, C3), strict=False):
        axes[2].plot(*to_dt(pts), color=color, linewidth=1.4, label=inst)
    style(axes[2], "Відкриті дескриптори реплік")
    for ax in axes:
        ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.12),
            ncol=3,
            frameon=False,
            labelcolor=INK,
            fontsize=8,
        )
    fig.tight_layout()
    fig.savefig(CHARTS / "soak_connections.png", dpi=150, facecolor=SURFACE)

    print(
        json.dumps(
            {
                k: summary[k]
                for k in (
                    "throughput",
                    "latency_nginx_ms",
                    "errors",
                    "latency_stability",
                    "resources",
                )
            },
            ensure_ascii=False,
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
