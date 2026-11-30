import sys

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import settings
from app.db.session import build_engine, get_session
from app.main import app
from app.models import Base


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setattr(settings, "cache_enabled", False)
    # Ізольована in-memory БД, щоб тести не залежали від запущеного PostgreSQL.
    engine = build_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_health(client: AsyncClient):
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


async def test_health_db(client: AsyncClient):
    response = await client.get("/api/v1/health/db")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected", "detail": None}


def test_all_tables_registered():
    expected = {
        "warehouses",
        "service_stations",
        "parts",
        "stock_items",
        "transfers",
        "transfer_items",
    }
    assert expected <= set(Base.metadata.tables)


async def test_instance_header_and_whoami(client: AsyncClient):
    first = await client.get("/api/v1/whoami")
    second = await client.get("/api/v1/whoami")
    assert first.status_code == 200
    body = first.json()
    assert first.headers["X-Instance-Id"] == body["instance_id"]
    assert second.json()["requests_served"] > body["requests_served"]


async def test_warehouse_tree_empty(client: AsyncClient):
    response = await client.get("/api/v1/warehouses/tree")
    assert response.status_code == 200
    assert response.json() == []


async def test_metrics_endpoint(client: AsyncClient):
    await client.get("/api/v1/health")
    body = (await client.get("/metrics")).text
    assert 'http_requests_total{method="GET",route="/api/v1/health",status="200"}' in body
    assert "http_request_duration_seconds_bucket" in body
    assert "db_pool_checked_out" in body
    if sys.platform.startswith("linux"):
        # Метрики процесу prometheus_client читає з /proc — вони є лише в Linux
        # (Docker, GitHub Actions); на macOS їх немає.
        assert "process_resident_memory_bytes" in body
    assert 'route="/metrics"' not in body  # опитування Prometheus не рахується
