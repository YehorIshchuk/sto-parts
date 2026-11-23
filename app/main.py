"""Точка входу FastAPI-застосунку."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api.router import api_router
from app.core.cache import close_redis
from app.core.config import settings
from app.core.instance import next_request_number
from app.db.session import db_query_count, engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    # Коректно закриваємо пули з'єднань при зупинці екземпляра.
    await engine.dispose()
    await close_redis()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Система обліку та розподілу запчастин для мережі СТО з ієрархією складів",
        debug=settings.debug,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def tag_instance(request: Request, call_next):
        # Кожна відповідь позначається ID репліки — так видно роботу балансувальника.
        request.state.request_number = next_request_number()
        counter = [0]
        db_query_count.set(counter)
        if settings.simulated_latency_ms:
            await asyncio.sleep(settings.simulated_latency_ms / 1000)
        response = await call_next(request)
        response.headers["X-Instance-Id"] = settings.instance_id
        response.headers["X-DB-Queries"] = str(counter[0])
        return response

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
