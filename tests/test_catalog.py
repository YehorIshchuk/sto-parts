"""Тести бізнес-логіки на PostgreSQL з невеликим набором даних, порахованим вручну.

Мережа:  C (центральний)
         ├── R1 ── S1 (СТО 1), S2 (СТО 2)
         └── R2 ── S3 (СТО 3)

Ці тести фіксують поведінку MVP: вони мають проходити і до, і після оптимізацій.
Потрібен PostgreSQL: рядок підключення задається змінною TEST_DATABASE_URL (локально або в CI);
якщо її немає — тести пропускаються.
"""

import os
from datetime import UTC, datetime

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.session import get_session
from app.main import app
from app.models import Base

TEST_URL = os.getenv("TEST_DATABASE_URL", "")


async def _ensure_database() -> bool:
    if not TEST_URL:
        return False
    dsn = TEST_URL.replace("postgresql+asyncpg://", "postgresql://")
    base, db_name = dsn.rsplit("/", 1)
    try:
        conn = await asyncpg.connect(f"{base}/postgres", timeout=3)
    except (OSError, asyncpg.PostgresError):
        return False
    try:
        if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", db_name):
            await conn.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await conn.close()
    return True


def t(day: int, month: int = 1) -> datetime:
    return datetime(2026, month, day, tzinfo=UTC)


SEED_SQL = [
    """INSERT INTO warehouses (id, code, name, level, parent_id, is_active) VALUES
       (1, 'C', 'Центральний', 'central', NULL, true),
       (2, 'R1', 'Регіон 1', 'regional', 1, true),
       (3, 'R2', 'Регіон 2', 'regional', 1, true),
       (4, 'S1', 'СТО 1', 'station', 2, true),
       (5, 'S2', 'СТО 2', 'station', 2, true),
       (6, 'S3', 'СТО 3', 'station', 3, true)""",
    """INSERT INTO service_stations (id, name, city, warehouse_id) VALUES
       (1, 'СТО 1', 'Львів', 4), (2, 'СТО 2', 'Луцьк', 5), (3, 'СТО 3', 'Одеса', 6)""",
    """INSERT INTO parts (id, sku, name, brand, category, unit_price) VALUES
       (1, 'P-1', 'Фільтр', 'Bosch', 'Фільтри', 100),
       (2, 'P-2', 'Колодки', 'Brembo', 'Гальма', 900),
       (3, 'P-3', 'Фільтр салону', 'Mann', 'Фільтри', 300)""",
    # warehouse, part, quantity, reserved, min_level
    """INSERT INTO stock_items (warehouse_id, part_id, quantity, reserved, min_level) VALUES
       (1, 1, 100, 10, 20), (2, 1, 10, 0, 20), (3, 1, 5, 5, 1),
       (4, 1, 3, 1, 2), (5, 1, 4, 0, 5), (6, 1, 7, 0, 1),
       (4, 2, 0, 0, 3), (1, 2, 50, 0, 10),
       (1, 3, 1, 0, 5)""",
]


@pytest.fixture
async def pg_client(monkeypatch):
    monkeypatch.setattr(settings, "cache_enabled", False)
    if not await _ensure_database():
        pytest.skip("PostgreSQL недоступний")
    engine = create_async_engine(TEST_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        for sql in SEED_SQL:
            await conn.exec_driver_sql(sql)
        await conn.exec_driver_sql(
            "INSERT INTO transfers (id, source_id, destination_id, status, created_at)"
            " VALUES ($1, $2, $3, $4, $5)",
            [
                (1, 1, 2, "received", t(1)),
                (2, 2, 4, "in_transit", t(1, 2)),
                (3, 1, 3, "draft", t(1, 2)),
            ],
        )
        await conn.exec_driver_sql(
            "INSERT INTO transfer_items (transfer_id, part_id, quantity) VALUES ($1, $2, $3)",
            [(1, 1, 5), (2, 1, 2), (2, 2, 1), (3, 1, 3)],
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
    await engine.dispose()


# ---------- Наявність ----------
async def test_availability_orders_by_hierarchy_distance(pg_client: AsyncClient):
    r = await pg_client.get("/api/v1/parts/P-1/availability", params={"station_id": 1})
    assert r.status_code == 200
    body = r.json()
    got = [(loc["code"], loc["distance"], loc["available"]) for loc in body["locations"]]
    # R2 відсутній: увесь залишок зарезервовано (5 - 5 = 0).
    assert got == [("S1", 0, 2), ("R1", 1, 10), ("S2", 2, 4), ("C", 3, 90), ("S3", 5, 7)]
    assert body["total_available"] == 113
    assert body["part_name"] == "Фільтр"


async def test_availability_limit_and_other_region(pg_client: AsyncClient):
    r = await pg_client.get("/api/v1/parts/P-1/availability", params={"station_id": 3, "limit": 2})
    body = r.json()
    assert [(loc["code"], loc["distance"]) for loc in body["locations"]] == [("S3", 0), ("C", 3)]
    assert body["total_available"] == 113  # загальна сума не залежить від limit


async def test_availability_not_found(pg_client: AsyncClient):
    assert (await pg_client.get("/api/v1/parts/NOPE/availability?station_id=1")).status_code == 404
    assert (await pg_client.get("/api/v1/parts/P-1/availability?station_id=99")).status_code == 404


# ---------- Залишки складу ----------
async def test_stock_sorted_by_sku_with_flags(pg_client: AsyncClient):
    body = (await pg_client.get("/api/v1/warehouses/1/stock")).json()
    assert body["total"] == 3
    assert [(i["sku"], i["available"], i["is_low"]) for i in body["items"]] == [
        ("P-1", 90, False),
        ("P-2", 50, False),
        ("P-3", 1, True),
    ]


async def test_stock_filters_and_pagination(pg_client: AsyncClient):
    low = (await pg_client.get("/api/v1/warehouses/1/stock?low_only=true")).json()
    assert [i["sku"] for i in low["items"]] == ["P-3"] and low["total"] == 1

    cat = (await pg_client.get("/api/v1/warehouses/1/stock", params={"category": "Фільтри"})).json()
    assert [i["sku"] for i in cat["items"]] == ["P-1", "P-3"]

    page2 = (await pg_client.get("/api/v1/warehouses/1/stock?size=2&page=2")).json()
    assert page2["total"] == 3 and [i["sku"] for i in page2["items"]] == ["P-3"]


async def test_stock_unknown_warehouse(pg_client: AsyncClient):
    assert (await pg_client.get("/api/v1/warehouses/999/stock")).status_code == 404


# ---------- Переміщення ----------
async def test_movements_newest_first(pg_client: AsyncClient):
    body = (await pg_client.get("/api/v1/parts/P-1/movements")).json()
    # T2 і T3 мають однаковий час — порядок за id (спадання).
    assert [
        (m["transfer_id"], m["source_code"], m["destination_code"], m["quantity"]) for m in body
    ] == [
        (3, "C", "R2", 3),
        (2, "R1", "S1", 2),
        (1, "C", "R1", 5),
    ]
    limited = (await pg_client.get("/api/v1/parts/P-1/movements?limit=1")).json()
    assert [m["transfer_id"] for m in limited] == [3]


# ---------- Звіт ----------
async def test_low_stock_report(pg_client: AsyncClient):
    body = (await pg_client.get("/api/v1/reports/low-stock")).json()
    assert body["total_positions"] == 9
    assert body["low_positions"] == 4
    assert [
        (r["region_code"], r["warehouses"], r["low_positions"], r["deficit_units"])
        for r in body["by_region"]
    ] == [("R1", 3, 3, 14), ("C", 1, 1, 4), ("R2", 2, 0, 0)]
    assert [(p["sku"], p["low_locations"], p["deficit_units"]) for p in body["top_parts"]] == [
        ("P-1", 2, 11),
        ("P-3", 1, 4),
        ("P-2", 1, 3),
    ]
