# ЛР3. Розділення конфігурацій sandbox / production, режими безпеки, CI/CD

## Що зроблено

| Вимога | Реалізація |
|---|---|
| Вилучити hardcoded-налаштування | `app/core/config.py`: `POSTGRES_USER/PASSWORD/DB`, `JWT_SECRET` без значень за замовчуванням; демо-паролі прибрано з міграцій і веб-сторінки; паролі Grafana і postgres-exporter — зі змінних оточення |
| Зчитування з `.env.sandbox` / `.env.production` | pydantic-settings, файл обирається змінною `APP_ENV`; шаблони `.env.*.example`, генератор `scripts/lab3/init_env.sh` |
| Ізоляція БД | різні проєкти Docker Compose → окремі контейнери PostgreSQL, мережі й томи; різні БД, користувачі й паролі |
| `DEBUG=False` у production | валідатор конфігурації: production з `DEBUG=true` не стартує |
| Без стектрейсів для користувача | `app/core/errors.py`: JSON або HTML-сторінка з кодом звернення; стектрейс — лише в журналі |
| README | розділ «Середовища: sandbox і production» |
| CI/CD (варіант A) | `.github/workflows/ci.yml`: pre-commit → pytest (PostgreSQL + Redis) → Docker-образ у ghcr.io |
| Тести | `tests/test_environments.py` (16 тестів) |

## Як обирається конфігурація

```
APP_ENV=sandbox      →  .env.sandbox      ┐
APP_ENV=production   →  .env.production   ├─ + змінні оточення процесу (мають пріоритет)
APP_ENV=test         →  .env.test / conftest / змінні CI ┘
```

У Docker `docker compose --env-file .env.production …` робить дві речі: підставляє `PROJECT_NAME`,
`HTTP_PORT`, `APP_ENV` у `docker-compose.yml` і передає весь файл контейнерам (`env_file`).

## Захист production від небезпечної конфігурації

`Settings._production_guards` перевіряє конфігурацію під час запуску. Якщо хоч одна умова порушена,
застосунок не стартує і пише зрозуміле повідомлення (значення секретів у повідомлення не потрапляють):

- `DEBUG` має бути `false`;
- `JWT_SECRET` — не коротший за 32 символи і без «навчальних» слів (`change-me`, `dev-only`, `test`…);
- `POSTGRES_PASSWORD` — від 12 символів і не збігається з логіном;
- `DEMO_ACCOUNTS` має бути порожнім.

Крім того, у production вимкнено Swagger (`/docs`, `/redoc`, `/openapi.json`), а `/health/db` не
розкриває тип помилки підключення.

## Обробка помилок 500

| | sandbox (`DEBUG=true`) | production (`DEBUG=false`) |
|---|---|---|
| Браузер | сторінка Starlette з повним стектрейсом | сторінка «Щось пішло не так» + код звернення |
| API (JSON) | стектрейс | `{"detail": "Внутрішня помилка сервера…", "error_id": "…"}` |
| Журнал сервера | стектрейс | стектрейс з тим самим `error_id` |

Для демонстрації є маршрути `/debug/error` (сторінка) і `/api/v1/debug/error` (API), що навмисно
падають. Вони вмикаються змінною `ERROR_DEMO_ENABLED`; у реальній експлуатації — `false`.

## Початкові дані за середовищем

Міграції Alembic тепер описують лише схему. Дані створює `scripts/bootstrap.py` (сервіс `migrate`):

| sandbox | production |
|---|---|
| повний тестовий набір (`seed_large`) | лише склади і СТО (`--structure-only`) |
| демо-акаунти з `DEMO_ACCOUNTS` | адміністратор з `ADMIN_USERNAME` / `ADMIN_PASSWORD` |

Скрипт ідемпотентний: повторний запуск нічого не дублює.

## CI/CD

```
push у main / Pull Request
        │
        ▼
  lint: pre-commit run --all-files  (ruff, black, синтаксис, секрети, великі файли)
        │ успіх
        ▼
  test: pytest -v  на PostgreSQL 16 + Redis 7 (сервіси GitHub Actions), звіт JUnit — артефакт
        │ успіх і це push у main
        ▼
  docker: збирання образу → ghcr.io/<власник>/sto-parts:latest і :<sha>
```

Помилка на будь-якому кроці зупиняє наступні; Pull Request з червоною перевіркою видно одразу.

## Демонстрація

```bash
bash scripts/lab3/init_env.sh
bash scripts/lab3/env.sh sandbox    up -d --build
bash scripts/lab3/env.sh production up -d --build
HOST=192.168.64.6 bash scripts/lab3/demo_envs.sh       # таблиця відмінностей
open http://192.168.64.6/ui  http://192.168.64.6:8080/ui
open http://192.168.64.6/debug/error  http://192.168.64.6:8080/debug/error
pytest -v tests/test_environments.py
```
