# syntax=docker/dockerfile:1
# Багатоетапне збирання (ЛР5, додаткове завдання 1).
#
#   Етап 1 «builder»: компілятори та заголовки (build-essential, libpq-dev) + встановлення
#                     залежностей в окреме віртуальне оточення /opt/venv.
#   Етап 2 «runtime»: чистий python:slim, у який копіюється ЛИШЕ готове /opt/venv і код.
#                     Компілятори, кеш pip і тимчасові файли збирання в образ не потрапляють.
#
# Порівняння з одноетапним варіантом: docker build -f Dockerfile.single -t sto-parts:single .
ARG PYTHON_VERSION=3.12

# ---------- Етап 1: збирання залежностей ----------
FROM python:${PYTHON_VERSION}-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Інструменти компіляції потрібні пакетам без готових wheel (C-розширення).
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
# Спершу лише requirements.txt — шар із залежностями кешується, доки вони не змінились.
COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt

# ---------- Етап 2: мінімальний образ для запуску ----------
FROM python:${PYTHON_VERSION}-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Застосунок працює не від root.
RUN groupadd --system app && useradd --system --gid app --home-dir /srv --no-create-home app

WORKDIR /srv

COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app alembic.ini ./
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app app ./app
COPY --chown=app:app scripts ./scripts

USER app
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
