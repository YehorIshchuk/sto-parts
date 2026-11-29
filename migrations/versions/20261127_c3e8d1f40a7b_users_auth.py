"""users table for login (JWT) + demo accounts

Revision ID: c3e8d1f40a7b
Revises: a5c42f2cf5bc
Create Date: 2026-11-27 13:30:00
"""

import base64
import hashlib
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3e8d1f40a7b"
down_revision: str | None = "a5c42f2cf5bc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Демо-облікові записи для показу входу (паролі відомі — це навчальний стенд).
DEMO_USERS = [
    ("mechanic", "mechanic123", "Механік СТО №17", "mechanic", 17),
    ("logist", "logist123", "Логіст мережі", "logistician", None),
]


def _hash(password: str, iterations: int = 200_000) -> str:
    # Той самий формат, що й app/core/security.hash_password (міграція не імпортує код застосунку).
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return (
        f"pbkdf2_sha256${iterations}$"
        f"{base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"
    )


def upgrade() -> None:
    users = op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("station_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["station_id"],
            ["service_stations.id"],
            name="fk_users_station_id_service_stations",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )
    # СТО №17 може бути відсутня в порожній БД — тоді механік без прив'язки.
    has_station = (
        op.get_bind().execute(sa.text("SELECT 1 FROM service_stations WHERE id = 17")).first()
    )
    op.bulk_insert(
        users,
        [
            {
                "username": u,
                "full_name": name,
                "password_hash": _hash(pw),
                "role": role,
                "station_id": station if has_station else None,
            }
            for u, pw, name, role, station in DEMO_USERS
        ],
    )


def downgrade() -> None:
    op.drop_table("users")
