#!/usr/bin/env bash
# EXPLAIN (ANALYZE, BUFFERS) для ключових запитів оптимізованої версії.
#   bash scripts/lab7/explain.sh <суфікс>   # напр. before-indexes / after-indexes
# Результат: docs/lab7/explain/<запит>-<суфікс>.txt
#
# Підключення: PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE; якщо не задано — з .env.sandbox (ЛР3).
set -euo pipefail
SUFFIX="$1"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/docs/lab7/explain"
mkdir -p "$OUT"
# shellcheck disable=SC1091
[ -f "$ROOT/.env.sandbox" ] && { set -a; . "$ROOT/.env.sandbox"; set +a; }
export PGHOST="${PGHOST:-localhost}" PGUSER="${PGUSER:-$POSTGRES_USER}"
export PGPASSWORD="${PGPASSWORD:-$POSTGRES_PASSWORD}" PGDATABASE="${PGDATABASE:-$POSTGRES_DB}"

RUNS="${RUNS:-7}"

explain() {  # $1 = назва, $2 = SQL. Виконує RUNS разів, зберігає останній план і медіану часу.
    local times=() plan
    for _ in $(seq "$RUNS"); do
        plan=$(psql -X -q -c "EXPLAIN (ANALYZE, BUFFERS) $2")
        times+=("$(echo "$plan" | sed -n 's/.*Execution Time: \([0-9.]*\) ms.*/\1/p')")
    done
    local median
    median=$(printf "%s\n" "${times[@]}" | sort -n | awk '{a[NR]=$1} END {print a[int((NR+1)/2)]}')
    {
        echo "-- $1"
        echo "$2"
        echo
        echo "-- Медіана Execution Time за $RUNS запусків: $median ms (окремі: ${times[*]})"
        echo
        echo "$plan"
    } > "$OUT/$1-$SUFFIX.txt"
    printf "%-20s медіана %8s ms\n" "$1" "$median"
}

psql -X -q -c "SELECT 1" >/dev/null   # прогрів

explain movements "SELECT t.id, t.created_at, t.status, src.code, dst.code, ti.quantity
FROM transfer_items ti
JOIN transfers t ON t.id = ti.transfer_id
JOIN warehouses src ON src.id = t.source_id
JOIN warehouses dst ON dst.id = t.destination_id
WHERE ti.part_id = 123
ORDER BY t.created_at DESC, t.id DESC LIMIT 20"

explain availability "SELECT w.id, w.code, si.quantity - si.reserved AS available
FROM stock_items si JOIN warehouses w ON w.id = si.warehouse_id
WHERE si.part_id = 123 AND si.quantity > si.reserved
ORDER BY available DESC LIMIT 20"

explain stock-central "SELECT p.sku, p.name, si.quantity, si.reserved, si.min_level, COUNT(*) OVER () AS total
FROM stock_items si JOIN parts p ON p.id = si.part_id
WHERE si.warehouse_id = 1 AND si.quantity < si.min_level
ORDER BY p.sku LIMIT 50"

explain report-top-parts "SELECT p.sku, p.name, COUNT(*) AS low_locations,
       SUM(si.min_level - si.quantity) AS deficit_units
FROM stock_items si JOIN parts p ON p.id = si.part_id
WHERE si.quantity < si.min_level
GROUP BY p.sku, p.name ORDER BY deficit_units DESC, p.sku LIMIT 10"

explain report-by-region "WITH s AS (
    SELECT si.warehouse_id, si.quantity, si.min_level,
           CASE WHEN w.level = 'station' THEN w.parent_id ELSE w.id END AS region_id
    FROM stock_items si JOIN warehouses w ON w.id = si.warehouse_id)
SELECT r.code, COUNT(DISTINCT s.warehouse_id), COUNT(*),
       COUNT(*) FILTER (WHERE s.quantity < s.min_level),
       COALESCE(SUM(s.min_level - s.quantity) FILTER (WHERE s.quantity < s.min_level), 0)
FROM s JOIN warehouses r ON r.id = s.region_id GROUP BY r.code"

explain report-by-region-v2 "WITH per_warehouse AS (
    SELECT warehouse_id, COUNT(*) AS positions,
           COUNT(*) FILTER (WHERE quantity < min_level) AS low_positions,
           COALESCE(SUM(min_level - quantity) FILTER (WHERE quantity < min_level), 0) AS deficit_units
    FROM stock_items GROUP BY warehouse_id)
SELECT r.code, COUNT(*), SUM(pw.positions), SUM(pw.low_positions), SUM(pw.deficit_units)
FROM per_warehouse pw
JOIN warehouses w ON w.id = pw.warehouse_id
JOIN warehouses r ON r.id = CASE WHEN w.level = 'station' THEN w.parent_id ELSE w.id END
GROUP BY r.code"

explain tree-stock-agg "SELECT warehouse_id, COALESCE(SUM(quantity), 0),
       COUNT(*) FILTER (WHERE quantity < min_level)
FROM stock_items GROUP BY warehouse_id"
