#!/usr/bin/env bash
# Завдання 3: серія послідовних запитів через Nginx (Round Robin).
#   bash scripts/lab6/demo_round_robin.sh [кількість, за замовч. 18]
set -euo pipefail
source "$(dirname "$0")/common.sh"

N="${1:-18}"
use_algo round_robin

echo
echo "=== $N послідовних запитів GET $BASE_URL/api/v1/whoami ==="
results=$(for i in $(seq "$N"); do probe "$i"; done)
echo "$results"

echo
echo "Розподіл:"
echo "$results" | count_by_instance

echo
echo "Відповідь API (JSON) — кожна репліка рахує власні запити:"
for _ in 1 2 3; do curl -s "$BASE_URL/api/v1/whoami"; echo; done
