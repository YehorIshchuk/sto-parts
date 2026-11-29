#!/usr/bin/env bash
# ЛР4. Первинне навантажувальне тестування (Locust) однією командою.
#
#   bash scripts/lab4/run.sh                 # контрольний + основний тест + аналіз (~9 хв)
#   SKIP_SMOKE=1 bash scripts/lab4/run.sh    # лише основний тест
#
# Locust працює в контейнері (профіль loadtest у docker-compose.yml) у тій самій
# мережі frontend, що й Nginx, тож на хост нічого встановлювати не потрібно.
#
# Параметри профілю (змінні оточення):
#   SMOKE_USERS=20  SMOKE_TIME=60                     — контрольний запуск
#   STEPS=100,250,500,750,1000,1250,1500  STEP_TIME=60 — ступені основного тесту
#   SPAWN_RATE=50                                     — розгін, користувачів/с
#   RUNNER=local — без Docker (локальний стенд: locust і uvicorn на цій машині)
set -euo pipefail
cd "$(dirname "$0")/../.."

RUNNER="${RUNNER:-docker}"
OUT=docs/lab4
SMOKE_USERS="${SMOKE_USERS:-20}"
SMOKE_TIME="${SMOKE_TIME:-60}"
STEPS="${STEPS:-100,250,500,750,1000,1250,1500}"
STEP_TIME="${STEP_TIME:-60}"
SPAWN_RATE="${SPAWN_RATE:-50}"
mkdir -p "$OUT"

step() { printf '\n\033[1m========== %s ==========\033[0m\n' "$*"; }

if [ "$RUNNER" = docker ]; then
    TARGET=http://nginx
    RES_DIR=/mnt/results
    step "0. Підготовка: система і образ Locust"
    docker compose up -d   # повертається, коли nginx стартував, тобто всі API вже healthy
    docker compose ps --format 'table {{.Service}}\t{{.Status}}'
    docker compose --profile loadtest build locust
    locust_run() {  # $1 = змінні оточення (KEY=VAL ...), далі — аргументи locust
        local envs=() e
        for e in $1; do envs+=(-e "$e"); done
        shift
        docker compose --profile loadtest run --rm "${envs[@]}" locust -f locustfile.py "$@"
    }
    analyze() { docker compose --profile loadtest run --rm --entrypoint python locust /mnt/scripts/analyze.py "$RES_DIR"; }
    SAMPLER_MODE=docker
else
    TARGET="${BASE_URL:-http://localhost}"
    RES_DIR="$OUT"
    locust_run() {
        local envs="$1"
        shift
        env $envs locust -f loadtest/locustfile.py "$@"
    }
    analyze() { python3 scripts/lab4/analyze.py "$OUT"; }
    SAMPLER_MODE=proc
fi

COMMON=(--headless --host "$TARGET" --only-summary --loglevel WARNING)

if [ -z "${SKIP_SMOKE:-}" ]; then
    step "1. Контрольний запуск: $SMOKE_USERS VUsers, ${SMOKE_TIME} с"
    locust_run "STEPS=$SMOKE_USERS STEP_TIME=$SMOKE_TIME SPAWN_RATE=$SPAWN_RATE" \
        "${COMMON[@]}" --csv "$RES_DIR/smoke" --html "$RES_DIR/smoke_report.html"
fi

step "2. Основний тест: ступені $STEPS VUsers по ${STEP_TIME} с, розгін $SPAWN_RATE/с"
python3 scripts/lab4/sample_resources.py "$SAMPLER_MODE" "$OUT/resources.csv" &
SAMPLER=$!
trap 'kill $SAMPLER 2>/dev/null || true' EXIT
sleep 3   # базовий рівень ресурсів до старту навантаження
locust_run "STEPS=$STEPS STEP_TIME=$STEP_TIME SPAWN_RATE=$SPAWN_RATE REQUEST_LOG=$RES_DIR/main_requests.csv" \
    "${COMMON[@]}" --csv "$RES_DIR/main" --html "$RES_DIR/main_report.html"
sleep 3
kill $SAMPLER 2>/dev/null || true
wait $SAMPLER 2>/dev/null || true
trap - EXIT

step "3. Аналіз: підсумкова таблиця, графіки, вузькі місця"
analyze

step "Готово"
echo "Результати:  $OUT/summary.md, $OUT/summary.json"
echo "Графіки:     $OUT/charts/{throughput,latency,steps,resources}.png"
echo "Звіти Locust: $OUT/main_report.html, $OUT/smoke_report.html"
