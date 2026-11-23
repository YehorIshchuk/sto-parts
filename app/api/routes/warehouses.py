from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.catalog import StockPage
from app.schemas.warehouse import WarehouseNode
from app.services import catalog_service
from app.services.warehouse_service import get_warehouse_tree

router = APIRouter(prefix="/warehouses", tags=["warehouses"])


@router.get("/tree", response_model=list[WarehouseNode])
async def warehouse_tree(session: AsyncSession = Depends(get_session)) -> list[WarehouseNode]:
    """Повне дерево складів із агрегованими залишками."""
    return await get_warehouse_tree(session)


@router.get("/{warehouse_id}/stock", response_model=StockPage)
async def warehouse_stock(
    warehouse_id: int,
    category: str | None = None,
    low_only: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> StockPage:
    """Залишки складу з фільтрами та пагінацією (сортування за SKU)."""
    return await catalog_service.get_warehouse_stock(
        session, warehouse_id, category, low_only, page, size
    )
