#!/usr/bin/env bash
# Додаткове завдання 2: порівняння 1 репліки та 3 реплік за Nginx (wrk).
#
# Сценарії:
#   direct   — клієнт → api-1 напряму (без Nginx), один екземпляр
#   nginx-1  — клієнт → Nginx → 1 репліка (ізолює накладні витрати проксі)
#   nginx-3  — клієнт → Nginx → 3 репліки, Round Robin
#
#   bash scripts/lab6/loadtest.sh [тривалість_с=20] [з'єднань=50]
# Результат: docs/lab6/loadtest/results.csv + сирі звіти wrk.
set -euo pipefail
source "$(dirname "$0")/common.sh"

DURATION="${1:-20}"
CONNS="${2:-50}"
THREADS=2
DIRECT_URL="${DIRECT_URL:-http://localhost:8001}"
OUT="$(cd "$LAB6_DIR/../.." && pwd)/docs/lab6/loadtest"
mkdir -p "$OUT"
CSV="$OUT/results.csv"
echo "endpoint,scenario,rps,lat_avg_ms,lat_p50_ms,lat_p90_ms,lat_p99_ms,errors" > "$CSV"

to_ms() {  # "1.23ms" | "850.00us" | "1.02s" -> мілісекунди
    awk -v v="$1" 'BEGIN {
        if (v ~ /us$/) { sub(/us$/, "", v); printf "%.2f", v / 1000 }
        else if (v ~ /ms$/) { sub(/ms$/, "", v); printf "%.2f", v }
        else if (v ~ /s$/)  { sub(/s$/, "", v);  printf "%.2f", v * 1000 }
    }'
}

run() {   # $1 = сценарій, $2 = базовий URL, $3 = шлях
    local name="$1" url="$2$3" tag
    tag="$(basename "$3")"
    curl -fs "$url" >/dev/null                     # перевірка доступності
    wrk -t"$THREADS" -c"$CONNS" -d3s "$url" >/dev/null   # прогрів
    local report="$OUT/${tag}_${name}.txt"
    wrk -t"$THREADS" -c"$CONNS" -d"${DURATION}s" --latency "$url" > "$report"

    local rps avg p50 p90 p99 errors
    rps=$(awk '/Requests\/sec/ {print $2}' "$report")
    avg=$(to_ms "$(awk '$1 == "Latency" {print $2; exit}' "$report")")
    p50=$(to_ms "$(awk '$1 == "50%" {print $2}' "$report")")
    p90=$(to_ms "$(awk '$1 == "90%" {print $2}' "$report")")
    p99=$(to_ms "$(awk '$1 == "99%" {print $2}' "$report")")
    errors=$(awk '/Non-2xx|Socket errors/ {s += $NF} END {print s + 0}' "$report")
    echo "$tag,$name,$rps,$avg,$p50,$p90,$p99,$errors" >> "$CSV"
    printf "  %-8s %-8s RPS=%9s  avg=%7s ms  p50=%7s  p99=%7s  errors=%s\n" \
        "$tag" "$name" "$rps" "$avg" "$p50" "$p99" "$errors"
}

echo "wrk: $THREADS потоки, $CONNS з'єднань, ${DURATION} с на сценарій; CPU клієнта: $(getconf _NPROCESSORS_ONLN) ядер"
for path in /api/v1/warehouses/tree /api/v1/health; do
    echo
    echo "=== $path ==="
    run direct "$DIRECT_URL" "$path"
    use_algo single >/dev/null
    run nginx-1 "$BASE_URL" "$path"
    use_algo round_robin >/dev/null
    run nginx-3 "$BASE_URL" "$path"
done

echo
echo "Збережено: $CSV"
