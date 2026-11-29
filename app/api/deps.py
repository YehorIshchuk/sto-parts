"""Спільні залежності FastAPI: автентифікація (хто ти) і авторизація (що тобі можна)."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.roles import Role
from app.core.security import InvalidTokenError, decode_access_token
from app.db.session import get_session
from app.models import User

# У Swagger UI з'являється кнопка «Authorize», куди вставляється токен.
bearer = HTTPBearer(auto_error=False, description="Токен з POST /api/v1/auth/login")


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def forbidden(detail: str = "Недостатньо прав") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Автентифікація: без дійсного токена — 401 Unauthorized."""
    if credentials is None:
        raise _unauthorized("Потрібен вхід: передайте заголовок Authorization: Bearer <токен>")
    try:
        payload = decode_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise _unauthorized(f"Недійсний токен: {exc}") from exc
    user = await session.scalar(select(User).where(User.username == payload["sub"]))
    if user is None:
        raise _unauthorized("Користувача не знайдено")
    return user


def require_roles(*roles: Role) -> Callable:
    """Вертикальне розмежування: доступ лише для перелічених ролей, інакше 403 Forbidden.

    Роль береться з бази, а не з токена: якщо адміністратор змінив роль,
    вона діє одразу, без повторного входу.
    """

    async def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise forbidden()
        return user

    return checker
