# Спільні функції для демо-скриптів лабораторної №6.
# MODE=docker (за замовчуванням) — стек із docker-compose.yml
# MODE=local                    — стек із scripts/lab6/local_stack.sh (без Docker)

MODE="${MODE:-docker}"
BASE_URL="${BASE_URL:-http://localhost}"
LAB6_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "$MODE" = "local" ]; then
    NGINX_LOG="${NGINX_LOG:-/tmp/sto-nginx/logs/access.log}"
    NGINX_ERR="${NGINX_ERR:-/tmp/sto-nginx/logs/error.log}"
fi

stop_replica() {   # $1 = 1|2|3
    if [ "$MODE" = "local" ]; then
        bash "$LAB6_DIR/local_stack.sh" stop-replica "$1"
    else
        docker compose stop "api-$1"
    fi
}

start_replica() {
    if [ "$MODE" = "local" ]; then
        bash "$LAB6_DIR/local_stack.sh" start-replica "$1"
    else
        docker compose start "api-$1"
        until [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q "api-$1")")" = healthy ]; do
            sleep 1
        done
    fi
}

use_algo() {       # $1 = round_robin | least_conn | weighted | ip_hash | single
    if [ "$MODE" = "local" ]; then
        bash "$LAB6_DIR/local_stack.sh" algo "$1"
    else
        LB_ALGO="$1" docker compose up -d --force-recreate --no-deps nginx >/dev/null
        until curl -fs "$BASE_URL/nginx-health" >/dev/null; do sleep 0.5; done
    fi
    echo ">>> Алгоритм балансування: $1"
}

nginx_error_log() {
    if [ "$MODE" = "local" ]; then cat "$NGINX_ERR"; else docker compose logs --no-log-prefix nginx 2>&1 | grep -E "error|warn"; fi
}

nginx_access_log() {
    if [ "$MODE" = "local" ]; then cat "$NGINX_LOG"; else docker compose logs --no-log-prefix nginx 2>&1 | grep "upstream="; fi
}

clear_nginx_logs() {
    if [ "$MODE" = "local" ]; then : > "$NGINX_LOG"; : > "$NGINX_ERR"; fi
}

# Один запит: друкує "№  HTTP-код  репліка  адреса  час"
probe() {          # $1 = номер, $2 = шлях (за замовч. /api/v1/whoami)
    local path="${2:-/api/v1/whoami}"
    curl -s -o /dev/null -D - -w 'HTTP %{http_code} %{time_total}\n' "$BASE_URL$path" \
        | awk -v n="$1" '
            tolower($1) == "x-instance-id:"   { id = $2 }
            tolower($1) == "x-upstream-addr:" { up = $0; sub(/^[^:]*: */, "", up) }
            /^HTTP [0-9]+ [0-9.]+$/           { code = $2; t = $3 }
            END { gsub(/\r/, "", id); gsub(/\r/, "", up);
                  printf "%3d  HTTP %s  %-6s  upstream=%-32s  %.3fs\n", n, code, id, up, t }'
}

# Рахує розподіл по репліках з рядків, що містять "  api-N  "
count_by_instance() {
    grep -oE ' api-[0-9]+ ' | sort | uniq -c | awk '{printf "    %-6s → %3d\n", $2, $1}'
}

# Розподіл запитів по репліках за access-логом Nginx (для навантажувальних прогонів)
count_from_access_log() {
    nginx_access_log | grep -oE 'instance=api-[0-9]+' | sort | uniq -c \
        | awk '{t[$2]=$1; s+=$1} END {for (k in t) printf "    %-15s → %5d  (%4.1f%%)\n", k, t[k], 100*t[k]/s}' | sort
}

# Зробити api-1 повільною (мс) або повернути нормальну швидкість (0)
set_replica1_latency() {
    if [ "$MODE" = "local" ]; then
        bash "$LAB6_DIR/local_stack.sh" stop-replica 1 >/dev/null
        SLOW_REPLICA=1 SLOW_MS="$1" bash "$LAB6_DIR/local_stack.sh" start-replica 1
    else
        API1_LATENCY_MS="$1" docker compose up -d --no-deps api-1
        until [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q api-1)")" = healthy ]; do
            sleep 1
        done
    fi
}
