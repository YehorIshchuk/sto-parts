"""lab2: admin account + transfer owner (created_by_id)

Revision ID: d7a2b9e5c1f3
Revises: c3e8d1f40a7b
Create Date: 2026-11-29 23:00:00
"""

import base64
import hashlib
import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7a2b9e5c1f3"
down_revision: str | None = "c3e8d1f40a7b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _hash(password: str, iterations: int = 200_000) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return (
        f"pbkdf2_sha256${iterations}$"
        f"{base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"
    )


def upgrade() -> None:
    # Власник заявки на переміщення — для перевірки прав (IDOR: чужу заявку змінювати не можна).
    op.add_column("transfers", sa.Column("created_by_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_transfers_created_by_id_users",
        "transfers",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_transfers_created_by_id", "transfers", ["created_by_id"])

    # Демо-адміністратор (реєстрація адміністраторів через API не передбачена).
    users = sa.table(
        "users",
        sa.column("username", sa.String),
        sa.column("full_name", sa.String),
        sa.column("password_hash", sa.String),
        sa.column("role", sa.String),
        sa.column("station_id", sa.Integer),
    )
    op.bulk_insert(
        users,
        [
            {
                "username": "admin",
                "full_name": "Адміністратор системи",
                "password_hash": _hash("admin123"),
                "role": "admin",
                "station_id": None,
            }
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM users WHERE username = 'admin'")
    op.drop_index("ix_transfers_created_by_id", table_name="transfers")
    op.drop_constraint("fk_transfers_created_by_id_users", "transfers", type_="foreignkey")
    op.drop_column("transfers", "created_by_id")
