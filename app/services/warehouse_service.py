"""Робота з ієрархією складів."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.warehouse import WarehouseNode

# Рекурсивний CTE обходить дерево від коренів; залишки агрегуються в окремому CTE.
TREE_SQL = text(
    """
    WITH RECURSIVE tree AS (
        SELECT id, code, name, level, parent_id, 0 AS depth
        FROM warehouses
        WHERE parent_id IS NULL AND is_active
        UNION ALL
        SELECT w.id, w.code, w.name, w.level, w.parent_id, t.depth + 1
        FROM warehouses w
        JOIN tree t ON w.parent_id = t.id
        WHERE w.is_active
    ),
    stock AS (
        SELECT warehouse_id,
               COALESCE(SUM(quantity), 0) AS total_quantity,
               COUNT(*) FILTER (WHERE quantity < min_level) AS low_stock_positions
        FROM stock_items
        GROUP BY warehouse_id
    )
    SELECT t.id, t.code, t.name, t.level, t.parent_id,
           COALESCE(s.total_quantity, 0) AS total_quantity,
           COALESCE(s.low_stock_positions, 0) AS low_stock_positions
    FROM tree t
    LEFT JOIN stock s ON s.warehouse_id = t.id
    ORDER BY t.depth, t.code
"""
)


async def get_warehouse_tree(session: AsyncSession) -> list[WarehouseNode]:
    rows = (await session.execute(TREE_SQL)).mappings().all()

    nodes: dict[int, WarehouseNode] = {}
    roots: list[WarehouseNode] = []
    for row in rows:  # рядки впорядковані за глибиною — батько завжди раніше за дітей
        node = WarehouseNode(
            id=row["id"],
            code=row["code"],
            name=row["name"],
            level=row["level"],
            total_quantity=row["total_quantity"],
            low_stock_positions=row["low_stock_positions"],
        )
        nodes[node.id] = node
        parent = nodes.get(row["parent_id"]) if row["parent_id"] else None
        (parent.children if parent else roots).append(node)
    return roots
