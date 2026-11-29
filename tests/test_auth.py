"""Вхід користувачів: хешування паролів, JWT, /auth/login і /auth/me."""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core import security
from app.core.config import settings
from app.db.session import build_engine, get_session
from app.main import app
from app.models import Base, User


# ---------- Паролі й токени ----------
def test_password_hash_roundtrip():
    stored = security.hash_password("secret", iterations=1_000)
    assert stored.startswith("pbkdf2_sha256$1000$")
    assert "secret" not in stored
    assert security.verify_password("secret", stored)
    assert not security.verify_password("wrong", stored)


def test_same_password_gives_different_hashes():
    # Випадкова сіль: однакові паролі не видно за однаковими хешами.
    assert security.hash_password("x", iterations=1_000) != security.hash_password(
        "x", iterations=1_000
    )


def test_token_roundtrip_and_tampering():
    token = security.create_access_token("mechanic", "mechanic")
    assert security.decode_access_token(token)["sub"] == "mechanic"
    header, payload, signature = token.split(".")
    forged = security._b64url(b'{"sub":"logist","role":"logistician","exp":9999999999}')
    with pytest.raises(security.InvalidTokenError):
        security.decode_access_token(f"{header}.{forged}.{signature}")


def test_expired_token_rejected():
    token = security.create_access_token("mechanic", "mechanic", ttl_s=-1)
    with pytest.raises(security.InvalidTokenError, match="минув"):
        security.decode_access_token(token)


# ---------- API ----------
@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setattr(settings, "cache_enabled", False)
    engine = build_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        session.add(
            User(
                username="mechanic",
                full_name="Механік",
                password_hash=security.hash_password("mechanic123", iterations=1_000),
                role="mechanic",
            )
        )
        await session.commit()

    async def override():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
    await engine.dispose()


async def test_login_and_me(client: AsyncClient):
    r = await client.post(
        "/api/v1/auth/login", json={"username": "mechanic", "password": "mechanic123"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "mechanic"
    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}
    )
    assert me.status_code == 200
    assert me.json()["username"] == "mechanic"


@pytest.mark.parametrize(
    ("username", "password"), [("mechanic", "wrong"), ("nobody", "mechanic123")]
)
async def test_login_rejects_bad_credentials(client: AsyncClient, username, password):
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 401
    assert r.json()["detail"] == "Неправильний логін або пароль"


async def test_me_requires_valid_token(client: AsyncClient):
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    bad = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert bad.status_code == 401


async def test_ui_page_served(client: AsyncClient):
    assert (await client.get("/")).status_code == 307
    page = await client.get("/ui")
    assert page.status_code == 200
    assert "Реєстрація" in page.text
