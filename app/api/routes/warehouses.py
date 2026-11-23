from fastapi import APIRouter, Depends, Query, Response
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import cached_json
from app.core.config import settings
from app.db.session import get_session
from app.schemas.catalog import StockPage
from app.schemas.warehouse import WarehouseNode
from app.services import catalog_service
from app.services.warehouse_service import get_warehouse_tree

router = APIRouter(prefix="/warehouses", tags=["warehouses"])
_tree_adapter = TypeAdapter(list[WarehouseNode])


@router.get("/tree", response_model=list[WarehouseNode])
async def warehouse_tree(session: AsyncSession = Depends(get_session)) -> Response:
    """Повне дерево складів із агрегованими залишками.

    Кешується в Redis на `CACHE_TTL_TREE_S` секунд (заголовок `X-Cache: HIT|MISS`).
    """

    async def produce() -> str:
        return _tree_adapter.dump_json(await get_warehouse_tree(session)).decode()

    body, hit = await cached_json("warehouses:tree", settings.cache_ttl_tree_s, produce)
    return Response(
        body, media_type="application/json", headers={"X-Cache": "HIT" if hit else "MISS"}
    )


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
