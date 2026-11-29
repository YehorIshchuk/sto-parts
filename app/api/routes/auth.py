"""Автентифікація: реєстрація, вхід (логін і пароль → JWT), «хто я»."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.roles import Role
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_session
from app.models import ServiceStation, User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        station_id=user.station_id,
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, session: AsyncSession = Depends(get_session)) -> UserOut:
    """Реєстрація звичайного користувача (механіка СТО).

    Роль не приймається з запиту — її неможливо підмінити, передавши "role": "admin".
    Логістів і адміністраторів призначає адміністратор (PATCH /admin/users/{id}/role).
    """
    if await session.scalar(select(User.id).where(User.username == body.username)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Користувач з таким логіном уже існує")
    if await session.get(ServiceStation, body.station_id) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"СТО №{body.station_id} не існує")
    user = User(
        username=body.username,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=Role.MECHANIC,
        station_id=body.station_id,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user_out(user)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    """Перевіряє логін і пароль і видає токен доступу (JWT, HS256)."""
    user = await session.scalar(select(User).where(User.username == body.username))
    # Однакова відповідь для неіснуючого логіна і неправильного пароля —
    # не підказуємо, які логіни є в системі.
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Неправильний логін або пароль"
        )
    return TokenResponse(
        access_token=create_access_token(user.username, user.role),
        expires_in=settings.jwt_ttl_min * 60,
        user=user_out(user),
    )


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    """Хто увійшов — працює лише з дійсним токеном."""
    return user_out(user)


@router.get("/demo-accounts")
async def demo_accounts() -> list[dict]:
    """Демо-акаунти для кнопок швидкого входу. Лише sandbox; у production — порожній список."""
    if settings.is_production:
        return []
    return [
        {"username": a["username"], "password": a["password"], "role": a["role"]}
        for a in settings.parsed_demo_accounts()
    ]
