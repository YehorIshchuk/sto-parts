"""Користувач системи: механік СТО або логіст мережі."""

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    full_name: Mapped[str] = mapped_column(String(255))
    # Лише хеш PBKDF2 — сам пароль ніде не зберігається (app/core/security.py).
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))  # mechanic | logistician
    # Механік закріплений за своєю СТО; у логіста — NULL (працює з усією мережею).
    station_id: Mapped[int | None] = mapped_column(
        ForeignKey("service_stations.id", ondelete="SET NULL")
    )
