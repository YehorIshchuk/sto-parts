"""Ієрархія складів: центральний -> регіональний -> склад СТО."""

import enum
from typing import TYPE_CHECKING

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.station import ServiceStation
    from app.models.stock import StockItem


class WarehouseLevel(enum.StrEnum):
    CENTRAL = "central"
    REGIONAL = "regional"
    STATION = "station"


class Warehouse(TimestampMixin, Base):
    """Вузол дерева складів.

    Дерево зберігається як список суміжності (`parent_id`). Для обходу
    піддерева на наступних етапах використаємо рекурсивний CTE.
    """

    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    level: Mapped[WarehouseLevel] = mapped_column(
        Enum(WarehouseLevel, name="warehouse_level", values_callable=lambda e: [m.value for m in e])
    )
    address: Mapped[str | None] = mapped_column(String(500))
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), index=True
    )
    is_active: Mapped[bool] = mapped_column(default=True)

    parent: Mapped["Warehouse | None"] = relationship(
        back_populates="children", remote_side="Warehouse.id"
    )
    children: Mapped[list["Warehouse"]] = relationship(back_populates="parent")
    station: Mapped["ServiceStation | None"] = relationship(back_populates="warehouse")
    stock_items: Mapped[list["StockItem"]] = relationship(back_populates="warehouse")

    def __repr__(self) -> str:
        return f"<Warehouse {self.code} ({self.level})>"
