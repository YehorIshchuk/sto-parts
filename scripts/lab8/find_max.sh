#!/usr/bin/env bash
# Пошук максимальної пропускної здатності (ЛР8, крок 1) і робочої інтенсивності = 75%.
#
#   BASE_URL=http://192.168.64.6 bash scripts/lab8/find_max.sh
#
# Змішаний профіль ЛР7 (wrk, замкнений цикл) при різній кількості клієнтів.
# Результат: docs/lab8/01-max-rps.log
set -euo pipefail
BASE_URL="${BASE_URL:-http://localhost}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/docs/lab8/01-max-rps.log"
mkdir -p "$(dirname "$OUT")"

curl -fs "$BASE_URL/api/v1/health" >/dev/null || { echo "API недоступне: $BASE_URL"; exit 1; }
echo "Прогрів 10 с..."
wrk -t2 -c16 -d10s -s "$ROOT/scripts/lab7/profile.lua" "$BASE_URL" >/dev/null

: > "$OUT"
best=0
for c in 8 16 32 64; do
    r=$(wrk -t2 -c"$c" -d30s --timeout 10s -s "$ROOT/scripts/lab7/profile.lua" "$BASE_URL" \
        | sed -n 's/^RESULT //p')
    echo "c=$c: $r" | tee -a "$OUT"
    rps=$(python3 -c 'import json,sys; print(int(json.loads(sys.argv[1])["rps"]))' "$r")
    [ "$rps" -gt "$best" ] && best=$rps
done
target=$(( best * 75 / 100 ))
echo | tee -a "$OUT"
echo "Максимум ≈ $best RPS -> робоча інтенсивність (75%): $target RPS" | tee -a "$OUT"
