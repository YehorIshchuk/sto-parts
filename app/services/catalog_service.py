"""Бізнес-логіка: наявність запчастин, залишки складів, переміщення, звіт про дефіцит."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Part, ServiceStation, StockItem, TransferItem, Warehouse, WarehouseLevel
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


async def _get_part(session: AsyncSession, sku: str) -> Part:
    part = await session.scalar(select(Part).where(Part.sku == sku))
    if part is None:
        raise HTTPException(status_code=404, detail=f"Запчастину {sku} не знайдено")
    return part


def _distance(wh: Warehouse, own_id: int, region_id: int | None) -> int:
    if wh.id == own_id:
        return 0
    if wh.id == region_id:
        return 1
    if wh.level == WarehouseLevel.STATION and wh.parent_id == region_id:
        return 2
    if wh.level == WarehouseLevel.CENTRAL:
        return 3
    if wh.level == WarehouseLevel.REGIONAL:
        return 4
    return 5


async def get_part_availability(
    session: AsyncSession, sku: str, station_id: int, limit: int
) -> PartAvailability:
    part = await _get_part(session, sku)
    station = await session.get(ServiceStation, station_id)
    if station is None:
        raise HTTPException(status_code=404, detail=f"СТО {station_id} не знайдено")
    own = await station.awaitable_attrs.warehouse

    items = (await session.scalars(select(StockItem).where(StockItem.part_id == part.id))).all()
    locations = []
    for item in items:
        available = item.quantity - item.reserved
        if available <= 0:
            continue
        wh = await item.awaitable_attrs.warehouse
        locations.append(
            AvailabilityLocation(
                warehouse_id=wh.id,
                code=wh.code,
                name=wh.name,
                level=wh.level,
                distance=_distance(wh, own.id, own.parent_id),
                available=available,
            )
        )
    locations.sort(key=lambda loc: (loc.distance, -loc.available, loc.code))
    return PartAvailability(
        sku=part.sku,
        part_name=part.name,
        station_id=station_id,
        total_available=sum(loc.available for loc in locations),
        locations=locations[:limit],
    )


async def get_warehouse_stock(
    session: AsyncSession,
    warehouse_id: int,
    category: str | None,
    low_only: bool,
    page: int,
    size: int,
) -> StockPage:
    if await session.get(Warehouse, warehouse_id) is None:
        raise HTTPException(status_code=404, detail=f"Склад {warehouse_id} не знайдено")

    items = (
        await session.scalars(select(StockItem).where(StockItem.warehouse_id == warehouse_id))
    ).all()
    rows = []
    for item in items:
        part = await item.awaitable_attrs.part
        if category and part.category != category:
            continue
        is_low = item.quantity < item.min_level
        if low_only and not is_low:
            continue
        rows.append(
            StockRow(
                sku=part.sku,
                name=part.name,
                brand=part.brand,
                category=part.category,
                quantity=item.quantity,
                reserved=item.reserved,
                available=item.quantity - item.reserved,
                min_level=item.min_level,
                is_low=is_low,
            )
        )
    rows.sort(key=lambda r: r.sku)
    start = (page - 1) * size
    return StockPage(
        warehouse_id=warehouse_id,
        total=len(rows),
        page=page,
        size=size,
        items=rows[start : start + size],
    )


async def get_part_movements(session: AsyncSession, sku: str, limit: int) -> list[PartMovement]:
    part = await _get_part(session, sku)
    items = (
        await session.scalars(select(TransferItem).where(TransferItem.part_id == part.id))
    ).all()
    movements = []
    for item in items:
        transfer = await item.awaitable_attrs.transfer
        source = await session.get(Warehouse, transfer.source_id)
        destination = await session.get(Warehouse, transfer.destination_id)
        movements.append(
            PartMovement(
                transfer_id=transfer.id,
                created_at=transfer.created_at,
                status=transfer.status,
                source_code=source.code,
                destination_code=destination.code,
                quantity=item.quantity,
            )
        )
    movements.sort(key=lambda m: (m.created_at, m.transfer_id), reverse=True)
    return movements[:limit]


async def get_low_stock_report(session: AsyncSession, top: int = 10) -> LowStockReport:
    warehouses = {w.id: w for w in (await session.scalars(select(Warehouse))).all()}
    parts = {p.id: p for p in (await session.scalars(select(Part))).all()}
    stock = (await session.scalars(select(StockItem))).all()

    def region_of(wh: Warehouse) -> Warehouse:
        return warehouses[wh.parent_id] if wh.level == WarehouseLevel.STATION else wh

    regions: dict[str, dict] = {}
    by_part: dict[int, list[int]] = {}
    low_total = 0
    for item in stock:
        region = region_of(warehouses[item.warehouse_id])
        entry = regions.setdefault(
            region.code,
            {"name": region.name, "warehouses": set(), "low": 0, "deficit": 0},
        )
        entry["warehouses"].add(item.warehouse_id)
        if item.quantity < item.min_level:
            deficit = item.min_level - item.quantity
            low_total += 1
            entry["low"] += 1
            entry["deficit"] += deficit
            by_part.setdefault(item.part_id, []).append(deficit)

    by_region = [
        RegionDeficit(
            region_code=code,
            region_name=e["name"],
            warehouses=len(e["warehouses"]),
            low_positions=e["low"],
            deficit_units=e["deficit"],
        )
        for code, e in regions.items()
    ]
    by_region.sort(key=lambda r: (-r.deficit_units, r.region_code))

    top_parts = [
        PartDeficit(
            sku=parts[pid].sku,
            name=parts[pid].name,
            low_locations=len(deficits),
            deficit_units=sum(deficits),
        )
        for pid, deficits in by_part.items()
    ]
    top_parts.sort(key=lambda p: (-p.deficit_units, p.sku))
    return LowStockReport(
        total_positions=len(stock),
        low_positions=low_total,
        by_region=by_region,
        top_parts=top_parts[:top],
    )
