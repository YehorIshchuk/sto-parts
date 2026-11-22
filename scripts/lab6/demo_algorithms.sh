#!/usr/bin/env bash
# Додаткове завдання 1: альтернативні алгоритми балансування Nginx.
#   bash scripts/lab6/demo_algorithms.sh
set -euo pipefail
source "$(dirname "$0")/common.sh"

echo "############ 1. Weighted Round Robin (weight 3:1:1) ############"
use_algo weighted
results=$(for i in $(seq 20); do probe "$i"; done)
echo "$results"
echo "Розподіл 20 запитів (очікуємо 12 : 4 : 4):"
echo "$results" | count_by_instance

echo
echo "############ 2. IP Hash (липкі сесії) ############"
use_algo ip_hash
results=$(for i in $(seq 10); do probe "$i"; done)
echo "$results"
echo "Розподіл (один клієнт → завжди одна репліка):"
echo "$results" | count_by_instance

echo
echo "############ 3. Least Connections vs Round Robin ############"
echo "Умова: api-1 повільна (+150 мс на кожен запит), 30 паралельних клієнтів, 900 запитів."
set_replica1_latency 150

for algo in round_robin least_conn; do
    echo
    use_algo "$algo"
    clear_nginx_logs
    ab -q -k -c 30 -n 900 "$BASE_URL/api/v1/health" 2>/dev/null \
        | grep -E "Requests per second|Time per request.*\(mean\)|Failed requests|Non-2xx" | sed 's/^/    /'
    echo "  Розподіл за access-логом Nginx:"
    count_from_access_log
done

set_replica1_latency 0 >/dev/null
use_algo round_robin >/dev/null
