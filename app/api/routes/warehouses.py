from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.warehouse import WarehouseNode
from app.services.warehouse_service import get_warehouse_tree

router = APIRouter(prefix="/warehouses", tags=["warehouses"])


@router.get("/tree", response_model=list[WarehouseNode])
async def warehouse_tree(session: AsyncSession = Depends(get_session)) -> list[WarehouseNode]:
    """Повне дерево складів із агрегованими залишками."""
    return await get_warehouse_tree(session)
