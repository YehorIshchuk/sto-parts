"""ЛР4. Аналіз результатів навантажувального тесту Locust.

    python3 scripts/lab4/analyze.py docs/lab4

Вхід (у теці результатів):
  main_stats.csv       — підсумок Locust за ендпоінтами (основний тест)
  main_requests.csv    — журнал кожного запиту (ts,name,ms,ok,status,users)
  resources.csv        — CPU/RAM сервісів (scripts/lab4/sample_resources.py)
  smoke_stats.csv      — підсумок контрольного запуску (необов'язково)
Вихід:
  summary.json, summary.md — підсумкові таблиці та виявлені вузькі місця
  charts/throughput.png, latency.png, steps.png, resources.png
"""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

RES = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/lab4")
CHARTS = RES / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)

BUCKET_S = 5  # крок часових графіків
SETTLE_S = 5  # скільки секунд після виходу на ступінь не враховувати (перехідний процес)

ENDPOINT_LABELS = {
    "/parts/[sku]/availability": "Наявність запчастини",
    "/parts/[sku]/movements": "Історія переміщень",
    "/warehouses/[id]/stock": "Залишки складу",
    "/warehouses/tree": "Дерево складів",
    "/reports/low-stock": "Звіт про дефіцит",
}
GROUP_LABELS = {
    "api": "API (3 репліки)",
    "postgres": "PostgreSQL",
    "nginx": "Nginx",
    "redis": "Redis",
    "locust": "Locust (генератор)",
}

# Палітра (світла тема): категоріальні слоти у фіксованому порядку
INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
BLUE, ORANGE, AQUA, YELLOW, MAGENTA = "#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"
RED = "#e34948"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})


def pct(values, q):
    return float(np.percentile(values, q)) if len(values) else 0.0


def times(x: float) -> str:
    """«у 2 рази», «у 6 разів»."""
    n = round(x)
    return f"у {n} рази" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else f"у {n} разів"


def r1(x):
    return round(float(x), 1)


# ---------- журнал запитів ----------
rows = []
with open(RES / "main_requests.csv") as fh:
    for rec in csv.DictReader(fh):
        rows.append(
            (float(rec["ts"]), rec["name"], float(rec["ms"]), rec["ok"] == "1", int(rec["users"]))
        )
rows.sort()
t0, t_end = rows[0][0], rows[-1][0]
duration = t_end - t0
lat_all = np.array([r[2] for r in rows])
ok_all = np.array([r[3] for r in rows])

overall = {
    "requests": len(rows),
    "duration_s": r1(duration),
    "rps_avg": r1(len(rows) / duration),
    "lat_avg_ms": r1(lat_all.mean()),
    "lat_min_ms": round(float(lat_all.min()), 2),
    "lat_max_ms": r1(lat_all.max()),
    "lat_p50_ms": r1(pct(lat_all, 50)),
    "lat_p95_ms": r1(pct(lat_all, 95)),
    "lat_p99_ms": r1(pct(lat_all, 99)),
    "errors": int((~ok_all).sum()),
    "error_rate_pct": round(100 * float((~ok_all).mean()), 3),
}

# ---------- за ендпоінтами ----------
by_ep = defaultdict(list)
for _, name, ms, ok, _ in rows:
    by_ep[name].append((ms, ok))
endpoints = []
for name, vals in sorted(by_ep.items(), key=lambda kv: -len(kv[1])):
    lat = np.array([v[0] for v in vals])
    oks = np.array([v[1] for v in vals])
    endpoints.append(
        {
            "name": name,
            "label": ENDPOINT_LABELS.get(name, name),
            "requests": len(vals),
            "share_pct": r1(100 * len(vals) / len(rows)),
            "rps": r1(len(vals) / duration),
            "lat_avg_ms": r1(lat.mean()),
            "lat_min_ms": round(float(lat.min()), 2),
            "lat_max_ms": r1(lat.max()),
            "lat_p50_ms": r1(pct(lat, 50)),
            "lat_p95_ms": r1(pct(lat, 95)),
            "error_rate_pct": round(100 * float((~oks).mean()), 3),
        }
    )

# ---------- ресурси ----------
res_rows = defaultdict(list)  # group -> [(ts, cpu, mem)]
capacity_cores, capacity_mem = 1.0, 1.0
res_path = RES / "resources.csv"
if res_path.exists():
    with open(res_path) as fh:
        for rec in csv.DictReader(fh):
            if rec["group"] == "_capacity":
                capacity_cores, capacity_mem = float(rec["cpu_cores"]), float(rec["mem_mb"])
            else:
                res_rows[rec["group"]].append(
                    (float(rec["ts"]), float(rec["cpu_cores"]), float(rec["mem_mb"]))
                )
SYSTEM = ("api", "postgres", "nginx", "redis")  # сервер = усе, крім генератора


def res_window(a, b):
    """Середні CPU (ядра) і RAM (МБ) кожної групи за інтервал [a, b)."""
    out = {}
    for g, series in res_rows.items():
        sel = [s for s in series if a <= s[0] < b]
        if sel:
            out[g] = (float(np.mean([s[1] for s in sel])), float(np.mean([s[2] for s in sel])))
    return out


def server_totals(window):
    cpu = sum(window.get(g, (0, 0))[0] for g in SYSTEM)
    mem = sum(window.get(g, (0, 0))[1] for g in SYSTEM)
    return cpu, mem


resources = {}
if res_rows:
    for g, series in res_rows.items():
        sel = [s for s in series if t0 <= s[0] <= t_end] or series
        resources[g] = {
            "cpu_avg_cores": round(float(np.mean([s[1] for s in sel])), 2),
            "cpu_max_cores": round(float(np.max([s[1] for s in sel])), 2),
            "mem_avg_mb": r1(np.mean([s[2] for s in sel])),
            "mem_max_mb": r1(np.max([s[2] for s in sel])),
        }
    # Сумарно по серверу на кожен момент заміру
    stamps = sorted({s[0] for g in SYSTEM for s in res_rows.get(g, []) if t0 <= s[0] <= t_end})
    tot_cpu = [
        sum(next((s[1] for s in res_rows.get(g, []) if s[0] == ts), 0) for g in SYSTEM)
        for ts in stamps
    ]
    tot_mem = [
        sum(next((s[2] for s in res_rows.get(g, []) if s[0] == ts), 0) for g in SYSTEM)
        for ts in stamps
    ]
    all_cpu = [
        sum(next((s[1] for s in series if s[0] == ts), 0) for series in res_rows.values())
        for ts in stamps
    ]
    resources["server"] = {
        "cpu_avg_cores": round(float(np.mean(tot_cpu)), 2),
        "cpu_max_cores": round(float(np.max(tot_cpu)), 2),
        "cpu_avg_pct": r1(100 * np.mean(tot_cpu) / capacity_cores),
        "cpu_max_pct": r1(100 * np.max(tot_cpu) / capacity_cores),
        "mem_avg_mb": r1(np.mean(tot_mem)),
        "mem_max_mb": r1(np.max(tot_mem)),
        "mem_max_pct": r1(100 * np.max(tot_mem) / capacity_mem),
        "machine_cpu_max_pct": r1(100 * np.max(all_cpu) / capacity_cores),
    }
    resources["capacity"] = {"cores": capacity_cores, "mem_mb": r1(capacity_mem)}

# ---------- по ступенях навантаження ----------
targets = []
for _, _, _, _, u in rows:
    if not targets or targets[-1] != u:
        targets.append(u)
# ступінь = максимальна кількість користувачів, на якій тест тримався ≥ 15 с
counts = defaultdict(list)
for ts, _, _, _, u in rows:
    counts[u].append(ts)
step_users = sorted(u for u, ts in counts.items() if ts[-1] - ts[0] >= 15)

steps = []
for u in step_users:
    ts_all = counts[u]
    a, b = ts_all[0] + SETTLE_S, ts_all[-1]
    sel = [r for r in rows if r[4] == u and a <= r[0] <= b]
    if len(sel) < 50:
        continue
    lat = np.array([r[2] for r in sel])
    oks = np.array([r[3] for r in sel])
    win = res_window(a, b)
    cpu, mem = server_totals(win)
    # перехідний процес: момент виходу на ступінь (розгін + перші SETTLE_S секунд)
    tr = [r[2] for r in rows if ts_all[0] - 2 <= r[0] < ts_all[0] + SETTLE_S]
    steps.append(
        {
            "users": u,
            "duration_s": r1(b - a),
            "rps": r1(len(sel) / (b - a)),
            "lat_avg_ms": r1(lat.mean()),
            "lat_p50_ms": r1(pct(lat, 50)),
            "lat_p95_ms": r1(pct(lat, 95)),
            "lat_p99_ms": r1(pct(lat, 99)),
            "lat_max_ms": r1(lat.max()),
            "error_rate_pct": round(100 * float((~oks).mean()), 3),
            "transition_p95_ms": r1(pct(tr, 95)) if tr else None,
            "server_cpu_pct": r1(100 * cpu / capacity_cores) if win else None,
            "server_mem_mb": r1(mem) if win else None,
            "cpu_cores": {g: round(v[0], 2) for g, v in win.items()},
            "slowest_endpoint_p95": max(
                (
                    (
                        n,
                        r1(pct([r[2] for r in sel if r[1] == n], 95)),
                    )
                    for n in {r[1] for r in sel}
                ),
                key=lambda x: x[1],
            ),
        }
    )

# ---------- вузькі місця ----------
findings = []
if steps:
    base = steps[0]
    eff0 = base["rps"] / base["users"]
    knee = next((s for s in steps[1:] if s["lat_p95_ms"] > 3 * base["lat_p95_ms"]), None)
    sat = next((s for s in steps[1:] if s["rps"] / s["users"] < 0.8 * eff0), None)
    err = next((s for s in steps if s["error_rate_pct"] > 1.0), None)
    peak = max(steps, key=lambda s: s["rps"])
    findings.append(
        {
            "kind": "peak_throughput",
            "text": f"Максимальна пропускна здатність — {peak['rps']} RPS "
            f"при {peak['users']} VUsers "
            f"(p95 = {peak['lat_p95_ms']} мс).",
        }
    )
    if sat:
        findings.append(
            {
                "kind": "saturation",
                "users": sat["users"],
                "text": f"Насичення: з {sat['users']} VUsers пропускна здатність перестає зростати "
                f"пропорційно кількості користувачів ({sat['rps']} RPS замість очікуваних "
                f"~{round(sat['users'] * eff0)}).",
            }
        )
    if knee:
        findings.append(
            {
                "kind": "latency_knee",
                "users": knee["users"],
                "text": f"Різке зростання затримки: при {knee['users']} VUsers p95 = "
                f"{knee['lat_p95_ms']} мс — {times(knee['lat_p95_ms'] / base['lat_p95_ms'])} "
                f"більше, ніж при {base['users']} VUsers ({base['lat_p95_ms']} мс).",
            }
        )
    if err:
        findings.append(
            {
                "kind": "errors",
                "users": err["users"],
                "text": f"Помилки: з {err['users']} VUsers частка помилок "
                f"{err['error_rate_pct']}%.",
            }
        )
    else:
        findings.append(
            {"kind": "errors", "text": "Помилок (Error Rate > 1%) на жодному ступені не виявлено."}
        )
    focus = sat or knee or steps[-1]
    cores = focus.get("cpu_cores") or {}
    if cores:
        sys_cores = {g: c for g, c in cores.items() if g in SYSTEM}
        top = max(sys_cores, key=sys_cores.get) if sys_cores else None
        machine_pct = 100 * sum(cores.values()) / capacity_cores
        if top:
            findings.append(
                {
                    "kind": "cpu",
                    "users": focus["users"],
                    "text": f"Ресурси при {focus['users']} VUsers: завантаження CPU машини "
                    f"{machine_pct:.0f}% ({sum(cores.values()):.1f} з {capacity_cores:.0f} ядер); "
                    f"найбільший споживач — {GROUP_LABELS.get(top, top)} "
                    f"({sys_cores[top]:.2f} ядра), PostgreSQL — {cores.get('postgres', 0):.2f}, "
                    f"генератор Locust — {cores.get('locust', 0):.2f}.",
                }
            )
        if cores.get("locust", 0) >= 0.9:
            findings.append(
                {
                    "kind": "generator",
                    "text": "Увага: процес Locust використовує ≈1 ядро — генератор навантаження "
                    "сам наближається до межі і може занижувати результат.",
                }
            )
    spikes = [
        s
        for s in steps[1:]
        if s["transition_p95_ms"] and s["transition_p95_ms"] > 3 * s["lat_p95_ms"]
    ]
    if len(spikes) >= max(1, (len(steps) - 1) // 2):
        pg = res_rows.get("postgres", [])
        pg_txt = ""
        if pg:
            pg_in = [x[2] for x in pg if t0 <= x[0] <= t_end]
            pg_txt = (
                f" Одночасно сходинками зростає пам'ять PostgreSQL "
                f"({min(pg_in):.0f} → {max(pg_in):.0f} МБ): на кожне нове з'єднання "
                "створюється окремий серверний процес."
            )
        worst = max(spikes, key=lambda s: s["transition_p95_ms"])
        findings.append(
            {
                "kind": "ramp_spikes",
                "text": "Сплески затримки під час розгону: у перші секунди нового ступеня "
                f"p95 зростає "
                f"{times(np.median([s['transition_p95_ms'] / s['lat_p95_ms'] for s in spikes]))} "
                f"відносно сталого режиму (до {worst['transition_p95_ms']} мс при переході на "
                f"{worst['users']} VUsers) — нові користувачі відкривають нові з'єднання, пул "
                f"SQLAlchemy розширюється.{pg_txt}",
            }
        )
    slow = max(endpoints, key=lambda e: e["lat_p95_ms"])
    findings.append(
        {
            "kind": "slowest_endpoint",
            "text": f"Найповільніший ендпоінт — «{slow['label']}» ({slow['name']}): p95 = "
            f"{slow['lat_p95_ms']} мс, максимум {slow['lat_max_ms']} мс.",
        }
    )

# ---------- контрольний запуск ----------
smoke = None
if (RES / "smoke_stats.csv").exists():
    with open(RES / "smoke_stats.csv") as fh:
        agg = next(r for r in csv.DictReader(fh) if r["Name"] == "Aggregated")
    smoke = {
        "requests": int(agg["Request Count"]),
        "failures": int(agg["Failure Count"]),
        "rps": r1(float(agg["Requests/s"])),
        "lat_avg_ms": r1(float(agg["Average Response Time"])),
        "lat_p95_ms": r1(float(agg["95%"])),
        "lat_max_ms": r1(float(agg["Max Response Time"])),
    }

summary = {
    "overall": overall,
    "endpoints": endpoints,
    "steps": steps,
    "resources": resources,
    "findings": findings,
    "smoke": smoke,
}
(RES / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))


# ---------- графіки ----------
def style(ax, title=None):
    ax.set_facecolor(SURFACE)
    if title:
        ax.set_title(title, loc="left", color=INK, fontsize=10.5)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)


def shade_steps(ax):
    """Світлі смуги-підкладки, що показують ступені навантаження."""
    for i, s in enumerate(step_users):
        a, b = (counts[s][0] - t0) / 60, (counts[s][-1] - t0) / 60
        if i % 2 == 0:
            ax.axvspan(a, b, color="#f1f0ea", zorder=0, linewidth=0)


nb = int(duration // BUCKET_S) + 1
bucket_lat = [[] for _ in range(nb)]
bucket_err = [0] * nb
bucket_users = [0] * nb
for ts, _, ms, ok, u in rows:
    i = int((ts - t0) // BUCKET_S)
    bucket_lat[i].append(ms)
    bucket_err[i] += 0 if ok else 1
    bucket_users[i] = max(bucket_users[i], u)
keep = [i for i in range(nb) if len(bucket_lat[i]) > 0 and (i + 1) * BUCKET_S <= duration]
tm = np.array([(i + 0.5) * BUCKET_S / 60 for i in keep])
rps = np.array([len(bucket_lat[i]) / BUCKET_S for i in keep])
err_rps = np.array([bucket_err[i] / BUCKET_S for i in keep])
users = np.array([bucket_users[i] for i in keep])
p50 = np.array([pct(bucket_lat[i], 50) for i in keep])
p95 = np.array([pct(bucket_lat[i], 95) for i in keep])
avg = np.array([np.mean(bucket_lat[i]) for i in keep])

# 1. Пропускна здатність + кількість користувачів (два окремі графіки, спільна вісь часу)
fig, (ax1, ax2) = plt.subplots(
    2, 1, figsize=(10, 5.6), sharex=True, gridspec_kw={"height_ratios": [1, 2]}
)
fig.patch.set_facecolor("white")
style(ax1, "Кількість віртуальних користувачів (VUsers)")
shade_steps(ax1)
ax1.step(tm, users, where="mid", color=MUTED, linewidth=2)
style(ax2, "Пропускна здатність, запитів/с (RPS)")
shade_steps(ax2)
ax2.plot(tm, rps, color=BLUE, linewidth=2, label="усі запити")
if err_rps.any():
    ax2.plot(tm, err_rps, color=RED, linewidth=2, label="помилки")
    ax2.legend(frameon=False, loc="upper left")
ax2.set_xlabel("Час від початку тесту, хв", color=MUTED)
ax2.set_ylim(bottom=0)
fig.tight_layout()
fig.savefig(CHARTS / "throughput.png", dpi=150)
plt.close(fig)

# 2. Динаміка часу відповіді
fig, ax = plt.subplots(figsize=(10, 4.2))
fig.patch.set_facecolor("white")
style(ax, "Час відповіді, мс (вікно 5 с)")
shade_steps(ax)
ax.plot(tm, p95, color=ORANGE, linewidth=2, label="p95")
ax.plot(tm, avg, color=BLUE, linewidth=2, label="середній")
ax.plot(tm, p50, color=AQUA, linewidth=2, label="медіана (p50)")
ax.set_ylim(bottom=0)
ax.set_xlabel("Час від початку тесту, хв", color=MUTED)
ax.legend(frameon=False, loc="lower right", bbox_to_anchor=(1, 1.0), ncols=3)
for s in step_users:
    x = (counts[s][0] + counts[s][-1]) / 2
    ax.text(
        (x - t0) / 60,
        ax.get_ylim()[1] * 0.97,
        f"{s} VU",
        ha="center",
        va="top",
        fontsize=8.5,
        color=MUTED,
    )
fig.tight_layout()
fig.savefig(CHARTS / "latency.png", dpi=150)
plt.close(fig)

# 3. Метрики по ступенях: RPS і p95 залежно від VUsers (два графіки поруч)
if steps:
    xs = [s["users"] for s in steps]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.9))
    fig.patch.set_facecolor("white")
    style(a1, "RPS на ступені")
    a1.plot(xs, [s["rps"] for s in steps], color=BLUE, linewidth=2, marker="o", markersize=6)
    eff0 = steps[0]["rps"] / steps[0]["users"]
    a1.plot(
        xs,
        [x * eff0 for x in xs],
        color=MUTED,
        linewidth=1,
        linestyle="--",
        label="лінійне зростання",
    )
    a1.legend(frameon=False, loc="upper left")
    a1.set_xlabel("VUsers", color=MUTED)
    a1.set_ylim(bottom=0)
    style(a2, "Час відповіді на ступені, мс")
    a2.plot(xs, [s["lat_p95_ms"] for s in steps], color=ORANGE, lw=2, marker="o", ms=6, label="p95")
    a2.plot(xs, [s["lat_p50_ms"] for s in steps], color=AQUA, lw=2, marker="o", ms=6, label="p50")
    a2.legend(frameon=False, loc="upper left")
    a2.set_xlabel("VUsers", color=MUTED)
    a2.set_ylim(bottom=0)
    fig.tight_layout()
    fig.savefig(CHARTS / "steps.png", dpi=150)
    plt.close(fig)

# 4. Ресурси: CPU (ядра) і RAM (МБ) за групами
if res_rows:
    order = [g for g in ("api", "postgres", "locust", "nginx", "redis") if g in res_rows]
    colors = dict(
        zip(
            ("api", "postgres", "locust", "nginx", "redis"),
            (BLUE, ORANGE, AQUA, YELLOW, MAGENTA),
            strict=True,
        )
    )
    fig, (c1, c2) = plt.subplots(2, 1, figsize=(10, 5.8), sharex=True)
    fig.patch.set_facecolor("white")
    style(c1, f"CPU, ядер (усього: {capacity_cores:.0f})")
    style(c2, "RAM, МБ")
    for g in order:
        ser = [s for s in res_rows[g] if t0 - 5 <= s[0] <= t_end + 5]
        x = [(s[0] - t0) / 60 for s in ser]
        c1.plot(x, [s[1] for s in ser], color=colors[g], linewidth=2, label=GROUP_LABELS[g])
        c2.plot(x, [s[2] for s in ser], color=colors[g], linewidth=2, label=GROUP_LABELS[g])
    shade_steps(c1)
    shade_steps(c2)
    c1.axhline(capacity_cores, color=MUTED, linewidth=1, linestyle="--")
    c1.set_ylim(0, capacity_cores * 1.08)
    c1.text(0, capacity_cores, " межа машини", va="bottom", fontsize=8.5, color=MUTED)
    c2.set_ylim(bottom=0)
    c1.legend(frameon=False, loc="lower right", bbox_to_anchor=(1, 1.0), ncols=5, fontsize=8.5)
    c2.set_xlabel("Час від початку тесту, хв", color=MUTED)
    fig.tight_layout()
    fig.savefig(CHARTS / "resources.png", dpi=150)
    plt.close(fig)

# ---------- summary.md ----------
L = []
o = overall
peak_rps = max((s["rps"] for s in steps), default=0)
L += [
    "# ЛР4 — результати навантажувального тестування\n",
    "## Підсумкова таблиця (основний тест)\n",
    "| Метрика | Значення |",
    "|---|---|",
    f"| Тривалість | {o['duration_s']} с |",
    f"| Запитів усього | {o['requests']} |",
    f"| RPS середній / піковий (ступінь) | {o['rps_avg']} / {peak_rps} |",
    f"| Latency середня | {o['lat_avg_ms']} мс |",
    f"| Latency min / max | {o['lat_min_ms']} / {o['lat_max_ms']} мс |",
    f"| Latency p50 / p95 / p99 | {o['lat_p50_ms']} / {o['lat_p95_ms']} / {o['lat_p99_ms']} мс |",
    f"| Error Rate | {o['error_rate_pct']}% ({o['errors']} помилок) |",
]
if "server" in resources:
    sv = resources["server"]
    L += [
        f"| CPU сервера середнє / пік | {sv['cpu_avg_pct']}% / {sv['cpu_max_pct']}% "
        f"({sv['cpu_avg_cores']} / {sv['cpu_max_cores']} з {capacity_cores:.0f} ядер) |",
        f"| RAM сервера середня / пік | {sv['mem_avg_mb']} / {sv['mem_max_mb']} МБ "
        f"({sv['mem_max_pct']}% з {capacity_mem / 1024:.1f} ГБ) |",
    ]
L += [
    "\n## За ендпоінтами\n",
    "| Ендпоінт | Частка | RPS | avg | min | max | p95 | Помилки |",
    "|---|---|---|---|---|---|---|---|",
]
for e in endpoints:
    L.append(
        f"| {e['label']} | {e['share_pct']}% | {e['rps']} | {e['lat_avg_ms']} | "
        f"{e['lat_min_ms']} | "
        f"{e['lat_max_ms']} | {e['lat_p95_ms']} | {e['error_rate_pct']}% |"
    )
L += [
    "\n## По ступенях\n",
    "| VUsers | RPS | avg | p50 | p95 | p99 | max | p95 розгону | Помилки "
    "| CPU сервера | RAM сервера |",
    "|---|---|---|---|---|---|---|---|---|---|---|",
]
for s in steps:
    L.append(
        f"| {s['users']} | {s['rps']} | {s['lat_avg_ms']} | {s['lat_p50_ms']} | "
        f"{s['lat_p95_ms']} | {s['lat_p99_ms']} | {s['lat_max_ms']} | "
        f"{s['transition_p95_ms']} | {s['error_rate_pct']}% | "
        f"{s['server_cpu_pct']}% | {s['server_mem_mb']} МБ |"
    )
L += ["\n## Виявлені вузькі місця\n"] + [f"- {f['text']}" for f in findings]
if smoke:
    L += [
        "\n## Контрольний запуск\n",
        f"{smoke['requests']} запитів, {smoke['failures']} помилок, {smoke['rps']} RPS, "
        f"avg {smoke['lat_avg_ms']} мс, p95 {smoke['lat_p95_ms']} мс, "
        f"max {smoke['lat_max_ms']} мс.",
    ]
(RES / "summary.md").write_text("\n".join(L) + "\n")
print("\n".join(L))
