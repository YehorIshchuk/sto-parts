#!/usr/bin/env bash
# Повний прогін ЛР7 у Docker: усі етапи оптимізації по черзі (git-теги).
#
#   BASE_URL=http://192.168.64.6 bash scripts/lab7/run_stages.sh
#
# Для кожного етапу (lab7-baseline -> lab7-queries -> lab7-indexes -> lab7-cache):
#   git checkout <тег> -> docker compose up --build -> перевірка еталонних
#   відповідей (golden) -> bench.sh (MODE=docker).
# Інструменти заміру беруться з поточної версії (копіюються у тимчасову теку),
# тож профіль навантаження однаковий для всіх етапів.
# Результат: docs/lab7/results-docker/*.json і docs/lab7/charts-docker/*.png
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
export BASE_URL="${BASE_URL:-http://localhost}"
STAGES=(baseline queries indexes cache)

if [ -n "$(git status --porcelain)" ]; then
    echo "Є незакомічені зміни — закомітьте або сховайте їх (git stash) перед прогоном."
    exit 1
fi
ORIG_REF="$(git symbolic-ref -q --short HEAD || git rev-parse HEAD)"
TMP="$(mktemp -d)"
cp -r scripts/lab7 "$TMP/lab7"
cp docs/lab7/golden.json "$TMP/golden.json"
mkdir -p "$TMP/results"
trap 'git checkout -q "$ORIG_REF"' EXIT

wait_api() {
    for _ in $(seq 120); do
        curl -fs "$BASE_URL/api/v1/health" >/dev/null 2>&1 && return
        sleep 2
    done
    echo "API не піднялося"; exit 1
}

echo "### Підготовка: великий набір даних, схема БД без індексів ЛР7"
docker compose up -d --build
docker compose run --rm migrate alembic downgrade b7dd840701d2
docker compose run --rm migrate python -m scripts.seed_large

for stage in "${STAGES[@]}"; do
    echo
    echo "################ Етап: $stage ################"
    git checkout -q "lab7-$stage"
    docker compose up -d --build --remove-orphans   # migrate застосує міграції етапу
    wait_api
    docker compose exec -T redis redis-cli flushall >/dev/null 2>&1 || true
    python3 - "$TMP/golden.json" "$BASE_URL" "$TMP/lab7/golden.py" <<'EOF'
import importlib.util, json, sys
golden_path, base, script = sys.argv[1:4]
spec = importlib.util.spec_from_file_location("golden", script)
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
expected = {p: tuple(v) for p, v in json.load(open(golden_path)).items()}
paths = g.build_requests()
bad = [p for p in paths if g.fetch(base, p) != expected.get(p)]
print(f"Еталонні відповіді: перевірено {len(paths)}, розбіжностей {len(bad)}")
EOF
    MODE=docker PROJECT_ROOT="$ROOT" RESULTS_DIR="$TMP/results" bash "$TMP/lab7/bench.sh" "$stage" 60
done

git checkout -q "$ORIG_REF"
trap - EXIT
docker compose up -d --build --remove-orphans
mkdir -p docs/lab7/results-docker
cp "$TMP"/results/*.json docs/lab7/results-docker/
python3 scripts/lab7/plot_results.py docs/lab7/results-docker docs/lab7/charts-docker
echo
echo "Готово: docs/lab7/results-docker/, графіки: docs/lab7/charts-docker/"
