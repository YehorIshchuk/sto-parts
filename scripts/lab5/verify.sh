#!/usr/bin/env bash
# ЛР5: перевірка контейнеризованої системи (основні завдання + multi-stage).
#
#   BASE_URL=http://192.168.64.6 bash scripts/lab5/verify.sh 2>&1 | tee docs/lab5/verify.log
#
# Кроки: збирання і запуск однією командою -> стан контейнерів -> мережі та ізоляція БД
# -> доступність API -> міграції в контейнері -> збереження даних у volume ->
# розмір образів (одноетапний vs багатоетапний).
set -uo pipefail

BASE_URL="${BASE_URL:-http://localhost}"
HOST="$(echo "$BASE_URL" | sed -E 's#^https?://##; s#[:/].*$##')"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

[ -f .env.sandbox ] || { echo "Немає файлу .env.sandbox — виконайте: bash scripts/lab3/init_env.sh"; exit 1; }
set -a; . ./.env.sandbox; set +a

step() { printf '\n\033[1m========== %s ==========\033[0m\n' "$1"; }
wait_api() {
    for _ in $(seq 90); do curl -fs "$BASE_URL/api/v1/health" >/dev/null 2>&1 && return 0; sleep 2; done
    echo "API не піднялося"; return 1
}
psql_db() { docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -X -q "$@"; }
port_open() {  # $1 = host, $2 = port -> 0 (відкрито) / інше (закрито)
    python3 -c "import socket,sys; s=socket.socket(); s.settimeout(2); sys.exit(s.connect_ex((sys.argv[1], int(sys.argv[2]))))" "$1" "$2"
}

step "1. Збирання і запуск однією командою: docker compose up --build -d"
docker compose up --build -d 2>&1 | grep -vE "^ *(=>|#[0-9])" | tail -20
wait_api && echo "API відповідає: $BASE_URL"

step "2. Стан контейнерів (docker compose ps)"
docker compose ps --format "table {{.Service}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"
echo
echo "migrate (одноразовий сервіс міграцій):"
docker compose ps -a migrate --format "  {{.Service}}: {{.Status}}"

step "3. Мережі та ізоляція бази даних"
docker network ls --filter "name=sto-parts" --format "table {{.Name}}\t{{.Driver}}\t{{.Internal}}"
for net in frontend backend; do
    printf "  %-9s: " "$net"
    docker network inspect "sto-parts_$net" \
        --format '{{range .Containers}}{{.Name}} {{end}}' 2>/dev/null | tr ' ' '\n' | sed 's/sto-parts-//; s/-1$//' \
        | grep -v '^$' | sort | tr '\n' ' '
    echo
done
echo
printf "Порт PostgreSQL 5432 на хості %s: " "$HOST"
if port_open "$HOST" 5432; then echo "ВІДКРИТИЙ (!)"; else echo "закритий — БД недоступна ззовні ✓"; fi
printf "Nginx (лише frontend) -> db:            "
docker compose exec -T nginx ping -c1 -W1 db >/dev/null 2>&1 \
    && echo "доступний (!)" || echo "недоступний — Nginx не бачить БД ✓"
printf "API (frontend + backend) -> db:5432:    "
docker compose exec -T api-1 python -c "import socket; socket.create_connection(('db', 5432), 2); print('доступний ✓')"

step "4. Доступність API"
for path in /api/v1/health /api/v1/health/db /api/v1/whoami \
            "/api/v1/parts/P-000123/availability?station_id=17&limit=3"; do
    echo "GET $path"
    curl -s "$BASE_URL$path" | head -c 400
    echo; echo
done

step "5. Міграції Alembic у контейнері"
echo "Лог сервісу migrate:"
docker compose logs --no-log-prefix migrate 2>&1 | tail -5 | sed 's/^/  /'
echo
echo "Поточна версія схеми (alembic_version) і таблиці:"
psql_db -c "SELECT version_num AS alembic_version FROM alembic_version;"
# Точний count(*) по кожній таблиці (n_live_tup з pg_stat обнуляється після рестарту VM)
psql_db -c "SELECT table_name AS table, (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I', table_name), false, true, '')))[1]::text::bigint AS rows FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 1;"

step "6. Збереження даних у Docker Volume (Data Persistence)"
psql_db -c "INSERT INTO parts (sku, name, unit_price) VALUES ('LAB5-PERSIST', 'Перевірка volume', 1)
            ON CONFLICT (sku) DO NOTHING;"
echo "Записано тестовий рядок:"
psql_db -c "SELECT id, sku, name, created_at FROM parts WHERE sku = 'LAB5-PERSIST';"
echo "-> docker compose down (контейнери видаляються, volume — ні)"
docker compose down 2>&1 | tail -3
echo
echo "Контейнерів проєкту після down: $(docker ps -a --filter "name=sto-parts" -q | wc -l | tr -d ' ')"
docker volume ls --filter "name=sto-parts_pgdata" --format "Volume на місці: {{.Name}} ({{.Driver}})"
echo
echo "-> docker compose up -d"
docker compose up -d 2>&1 | tail -2
wait_api >/dev/null
echo "Рядок після перестворення контейнерів:"
psql_db -c "SELECT id, sku, name, created_at FROM parts WHERE sku = 'LAB5-PERSIST';"
psql_db -c "DELETE FROM parts WHERE sku = 'LAB5-PERSIST';" >/dev/null
echo "(тестовий рядок видалено)"

step "7. Розмір образу: одноетапний vs багатоетапний (multi-stage)"
docker build -q -f Dockerfile.single -t sto-parts:single . >/dev/null
docker build -q -t sto-parts:multi . >/dev/null
docker image ls sto-parts --format "table {{.Repository}}:{{.Tag}}\t{{.Size}}"
echo
for tag in single multi; do
    printf "sto-parts:%-7s gcc: %-28s користувач: %s\n" "$tag" \
        "$(docker run --rm --entrypoint sh "sto-parts:$tag" -c 'command -v gcc || echo відсутній')" \
        "$(docker run --rm --entrypoint whoami "sto-parts:$tag")"
done

step "Готово"
