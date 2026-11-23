#!/usr/bin/env bash
# Та сама топологія, що й у docker-compose.yml, але без Docker:
# 3 процеси uvicorn (порти 8001-8003) + нативний Nginx на порту 80.
# Конфігурація Nginx береться з config/nginx/, адреси api-N:8000 -> 127.0.0.1:800N.
#
#   bash scripts/lab6/local_stack.sh up [round_robin|least_conn|weighted|ip_hash|single]
#   bash scripts/lab6/local_stack.sh down
#   bash scripts/lab6/local_stack.sh stop-replica 2 | start-replica 2
#   bash scripts/lab6/local_stack.sh algo least_conn
#   SLOW_REPLICA=1 SLOW_MS=150 bash scripts/lab6/local_stack.sh up   # api-1 повільніша
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PREFIX=/tmp/sto-nginx
RUN=/tmp/sto-replicas
PORT="${NGINX_PORT:-80}"
mkdir -p "$PREFIX/logs" "$RUN"

render_nginx() {   # $1 = алгоритм
    sed -e "s#/var/log/nginx/#$PREFIX/logs/#g" \
        -e "s#/etc/nginx/upstream.conf#$PREFIX/upstream.conf#" \
        -e "s#listen 80;#listen $PORT;#" \
        "$ROOT/config/nginx/nginx.conf" > "$PREFIX/nginx.conf"
    sed -E 's#api-([0-9]+):8000#127.0.0.1:800\1#g' \
        "$ROOT/config/nginx/upstreams/$1.conf" > "$PREFIX/upstream.conf"
    nginx -t -q -p "$PREFIX" -c "$PREFIX/nginx.conf"
}

start_replica() {
    local n="$1" latency=0
    [ "${SLOW_REPLICA:-}" = "$n" ] && latency="${SLOW_MS:-150}"
    # Фоном запускаємо саме uvicorn (а не підоболонку), щоб $! був PID репліки.
    (
        cd "$ROOT"
        INSTANCE_ID="api-$n" SIMULATED_LATENCY_MS="$latency" \
            nohup uvicorn app.main:app --host 127.0.0.1 --port "800$n" \
            --log-level warning > "$RUN/api-$n.log" 2>&1 &
        echo $! > "$RUN/api-$n.pid"
    )
    for _ in $(seq 50); do
        curl -fs "http://127.0.0.1:800$n/api/v1/health" >/dev/null && { echo "api-$n up (:800$n, latency=${latency}ms)"; return; }
        sleep 0.2
    done
    echo "api-$n не стартувала" >&2; exit 1
}

stop_replica() {
    local pidfile="$RUN/api-$1.pid"
    [ -f "$pidfile" ] && kill "$(cat "$pidfile")" 2>/dev/null || true
    rm -f "$pidfile"
    for _ in $(seq 25); do
        curl -fs "http://127.0.0.1:800$1/api/v1/health" >/dev/null || { echo "api-$1 зупинена"; return; }
        sleep 0.2
    done
    echo "api-$1 досі відповідає!" >&2; exit 1
}

nginx_running() { [ -f /tmp/nginx.pid ] && kill -0 "$(cat /tmp/nginx.pid)" 2>/dev/null; }

case "${1:-}" in
    up)
        # Redis для кешу (ЛР7), якщо встановлений і ще не запущений.
        if command -v redis-server >/dev/null && ! redis-cli ping >/dev/null 2>&1; then
            redis-server --daemonize yes --save "" --appendonly no >/dev/null
        fi
        redis-cli flushall >/dev/null 2>&1 || true   # кожен прогін — з холодним кешем
        render_nginx "${2:-round_robin}"
        for n in 1 2 3; do start_replica "$n"; done
        nginx_running && nginx -s stop -p "$PREFIX" -c "$PREFIX/nginx.conf" && sleep 0.5
        nginx -p "$PREFIX" -c "$PREFIX/nginx.conf"
        echo "nginx up (:$PORT, ${2:-round_robin})"
        ;;
    down)
        nginx_running && nginx -s stop -p "$PREFIX" -c "$PREFIX/nginx.conf" || true
        for n in 1 2 3; do stop_replica "$n"; done
        ;;
    algo)
        render_nginx "$2"
        nginx -s reload -p "$PREFIX" -c "$PREFIX/nginx.conf" 2>/dev/null
        sleep 1   # старі воркери завершуються плавно
        ;;
    stop-replica) stop_replica "$2" ;;
    start-replica) start_replica "$2" ;;
    *) sed -n '2,12p' "$0"; exit 1 ;;
esac
