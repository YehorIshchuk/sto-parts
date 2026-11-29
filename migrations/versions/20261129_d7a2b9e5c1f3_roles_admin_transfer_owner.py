"""lab2: admin account + transfer owner (created_by_id)

Revision ID: d7a2b9e5c1f3
Revises: c3e8d1f40a7b
Create Date: 2026-11-29 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7a2b9e5c1f3"
down_revision: str | None = "c3e8d1f40a7b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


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
    # ЛР3: адміністратор створюється не тут, а scripts/bootstrap.py (логін і пароль — з .env).


def downgrade() -> None:
    op.drop_index("ix_transfers_created_by_id", table_name="transfers")
    op.drop_constraint("fk_transfers_created_by_id_users", "transfers", type_="foreignkey")
    op.drop_column("transfers", "created_by_id")
