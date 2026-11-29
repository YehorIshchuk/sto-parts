from datetime import datetime

from pydantic import BaseModel, Field


class TransferCreate(BaseModel):
    """Заявка механіка: привезти запчастину з іншого складу на склад своєї СТО."""

    sku: str = Field(examples=["P-000123"])
    quantity: int = Field(gt=0, le=1000)
    source_warehouse_id: int = Field(ge=1, description="Склад, з якого везти")
    comment: str | None = Field(default=None, max_length=500)


class TransferUpdate(BaseModel):
    """Автор може змінити кількість або коментар, поки заявка — чернетка."""

    quantity: int | None = Field(default=None, gt=0, le=1000)
    comment: str | None = Field(default=None, max_length=500)


class WarehouseRef(BaseModel):
    id: int
    code: str
    name: str


class TransferItemOut(BaseModel):
    sku: str
    part_name: str
    quantity: int


class UserRef(BaseModel):
    id: int
    username: str
    full_name: str


class TransferOut(BaseModel):
    id: int
    status: str
    created_at: datetime
    source: WarehouseRef
    destination: WarehouseRef
    items: list[TransferItemOut]
    created_by: UserRef | None
    comment: str | None
