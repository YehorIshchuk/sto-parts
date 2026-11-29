"""Точка входу FastAPI-застосунку."""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.router import api_router
from app.core.cache import close_redis
from app.core.config import Settings, settings
from app.core.errors import register_error_handlers
from app.core.instance import next_request_number
from app.core.metrics import HTTP_IN_PROGRESS, HTTP_LATENCY, HTTP_REQUESTS, register_db_pool
from app.db.session import db_query_count, engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    # Коректно закриваємо пули з'єднань при зупинці екземпляра.
    await engine.dispose()
    await close_redis()


def create_app(config: Settings = settings) -> FastAPI:
    docs = config.show_docs  # у production Swagger і схема API не публікуються
    app = FastAPI(
        title=config.app_name,
        version=config.app_version,
        description="Система обліку та розподілу запчастин для мережі СТО з ієрархією складів",
        debug=config.debug,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    register_error_handlers(app)
    register_db_pool(engine)

    @app.middleware("http")
    async def tag_instance(request: Request, call_next):
        if request.url.path == "/metrics":  # опитування Prometheus не рахуємо
            return await call_next(request)
        # Кожна відповідь позначається ID репліки — так видно роботу балансувальника.
        request.state.request_number = next_request_number()
        counter = [0]
        db_query_count.set(counter)
        started = time.perf_counter()
        HTTP_IN_PROGRESS.inc()
        status = 500
        try:
            if settings.simulated_latency_ms:
                await asyncio.sleep(settings.simulated_latency_ms / 1000)
            response = await call_next(request)
            status = response.status_code
        finally:
            HTTP_IN_PROGRESS.dec()
            # Шаблон маршруту (/parts/{sku}/...), а не конкретний шлях — обмежена кардинальність.
            route = request.scope.get("route")
            route_path = getattr(route, "path", None)
            if route_path is None:
                route_path = "unmatched"
            elif request.url.path.startswith(settings.api_v1_prefix) and not route_path.startswith(
                settings.api_v1_prefix
            ):
                route_path = settings.api_v1_prefix + route_path
            HTTP_LATENCY.labels(route_path).observe(time.perf_counter() - started)
            HTTP_REQUESTS.labels(request.method, route_path, str(status)).inc()
        response.headers["X-Instance-Id"] = settings.instance_id
        response.headers["X-DB-Queries"] = str(counter[0])
        return response

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    # Проста веб-сторінка: вхід і пошук запчастин (один HTML-файл, логіка в JS через API).
    web_page = (Path(__file__).parent / "web" / "index.html").read_text(encoding="utf-8")

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse("/ui")

    @app.get("/ui", include_in_schema=False)
    async def ui() -> HTMLResponse:
        return HTMLResponse(web_page)

    if config.error_demo_enabled:

        @app.get("/debug/error", include_in_schema=False)  # сторінка (HTML для браузера)
        @app.get(f"{config.api_v1_prefix}/debug/error", include_in_schema=False)  # API (JSON)
        async def error_demo() -> None:
            # Імітація помилки в коді: «внутрішні» деталі, які не можна показувати користувачу.
            raise RuntimeError("DB password for host db-internal:5432 is wrong (demo)")

    app.include_router(api_router, prefix=config.api_v1_prefix)
    return app


app = create_app()
