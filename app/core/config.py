"""Конфігурація застосунку.

Усі параметри читаються зі змінних середовища або файлу `.env`
(принцип 12-factor app), тож один і той самий образ можна запускати
локально, у Docker та в кількох екземплярах за балансувальником.
"""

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

    # --- PostgreSQL ---
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "sto"
    postgres_password: str = "sto"
    postgres_db: str = "sto_parts"

    # Пул з'єднань: важливо для високого навантаження, коли
    # кілька екземплярів API працюють з однією БД.
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False

    # --- Redis (кешування, наступні етапи) ---
    redis_url: str = "redis://localhost:6379/0"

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
