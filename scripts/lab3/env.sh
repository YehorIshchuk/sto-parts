#!/usr/bin/env bash
# ЛР3. docker compose для обраного середовища:
#   bash scripts/lab3/env.sh sandbox    up -d --build
#   bash scripts/lab3/env.sh production up -d --build
#   bash scripts/lab3/env.sh production ps | logs migrate | down
set -eo pipefail
cd "$(dirname "$0")/../.."
ENV_NAME="${1:-}"
case "$ENV_NAME" in
    sandbox|production) shift ;;
    *) echo "Використання: bash scripts/lab3/env.sh sandbox|production <команда docker compose>"; exit 1 ;;
esac
if [ ! -f ".env.$ENV_NAME" ]; then
    echo "Немає .env.$ENV_NAME — спершу виконайте: bash scripts/lab3/init_env.sh"
    exit 1
fi
exec docker compose --env-file ".env.$ENV_NAME" "$@"
