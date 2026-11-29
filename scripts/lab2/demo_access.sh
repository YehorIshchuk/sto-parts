#!/usr/bin/env bash
# ЛР2. Демонстрація розмежування доступу через API (curl), той самий набір сценаріїв, що й у тестах:
#   401 — анонімний доступ, 200/401 — вхід, 403 — адмін-панель для звичайного користувача,
#   403 — IDOR (чужий профіль і чужа заявка).
#
#   BASE_URL=http://192.168.64.6 bash scripts/lab2/demo_access.sh
set -o pipefail
BASE="${BASE_URL:-http://localhost}/api/v1"
J='Content-Type: application/json'

step() { printf '\n\033[1m========== %s ==========\033[0m\n' "$*"; }
# code METHOD URL [TOKEN] [JSON] — друкує HTTP-код і тіло відповіді
code() {
    local auth=() data=()
    [ -n "${3:-}" ] && auth=(-H "Authorization: Bearer $3")
    [ -n "${4:-}" ] && data=(-H "$J" -d "$4")
    local out
    # ${a[@]+"${a[@]}"} — порожній масив коректно працює і в bash 3.2 (macOS)
    out=$(curl -s -o /tmp/lab2_body -w '%{http_code}' -X "$1" ${auth[@]+"${auth[@]}"} ${data[@]+"${data[@]}"} "$BASE$2")
    printf '  %-6s %-40s → %s  %s\n' "$1" "$2" "$out" "$(head -c 110 /tmp/lab2_body)"
}
token() {
    curl -s -H "$J" -d "{\"username\":\"$1\",\"password\":\"$2\"}" "$BASE/auth/login" \
        | python3 -c "import json,sys; print(json.load(sys.stdin).get('access_token',''))"
}
uid() {
    curl -s -H "Authorization: Bearer $1" "$BASE/auth/me" \
        | python3 -c "import json,sys; print(json.load(sys.stdin)['id'])"
}

SUFFIX=$(date +%s | tail -c 5)
U1="demo_a$SUFFIX"
U2="demo_b$SUFFIX"

step "1. Анонімний доступ до захищених маршрутів → 401"
code GET /auth/me
code GET /admin/users
code GET /transfers

step "2. Реєстрація звичайних користувачів (роль з запиту ігнорується)"
code POST /auth/register "" "{\"username\":\"$U1\",\"password\":\"secret-123\",\"full_name\":\"Демо А\",\"station_id\":17,\"role\":\"admin\"}"
code POST /auth/register "" "{\"username\":\"$U2\",\"password\":\"secret-123\",\"full_name\":\"Демо Б\",\"station_id\":5}"

step "3. Вхід: правильний пароль → 200, неправильний → 401"
code POST /auth/login "" "{\"username\":\"$U1\",\"password\":\"secret-123\"}"
code POST /auth/login "" "{\"username\":\"$U1\",\"password\":\"wrong-pass\"}"
TA=$(token "$U1" secret-123)
TB=$(token "$U2" secret-123)
TADMIN=$(token admin admin123)
TLOG=$(token logist logist123)
IDA=$(uid "$TA")
IDB=$(uid "$TB")

step "4. Вертикальне розмежування: адмін-панель"
code GET /admin/users "$TA"
code GET /admin/users "$TLOG"
code GET /admin/users "$TADMIN"

step "5. Горизонтальне розмежування (IDOR): чужий профіль"
code PATCH "/users/$IDA" "$TA" '{"full_name":"Демо А (змінено)"}'
code PATCH "/users/$IDB" "$TA" '{"full_name":"Зламано"}'
code GET "/users/$IDB" "$TA"

step "6. Заявки на переміщення (MVP): чужа заявка → 403"
code POST /transfers "$TB" '{"sku":"P-000123","quantity":2,"source_warehouse_id":1}'
TID=$(python3 -c "import json; print(json.load(open('/tmp/lab2_body'))['id'])")
code PATCH "/transfers/$TID" "$TA" '{"quantity":1}'
code POST "/transfers/$TID/cancel" "$TA"
code POST "/transfers/$TID/approve" "$TB"
code POST "/transfers/$TID/approve" "$TLOG"
code POST /transfers "$TA" '{"sku":"P-000123","quantity":900,"source_warehouse_id":1}'
