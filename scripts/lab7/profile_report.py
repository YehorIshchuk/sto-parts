"""Де витрачається час у базовій версії звіту про дефіцит: SQL чи Python/ORM.

    python3 -m scripts.lab7.profile_report
"""

import asyncio
import time

from sqlalchemy import select, text

from app.db.session import SessionLocal, engine
from app.models import StockItem
from app.services.catalog_service import get_low_stock_report


async def main() -> None:
    async with SessionLocal() as session:
        await session.execute(text("SELECT 1"))  # прогрів з'єднання

        t0 = time.perf_counter()
        rows = (await session.execute(text("SELECT * FROM stock_items"))).all()
        t_raw = time.perf_counter() - t0

        t0 = time.perf_counter()
        objs = (await session.scalars(select(StockItem))).all()
        t_orm = time.perf_counter() - t0
        session.expunge_all()

        t0 = time.perf_counter()
        await get_low_stock_report(session)
        t_total = time.perf_counter() - t0

    print(f"Рядків stock_items: {len(rows)}")
    print(f"  SQL + передача рядків (без ORM):     {t_raw * 1000:7.1f} мс")
    print(f"  ті самі рядки як ORM-об'єкти:         {t_orm * 1000:7.1f} мс  ({len(objs)} об'єктів)")
    print(f"  повний звіт (базова версія):          {t_total * 1000:7.1f} мс")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
