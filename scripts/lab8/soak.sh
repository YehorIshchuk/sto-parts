#!/usr/bin/env bash
# Тривалий тест стабільності (soak) ЛР8: постійна інтенсивність запитів (wrk2 -R).
#
#   bash scripts/lab8/soak.sh <RPS> <хвилин>            # напр. 360 60
#   MODE=docker BASE_URL=http://192.168.64.6 bash scripts/lab8/soak.sh 360 60
#
# Генератор: wrk2, а якщо його немає (або LOADGEN=k6) — k6 (macOS: brew install k6).
# Збір метрик: Prometheus (кожні 5 с) + access-лог Nginx (кожен запит) + підсумок генератора.
# Результат: docs/lab8/soak/{meta.json, loadgen.txt, access.log.gz}
set -euo pipefail

RATE="$1"
MINUTES="$2"
MODE="${MODE:-local}"
BASE_URL="${BASE_URL:-http://localhost}"
CONNS="${CONNS:-32}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/docs/lab8/soak"
mkdir -p "$OUT"

if [ "$MODE" = "docker" ]; then
    (cd "$ROOT" && docker compose restart api-1 api-2 api-3 nginx >/dev/null)
    (cd "$ROOT" && docker compose exec -T redis redis-cli flushall >/dev/null) || true
else
    bash "$ROOT/scripts/lab6/local_stack.sh" down >/dev/null 2>&1 || true
    bash "$ROOT/scripts/lab6/local_stack.sh" up >/dev/null 2>&1
    : > /tmp/sto-nginx/logs/access.log
fi
for _ in $(seq 60); do curl -fs "$BASE_URL/api/v1/health" >/dev/null && break; sleep 1; done

LOADGEN="${LOADGEN:-$(command -v wrk2 >/dev/null && echo wrk2 || echo k6)}"
START=$(date +%s)
echo "Soak: $RATE RPS, $MINUTES хв, генератор $LOADGEN, старт $(date '+%F %T')"
if [ "$LOADGEN" = "k6" ]; then
    k6 run -q -e BASE_URL="$BASE_URL" -e RATE="$RATE" -e DURATION="${MINUTES}m" \
        "$ROOT/scripts/lab8/profile.k6.js" > "$OUT/loadgen.txt" 2>&1 || true
else
    wrk2 -t2 -c"$CONNS" -d"${MINUTES}m" -R"$RATE" --timeout 10s --latency \
        -s "$ROOT/scripts/lab7/profile.lua" "$BASE_URL" > "$OUT/loadgen.txt" 2>&1 || true
fi
END=$(date +%s)

if [ "$MODE" = "docker" ]; then
    (cd "$ROOT" && docker compose logs --no-log-prefix --since "$START" nginx) \
        | grep "upstream=" | gzip > "$OUT/access.log.gz"
    LOG_BYTES=$(gzip -dc "$OUT/access.log.gz" | wc -c | tr -d ' ')
else
    LOG_BYTES=$(stat -c %s /tmp/sto-nginx/logs/access.log)
    gzip -c /tmp/sto-nginx/logs/access.log > "$OUT/access.log.gz"
fi

python3 - "$OUT/meta.json" "$RATE" "$MINUTES" "$CONNS" "$START" "$END" "$MODE" "${LOG_BYTES:-0}" \
    "$LOADGEN" <<'EOF'
import json, sys
out, rate, minutes, conns, start, end, mode, log_bytes, loadgen = sys.argv[1:10]
json.dump({"rate_rps": int(rate), "minutes": int(minutes), "connections": int(conns),
           "start": int(start), "end": int(end), "mode": mode, "loadgen": loadgen,
           "nginx_log_bytes": int(log_bytes)}, open(out, "w"), indent=2)
EOF
echo "Готово: $(date '+%F %T'). Підсумок ($LOADGEN):"
sed -n 's/^RESULT //p' "$OUT/loadgen.txt"
