#!/usr/bin/env bash
# Завдання 4: відмовостійкість. Зупиняємо api-2 і показуємо, що Nginx
# виключає її з ротації, а клієнти не отримують жодної помилки.
#   bash scripts/lab6/demo_failover.sh
set -euo pipefail
source "$(dirname "$0")/common.sh"

use_algo round_robin
clear_nginx_logs

echo
echo "=== Етап 1. Усі репліки працюють ==="
for i in $(seq 6); do probe "$i"; done

echo
echo "=== Етап 2. Симулюємо збій: зупиняємо api-2 ($(date +%T)) ==="
stop_replica 2

echo
echo "=== Етап 3. 12 запитів, поки api-2 недоступна ==="
results=$(for i in $(seq 12); do probe "$i"; done)
echo "$results"
echo
echo "Розподіл (очікуємо лише api-1 та api-3):"
echo "$results" | count_by_instance
fails=$(echo "$results" | grep -vc 'HTTP 200' || true)
echo "Невдалих відповідей клієнту: $fails"

echo
echo "Журнал помилок Nginx (виявлення збою та виключення репліки):"
nginx_error_log | grep -E "connect\(\) failed|timed out|upstream server temporarily disabled|no live upstreams" \
    | sed -E 's/^[0-9\/]+ //; s/, client:.*upstream: /  upstream: /; s/, host:.*//' | head -6

echo
echo "=== Етап 4. Відновлюємо api-2 ($(date +%T)) ==="
start_replica 2
echo "Чекаємо завершення fail_timeout=10s, після якого Nginx знову пробує репліку..."
sleep 11

echo
echo "=== Етап 5. api-2 повернулась у ротацію ==="
results=$(for i in $(seq 9); do probe "$i"; done)
echo "$results"
echo
echo "Розподіл:"
echo "$results" | count_by_instance
