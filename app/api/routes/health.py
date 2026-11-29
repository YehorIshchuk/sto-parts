"""Health-check ендпоінти.

`/health` — liveness (процес живий), використовується балансувальником.
`/health/db` — readiness (є з'єднання з БД).
"""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_session
from app.schemas.health import DatabaseHealthResponse, HealthResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        instance_id=settings.instance_id,
    )


@router.get("/db", response_model=DatabaseHealthResponse)
async def health_db(
    response: Response, session: AsyncSession = Depends(get_session)
) -> DatabaseHealthResponse:
    try:
        await session.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError) as exc:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        # Тип помилки показуємо лише з DEBUG (sandbox); у production — без внутрішніх деталей.
        return DatabaseHealthResponse(
            status="error",
            database="unavailable",
            detail=exc.__class__.__name__ if settings.debug else None,
        )
    return DatabaseHealthResponse(status="ok", database="connected")
