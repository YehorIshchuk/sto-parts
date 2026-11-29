#!/usr/bin/env bash
# Стрес- і пікове тестування (ЛР8, додаткове завдання 1).
#
#   bash scripts/lab8/stress.sh
#   MODE=docker BASE_URL=http://192.168.64.6 bash scripts/lab8/stress.sh
#
# Фаза A (step):     інтенсивність зростає сходинками до відмови -> точка зламу.
# Фаза B (recovery): одразу після перевантаження — робоча інтенсивність; час відновлення.
# Фаза C (spike):    фон 300 RPS + раптовий стрибок +1200 RPS на 30 с; час відновлення.
# Результат: docs/lab8/stress/{steps.jsonl, phases.json, *.log.gz}
set -euo pipefail

STEPS="${STEPS:-240 360 480 600 720 900 1200 1500}"
STEP_S="${STEP_S:-45}"
WORK_RPS="${WORK_RPS:-360}"
SPIKE_BASE="${SPIKE_BASE:-300}"
SPIKE_EXTRA="${SPIKE_EXTRA:-1200}"
MODE="${MODE:-local}"
BASE_URL="${BASE_URL:-http://localhost}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/docs/lab8/stress"
PROFILE="$ROOT/scripts/lab7/profile.lua"
mkdir -p "$OUT"
: > "$OUT/steps.jsonl"

reset_stack() {
    if [ "$MODE" = "docker" ]; then
        (cd "$ROOT" && docker compose restart api-1 api-2 api-3 nginx >/dev/null)
    else
        bash "$ROOT/scripts/lab6/local_stack.sh" down >/dev/null 2>&1 || true
        bash "$ROOT/scripts/lab6/local_stack.sh" up >/dev/null 2>&1
    fi
    for _ in $(seq 60); do curl -fs "$BASE_URL/api/v1/health" >/dev/null && break; sleep 1; done
    sleep 3
}

save_log() {  # $1 = назва фази, $2 = час початку (unix)
    if [ "$MODE" = "docker" ]; then
        (cd "$ROOT" && docker compose logs --no-log-prefix --since "$2" nginx) \
            | grep "upstream=" | gzip > "$OUT/$1.log.gz"
    else
        gzip -c /tmp/sto-nginx/logs/access.log > "$OUT/$1.log.gz"
        : > /tmp/sto-nginx/logs/access.log
    fi
}

LOADGEN="${LOADGEN:-$(command -v wrk2 >/dev/null && echo wrk2 || echo k6)}"
echo "Генератор навантаження: $LOADGEN"

load() {  # $1 = RPS, $2 = секунд, $3 = з'єднань (wrk2); для k6 максимум VU = $3 x 8
    if [ "$LOADGEN" = "k6" ]; then
        k6 run -q -e BASE_URL="$BASE_URL" -e RATE="$1" -e DURATION="$2s" \
            -e MAX_VUS="$(( $3 * 8 ))" "$ROOT/scripts/lab8/profile.k6.js" 2>&1 \
            | sed -n 's/^RESULT //p'
    else
        wrk2 -t2 -c"$3" -d"$2"s -R"$1" --timeout 10s -s "$PROFILE" "$BASE_URL" 2>&1 \
            | sed -n 's/^RESULT //p'
    fi
}

echo "=== Фаза A: сходинки ($STEPS RPS по $STEP_S с) ==="
reset_stack
[ "$MODE" = "local" ] && : > /tmp/sto-nginx/logs/access.log
A_START=$(date +%s)
for rate in $STEPS; do
    t0=$(date +%s)
    r=$(load "$rate" "$STEP_S" 128)
    echo "{\"target_rps\": $rate, \"start\": $t0, \"end\": $(date +%s), \"result\": $r}" >> "$OUT/steps.jsonl"
    echo "  $rate RPS -> $r"
done
A_END=$(date +%s)

echo "=== Фаза B: відновлення — $WORK_RPS RPS одразу після перевантаження ==="
B_START=$(date +%s)
B_RES=$(load "$WORK_RPS" 120 32)
B_END=$(date +%s)
echo "  $B_RES"
save_log steps_and_recovery "$A_START"

echo "=== Фаза C: пік — фон $SPIKE_BASE RPS, стрибок +$SPIKE_EXTRA RPS на 30 с ==="
reset_stack
[ "$MODE" = "local" ] && : > /tmp/sto-nginx/logs/access.log
C_START=$(date +%s)
load "$SPIKE_BASE" 180 32 > /tmp/lab8_spike_base.json &
BASE_PID=$!
sleep 60
S_START=$(date +%s)
SPIKE_RES=$(load "$SPIKE_EXTRA" 30 128)
S_END=$(date +%s)
wait "$BASE_PID"
C_END=$(date +%s)
echo "  стрибок: $SPIKE_RES"
echo "  фон:     $(cat /tmp/lab8_spike_base.json)"
save_log spike "$C_START"

python3 - "$OUT/phases.json" "$A_START" "$A_END" "$B_START" "$B_END" "$C_START" "$C_END" \
    "$S_START" "$S_END" "$WORK_RPS" "$SPIKE_BASE" "$SPIKE_EXTRA" "$B_RES" "$SPIKE_RES" \
    "$(cat /tmp/lab8_spike_base.json)" <<'EOF'
import json, sys
a = sys.argv[2:]
json.dump({
    "steps": {"start": int(a[0]), "end": int(a[1])},
    "recovery": {"start": int(a[2]), "end": int(a[3]), "rps": int(a[8]), "result": json.loads(a[11] or "{}")},
    "spike": {"start": int(a[4]), "end": int(a[5]), "spike_start": int(a[6]), "spike_end": int(a[7]),
              "base_rps": int(a[9]), "extra_rps": int(a[10]),
              "spike_result": json.loads(a[12] or "{}"), "base_result": json.loads(a[13] or "{}")},
}, open(sys.argv[1], "w"), indent=2)
EOF
reset_stack
echo "Готово."
