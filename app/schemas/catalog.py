"""Схеми відповідей для ендпоінтів наявності, залишків, переміщень і звітів."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.stock import TransferStatus
from app.models.warehouse import WarehouseLevel


# ---------- Наявність запчастини по мережі ----------
class AvailabilityLocation(BaseModel):
    warehouse_id: int
    code: str
    name: str
    level: WarehouseLevel
    distance: int = Field(
        description="0 — власний склад СТО, 1 — свій регіональний, 2 — сусідні СТО регіону, "
        "3 — центральний, 4 — інші регіональні, 5 — СТО інших регіонів"
    )
    available: int = Field(description="quantity - reserved")


class PartAvailability(BaseModel):
    sku: str
    part_name: str
    station_id: int
    total_available: int
    locations: list[AvailabilityLocation]


# ---------- Залишки складу ----------
class StockRow(BaseModel):
    sku: str
    name: str
    brand: str | None
    category: str | None
    quantity: int
    reserved: int
    available: int
    min_level: int
    is_low: bool


class StockPage(BaseModel):
    warehouse_id: int
    total: int
    page: int
    size: int
    items: list[StockRow]


# ---------- Історія переміщень запчастини ----------
class PartMovement(BaseModel):
    transfer_id: int
    created_at: datetime
    status: TransferStatus
    source_code: str
    destination_code: str
    quantity: int


# ---------- Звіт про дефіцит ----------
class RegionDeficit(BaseModel):
    region_code: str
    region_name: str
    warehouses: int
    low_positions: int
    deficit_units: int


class PartDeficit(BaseModel):
    sku: str
    name: str
    low_locations: int
    deficit_units: int


class LowStockReport(BaseModel):
    total_positions: int
    low_positions: int
    by_region: list[RegionDeficit]
    top_parts: list[PartDeficit]
