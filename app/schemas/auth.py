from pydantic import BaseModel, Field

from app.core.roles import Role


class LoginRequest(BaseModel):
    username: str = Field(examples=["mechanic"])
    password: str = Field(examples=["mechanic123"])


class RegisterRequest(BaseModel):
    """Самостійна реєстрація: користувач завжди отримує роль механіка."""

    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    station_id: int = Field(ge=1, description="СТО, за якою закріплений механік")


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    station_id: int | None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Скільки секунд дійсний токен")
    user: UserOut


class ProfileUpdate(BaseModel):
    """Що користувач може змінити у своєму профілі."""

    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class RoleUpdate(BaseModel):
    role: Role
    station_id: int | None = Field(default=None, ge=1)
