"""ЛР2: інтеграційні тести авторизації та контролю доступу.

Сценарії з завдання:
  1. Анонімний доступ до захищених маршрутів → 401 Unauthorized.
  2. Успішний вхід → 200; неправильний логін/пароль → 401.
  3. Вертикальне розмежування: звичайний користувач в адмін-панелі → 403 Forbidden.
  4. Горизонтальне розмежування (IDOR): зміна чужого профілю або чужої заявки → 403.
Плюс бізнес-логіка MVP: реєстрація, створення й погодження заявок на переміщення.

Кожен тест отримує власну in-memory БД SQLite з мінімальними даними.
"""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core import security
from app.core.config import settings
from app.db.session import build_engine, get_session
from app.main import app
from app.models import Base, Part, ServiceStation, StockItem, User, Warehouse, WarehouseLevel

PASSWORD = "password123"


def _user(uid: int, username: str, role: str, station_id: int | None = None) -> User:
    return User(
        id=uid,
        username=username,
        full_name=username.capitalize(),
        password_hash=security.hash_password(PASSWORD, iterations=1_000),
        role=role,
        station_id=station_id,
    )


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setattr(settings, "cache_enabled", False)
    engine = build_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        s.add_all(
            [
                Warehouse(id=1, code="CENTRAL", name="Центральний", level=WarehouseLevel.CENTRAL),
                Warehouse(
                    id=2, code="ST-A", name="Склад СТО A", level=WarehouseLevel.STATION, parent_id=1
                ),
                Warehouse(
                    id=3, code="ST-B", name="Склад СТО B", level=WarehouseLevel.STATION, parent_id=1
                ),
            ]
        )
        await s.flush()
        s.add_all(
            [
                ServiceStation(id=1, name="СТО A", city="Київ", warehouse_id=2),
                ServiceStation(id=2, name="СТО B", city="Львів", warehouse_id=3),
                Part(id=1, sku="P-1", name="Фільтр", brand="Bosch", category="Фільтри"),
            ]
        )
        await s.flush()
        s.add_all(
            [
                StockItem(warehouse_id=1, part_id=1, quantity=50, reserved=10, min_level=5),
                _user(1, "admin", "admin"),
                _user(2, "logist", "logistician"),
                _user(3, "alice", "mechanic", station_id=1),
                _user(4, "bob", "mechanic", station_id=2),
            ]
        )
        await s.commit()

    async def override():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
    await engine.dispose()


async def auth(client: AsyncClient, username: str) -> dict[str, str]:
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def new_transfer(client: AsyncClient, headers: dict, quantity: int = 5) -> dict:
    r = await client.post(
        "/api/v1/transfers",
        json={"sku": "P-1", "quantity": quantity, "source_warehouse_id": 1},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


# ---------- 1. Анонімний доступ → 401 ----------
@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/admin/users"),
        ("GET", "/api/v1/users/3"),
        ("PATCH", "/api/v1/users/3"),
        ("GET", "/api/v1/transfers"),
        ("POST", "/api/v1/transfers"),
        ("POST", "/api/v1/transfers/1/approve"),
    ],
)
async def test_anonymous_gets_401(client: AsyncClient, method: str, url: str):
    r = await client.request(method, url, json={})
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


async def test_public_catalog_stays_open(client: AsyncClient):
    # Перегляд каталогу (ЛР4–ЛР8) доступний без входу — захищені лише дії.
    r = await client.get("/api/v1/parts/P-1/movements")
    assert r.status_code == 200


# ---------- 2. Вхід ----------
@pytest.mark.parametrize("username", ["admin", "logist", "alice"])
async def test_login_success_for_each_role(client: AsyncClient, username: str):
    headers = await auth(client, username)
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == username


@pytest.mark.parametrize(("username", "password"), [("alice", "wrong-pass"), ("ghost", PASSWORD)])
async def test_login_failure(client: AsyncClient, username: str, password: str):
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 401


# ---------- Реєстрація ----------
async def test_register_creates_mechanic_and_can_login(client: AsyncClient):
    body = {"username": "carol", "password": "secret-123", "full_name": "Керол", "station_id": 2}
    r = await client.post("/api/v1/auth/register", json={**body, "role": "admin"})
    assert r.status_code == 201
    assert r.json()["role"] == "mechanic"  # роль із запиту ігнорується
    login = await client.post(
        "/api/v1/auth/login", json={"username": "carol", "password": "secret-123"}
    )
    assert login.status_code == 200


async def test_register_rejects_duplicate_and_bad_input(client: AsyncClient):
    dup = {"username": "alice", "password": "secret-123", "full_name": "Аліса", "station_id": 1}
    assert (await client.post("/api/v1/auth/register", json=dup)).status_code == 409
    short = {**dup, "username": "dave", "password": "123"}
    assert (await client.post("/api/v1/auth/register", json=short)).status_code == 422
    no_station = {**dup, "username": "dave", "station_id": 99}
    assert (await client.post("/api/v1/auth/register", json=no_station)).status_code == 400


# ---------- 3. Вертикальне розмежування → 403 ----------
@pytest.mark.parametrize("username", ["alice", "logist"])
async def test_non_admin_forbidden_in_admin_panel(client: AsyncClient, username: str):
    headers = await auth(client, username)
    assert (await client.get("/api/v1/admin/users", headers=headers)).status_code == 403
    r = await client.patch("/api/v1/admin/users/4/role", json={"role": "admin"}, headers=headers)
    assert r.status_code == 403


async def test_admin_panel_works_for_admin(client: AsyncClient):
    headers = await auth(client, "admin")
    users = await client.get("/api/v1/admin/users", headers=headers)
    assert users.status_code == 200
    assert {u["username"] for u in users.json()} == {"admin", "logist", "alice", "bob"}
    r = await client.patch(
        "/api/v1/admin/users/4/role", json={"role": "logistician"}, headers=headers
    )
    assert r.status_code == 200
    assert r.json()["role"] == "logistician"
    assert r.json()["station_id"] is None


async def test_role_change_applies_immediately(client: AsyncClient):
    bob = await auth(client, "bob")  # токен виданий, поки bob — механік
    admin = await auth(client, "admin")
    await client.patch("/api/v1/admin/users/4/role", json={"role": "admin"}, headers=admin)
    # Роль перевіряється за базою, а не за токеном — новий доступ діє одразу.
    assert (await client.get("/api/v1/admin/users", headers=bob)).status_code == 200


async def test_mechanic_cannot_approve_transfers(client: AsyncClient):
    alice = await auth(client, "alice")
    t = await new_transfer(client, alice)
    r = await client.post(f"/api/v1/transfers/{t['id']}/approve", headers=alice)
    assert r.status_code == 403


async def test_only_mechanic_creates_transfers(client: AsyncClient):
    logist = await auth(client, "logist")
    r = await client.post(
        "/api/v1/transfers",
        json={"sku": "P-1", "quantity": 1, "source_warehouse_id": 1},
        headers=logist,
    )
    assert r.status_code == 403


# ---------- 4. Горизонтальне розмежування (IDOR) → 403 ----------
async def test_cannot_read_or_change_foreign_profile(client: AsyncClient):
    alice = await auth(client, "alice")
    assert (await client.get("/api/v1/users/4", headers=alice)).status_code == 403
    r = await client.patch("/api/v1/users/4", json={"full_name": "Зламано"}, headers=alice)
    assert r.status_code == 403
    # Неіснуючий id теж 403, а не 404 — перебором не дізнатися, які id зайняті.
    assert (await client.get("/api/v1/users/999", headers=alice)).status_code == 403
    # Профіль bob не змінився.
    bob = await auth(client, "bob")
    assert (await client.get("/api/v1/users/4", headers=bob)).json()["full_name"] != "Зламано"


async def test_own_profile_editable_and_admin_can_edit_any(client: AsyncClient):
    alice = await auth(client, "alice")
    r = await client.patch("/api/v1/users/3", json={"full_name": "Аліса К."}, headers=alice)
    assert r.status_code == 200
    assert r.json()["full_name"] == "Аліса К."
    admin = await auth(client, "admin")
    r = await client.patch("/api/v1/users/4", json={"full_name": "Боб"}, headers=admin)
    assert r.status_code == 200


async def test_cannot_touch_foreign_transfer(client: AsyncClient):
    bob = await auth(client, "bob")
    t = await new_transfer(client, bob)
    alice = await auth(client, "alice")
    tid = t["id"]
    assert (await client.get(f"/api/v1/transfers/{tid}", headers=alice)).status_code == 403
    r = await client.patch(f"/api/v1/transfers/{tid}", json={"quantity": 1}, headers=alice)
    assert r.status_code == 403
    assert (await client.post(f"/api/v1/transfers/{tid}/cancel", headers=alice)).status_code == 403
    # Заявка не змінилася.
    own = await client.get(f"/api/v1/transfers/{tid}", headers=bob)
    assert own.json()["status"] == "draft"
    assert own.json()["items"][0]["quantity"] == 5


async def test_mechanic_lists_only_own_transfers(client: AsyncClient):
    alice, bob = await auth(client, "alice"), await auth(client, "bob")
    await new_transfer(client, alice)
    await new_transfer(client, bob)
    mine = await client.get("/api/v1/transfers", headers=alice)
    assert [t["created_by"]["username"] for t in mine.json()] == ["alice"]
    staff = await client.get("/api/v1/transfers", headers=await auth(client, "logist"))
    assert len(staff.json()) == 2


# ---------- Бізнес-логіка заявок ----------
async def test_transfer_lifecycle(client: AsyncClient):
    alice = await auth(client, "alice")
    t = await new_transfer(client, alice, quantity=5)
    assert t["status"] == "draft"
    assert t["destination"]["code"] == "ST-A"  # завжди склад власної СТО
    r = await client.patch(f"/api/v1/transfers/{t['id']}", json={"quantity": 8}, headers=alice)
    assert r.json()["items"][0]["quantity"] == 8
    logist = await auth(client, "logist")
    approved = await client.post(f"/api/v1/transfers/{t['id']}/approve", headers=logist)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    # Після розгляду автор уже не може змінити заявку.
    r = await client.patch(f"/api/v1/transfers/{t['id']}", json={"quantity": 1}, headers=alice)
    assert r.status_code == 409


async def test_transfer_respects_available_stock(client: AsyncClient):
    alice = await auth(client, "alice")
    # На центральному складі 50 шт, з них 10 зарезервовано — доступно 40.
    r = await client.post(
        "/api/v1/transfers",
        json={"sku": "P-1", "quantity": 41, "source_warehouse_id": 1},
        headers=alice,
    )
    assert r.status_code == 409
    own = await client.post(
        "/api/v1/transfers",
        json={"sku": "P-1", "quantity": 1, "source_warehouse_id": 2},
        headers=alice,
    )
    assert own.status_code == 400  # зі свого ж складу везти не потрібно


async def test_staff_rejects_transfer(client: AsyncClient):
    alice = await auth(client, "alice")
    t = await new_transfer(client, alice)
    r = await client.post(
        f"/api/v1/transfers/{t['id']}/cancel", headers=await auth(client, "logist")
    )
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"
