"""Бізнес-логіка: наявність запчастин, залишки складів, переміщення, звіт про дефіцит.

Оптимізація (ЛР7, етап 1): кожен ендпоінт виконує фіксовану кількість SQL-запитів
(1–3) замість N+1. Фільтрація, сортування, пагінація та агрегація виконуються в
PostgreSQL, а в Python потрапляють лише рядки, потрібні для відповіді, —
без створення ORM-об'єктів.
"""

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.catalog import (
    AvailabilityLocation,
    LowStockReport,
    PartAvailability,
    PartDeficit,
    PartMovement,
    RegionDeficit,
    StockPage,
    StockRow,
)


async def _get_part(session: AsyncSession, sku: str):
    part = (
        await session.execute(
            text("SELECT id, sku, name FROM parts WHERE sku = :sku"), {"sku": sku}
        )
    ).first()
    if part is None:
        raise HTTPException(status_code=404, detail=f"Запчастину {sku} не знайдено")
    return part


# Відстань в ієрархії складів обчислюється в SQL одним виразом CASE.
AVAILABILITY_SQL = text(
    """
    SELECT w.id, w.code, w.name, w.level,
           si.quantity - si.reserved AS available,
           CASE
               WHEN w.id = :own_id THEN 0
               WHEN w.id = :region_id THEN 1
               WHEN w.level = 'station' AND w.parent_id = :region_id THEN 2
               WHEN w.level = 'central' THEN 3
               WHEN w.level = 'regional' THEN 4
               ELSE 5
           END AS distance,
           SUM(si.quantity - si.reserved) OVER () AS total_available
    FROM stock_items si
    JOIN warehouses w ON w.id = si.warehouse_id
    WHERE si.part_id = :part_id AND si.quantity > si.reserved
    ORDER BY distance, available DESC, w.code
    LIMIT :limit
"""
)


async def get_part_availability(
    session: AsyncSession, sku: str, station_id: int, limit: int
) -> PartAvailability:
    part = await _get_part(session, sku)
    own = (
        await session.execute(
            text(
                "SELECT w.id, w.parent_id FROM service_stations s"
                " JOIN warehouses w ON w.id = s.warehouse_id WHERE s.id = :sid"
            ),
            {"sid": station_id},
        )
    ).first()
    if own is None:
        raise HTTPException(status_code=404, detail=f"СТО {station_id} не знайдено")

    rows = (
        await session.execute(
            AVAILABILITY_SQL,
            {"own_id": own.id, "region_id": own.parent_id, "part_id": part.id, "limit": limit},
        )
    ).all()
    return PartAvailability(
        sku=part.sku,
        part_name=part.name,
        station_id=station_id,
        total_available=rows[0].total_available if rows else 0,
        locations=[
            AvailabilityLocation(
                warehouse_id=r.id,
                code=r.code,
                name=r.name,
                level=r.level,
                distance=r.distance,
                available=r.available,
            )
            for r in rows
        ],
    )


def _stock_filters(category: str | None, low_only: bool) -> str:
    sql = "si.warehouse_id = :wid"
    if category:
        sql += " AND p.category = :category"
    if low_only:
        sql += " AND si.quantity < si.min_level"
    return sql


async def get_warehouse_stock(
    session: AsyncSession,
    warehouse_id: int,
    category: str | None,
    low_only: bool,
    page: int,
    size: int,
) -> StockPage:
    exists = await session.scalar(
        text("SELECT 1 FROM warehouses WHERE id = :wid"), {"wid": warehouse_id}
    )
    if exists is None:
        raise HTTPException(status_code=404, detail=f"Склад {warehouse_id} не знайдено")

    where = _stock_filters(category, low_only)
    params = {"wid": warehouse_id, "category": category, "size": size, "offset": (page - 1) * size}
    rows = (
        await session.execute(
            text(
                f"""
                SELECT p.sku, p.name, p.brand, p.category,
                       si.quantity, si.reserved, si.min_level,
                       COUNT(*) OVER () AS total
                FROM stock_items si
                JOIN parts p ON p.id = si.part_id
                WHERE {where}
                ORDER BY p.sku
                LIMIT :size OFFSET :offset
            """
            ),
            params,
        )
    ).all()
    if rows:
        total = rows[0].total
    else:  # сторінка за межами результату — загальну кількість рахуємо окремо
        total = await session.scalar(
            text(
                "SELECT COUNT(*) FROM stock_items si JOIN parts p ON p.id = si.part_id"
                f" WHERE {where}"
            ),
            params,
        )
    return StockPage(
        warehouse_id=warehouse_id,
        total=total,
        page=page,
        size=size,
        items=[
            StockRow(
                sku=r.sku,
                name=r.name,
                brand=r.brand,
                category=r.category,
                quantity=r.quantity,
                reserved=r.reserved,
                available=r.quantity - r.reserved,
                min_level=r.min_level,
                is_low=r.quantity < r.min_level,
            )
            for r in rows
        ],
    )


MOVEMENTS_SQL = text(
    """
    SELECT t.id, t.created_at, t.status, src.code AS source_code,
           dst.code AS destination_code, ti.quantity
    FROM transfer_items ti
    JOIN transfers t ON t.id = ti.transfer_id
    JOIN warehouses src ON src.id = t.source_id
    JOIN warehouses dst ON dst.id = t.destination_id
    WHERE ti.part_id = :part_id
    ORDER BY t.created_at DESC, t.id DESC
    LIMIT :limit
"""
)


async def get_part_movements(session: AsyncSession, sku: str, limit: int) -> list[PartMovement]:
    part = await _get_part(session, sku)
    rows = (await session.execute(MOVEMENTS_SQL, {"part_id": part.id, "limit": limit})).all()
    return [
        PartMovement(
            transfer_id=r.id,
            created_at=r.created_at,
            status=r.status,
            source_code=r.source_code,
            destination_code=r.destination_code,
            quantity=r.quantity,
        )
        for r in rows
    ]


# Регіон складу: для СТО — батьківський регіональний склад, для інших — сам склад.
# Етап 2 (за EXPLAIN): спершу агрегуємо 80 тис. залишків до 206 рядків «по складу»
# (один HashAggregate), і лише потім зводимо склади в регіони. Попередній варіант
# з'єднував усі 80 тис. рядків за виразом CASE і сортував їх для COUNT(DISTINCT).
REPORT_BY_REGION_SQL = text(
    """
    WITH per_warehouse AS (
        SELECT warehouse_id,
               COUNT(*) AS positions,
               COUNT(*) FILTER (WHERE quantity < min_level) AS low_positions,
               COALESCE(SUM(min_level - quantity) FILTER (WHERE quantity < min_level), 0)
                   AS deficit_units
        FROM stock_items
        GROUP BY warehouse_id
    )
    SELECT r.code, r.name,
           COUNT(*) AS warehouses,
           SUM(pw.positions) AS positions,
           SUM(pw.low_positions) AS low_positions,
           SUM(pw.deficit_units) AS deficit_units
    FROM per_warehouse pw
    JOIN warehouses w ON w.id = pw.warehouse_id
    JOIN warehouses r ON r.id = CASE WHEN w.level = 'station' THEN w.parent_id ELSE w.id END
    GROUP BY r.code, r.name
    ORDER BY deficit_units DESC, r.code
"""
)

REPORT_TOP_PARTS_SQL = text(
    """
    SELECT p.sku, p.name, COUNT(*) AS low_locations,
           SUM(si.min_level - si.quantity) AS deficit_units
    FROM stock_items si
    JOIN parts p ON p.id = si.part_id
    WHERE si.quantity < si.min_level
    GROUP BY p.sku, p.name
    ORDER BY deficit_units DESC, p.sku
    LIMIT :top
"""
)


async def get_low_stock_report(session: AsyncSession, top: int = 10) -> LowStockReport:
    regions = (await session.execute(REPORT_BY_REGION_SQL)).all()
    parts = (await session.execute(REPORT_TOP_PARTS_SQL, {"top": top})).all()
    return LowStockReport(
        total_positions=sum(r.positions for r in regions),
        low_positions=sum(r.low_positions for r in regions),
        by_region=[
            RegionDeficit(
                region_code=r.code,
                region_name=r.name,
                warehouses=r.warehouses,
                low_positions=r.low_positions,
                deficit_units=r.deficit_units,
            )
            for r in regions
        ],
        top_parts=[
            PartDeficit(
                sku=p.sku,
                name=p.name,
                low_locations=p.low_locations,
                deficit_units=p.deficit_units,
            )
            for p in parts
        ],
    )
