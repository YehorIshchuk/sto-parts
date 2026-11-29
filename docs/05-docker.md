# Лабораторна робота №5. Контейнеризація веб-системи за допомогою Docker

Уся система піднімається однією командою:

```bash
bash scripts/lab3/init_env.sh  # один раз (ЛР3: .env.sandbox і .env.production)
docker compose up --build -d
```

## 1. Dockerfile бекенду (`Dockerfile`)

| Вимога | Реалізація |
|---|---|
| Базовий образ | `python:3.12-slim` (Debian slim: glibc, готові wheel для asyncpg/uvloop, на відміну від Alpine з musl) |
| Робоча директорія | `WORKDIR /srv` |
| `.dockerignore` | виключає `.git`, `__pycache__`, `*.pyc`, `.env*` (секрети передаються контейнеру під час запуску, а не вшиваються в образ), логи, кеші тестів і лінтерів, `tests/`, `docs/`, IDE-файли |
| Команда запуску | `uvicorn app.main:app --host 0.0.0.0 --port 8000` |
| Безпека | застосунок працює від непривілейованого користувача `app` |
| Кешування шарів | спершу копіюється лише `requirements.txt`: при зміні коду залежності не перевстановлюються |

## 2. База даних у контейнері

- Офіційний образ `postgres:16-alpine`.
- Дані — в іменованому томі `pgdata:/var/lib/postgresql/data`: переживають `docker compose down`,
  видалення й перестворення контейнера (видаляються лише явно — `docker compose down -v`).
- Облікові дані БД (`POSTGRES_USER/PASSWORD/DB`) зчитуються з `.env.sandbox` / `.env.production` (ЛР3).
- Готовність перевіряє `pg_isready` (healthcheck).

## 3. Оркестрація (`docker-compose.yml`)

| Вимога | Реалізація |
|---|---|
| Сервіси в одному файлі | `db`, `redis`, `migrate`, `api-1..3`, `nginx` (+ профіль `monitoring` з ЛР8) |
| Змінні з `.env` | `env_file: .env.${APP_ENV}` у `db`, `migrate`, репліках API; шаблони — `.env.sandbox.example`, `.env.production.example` |
| Внутрішні мережі | `frontend` (Nginx, API, моніторинг; лише тут публікуються порти) і `backend` з `internal: true` (PostgreSQL, Redis — недоступні ззовні й без виходу в інтернет) |
| Черговість запуску | `db` (healthy) → `migrate` (completed successfully) → `redis` (healthy) → `api-1..3` (healthy) → `nginx` |

```
            ┌──────────── frontend ────────────┐
 клієнт ──> │ nginx :80 ──> api-1, api-2, api-3│
            └──────────────────────┬───────────┘
                                   │ (API в обох мережах)
            ┌──── backend (internal) ──────────┐
            │  db (PostgreSQL)   redis   migrate│
            └───────────────────────────────────┘
```

Сервіс `migrate` виконує `alembic upgrade head` і заповнює БД демо-даними (якщо вона порожня),
після чого завершується; репліки API стартують лише після його успішного завершення.

## 4. Перевірка

`bash scripts/lab5/verify.sh` — по черзі:
1. `docker compose up --build -d` і очікування готовності API;
2. стан контейнерів (`healthy`, `migrate` — `Exited (0)`);
3. мережі: `backend` внутрішня; порт 5432 закритий на хості; Nginx не бачить `db`; API бачить;
4. запити до API (`/health`, `/health/db`, `/whoami`, бізнес-ендпоінт);
5. версія схеми Alembic і таблиці з кількістю рядків;
6. persistence: запис тестового рядка → `docker compose down` → `up` → рядок на місці;
7. розмір образу одноетапного й багатоетапного збирання.

## 5. Додаткове: Multi-stage build

`Dockerfile` має два етапи:
- **builder** — `build-essential`, `libpq-dev`, встановлення залежностей у `/opt/venv`;
- **runtime** — чистий `python:3.12-slim`, куди копіюється лише `/opt/venv` і код.

Компілятори, заголовки, кеш apt/pip і тимчасові файли залишаються в етапі builder і в
підсумковий образ не потрапляють. Для порівняння — `Dockerfile.single` (одноетапний варіант
з інструментами збирання в тому ж образі).

## 6. Додаткове: Hot-Reload

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up
```
- `./app` прокидається в контейнери через bind mount — образ не перезбирається;
- `uvicorn --reload --reload-dir /srv/app` перезапускає сервер при зміні `.py`;
- `WATCHFILES_FORCE_POLLING=true` — на macOS/Windows (Docker у VM) події файлової системи
  через bind mount доходять ненадійно, тому використовується опитування;
- PostgreSQL у dev-режимі публікується на `localhost:5432` для psql / IDE.

Демонстрація: `bash scripts/lab5/dev_reload_demo.sh` — змінює версію застосунку в коді й
показує, що сервер сам перезапустився і віддає нову версію без `docker build`.
