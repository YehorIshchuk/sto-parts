#!/usr/bin/env bash
# Моніторинг для локального стеку без Docker: Prometheus + експортери вузла,
# PostgreSQL і Redis (пакети Ubuntu: prometheus, prometheus-*-exporter).
#
#   bash scripts/lab8/monitoring_local.sh up | down
# Prometheus UI: http://localhost:9090
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
RUN=/tmp/sto-monitoring
DATA="${PROM_DATA:-/tmp/prom-lab8}"
mkdir -p "$RUN" "$DATA"
# Облікові дані БД — з .env.sandbox (ЛР3), а не з коду.
# shellcheck disable=SC1091
set -a; . "$ROOT/.env.sandbox"; set +a

start() {  # $1 = ім'я, далі — команда
    local name="$1"; shift
    if [ -f "$RUN/$name.pid" ] && kill -0 "$(cat "$RUN/$name.pid")" 2>/dev/null; then return; fi
    nohup "$@" > "$RUN/$name.log" 2>&1 &
    echo $! > "$RUN/$name.pid"
    echo "$name запущено"
}

case "${1:-}" in
    up)
        start node-exporter prometheus-node-exporter --web.listen-address=127.0.0.1:9100
        DATA_SOURCE_NAME="postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@localhost:5432/$POSTGRES_DB?sslmode=disable" \
            start postgres-exporter prometheus-postgres-exporter --web.listen-address=127.0.0.1:9187
        start redis-exporter prometheus-redis-exporter -web.listen-address 127.0.0.1:9121 \
            -redis.addr redis://localhost:6379
        start prometheus prometheus --config.file="$ROOT/monitoring/prometheus/prometheus.local.yml" \
            --storage.tsdb.path="$DATA" --web.listen-address=127.0.0.1:9090 \
            --storage.tsdb.retention.time=7d
        ;;
    down)
        for f in "$RUN"/*.pid; do [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null; rm -f "$f"; done
        echo "моніторинг зупинено"
        ;;
    *) sed -n '2,7p' "$0"; exit 1 ;;
esac
