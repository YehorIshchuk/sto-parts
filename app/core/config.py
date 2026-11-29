"""Конфігурація застосунку.

Усі параметри читаються зі змінних середовища або файлу `.env`
(принцип 12-factor app), тож один і той самий образ можна запускати
локально, у Docker та в кількох екземплярах за балансувальником.
"""

import socket
from functools import lru_cache

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Загальне ---
    app_name: str = "STO Parts Network"
    app_version: str = "0.1.0"
    environment: str = Field(default="local", description="local | dev | prod")
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # Ідентифікатор репліки. Якщо не задано — hostname (у Docker це ID/ім'я контейнера).
    instance_id: str = Field(default_factory=socket.gethostname)
    # Лише для експериментів із балансуванням: штучна затримка кожної відповіді,
    # що імітує повільнішу репліку. У продакшені — 0.
    simulated_latency_ms: int = 0

    # --- PostgreSQL ---
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "sto"
    postgres_password: str = "sto"
    postgres_db: str = "sto_parts"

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

    # --- Вхід користувачів (JWT) ---
    # У продакшені секрет обов'язково задається через .env / змінну оточення.
    jwt_secret: str = "dev-only-change-me"
    jwt_ttl_min: int = 60

    # Дозволяє повністю перевизначити рядок підключення (наприклад, для тестів).
    database_url_override: str | None = Field(default=None, alias="DATABASE_URL")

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
