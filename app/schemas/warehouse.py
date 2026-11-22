from pydantic import BaseModel, Field

from app.models.warehouse import WarehouseLevel


class WarehouseNode(BaseModel):
    id: int
    code: str
    name: str
    level: WarehouseLevel
    total_quantity: int = Field(description="Сумарний залишок на самому складі")
    low_stock_positions: int = Field(description="Позицій із залишком нижче min_level")
    children: list["WarehouseNode"] = []
