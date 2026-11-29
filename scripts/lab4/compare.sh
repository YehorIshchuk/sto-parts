#!/usr/bin/env bash
# Порівняльні прогони тим самим інструментом і профілем, що й у ЛР4 (Locust).
#
#   bash scripts/lab4/compare.sh              # обидва порівняння (~20 хв)
#   bash scripts/lab4/compare.sh baseline     # лише ЛР7: система ДО оптимізацій
#   bash scripts/lab4/compare.sh single       # лише ЛР6: одна репліка за Nginx
#
# baseline — версія з git-тегу lab7-baseline (до оптимізацій ЛР7: N+1, без
#            індексів, без кешу). Код береться через `git worktree` в окрему теку,
#            тож робоча копія (і незакомічені файли) не змінюється.
# single   — поточна версія, але Nginx направляє весь трафік на одну репліку
#            (LB_ALGO=single).
# «ПІСЛЯ» / «3 репліки» — результати основного тесту ЛР4 (docs/lab4/summary.json).
#
# Профіль — як у ЛР4: STEPS=100,250,500,750,1000,1250,1500, STEP_TIME=60, SPAWN_RATE=50.
# Результати: docs/lab4/compare/<етап>/ і графіки docs/lab4/compare/*.png
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
WHAT="${1:-all}"
STEPS="${STEPS:-100,250,500,750,1000,1250,1500}"
STEP_TIME="${STEP_TIME:-60}"
SPAWN_RATE="${SPAWN_RATE:-50}"
IMAGE=sto-parts-locust:lab4
OUT="$ROOT/docs/lab4/compare"
mkdir -p "$OUT"

step() { printf '\n\033[1m========== %s ==========\033[0m\n' "$*"; }

nginx_network() {  # мережа, у якій працює nginx поточного стека
    docker inspect "$(docker ps -qf name=sto-parts-nginx)" \
        --format '{{range $k, $v := .NetworkSettings.Networks}}{{println $k}}{{end}}' \
        | grep -v '^$' | head -1
}

wait_nginx() {
    for _ in $(seq 90); do
        docker exec "$(docker ps -qf name=sto-parts-nginx)" \
            wget -qO- http://127.0.0.1/api/v1/health >/dev/null 2>&1 && return
        sleep 2
    done
    echo "API за Nginx не відповідає:"
    docker logs --tail 20 "$(docker ps -aqf name=sto-parts-nginx)" 2>&1 || true
    exit 1
}

run_profile() {  # $1 = назва етапу
    local name="$1" dir="$OUT/$1" net
    rm -rf "$dir" && mkdir -p "$dir"
    net="$(nginx_network)"
    echo "Мережа: $net; ступені: $STEPS по ${STEP_TIME} с"
    python3 scripts/lab4/sample_resources.py docker "$dir/resources.csv" &
    local sampler=$!
    sleep 3
    docker run --rm --name "sto-parts-locust-$name" --network "$net" \
        -v "$ROOT/loadtest:/mnt/locust:ro" -v "$dir:/mnt/results" \
        -e STEPS="$STEPS" -e STEP_TIME="$STEP_TIME" -e SPAWN_RATE="$SPAWN_RATE" \
        -e REQUEST_LOG=/mnt/results/main_requests.csv \
        "$IMAGE" -f locustfile.py --headless --host http://nginx --only-summary \
        --loglevel WARNING --csv /mnt/results/main --html /mnt/results/main_report.html \
        || true   # Locust повертає 1, якщо були помилки запитів — це теж результат
    sleep 3
    kill $sampler 2>/dev/null || true
    wait $sampler 2>/dev/null || true
    docker run --rm -v "$ROOT/scripts/lab4:/mnt/scripts:ro" -v "$dir:/mnt/results" \
        --entrypoint python "$IMAGE" /mnt/scripts/analyze.py /mnt/results \
        | sed -n '/Підсумкова таблиця/,/## За ендпоінтами/p;/Виявлені вузькі місця/,$p'
}

step "Підготовка: образ Locust"
docker build -q -t "$IMAGE" loadtest

if [ "$WHAT" = all ] || [ "$WHAT" = baseline ]; then
    step "ЛР7 «ДО»: версія lab7-baseline (без оптимізацій)"
    git rev-parse -q --verify lab7-baseline >/dev/null || { echo "немає git-тегу lab7-baseline"; exit 1; }
    WT="$HOME/.sto-parts-baseline"
    git worktree remove --force "$WT" 2>/dev/null || rm -rf "$WT"
    git worktree prune
    git worktree add -q --detach "$WT" lab7-baseline
    restore() {
        step "Повернення до поточної версії"
        (cd "$WT" && docker compose -p sto-parts down --remove-orphans) >/dev/null 2>&1 || true
        git worktree remove --force "$WT" 2>/dev/null || true
        docker compose up -d --build --remove-orphans   # migrate поверне індекси ЛР7
    }
    trap restore EXIT
    # Індекси ЛР7 знімаємо поточним кодом (у baseline немає файлу цієї міграції)
    docker compose up -d
    docker compose run --rm migrate alembic downgrade b7dd840701d2
    docker compose down --remove-orphans
    (cd "$WT" && docker compose -p sto-parts up -d --build)
    wait_nginx
    docker exec "$(docker ps -qf name=sto-parts-redis)" redis-cli flushall >/dev/null 2>&1 || true
    run_profile baseline
    restore
    trap - EXIT
fi

if [ "$WHAT" = all ] || [ "$WHAT" = single ]; then
    step "ЛР6: одна репліка за Nginx (LB_ALGO=single)"
    docker compose up -d
    LB_ALGO=single docker compose up -d --force-recreate nginx
    trap 'docker compose up -d --force-recreate nginx' EXIT
    wait_nginx
    run_profile single
    docker compose up -d --force-recreate nginx   # назад до round_robin
    trap - EXIT
fi

step "Порівняльні графіки"
docker run --rm -v "$ROOT/scripts/lab4:/mnt/scripts:ro" -v "$ROOT/docs/lab4:/mnt/lab4" \
    --entrypoint python "$IMAGE" /mnt/scripts/compare_plot.py /mnt/lab4
echo
echo "Готово: docs/lab4/compare/ (summary.json кожного етапу, compare.md, *.png)"
