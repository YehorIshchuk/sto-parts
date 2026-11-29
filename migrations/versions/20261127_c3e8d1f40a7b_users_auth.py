"""users table for login (JWT) + demo accounts

Revision ID: c3e8d1f40a7b
Revises: a5c42f2cf5bc
Create Date: 2026-11-27 13:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3e8d1f40a7b"
down_revision: str | None = "a5c42f2cf5bc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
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
    # ЛР3: демо-облікові записи більше не створюються міграцією (у ній були паролі у відкритому
    # вигляді). Міграції описують лише схему; користувачів створює scripts/bootstrap.py
    # відповідно до середовища: sandbox — демо-акаунти, production — адміністратор з .env.


def downgrade() -> None:
    op.drop_table("users")
