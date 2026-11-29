"""Реєстр усіх моделей — імпортується Alembic для autogenerate."""

from app.db.base import Base
from app.models.part import Part
from app.models.station import ServiceStation
from app.models.stock import StockItem, Transfer, TransferItem, TransferStatus
from app.models.user import User
from app.models.warehouse import Warehouse, WarehouseLevel

__all__ = [
    "Base",
    "Part",
    "ServiceStation",
    "StockItem",
    "Transfer",
    "TransferItem",
    "TransferStatus",
    "User",
    "Warehouse",
    "WarehouseLevel",
]
