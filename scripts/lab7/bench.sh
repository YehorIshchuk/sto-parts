#!/usr/bin/env bash
# Замір одного етапу оптимізації ЛР7.
#
#   bash scripts/lab7/bench.sh <етап> [тривалість_с=60]
#   MODE=docker BASE_URL=http://192.168.64.6 bash scripts/lab7/bench.sh baseline
#
# Профіль однаковий для всіх етапів:
#   1) робочий:  змішаний сценарій (profile.lua), 8 клієнтів, 60 с + монітор CPU/RAM;
#   2) по ендпоінтах: кожен тип запиту окремо, 8 клієнтів, 15 с (атрибуція приросту);
#   3) стрес:    змішаний сценарій, 50 клієнтів, 30 с (чи немає каскадної відмови).
# Перед кожним блоком стек перезапускається, щоб залишки попереднього навантаження
# не впливали на результат. Результат: $RESULTS_DIR/<етап>.json
set -euo pipefail

STAGE="$1"
DURATION="${2:-60}"
EP_DURATION="${EP_DURATION:-15}"
STRESS_DURATION="${STRESS_DURATION:-30}"
CONNS="${CONNS:-8}"
STRESS_CONNS="${STRESS_CONNS:-50}"
MODE="${MODE:-local}"
BASE_URL="${BASE_URL:-http://localhost}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="${PROJECT_ROOT:-$(cd "$HERE/../.." && pwd)}"
RESULTS_DIR="${RESULTS_DIR:-$ROOT/docs/lab7/results}"
mkdir -p "$RESULTS_DIR"

if [ "$MODE" = "docker" ]; then
    MONITOR_MODE=docker
    reset_stack() {
        (cd "$ROOT" && docker compose restart api-1 api-2 api-3 nginx >/dev/null 2>&1)
        (cd "$ROOT" && docker compose exec -T redis redis-cli flushall >/dev/null 2>&1) || true
        for _ in $(seq 60); do curl -fs "$BASE_URL/api/v1/health" >/dev/null && break; sleep 1; done
        sleep 3
    }
else
    MONITOR_MODE=proc
    reset_stack() {
        bash "$ROOT/scripts/lab6/local_stack.sh" down >/dev/null 2>&1 || true
        bash "$ROOT/scripts/lab6/local_stack.sh" up >/dev/null 2>&1
    }
fi

wrk_run() {  # $1 = тривалість, $2 = клієнтів; ENDPOINT у середовищі
    wrk -t2 -c"$2" -d"$1"s --timeout 10s -s "$HERE/profile.lua" "$BASE_URL" \
        | sed -n 's/^RESULT //p'
}

echo "=== Етап: $STAGE ($MODE, $BASE_URL) ==="
reset_stack
curl -fs "$BASE_URL/api/v1/health" >/dev/null || { echo "API недоступне"; exit 1; }

echo "Прогрів 10 с..."
wrk_run 10 "$CONNS" >/dev/null

echo "1) Робочий профіль: $DURATION с, $CONNS клієнтів"
python3 "$HERE/resources.py" "$MONITOR_MODE" > /tmp/lab7_resources.json &
MON=$!
MIXED=$(wrk_run "$DURATION" "$CONNS")
kill -TERM "$MON"; wait "$MON" || true
RES=$(cat /tmp/lab7_resources.json)
echo "   $MIXED"
echo "   ресурси: $RES"

echo "2) По ендпоінтах: по $EP_DURATION с, $CONNS клієнтів"
ENDPOINTS="{}"
for ep in availability stock movements tree report; do
    reset_stack
    r=$(ENDPOINT=$ep wrk_run "$EP_DURATION" "$CONNS")
    echo "   $ep: $r"
    ENDPOINTS=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); d[sys.argv[2]]=json.loads(sys.argv[3]); print(json.dumps(d))' "$ENDPOINTS" "$ep" "$r")
done

echo "3) Стрес: $STRESS_DURATION с, $STRESS_CONNS клієнтів"
reset_stack
STRESS=$(wrk_run "$STRESS_DURATION" "$STRESS_CONNS")
echo "   $STRESS"

python3 - "$STAGE" "$MIXED" "$RES" "$ENDPOINTS" "$STRESS" "$RESULTS_DIR/$STAGE.json" <<'EOF'
import json, sys, datetime
stage, mixed, res, eps, stress, out = sys.argv[1:7]
json.dump({"stage": stage, "measured_at": datetime.datetime.now().isoformat(timespec="seconds"),
           "mixed": json.loads(mixed), "resources": json.loads(res),
           "endpoints": json.loads(eps), "stress": json.loads(stress)},
          open(out, "w"), ensure_ascii=False, indent=2)
print("Збережено:", out)
EOF
reset_stack
