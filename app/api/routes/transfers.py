"""Заявки на переміщення запчастин між складами (потребують входу)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_roles
from app.core.roles import STAFF_ROLES, Role
from app.db.session import get_session
from app.models import User
from app.schemas.transfer import TransferCreate, TransferOut, TransferUpdate
from app.services import transfer_service

router = APIRouter(prefix="/transfers", tags=["transfers"])

StatusFilter = Literal["draft", "approved", "in_transit", "received", "cancelled"]


@router.post("", response_model=TransferOut, status_code=status.HTTP_201_CREATED)
async def create_transfer(
    body: TransferCreate,
    user: User = Depends(require_roles(Role.MECHANIC)),
    session: AsyncSession = Depends(get_session),
) -> TransferOut:
    """Механік замовляє запчастину з іншого складу на склад своєї СТО."""
    return await transfer_service.create(session, user, body)


@router.get("", response_model=list[TransferOut])
async def list_transfers(
    status_filter: StatusFilter | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TransferOut]:
    """Механік бачить лише власні заявки, логіст і адміністратор — заявки всіх СТО."""
    return await transfer_service.list_for(session, user, status_filter, limit)


@router.get("/{transfer_id}", response_model=TransferOut)
async def get_transfer(
    transfer_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransferOut:
    return await transfer_service.get_for(session, user, transfer_id)


@router.patch("/{transfer_id}", response_model=TransferOut)
async def update_transfer(
    transfer_id: int,
    body: TransferUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransferOut:
    """Змінити кількість/коментар — лише автор і лише поки заявка є чернеткою."""
    return await transfer_service.update(session, user, transfer_id, body)


@router.post("/{transfer_id}/cancel", response_model=TransferOut)
async def cancel_transfer(
    transfer_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransferOut:
    return await transfer_service.cancel(session, user, transfer_id)


@router.post("/{transfer_id}/approve", response_model=TransferOut)
async def approve_transfer(
    transfer_id: int,
    user: User = Depends(require_roles(*STAFF_ROLES)),
    session: AsyncSession = Depends(get_session),
) -> TransferOut:
    """Погодити заявку — лише логіст або адміністратор."""
    return await transfer_service.approve(session, user, transfer_id)
