"""Конфігурація застосунку (ЛР3: розділення середовищ).

Середовище обирається змінною `APP_ENV`:

    sandbox     — тестове: демо-дані, DEBUG можна вмикати, Swagger відкритий;
    production  — робоче: DEBUG заборонено, сильні секрети обов'язкові, Swagger вимкнено;
    test        — автотести (pytest, CI).

Значення читаються в такому порядку (наступне перекриває попереднє):
файл `.env.<APP_ENV>` → змінні оточення процесу. У коді немає жодного пароля, ключа
чи рядка підключення: без `POSTGRES_PASSWORD` і `JWT_SECRET` застосунок не стартує.
"""

import os
import socket
from functools import lru_cache
from typing import Literal

from pydantic import Field, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["sandbox", "production", "test"]
APP_ENV = os.getenv("APP_ENV", "sandbox")

# Ознаки «навчальних» секретів, які не можна використовувати в production.
_WEAK_SECRET_MARKERS = ("change-me", "changeme", "dev-only", "secret", "test", "sandbox")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=f".env.{APP_ENV}",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,  # у повідомленні про помилку конфігурації не друкувати секрети
    )

    # --- Загальне ---
    app_name: str = "STO Parts Network"
    app_version: str = "0.1.0"
    environment: Environment = Field(default="sandbox", alias="APP_ENV")
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    # Swagger UI (/docs, /redoc, /openapi.json). None = за замовчуванням: вимкнено в production.
    docs_enabled: bool | None = None
    # Маршрут /api/v1/debug/error, що навмисно падає з помилкою 500 (демонстрація ЛР3).
    error_demo_enabled: bool = False

    # Ідентифікатор репліки. Якщо не задано — hostname (у Docker це ID/ім'я контейнера).
    instance_id: str = Field(default_factory=socket.gethostname)
    # Лише для експериментів із балансуванням: штучна затримка кожної відповіді,
    # що імітує повільнішу репліку. У продакшені — 0.
    simulated_latency_ms: int = 0

    # --- PostgreSQL: облікові дані лише зі змінних оточення, без значень за замовчуванням ---
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str
    postgres_password: str
    postgres_db: str

    # Пул з'єднань. Сесія тримає з'єднання весь час обробки запиту, тому пул
    # має покривати пікову кількість одночасних запитів на репліку. Overflow
    # вимкнено: тимчасові з'єднання під навантаженням постійно відкриваються й
    # закриваються (fork + автентифікація в PostgreSQL) — див. docs/06-load-balancing.md.
    # Обмеження: репліки x (pool_size + max_overflow) < max_connections PostgreSQL.
    db_pool_size: int = 30
    db_max_overflow: int = 0
    db_echo: bool = False

    # --- Redis: кеш «важких» агрегатів (ЛР7) ---
    redis_url: str = "redis://localhost:6379/0"
    cache_enabled: bool = True
    cache_ttl_tree_s: int = 30  # дерево складів (дашборд логіста)
    cache_ttl_report_s: int = 60  # звіт про дефіцит (аналітика)

    # --- Вхід користувачів (JWT): секрет лише зі змінних оточення ---
    jwt_secret: str
    jwt_ttl_min: int = 60

    # --- Початкові користувачі (створює scripts/bootstrap.py) ---
    # Лише sandbox: демо-акаунти «логін:пароль:роль[:СТО]» через кому; кнопки швидкого входу в UI.
    demo_accounts: str = ""
    # Production: перший адміністратор (далі ролі призначаються в адмін-панелі).
    admin_username: str | None = None
    admin_password: str | None = None

    # Дозволяє повністю перевизначити рядок підключення (наприклад, для тестів).
    database_url_override: str | None = Field(default=None, alias="DATABASE_URL")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def show_docs(self) -> bool:
        return self.docs_enabled if self.docs_enabled is not None else not self.is_production

    def parsed_demo_accounts(self) -> list[dict]:
        """`admin:admin123:admin,mechanic:mechanic123:mechanic:17` → список словників."""
        result = []
        for item in filter(None, (x.strip() for x in self.demo_accounts.split(","))):
            username, password, role, *station = item.split(":")
            result.append(
                {
                    "username": username,
                    "password": password,
                    "role": role,
                    "station_id": int(station[0]) if station else None,
                }
            )
        return result

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        """Production не стартує з небезпечною конфігурацією — помилка видна одразу при запуску."""
        if not self.is_production:
            return self
        problems = []
        if self.debug:
            problems.append("DEBUG має бути false")
        secret = self.jwt_secret.lower()
        if len(self.jwt_secret) < 32 or any(m in secret for m in _WEAK_SECRET_MARKERS):
            problems.append("JWT_SECRET має бути випадковим рядком від 32 символів")
        if len(self.postgres_password) < 12 or self.postgres_password == self.postgres_user:
            problems.append("POSTGRES_PASSWORD має бути від 12 символів і не дорівнювати логіну")
        if self.demo_accounts:
            problems.append("DEMO_ACCOUNTS заборонені (демо-акаунти лише в sandbox)")
        if problems:
            raise ValueError("Небезпечна конфігурація production: " + "; ".join(problems))
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        if self.database_url_override:
            return self.database_url_override
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
