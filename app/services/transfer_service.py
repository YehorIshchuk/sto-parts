"""Заявки на переміщення запчастин (MVP-бізнес-логіка ЛР2).

Життєвий цикл заявки:
    механік створює (draft) → логіст погоджує (approved) або відхиляє (cancelled);
    поки заявка draft, автор може змінити кількість чи коментар або скасувати її.

Правила доступу:
    - створює заявку лише механік і лише на склад СВОЄЇ СТО;
    - переглядати заявку можуть автор, логіст і адміністратор;
    - змінювати — лише автор (горизонтальне розмежування, захист від IDOR);
    - погоджувати — лише логіст або адміністратор (вертикальне розмежування).
"""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import forbidden
from app.core.roles import STAFF_ROLES
from app.models import Part, ServiceStation, StockItem, Transfer, TransferItem, User, Warehouse
from app.models.stock import TransferStatus
from app.schemas.transfer import (
    TransferCreate,
    TransferItemOut,
    TransferOut,
    TransferUpdate,
    UserRef,
    WarehouseRef,
)

_LOAD = (
    selectinload(Transfer.items).selectinload(TransferItem.part),
    selectinload(Transfer.source),
    selectinload(Transfer.destination),
    selectinload(Transfer.created_by),
)


def to_out(t: Transfer) -> TransferOut:
    return TransferOut(
        id=t.id,
        status=t.status.value,
        created_at=t.created_at,
        source=WarehouseRef(id=t.source.id, code=t.source.code, name=t.source.name),
        destination=WarehouseRef(
            id=t.destination.id, code=t.destination.code, name=t.destination.name
        ),
        items=[
            TransferItemOut(sku=i.part.sku, part_name=i.part.name, quantity=i.quantity)
            for i in t.items
        ],
        created_by=(
            UserRef(
                id=t.created_by.id, username=t.created_by.username, full_name=t.created_by.full_name
            )
            if t.created_by
            else None
        ),
        comment=t.comment,
    )


async def _available(session: AsyncSession, warehouse_id: int, part_id: int) -> int:
    stock = await session.scalar(
        select(StockItem).where(
            StockItem.warehouse_id == warehouse_id, StockItem.part_id == part_id
        )
    )
    return stock.quantity - stock.reserved if stock else 0


async def _load(session: AsyncSession, transfer_id: int) -> Transfer:
    t = await session.scalar(select(Transfer).where(Transfer.id == transfer_id).options(*_LOAD))
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Заявку не знайдено")
    return t


async def create(session: AsyncSession, user: User, body: TransferCreate) -> TransferOut:
    if user.station_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Користувач не закріплений за СТО")
    station = await session.get(ServiceStation, user.station_id)
    part = await session.scalar(select(Part).where(Part.sku == body.sku.upper()))
    if part is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Запчастину {body.sku} не знайдено")
    if await session.get(Warehouse, body.source_warehouse_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Склад-джерело не знайдено")
    if body.source_warehouse_id == station.warehouse_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Це склад вашої СТО — везти не потрібно")
    available = await _available(session, body.source_warehouse_id, part.id)
    if body.quantity > available:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"На складі-джерелі доступно лише {available} шт, запитано {body.quantity}",
        )
    transfer = Transfer(
        source_id=body.source_warehouse_id,
        destination_id=station.warehouse_id,
        status=TransferStatus.DRAFT,
        comment=body.comment,
        created_by_id=user.id,
        items=[TransferItem(part_id=part.id, quantity=body.quantity)],
    )
    session.add(transfer)
    await session.commit()
    return to_out(await _load(session, transfer.id))


async def list_for(
    session: AsyncSession, user: User, status_filter: str | None, limit: int
) -> list[TransferOut]:
    query = select(Transfer).options(*_LOAD).order_by(Transfer.id.desc()).limit(limit)
    if user.role not in STAFF_ROLES:
        query = query.where(Transfer.created_by_id == user.id)  # механік бачить лише свої
    else:
        query = query.where(Transfer.created_by_id.is_not(None))  # заявки користувачів системи
    if status_filter:
        query = query.where(Transfer.status == TransferStatus(status_filter))
    return [to_out(t) for t in await session.scalars(query)]


async def get_for(session: AsyncSession, user: User, transfer_id: int) -> TransferOut:
    t = await _load(session, transfer_id)
    if user.role not in STAFF_ROLES and t.created_by_id != user.id:
        raise forbidden("Це заявка іншого користувача")
    return to_out(t)


def _require_owner_draft(t: Transfer, user: User) -> None:
    if t.created_by_id != user.id:
        raise forbidden("Змінювати заявку може лише її автор")
    if t.status != TransferStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "Заявку вже розглянуто — змінити не можна")


async def update(
    session: AsyncSession, user: User, transfer_id: int, body: TransferUpdate
) -> TransferOut:
    t = await _load(session, transfer_id)
    _require_owner_draft(t, user)
    if body.quantity is not None:
        item = t.items[0]
        available = await _available(session, t.source_id, item.part_id)
        if body.quantity > available:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"На складі-джерелі доступно лише {available} шт"
            )
        item.quantity = body.quantity
    if body.comment is not None:
        t.comment = body.comment
    await session.commit()
    return to_out(await _load(session, transfer_id))


async def cancel(session: AsyncSession, user: User, transfer_id: int) -> TransferOut:
    """Автор скасовує свою чернетку; логіст/адміністратор — відхиляє будь-яку чернетку."""
    t = await _load(session, transfer_id)
    if user.role in STAFF_ROLES:
        if t.status != TransferStatus.DRAFT:
            raise HTTPException(status.HTTP_409_CONFLICT, "Заявку вже розглянуто")
    else:
        _require_owner_draft(t, user)
    t.status = TransferStatus.CANCELLED
    await session.commit()
    return to_out(await _load(session, transfer_id))


async def approve(session: AsyncSession, user: User, transfer_id: int) -> TransferOut:
    t = await _load(session, transfer_id)
    if t.status != TransferStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "Погодити можна лише чернетку")
    # Залишок міг змінитися, поки заявка чекала розгляду.
    item = t.items[0]
    if item.quantity > await _available(session, t.source_id, item.part_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "На складі-джерелі вже недостатньо запчастин")
    t.status = TransferStatus.APPROVED
    await session.commit()
    return to_out(await _load(session, transfer_id))
