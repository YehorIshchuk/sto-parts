from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cached_json
from app.core.config import settings
from app.db.session import get_session
from app.schemas.catalog import LowStockReport
from app.services import catalog_service

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/low-stock", response_model=LowStockReport)
async def low_stock_report(session: AsyncSession = Depends(get_session)) -> Response:
    """Дефіцит по мережі: позиції з залишком нижче min_level за регіонами і топ запчастин.

    Кешується в Redis на `CACHE_TTL_REPORT_S` секунд (заголовок `X-Cache: HIT|MISS`).
    """

    async def produce() -> str:
        return (await catalog_service.get_low_stock_report(session)).model_dump_json()

    body, hit = await cached_json("reports:low-stock", settings.cache_ttl_report_s, produce)
    return Response(
        body, media_type="application/json", headers={"X-Cache": "HIT" if hit else "MISS"}
    )
