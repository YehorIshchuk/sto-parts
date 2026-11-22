"""Станція технічного обслуговування (СТО)."""

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.warehouse import Warehouse


class ServiceStation(TimestampMixin, Base):
    __tablename__ = "service_stations"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    city: Mapped[str] = mapped_column(String(120), index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    # Кожна СТО має власний склад нижнього рівня ієрархії.
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), unique=True
    )

    warehouse: Mapped["Warehouse"] = relationship(back_populates="station")
