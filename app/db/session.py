"""Асинхронне підключення до PostgreSQL (SQLAlchemy 2.x + asyncpg)."""

from collections.abc import AsyncIterator
from contextvars import ContextVar

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings


def build_engine(url: str | None = None) -> AsyncEngine:
    url = url or settings.database_url
    kwargs: dict = {"echo": settings.db_echo, "pool_pre_ping": True}
    # SQLite (використовується в тестах) не підтримує налаштування пулу.
    if not url.startswith("sqlite"):
        kwargs.update(
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
        )
    return create_async_engine(url, **kwargs)


engine: AsyncEngine = build_engine()

# Кількість SQL-запитів у межах поточного HTTP-запиту (заголовок X-DB-Queries).
# Дешевий інструмент спостереження: одразу видно проблему N+1.
db_query_count: ContextVar[list[int] | None] = ContextVar("db_query_count", default=None)


@event.listens_for(engine.sync_engine, "before_cursor_execute")
def _count_query(*_args) -> None:
    counter = db_query_count.get()
    if counter is not None:
        counter[0] += 1


SessionLocal = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI-залежність: одна сесія на запит."""
    async with SessionLocal() as session:
        yield session
