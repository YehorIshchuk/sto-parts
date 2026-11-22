"""Наповнення БД демонстраційною ієрархією складів.

Запуск: python -m scripts.seed
"""

import asyncio
from decimal import Decimal

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models import Part, ServiceStation, StockItem, Warehouse, WarehouseLevel

REGIONS = {
    "REG-WEST": ("Регіональний склад Захід", "Львів", ["Львів-1", "Луцьк-1"]),
    "REG-SOUTH": ("Регіональний склад Південь", "Одеса", ["Одеса-1", "Миколаїв-1"]),
    "REG-EAST": ("Регіональний склад Схід", "Харків", ["Харків-1", "Дніпро-1"]),
}

PARTS = [
    ("OF-1001", "Масляний фільтр", "Bosch", "Фільтри", "185.00"),
    ("BP-2040", "Гальмівні колодки передні", "Brembo", "Гальма", "1450.00"),
    ("SP-0301", "Свічка запалювання", "NGK", "Запалювання", "220.00"),
    ("TB-7710", "Ремінь ГРМ", "Gates", "Двигун", "980.00"),
]


async def seed() -> None:
    async with SessionLocal() as session:
        if await session.scalar(select(Warehouse).limit(1)):
            print("БД вже містить дані — пропускаю.")
            return

        central = Warehouse(code="CENTRAL", name="Центральний склад", level=WarehouseLevel.CENTRAL)
        session.add(central)

        parts = [
            Part(sku=s, name=n, brand=b, category=c, unit_price=Decimal(p))
            for s, n, b, c, p in PARTS
        ]
        session.add_all(parts)
        for part in parts:
            central.stock_items.append(StockItem(part=part, quantity=500, min_level=100))

        for code, (name, city, stations) in REGIONS.items():
            region = Warehouse(code=code, name=name, level=WarehouseLevel.REGIONAL, parent=central)
            for part in parts:
                region.stock_items.append(StockItem(part=part, quantity=80, min_level=20))
            for i, st_name in enumerate(stations, start=1):
                wh = Warehouse(
                    code=f"{code}-ST{i}",
                    name=f"Склад СТО {st_name}",
                    level=WarehouseLevel.STATION,
                    parent=region,
                )
                for part in parts:
                    wh.stock_items.append(StockItem(part=part, quantity=10, min_level=3))
                session.add(ServiceStation(name=f"СТО {st_name}", city=city, warehouse=wh))

        await session.commit()
        print("Демо-дані створено.")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
