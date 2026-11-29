#!/usr/bin/env bash
# ЛР5, додаткове завдання 2: режим розробки з hot-reload.
#
#   BASE_URL=http://192.168.64.6 bash scripts/lab5/dev_reload_demo.sh 2>&1 | tee docs/lab5/hot-reload.log
#
# 1) запускає систему з docker-compose.dev.yml (bind mount ./app + uvicorn --reload);
# 2) змінює код (версію застосунку в app/core/config.py) БЕЗ перезбирання образу;
# 3) показує, що сервер сам перезапустився і віддає нову версію;
# 4) повертає код і звичайний (production) режим.
set -uo pipefail

BASE_URL="${BASE_URL:-http://localhost}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
DEV="docker compose -f docker-compose.yml -f docker-compose.dev.yml"
CONFIG=app/core/config.py
OLD='app_version: str = "0.1.0"'
NEW='app_version: str = "0.1.0-hot-reload"'

step() { printf '\n\033[1m========== %s ==========\033[0m\n' "$1"; }
version() { curl -s "$BASE_URL/api/v1/health" | python3 -c "import json,sys; print(json.load(sys.stdin)['version'])" 2>/dev/null; }
edit() { python3 -c "import sys,pathlib; p=pathlib.Path(sys.argv[1]); p.write_text(p.read_text().replace(sys.argv[2], sys.argv[3]))" "$CONFIG" "$1" "$2"; }

restore() {
    edit "$NEW" "$OLD"
    step "Повернення до звичайного режиму (без bind mount і --reload)"
    docker compose up -d 2>&1 | tail -2
}
trap restore EXIT

step "1. Запуск у режимі розробки"
echo "\$ $DEV up -d"
$DEV up -d 2>&1 | tail -3
for _ in $(seq 60); do [ -n "$(version)" ] && break; sleep 2; done
echo
echo "Команда та монтування в api-1:"
docker inspect sto-parts-api-1-1 --format '  command: {{join .Config.Cmd " "}}'
docker inspect sto-parts-api-1-1 --format '{{range .Mounts}}  mount: {{.Source}} -> {{.Destination}} ({{.Type}}){{"\n"}}{{end}}'
echo "Версія до зміни коду: $(version)"

step "2. Змінюємо код на хості (образ не перезбирається)"
echo "  $CONFIG:  $OLD  ->  $NEW"
edit "$OLD" "$NEW"
start=$(date +%s)

step "3. Сервер перезапускається автоматично"
for _ in $(seq 60); do
    [ "$(version)" = "0.1.0-hot-reload" ] && break
    sleep 1
done
echo "Версія після зміни коду: $(version)  (через $(( $(date +%s) - start )) с, без docker build)"
echo
echo "Лог api-1 (uvicorn --reload):"
docker compose logs --no-log-prefix --since 2m api-1 2>&1 | grep -iE "reload|change|started|startup" | tail -6 | sed 's/^/  /'
