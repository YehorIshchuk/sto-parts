from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.catalog import LowStockReport
from app.services import catalog_service

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/low-stock", response_model=LowStockReport)
async def low_stock_report(session: AsyncSession = Depends(get_session)) -> LowStockReport:
    """Дефіцит по мережі: позиції з залишком нижче min_level за регіонами і топ запчастин."""
    return await catalog_service.get_low_stock_report(session)
