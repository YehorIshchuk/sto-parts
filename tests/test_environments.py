"""ЛР3: розділення конфігурацій і режими безпеки.

- секрети не мають значень за замовчуванням у коді;
- production не стартує з DEBUG=true, слабким JWT_SECRET, демо-акаунтами;
- при помилці 500 у production користувач не бачить стектрейс, а в sandbox (DEBUG) — бачить;
- Swagger і демо-акаунти доступні лише поза production.
"""

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app

STRONG = "9f8e7d6c5b4a39281706f5e4d3c2b1a0ffeeddccbbaa99887766554433221100"
PROD = {
    "APP_ENV": "production",
    "DEBUG": "false",
    "POSTGRES_USER": "sto_production",
    "POSTGRES_PASSWORD": "Xq7-long-random-password",
    "POSTGRES_DB": "sto_production",
    "JWT_SECRET": STRONG,
    "DEMO_ACCOUNTS": "",
}


def make(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


@pytest.mark.parametrize("missing", ["POSTGRES_PASSWORD", "JWT_SECRET", "POSTGRES_USER"])
def test_secrets_have_no_defaults_in_code(monkeypatch, missing):
    monkeypatch.delenv(missing, raising=False)
    with pytest.raises(ValidationError, match=missing.lower()):
        Settings(_env_file=None)


def test_database_url_built_from_environment(monkeypatch):
    s = make(monkeypatch, **PROD, POSTGRES_HOST="db")
    assert s.database_url == (
        "postgresql+asyncpg://sto_production:Xq7-long-random-password@db:5432/sto_production"
    )


def test_valid_production_config(monkeypatch):
    s = make(monkeypatch, **PROD)
    assert s.is_production and not s.debug and not s.show_docs


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"DEBUG": "true"}, "DEBUG"),
        ({"JWT_SECRET": "dev-only-change-me"}, "JWT_SECRET"),
        ({"JWT_SECRET": "short"}, "JWT_SECRET"),
        ({"POSTGRES_PASSWORD": "sto"}, "POSTGRES_PASSWORD"),
        ({"DEMO_ACCOUNTS": "admin:admin123:admin"}, "DEMO_ACCOUNTS"),
    ],
)
def test_production_refuses_unsafe_config(monkeypatch, override, message):
    with pytest.raises(ValidationError, match=message):
        make(monkeypatch, **{**PROD, **override})


def test_sandbox_allows_debug_and_demo_accounts(monkeypatch):
    s = make(
        monkeypatch,
        **{
            **PROD,
            "APP_ENV": "sandbox",
            "DEBUG": "true",
            "JWT_SECRET": "short",
            "DEMO_ACCOUNTS": "admin:admin123:admin,mechanic:mechanic123:mechanic:17",
        },
    )
    assert s.debug and s.show_docs
    assert s.parsed_demo_accounts()[1] == {
        "username": "mechanic",
        "password": "mechanic123",
        "role": "mechanic",
        "station_id": 17,
    }


def _app(monkeypatch, **env):
    config = make(monkeypatch, **{**PROD, "ERROR_DEMO_ENABLED": "true", **env})
    return create_app(config)


async def _get(app, path, accept="application/json"):
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers={"Accept": accept})


async def test_production_500_hides_stacktrace(monkeypatch):
    r = await _get(_app(monkeypatch), "/api/v1/debug/error")
    assert r.status_code == 500
    body = r.json()
    assert body["detail"].startswith("Внутрішня помилка сервера")
    assert len(body["error_id"]) == 12
    for leak in ("Traceback", "RuntimeError", "password", "db-internal", ".py"):
        assert leak not in r.text


async def test_production_500_html_page_for_browser(monkeypatch):
    app = _app(monkeypatch)

    @app.get("/boom-page")
    async def boom() -> None:
        raise ZeroDivisionError("secret internals")

    r = await _get(app, "/boom-page", accept="text/html")
    assert r.status_code == 500
    assert "text/html" in r.headers["content-type"]
    assert "Щось пішло не так" in r.text and "Код звернення" in r.text
    assert "ZeroDivisionError" not in r.text and "secret internals" not in r.text


async def test_sandbox_debug_shows_stacktrace_to_developer(monkeypatch):
    app = _app(monkeypatch, APP_ENV="sandbox", DEBUG="true")
    r = await _get(app, "/api/v1/debug/error", accept="text/html")
    assert r.status_code == 500
    assert "RuntimeError" in r.text and "Traceback" in r.text


async def test_docs_disabled_in_production(monkeypatch):
    assert (await _get(_app(monkeypatch), "/docs")).status_code == 404
    assert (await _get(_app(monkeypatch), "/openapi.json")).status_code == 404
    sandbox = _app(monkeypatch, APP_ENV="sandbox")
    assert (await _get(sandbox, "/docs")).status_code == 200


async def test_error_demo_route_absent_when_disabled(monkeypatch):
    r = await _get(_app(monkeypatch, ERROR_DEMO_ENABLED="false"), "/api/v1/debug/error")
    assert r.status_code == 404
