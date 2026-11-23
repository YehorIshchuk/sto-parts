# STO Parts Network

**Система обліку та розподілу запчастин для мережі СТО з ієрархією складів**
(центральний склад → регіональні склади → склади СТО).

Стек: Python 3.12 · FastAPI · SQLAlchemy 2 (async) · PostgreSQL 16 · Alembic · Docker ·
Ruff · Black · pre-commit · Nginx (балансування на 3 репліки) · Redis (кеш).

![Архітектура](docs/diagrams/01-architecture.png)

## Структура репозиторію

```
sto-parts/
├── app/                  # Код застосунку
│   ├── api/              #   HTTP-роутери (v1)
│   ├── core/             #   конфігурація (pydantic-settings)
│   ├── db/               #   engine, сесії, базова модель
│   ├── models/           #   ORM-моделі: Warehouse, ServiceStation, Part, StockItem, Transfer
│   ├── schemas/          #   Pydantic-схеми
│   ├── services/         #   бізнес-логіка (наступні етапи)
│   └── main.py           #   точка входу FastAPI
├── migrations/           # Міграції Alembic
├── tests/                # Pytest
├── config/nginx/         # Nginx: nginx.conf + upstreams/ (алгоритми балансування)
├── docs/                 # Документація та схеми (Mermaid + PNG/SVG)
├── scripts/              # Seed-дані, демонстрація pre-commit
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml        # Налаштування ruff / black / pytest
└── .pre-commit-config.yaml
```

## Швидкий старт

### Варіант A — Docker

```bash
docker compose up --build        # PostgreSQL + міграції + 3 репліки API + Nginx
curl localhost/api/v1/whoami     # яка репліка відповіла
# Swagger: http://localhost/docs (через балансувальник) або http://localhost:8001/docs
```

### Варіант B — локально

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env             # вкажіть параметри своєї PostgreSQL
docker compose up -d db          # або власний PostgreSQL
alembic upgrade head
python -m scripts.seed           # демонстраційна ієрархія складів
uvicorn app.main:app --reload
```

Перевірка:

```bash
curl localhost:8000/api/v1/health      # {"status":"ok",...}
curl localhost:8000/api/v1/health/db   # {"status":"ok","database":"connected"}
```

## Якість коду

```bash
pre-commit install            # один раз після клонування
ruff check . && black --check .
pytest
bash scripts/precommit_demo.sh   # демонстрація блокування коміту
```

## Документація

1. [Предметна область та обґрунтування](docs/01-domain.md)
2. [Архітектура](docs/02-architecture.md)
3. [Контроль якості коду](docs/03-code-quality.md)
4. [ЛР6: балансування навантаження Nginx](docs/06-load-balancing.md)
5. [ЛР7: оптимізація продуктивності](docs/07-optimization.md)
