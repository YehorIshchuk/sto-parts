# STO Parts Network

**Система обліку та розподілу запчастин для мережі СТО з ієрархією складів**
(центральний склад → регіональні склади → склади СТО).

Стек: Python 3.12 · FastAPI · SQLAlchemy 2 (async) · PostgreSQL 16 · Alembic · Docker ·
Ruff · Black · pre-commit · Nginx (балансування на 3 репліки) · Redis (кеш) · Prometheus + Grafana.

![Архітектура](docs/diagrams/01-architecture.png)

## Структура репозиторію

```
sto-parts/
├── app/                       # Код застосунку
│   ├── api/                   #   HTTP-маршрути (v1), залежності авторизації
│   ├── core/                  #   конфігурація (pydantic-settings), безпека, обробка помилок
│   ├── db/                    #   engine, сесії
│   ├── models/                #   ORM-моделі
│   ├── schemas/               #   Pydantic-схеми
│   ├── services/              #   бізнес-логіка
│   ├── web/                   #   веб-сторінка /ui
│   └── main.py                #   точка входу FastAPI
├── migrations/                # Міграції Alembic (лише схема БД)
├── tests/                     # Pytest
├── scripts/                   # bootstrap (початкові дані), демо-скрипти лабораторних
├── config/nginx/              # Nginx: балансування на 3 репліки
├── docs/                      # Документація, діаграми, результати лабораторних
├── .github/workflows/ci.yml   # CI/CD: лінтери → тести → Docker-образ
├── .env.sandbox.example       # шаблон тестового середовища
├── .env.production.example    # шаблон робочого середовища
├── docker-compose.yml
├── Dockerfile
└── pyproject.toml             # ruff / black / pytest
```

## Середовища: sandbox і production

| | **sandbox** (тестове) | **production** (робоче) |
|---|---|---|
| Файл змінних оточення | `.env.sandbox` | `.env.production` |
| Адреса | `http://<хост>/` (порт 80) | `http://<хост>:8080/` |
| Проєкт Docker / том БД | `sto-parts` / `sto-parts_pgdata` | `sto-parts-production` / `sto-parts-production_pgdata` |
| База даних | `sto_parts` (свій контейнер PostgreSQL) | `sto_production` (окремий контейнер PostgreSQL) |
| Дані | тестові: 206 складів, 5 000 запчастин, 80 000 залишків, 40 000 переміщень | лише структура мережі (склади, СТО); жодних тестових даних |
| Користувачі | демо-акаунти `admin`, `logist`, `mechanic` (кнопки на сторінці входу) | лише адміністратор з `ADMIN_USERNAME` / `ADMIN_PASSWORD` |
| `DEBUG` | `true`: стектрейс помилки 500 видно розробнику | `false` (інакше застосунок не стартує) |
| Помилка 500 | повний стектрейс | «Внутрішня помилка сервера» + код звернення; стектрейс лише в журналі сервера |
| Swagger `/docs` | відкритий | вимкнений |
| Секрети | випадкові, свої | випадкові, свої (перевіряється довжина й відсутність «навчальних» значень) |

У коді немає паролів, ключів і рядків підключення: без `POSTGRES_PASSWORD` і `JWT_SECRET` застосунок
не запуститься. Файли `.env.sandbox` і `.env.production` містять секрети і в git не потрапляють — у
репозиторії лише шаблони `*.example`. Докладно: [docs/11-environments-cicd.md](docs/11-environments-cicd.md).

### 1. Один раз: створити файли змінних оточення

```bash
bash scripts/lab3/init_env.sh
```

Скрипт копіює шаблони і замінює `__GENERATE__` випадковими паролями та ключами, а також друкує
пароль адміністратора production (він також є у `.env.production`, змінна `ADMIN_PASSWORD`).
Наявні файли не перезаписуються.

### 2. Запуск у Docker

```bash
bash scripts/lab3/env.sh sandbox    up -d --build     # тестове середовище    → http://<хост>/ui
bash scripts/lab3/env.sh production up -d --build     # робоче середовище     → http://<хост>:8080/ui
```

`scripts/lab3/env.sh <середовище> …` — це `docker compose --env-file .env.<середовище> …`, тож
працюють усі команди Compose:

```bash
bash scripts/lab3/env.sh production ps             # стан контейнерів
bash scripts/lab3/env.sh production logs migrate   # міграції і початкові дані
bash scripts/lab3/env.sh production down           # зупинити (дані в томі зберігаються)
```

Обидва середовища можна запускати одночасно. Порівняння «наживо»:

```bash
HOST=<хост> bash scripts/lab3/demo_envs.sh
```

Без `--env-file` команда `docker compose …` працює з sandbox — так влаштовані скрипти ЛР4–ЛР8.

### 3. Запуск без Docker (локально)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
# у .env.<середовище> вкажіть POSTGRES_HOST / REDIS_URL своєї машини
APP_ENV=sandbox alembic upgrade head && APP_ENV=sandbox python -m scripts.bootstrap
APP_ENV=sandbox uvicorn app.main:app --reload --port 8000
# production: те саме з APP_ENV=production (без --reload)
```

Середовище обирається змінною `APP_ENV`; застосунок читає файл `.env.$APP_ENV`, а змінні оточення
процесу мають пріоритет над файлом.

### Перевірка

```bash
curl <адреса>/api/v1/health      # {"status":"ok","environment":"sandbox"|"production",...}
curl <адреса>/api/v1/health/db   # {"status":"ok","database":"connected"}
```

## Якість коду

```bash
pre-commit install            # один раз після клонування
ruff check . && black --check .
pytest                        # БД не потрібна; з TEST_DATABASE_URL — ще й тести на PostgreSQL
bash scripts/precommit_demo.sh   # демонстрація блокування коміту
```

**CI/CD** (`.github/workflows/ci.yml`) запускається на кожен push у `main` і на кожен Pull Request:
лінтери (pre-commit) → усі тести pytest на PostgreSQL 16 і Redis 7 → для `main` збирання Docker-образу
і публікація в GitHub Container Registry (`ghcr.io/<власник>/sto-parts:latest`).

## Документація

1. [Предметна область та обґрунтування](docs/01-domain.md)
2. [Архітектура](docs/02-architecture.md)
3. [Контроль якості коду](docs/03-code-quality.md)
4. [ЛР4: первинне навантажувальне тестування (Locust)](docs/04-load-testing.md)
5. [ЛР5: контейнеризація Docker](docs/05-docker.md)
6. [ЛР6: балансування навантаження Nginx](docs/06-load-balancing.md)
7. [ЛР7: оптимізація продуктивності](docs/07-optimization.md)
8. [ЛР8: фінальне тестування стабільності](docs/08-stability.md)
9. [Вхід (JWT) і веб-сторінка пошуку](docs/09-auth-ui.md)
10. [ЛР2: користувачі, ролі, розмежування доступу, MVP заявок](docs/10-roles-access.md)
11. [ЛР3: середовища sandbox / production, безпека, CI/CD](docs/11-environments-cicd.md)
