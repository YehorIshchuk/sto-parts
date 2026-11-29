"""Залишки на складах та переміщення між рівнями ієрархії."""

import enum
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.part import Part
    from app.models.user import User
    from app.models.warehouse import Warehouse


class StockItem(TimestampMixin, Base):
    """Скільки одиниць запчастини лежить на конкретному складі."""

    __tablename__ = "stock_items"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "part_id", name="uq_stock_items_warehouse_part"),
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
        CheckConstraint("reserved >= 0 AND reserved <= quantity", name="reserved_valid"),
        # ЛР7: частковий покривний індекс лише для дефіцитних позицій (~8% рядків).
        # Обслуговує фільтр low_only у залишках складу та топ дефіциту у звіті
        # (index-only scan замість повного перебору таблиці).
        Index(
            "ix_stock_items_low_stock",
            "warehouse_id",
            "part_id",
            postgresql_include=["quantity", "min_level"],
            postgresql_where=text("quantity < min_level"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), index=True
    )
    part_id: Mapped[int] = mapped_column(ForeignKey("parts.id", ondelete="RESTRICT"), index=True)
    quantity: Mapped[int] = mapped_column(default=0)
    reserved: Mapped[int] = mapped_column(default=0)
    # Мінімальний залишок — нижче нього система ініціює поповнення з батьківського складу.
    min_level: Mapped[int] = mapped_column(default=0)

    warehouse: Mapped["Warehouse"] = relationship(back_populates="stock_items")
    part: Mapped["Part"] = relationship(back_populates="stock_items")


class TransferStatus(enum.StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    IN_TRANSIT = "in_transit"
    RECEIVED = "received"
    CANCELLED = "cancelled"


class Transfer(TimestampMixin, Base):
    """Заявка на переміщення запчастин між складами."""

    __tablename__ = "transfers"
    __table_args__ = (CheckConstraint("source_id <> destination_id", name="different_warehouses"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), index=True)
    destination_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), index=True)
    status: Mapped[TransferStatus] = mapped_column(
        Enum(
            TransferStatus,
            name="transfer_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        default=TransferStatus.DRAFT,
        index=True,
    )
    comment: Mapped[str | None] = mapped_column(String(500))
    # ЛР2: хто створив заявку (механік СТО). NULL — історичні заявки з початкових даних.
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    items: Mapped[list["TransferItem"]] = relationship(
        back_populates="transfer", cascade="all, delete-orphan"
    )
    source: Mapped["Warehouse"] = relationship(foreign_keys=[source_id])
    destination: Mapped["Warehouse"] = relationship(foreign_keys=[destination_id])
    created_by: Mapped["User | None"] = relationship()


class TransferItem(Base):
    __tablename__ = "transfer_items"
    __table_args__ = (
        UniqueConstraint("transfer_id", "part_id", name="uq_transfer_items_transfer_part"),
        # ЛР7: історія переміщень запчастини шукає позиції за part_id.
        # transfer_id окремого індексу не потребує — його покриває унікальний індекс вище.
        Index("ix_transfer_items_part_id", "part_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("transfers.id", ondelete="CASCADE"))
    part_id: Mapped[int] = mapped_column(ForeignKey("parts.id", ondelete="RESTRICT"))
    quantity: Mapped[int]

    transfer: Mapped[Transfer] = relationship(back_populates="items")
    part: Mapped["Part"] = relationship()
