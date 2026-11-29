"""Кешування «важких» відповідей у Redis (cache-aside з TTL).

- Значення — готовий JSON відповіді: при влучанні не потрібні ні БД, ні серіалізація.
- Single-flight: якщо ключ щойно протух, лише один запит у межах процесу
  перераховує значення, решта чекає на нього (захист від «натовпу» до БД).
- Відмова Redis не ламає API: запит просто виконується без кешу.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.metrics import CACHE_REQUESTS

log = logging.getLogger(__name__)

# Ключі агрегатів, що залежать від залишків (інвалідуються при зміні stock_items).
STOCK_AGGREGATE_KEYS = ("warehouses:tree", "reports:low-stock")

_client: Redis | None = None
_locks: dict[str, asyncio.Lock] = {}


def get_redis() -> Redis:
    global _client
    if _client is None:
        _client = Redis.from_url(settings.redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)
    return _client


def set_redis(client: Redis | None) -> None:
    """Підміна клієнта (тести)."""
    global _client
    _client = client


async def close_redis() -> None:
    if _client is not None:
        await _client.aclose()


async def cached_json(
    key: str, ttl: int, produce: Callable[[], Awaitable[str]]
) -> tuple[str, bool]:
    """Повертає (json, hit). produce() викликається лише при промаху."""
    if not settings.cache_enabled:
        return await produce(), False
    redis = get_redis()
    try:
        if (value := await redis.get(key)) is not None:
            CACHE_REQUESTS.labels(key, "hit").inc()
            return value.decode(), True
    except RedisError as exc:
        log.warning("Redis недоступний (%s) — працюємо без кешу", exc)
        CACHE_REQUESTS.labels(key, "error").inc()
        return await produce(), False

    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        try:  # поки чекали на lock, значення міг покласти інший запит
            if (value := await redis.get(key)) is not None:
                CACHE_REQUESTS.labels(key, "hit").inc()
                return value.decode(), True
        except RedisError:
            return await produce(), False
        CACHE_REQUESTS.labels(key, "miss").inc()
        value = await produce()
        try:
            await redis.set(key, value, ex=ttl)
        except RedisError as exc:
            log.warning("Не вдалося записати в Redis: %s", exc)
        return value, False


async def invalidate(*keys: str) -> None:
    """Скинути кеш після зміни даних (напр., проведення переміщення)."""
    if settings.cache_enabled and keys:
        try:
            await get_redis().delete(*keys)
        except RedisError as exc:
            log.warning("Не вдалося інвалідувати кеш: %s", exc)
