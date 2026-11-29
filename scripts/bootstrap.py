"""Початкове наповнення БД відповідно до середовища (ЛР3). Запускається після `alembic upgrade`.

    sandbox / test: повний набір тестових даних (склади, запчастини, залишки, переміщення)
                    + демо-акаунти з DEMO_ACCOUNTS;
    production:     лише структура мережі (склади і СТО) + адміністратор з ADMIN_USERNAME /
                    ADMIN_PASSWORD. Тестові запчастини, залишки й заявки сюди не потрапляють.

Скрипт ідемпотентний: повторний запуск нічого не дублює.

    python -m scripts.bootstrap
"""

import asyncio
import sys

import asyncpg

from app.core.config import settings
from app.core.roles import Role
from app.core.security import hash_password
from scripts.seed_large import _asyncpg_dsn, seed

USER_SQL = """
    INSERT INTO users (username, full_name, password_hash, role, station_id)
    VALUES ($1, $2, $3, $4, (SELECT id FROM service_stations WHERE id = $5))
    ON CONFLICT (username) DO NOTHING
"""

FULL_NAMES = {
    Role.ADMIN: "Адміністратор системи",
    Role.LOGISTICIAN: "Логіст мережі",
    Role.MECHANIC: "Механік СТО",
}


async def create_users(accounts: list[dict]) -> None:
    conn = await asyncpg.connect(_asyncpg_dsn())
    try:
        for a in accounts:
            role = Role(a["role"])
            name = FULL_NAMES[role]
            if role is Role.MECHANIC and a.get("station_id"):
                name = f"{name} №{a['station_id']}"
            status = await conn.execute(
                USER_SQL,
                a["username"],
                name,
                hash_password(a["password"]),
                role.value,
                a.get("station_id"),
            )
            print(
                f"  {a['username']} ({role.value}):",
                "створено" if status.endswith("1") else "вже є",
            )
    finally:
        await conn.close()


async def main() -> int:
    env = settings.environment
    print(f"Середовище: {env}, БД: {settings.postgres_db}@{settings.postgres_host}")
    if settings.is_production:
        await seed(if_empty=True, structure_only=True)
        if not (settings.admin_username and settings.admin_password):
            print(
                "ПОМИЛКА: для production задайте ADMIN_USERNAME і ADMIN_PASSWORD", file=sys.stderr
            )
            return 1
        if len(settings.admin_password) < 12:
            print("ПОМИЛКА: ADMIN_PASSWORD має бути від 12 символів", file=sys.stderr)
            return 1
        await create_users(
            [
                {
                    "username": settings.admin_username,
                    "password": settings.admin_password,
                    "role": "admin",
                }
            ]
        )
    else:
        await seed(if_empty=True)
        await create_users(settings.parsed_demo_accounts())
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
