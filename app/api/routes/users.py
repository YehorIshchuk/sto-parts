"""Профілі користувачів і адмін-панель.

Горизонтальне розмежування (IDOR): переглядати і змінювати профіль може лише його власник
або адміністратор. Для чужого профілю — 403, навіть якщо такого id не існує:
так не можна з'ясувати перебором, які id зайняті.

Вертикальне розмежування: /admin/* — лише для ролі admin, іншим — 403.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import forbidden, get_current_user, require_roles
from app.api.routes.auth import user_out
from app.core.roles import Role
from app.core.security import hash_password
from app.db.session import get_session
from app.models import ServiceStation, User
from app.schemas.auth import ProfileUpdate, RoleUpdate, UserOut

router = APIRouter(tags=["users"])


async def _get_profile(user_id: int, current: User, session: AsyncSession) -> User:
    if current.id != user_id and current.role != Role.ADMIN:
        raise forbidden("Можна переглядати і змінювати лише власний профіль")
    target = await session.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Користувача не знайдено")
    return target


@router.get("/users/{user_id}", response_model=UserOut)
async def get_profile(
    user_id: int,
    current: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    return user_out(await _get_profile(user_id, current, session))


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_profile(
    user_id: int,
    body: ProfileUpdate,
    current: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    target = await _get_profile(user_id, current, session)
    if body.full_name is not None:
        target.full_name = body.full_name
    if body.password is not None:
        target.password_hash = hash_password(body.password)
    await session.commit()
    return user_out(target)


# ---------- Адмін-панель ----------
admin_only = require_roles(Role.ADMIN)


@router.get("/admin/users", response_model=list[UserOut])
async def list_users(
    _: User = Depends(admin_only), session: AsyncSession = Depends(get_session)
) -> list[UserOut]:
    users = await session.scalars(select(User).order_by(User.id))
    return [user_out(u) for u in users]


@router.patch("/admin/users/{user_id}/role", response_model=UserOut)
async def change_role(
    user_id: int,
    body: RoleUpdate,
    admin: User = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    if user_id == admin.id:
        # Захист від ситуації, коли в системі не лишається жодного адміністратора.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Не можна змінити роль самому собі")
    target = await session.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Користувача не знайдено")
    station_id = body.station_id if body.station_id is not None else target.station_id
    if body.role == Role.MECHANIC:
        if station_id is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Механіку потрібна СТО")
        if await session.get(ServiceStation, station_id) is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"СТО №{station_id} не існує")
    target.role = body.role
    target.station_id = station_id if body.role == Role.MECHANIC else None
    await session.commit()
    return user_out(target)
