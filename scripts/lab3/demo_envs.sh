#!/usr/bin/env bash
# ЛР3. Порівняння тестового і робочого середовищ, запущених одночасно:
#   HOST=192.168.64.6 bash scripts/lab3/demo_envs.sh
# sandbox — порт 80, production — порт 8080 (HTTP_PORT у .env.<середовище>).
set -o pipefail
HOST="${HOST:-localhost}"
SANDBOX="${SANDBOX_URL:-http://$HOST}"
PRODUCTION="${PRODUCTION_URL:-http://$HOST:8080}"

row() {  # назва, sandbox, production (вирівнювання в символах, а не байтах — для кирилиці)
    python3 -c 'import sys; a=sys.argv[1:]; print(f"  {a[0]:<34} | {a[1]:<28} | {a[2]}")' "$1" "$2" "$3"
}
get() {  # URL [Accept] → "код тіло"
    curl -s -m 5 -H "Accept: ${2:-application/json}" -o /tmp/lab3_body -w '%{http_code}' "$1" 2>/dev/null
}
field() {  # JSON-поле з /tmp/lab3_body
    python3 -c "import json,sys; d=json.load(open('/tmp/lab3_body')); print(d.get('$1', ''))" 2>/dev/null
}

printf '\n\033[1m%s\033[0m\n' "Середовища: sandbox = $SANDBOX, production = $PRODUCTION"
row "Перевірка" "sandbox" "production"
row "$(printf -- "-%.0s" {1..34})" "$(printf -- "-%.0s" {1..28})" "$(printf -- "-%.0s" {1..28})"

s=$(get "$SANDBOX/api/v1/health"); se=$(field environment)
p=$(get "$PRODUCTION/api/v1/health"); pe=$(field environment)
row "GET /health → environment" "$s $se" "$p $pe"

row "GET /docs (Swagger)" "$(get "$SANDBOX/docs" text/html)" "$(get "$PRODUCTION/docs" text/html)"

get "$SANDBOX/api/v1/auth/demo-accounts" >/dev/null
sa=$(python3 -c "import json; print(len(json.load(open('/tmp/lab3_body'))))" 2>/dev/null)
get "$PRODUCTION/api/v1/auth/demo-accounts" >/dev/null
pa=$(python3 -c "import json; print(len(json.load(open('/tmp/lab3_body'))))" 2>/dev/null)
row "Демо-акаунти на сторінці входу" "$sa шт." "$pa шт."

s=$(get "$SANDBOX/api/v1/parts/P-000123/availability?station_id=17")
p=$(get "$PRODUCTION/api/v1/parts/P-000123/availability?station_id=17")
row "Тестова запчастина P-000123" "$s (є тестові дані)" "$p (тестових даних немає)"

s=$(get "$SANDBOX/api/v1/debug/error" text/html); grep -q Traceback /tmp/lab3_body && st="стектрейс показано" || st="без стектрейсу"
p=$(get "$PRODUCTION/api/v1/debug/error"); grep -q Traceback /tmp/lab3_body && pt="стектрейс показано" || pt="без стектрейсу"
row "Помилка 500 (/api/v1/debug/error)" "$s $st" "$p $pt"
printf '\n  Відповідь production на помилку 500:\n  %s\n' "$(cat /tmp/lab3_body)"

if command -v docker >/dev/null 2>&1; then
    printf '\n\033[1m%s\033[0m\n' "Окремі томи з даними PostgreSQL:"
    docker volume ls --format '{{.Name}}' 2>/dev/null | grep -E '^sto-parts(-production)?_pgdata$' | sed 's/^/  /' || true
fi
