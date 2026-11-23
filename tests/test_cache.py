"""Шар кешування: влучання/промах, TTL, single-flight, робота без Redis."""

import asyncio

import fakeredis
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core import cache
from app.core.config import settings


@pytest.fixture
def fake_redis(monkeypatch):
    client = fakeredis.FakeAsyncRedis()
    cache.set_redis(client)
    monkeypatch.setattr(settings, "cache_enabled", True)
    yield client
    cache.set_redis(None)


async def test_miss_then_hit_with_ttl(fake_redis):
    calls = 0

    async def produce():
        nonlocal calls
        calls += 1
        return '{"v": 1}'

    assert await cache.cached_json("k", 30, produce) == ('{"v": 1}', False)
    assert await cache.cached_json("k", 30, produce) == ('{"v": 1}', True)
    assert calls == 1
    assert 0 < await fake_redis.ttl("k") <= 30


async def test_single_flight_recomputes_once(fake_redis):
    calls = 0

    async def slow_produce():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return "[]"

    results = await asyncio.gather(*(cache.cached_json("k2", 30, slow_produce) for _ in range(10)))
    assert calls == 1  # 10 одночасних промахів -> один запит до БД
    assert sum(hit for _, hit in results) == 9


async def test_invalidate(fake_redis):
    await fake_redis.set(cache.STOCK_AGGREGATE_KEYS[0], "old")
    await cache.invalidate(*cache.STOCK_AGGREGATE_KEYS)
    assert await fake_redis.get(cache.STOCK_AGGREGATE_KEYS[0]) is None


async def test_redis_down_falls_back_to_db(monkeypatch):
    class BrokenRedis:
        async def get(self, *_):
            raise RedisConnectionError("down")

    cache.set_redis(BrokenRedis())
    monkeypatch.setattr(settings, "cache_enabled", True)

    async def produce():
        return "fresh"

    try:
        assert await cache.cached_json("k", 30, produce) == ("fresh", False)
    finally:
        cache.set_redis(None)


async def test_disabled_cache_always_produces(monkeypatch):
    monkeypatch.setattr(settings, "cache_enabled", False)

    async def produce():
        return "x"

    assert await cache.cached_json("k", 30, produce) == ("x", False)
