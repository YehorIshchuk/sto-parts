#!/usr/bin/env bash
# Замір одного етапу оптимізації ЛР7.
#
#   bash scripts/lab7/bench.sh <етап> [тривалість_с=60]
#   MODE=docker BASE_URL=http://192.168.64.6 bash scripts/lab7/bench.sh baseline
#
# 1) змішаний профіль (profile.lua) через Nginx + монітор CPU/RAM;
# 2) кожен тип запиту окремо (для атрибуції приросту по ендпоінтах).
# Результат: $RESULTS_DIR/<етап>.json (за замовч. docs/lab7/results).
set -euo pipefail

STAGE="$1"
DURATION="${2:-60}"
EP_DURATION="${EP_DURATION:-15}"
MODE="${MODE:-local}"
BASE_URL="${BASE_URL:-http://localhost}"
CONNS="${CONNS:-50}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RESULTS_DIR="${RESULTS_DIR:-$HERE/../../docs/lab7/results}"
mkdir -p "$RESULTS_DIR"
MONITOR_MODE=proc; [ "$MODE" = "docker" ] && MONITOR_MODE=docker

wrk_run() {  # $1 = тривалість, $2 = з'єднань; ENDPOINT у середовищі
    wrk -t2 -c"$2" -d"$1"s --timeout 10s -s "$HERE/profile.lua" "$BASE_URL" \
        | sed -n 's/^RESULT //p'
}

echo "=== Етап: $STAGE ($MODE, $BASE_URL) ==="
curl -fs "$BASE_URL/api/v1/health" >/dev/null || { echo "API недоступне"; exit 1; }

echo "Прогрів 10 с..."
wrk_run 10 "$CONNS" >/dev/null

echo "Змішаний профіль: $DURATION с, $CONNS з'єднань"
python3 "$HERE/resources.py" "$MONITOR_MODE" > /tmp/lab7_resources.json &
MON=$!
MIXED=$(wrk_run "$DURATION" "$CONNS")
kill -TERM "$MON"; wait "$MON" || true
RES=$(cat /tmp/lab7_resources.json)
echo "  $MIXED"
echo "  ресурси: $RES"

ENDPOINTS="{}"
for ep in availability stock movements tree report; do
    r=$(ENDPOINT=$ep wrk_run "$EP_DURATION" 20)
    echo "  $ep: $r"
    ENDPOINTS=$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); d[sys.argv[2]]=json.loads(sys.argv[3]); print(json.dumps(d))' "$ENDPOINTS" "$ep" "$r")
done

python3 - "$STAGE" "$MIXED" "$RES" "$ENDPOINTS" "$RESULTS_DIR/$STAGE.json" <<'EOF'
import json, sys, datetime
stage, mixed, res, eps, out = sys.argv[1:6]
json.dump({"stage": stage, "measured_at": datetime.datetime.now().isoformat(timespec="seconds"),
           "mixed": json.loads(mixed), "resources": json.loads(res),
           "endpoints": json.loads(eps)}, open(out, "w"), ensure_ascii=False, indent=2)
print("Збережено:", out)
EOF
