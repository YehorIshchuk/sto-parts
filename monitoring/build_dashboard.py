"""Генерує дашборд Grafana (monitoring/grafana/dashboards/sto-parts.json).

Дашборд описано в коді, а не «наклікано», щоб він версіонувався разом із проєктом.
    python3 monitoring/build_dashboard.py
"""

import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "prometheus"}
RATE = "$__rate_interval"


def quantile(q: float) -> str:
    return (
        f"histogram_quantile({q}, sum by (le) "
        f"(rate(http_request_duration_seconds_bucket[{RATE}])))"
    )


# (заголовок, [(запит PromQL, легенда)], одиниця, ширина, критерій-поріг)
PANELS = [
    (
        "Пропускна здатність, запитів/с",
        [
            (f'sum(rate(http_requests_total{{route!="unmatched"}}[{RATE}]))', "усього"),
            (f"sum by (instance) (rate(http_requests_total[{RATE}]))", "{{instance}}"),
        ],
        "reqps",
        12,
        None,
    ),
    (
        "Затримка (p50 / p95 / p99), реплікою",
        [
            (quantile(0.50), "p50"),
            (quantile(0.95), "p95"),
            (quantile(0.99), "p99"),
        ],
        "s",
        12,
        None,
    ),
    (
        "Error Rate, % (критерій ≤ 0.1%)",
        [
            (
                f'100 * (sum(rate(http_requests_total{{status=~"5.."}}[{RATE}])) or vector(0)) '
                f"/ clamp_min(sum(rate(http_requests_total[{RATE}])), 1e-9)",
                "5xx %",
            ),
        ],
        "percent",
        8,
        0.1,
    ),
    (
        "CPU хоста, % (критерій ≤ 80%)",
        [
            (f'100 * (1 - avg(rate(node_cpu_seconds_total{{mode="idle"}}[{RATE}])))', "CPU"),
        ],
        "percent",
        8,
        80,
    ),
    (
        "RAM хоста, % (критерій ≤ 80%)",
        [
            ("100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)", "RAM"),
        ],
        "percent",
        8,
        80,
    ),
    (
        "Пам'ять реплік API (RSS) — пошук витоків",
        [
            ('process_resident_memory_bytes{job="api"}', "{{instance}}"),
        ],
        "bytes",
        12,
        None,
    ),
    (
        "CPU реплік API, ядра",
        [
            (f'rate(process_cpu_seconds_total{{job="api"}}[{RATE}])', "{{instance}}"),
        ],
        "short",
        12,
        None,
    ),
    (
        "Пул з'єднань до БД: видано запитам",
        [
            ("db_pool_checked_out", "{{instance}}"),
        ],
        "short",
        8,
        None,
    ),
    (
        "З'єднання PostgreSQL за станом",
        [
            ('sum by (state) (pg_stat_activity_count{datname="sto_parts"})', "{{state}}"),
        ],
        "short",
        8,
        None,
    ),
    (
        "Відкриті файлові дескриптори реплік",
        [
            ('process_open_fds{job="api"}', "{{instance}}"),
        ],
        "short",
        8,
        None,
    ),
    (
        "Кеш Redis: частка влучань, %",
        [
            (
                f'100 * sum(rate(cache_requests_total{{result="hit"}}[{RATE}])) '
                f"/ clamp_min(sum(rate(cache_requests_total[{RATE}])), 1e-9)",
                "hit %",
            ),
        ],
        "percent",
        8,
        None,
    ),
    (
        "Запити в обробці (черга реплік)",
        [
            ("http_requests_in_progress", "{{instance}}"),
        ],
        "short",
        8,
        None,
    ),
    (
        "Вільне місце на диску, %",
        [
            (
                '100 * node_filesystem_avail_bytes{mountpoint="/",fstype!="rootfs"} '
                '/ node_filesystem_size_bytes{mountpoint="/",fstype!="rootfs"}',
                "/",
            ),
        ],
        "percent",
        8,
        None,
    ),
]


def panel(idx, title, targets, unit, width, threshold, x, y):
    field = {"unit": unit, "custom": {"lineWidth": 2, "fillOpacity": 8}}
    if threshold is not None:
        field["thresholds"] = {
            "mode": "absolute",
            "steps": [{"color": "green", "value": None}, {"color": "red", "value": threshold}],
        }
        field["custom"]["thresholdsStyle"] = {"mode": "dashed"}
    return {
        "id": idx,
        "type": "timeseries",
        "title": title,
        "datasource": DS,
        "gridPos": {"h": 8, "w": width, "x": x, "y": y},
        "fieldConfig": {"defaults": field, "overrides": []},
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom"},
            "tooltip": {"mode": "multi"},
        },
        "targets": [
            {"refId": chr(65 + i), "datasource": DS, "expr": expr, "legendFormat": legend}
            for i, (expr, legend) in enumerate(targets)
        ],
    }


def build() -> dict:
    panels, x, y = [], 0, 0
    for idx, (title, targets, unit, width, threshold) in enumerate(PANELS, start=1):
        if x + width > 24:
            x, y = 0, y + 8
        panels.append(panel(idx, title, targets, unit, width, threshold, x, y))
        x += width
    return {
        "uid": "sto-parts-soak",
        "title": "STO Parts — стабільність і ресурси",
        "tags": ["sto-parts", "lab8"],
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "10s",
        "time": {"from": "now-1h", "to": "now"},
        "panels": panels,
    }


if __name__ == "__main__":
    out = Path(__file__).parent / "grafana/dashboards/sto-parts.json"
    out.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n")
    print("Збережено:", out)
