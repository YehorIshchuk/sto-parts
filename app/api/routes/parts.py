from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.catalog import PartAvailability, PartMovement
from app.services import catalog_service

router = APIRouter(prefix="/parts", tags=["parts"])


@router.get("/{sku}/availability", response_model=PartAvailability)
async def part_availability(
    sku: str,
    station_id: int = Query(..., description="СТО, для якої шукаємо найближчі склади"),
    limit: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> PartAvailability:
    """Де є запчастина, від найближчого складу до найвіддаленішого."""
    return await catalog_service.get_part_availability(session, sku, station_id, limit)


@router.get("/{sku}/movements", response_model=list[PartMovement])
async def part_movements(
    sku: str,
    limit: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> list[PartMovement]:
    """Останні переміщення запчастини між складами."""
    return await catalog_service.get_part_movements(session, sku, limit)
