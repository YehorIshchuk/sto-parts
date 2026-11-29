"""Реалістичний обсяг даних для навантажувального тестування.

Мережа: 1 центральний склад, 5 регіональних, 200 складів СТО (40 на регіон),
5 000 запчастин, ~80 тис. залишків і ~40 тис. переміщень (~120 тис. позицій).

Генерація детермінована (фіксований seed і базова дата), тож після кожного
перестворення БД ідентифікатори та відповіді API однакові — це потрібно для
порівняння «ДО/ПІСЛЯ» оптимізації.

    python -m scripts.seed_large            # перестворює дані
    python -m scripts.seed_large --if-empty # лише якщо БД порожня
"""

import argparse
import asyncio
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import asyncpg

from app.core.config import settings

SEED = 42
BASE_DATE = datetime(2026, 1, 1, tzinfo=UTC)

REGIONS = [
    ("REG-WEST", "Регіональний склад Захід", ["Львів", "Луцьк", "Рівне", "Тернопіль", "Ужгород"]),
    ("REG-SOUTH", "Регіональний склад Південь", ["Одеса", "Миколаїв", "Херсон", "Ізмаїл"]),
    ("REG-EAST", "Регіональний склад Схід", ["Харків", "Дніпро", "Запоріжжя", "Полтава"]),
    ("REG-CENTER", "Регіональний склад Центр", ["Київ", "Біла Церква", "Житомир", "Черкаси"]),
    ("REG-NORTH", "Регіональний склад Північ", ["Чернігів", "Суми", "Ніжин", "Конотоп"]),
]
STATIONS_PER_REGION = 40
N_PARTS = 5_000
REGIONAL_ASSORTMENT = 3_000  # позицій на регіональному складі
STATION_ASSORTMENT = 300  # позицій на складі СТО
N_TRANSFERS = 40_000
LOW_SHARE = 0.08  # частка позицій із залишком нижче min_level

CATEGORIES = {
    "Фільтри": ["Масляний фільтр", "Повітряний фільтр", "Салонний фільтр", "Паливний фільтр"],
    "Гальма": ["Гальмівні колодки", "Гальмівний диск", "Гальмівний шланг", "Супорт"],
    "Підвіска": ["Амортизатор", "Кульова опора", "Сайлентблок", "Стійка стабілізатора"],
    "Двигун": ["Ремінь ГРМ", "Помпа", "Прокладка ГБЦ", "Термостат"],
    "Запалювання": ["Свічка запалювання", "Котушка запалювання", "Дроти запалювання"],
    "Електрика": ["Акумулятор", "Генератор", "Стартер", "Лампа фари"],
    "Трансмісія": ["Комплект зчеплення", "ШРУС", "Пильовик ШРУС", "Підшипник маточини"],
    "Охолодження": ["Радіатор", "Патрубок", "Вентилятор радіатора"],
    "Рульове": ["Рульова тяга", "Наконечник тяги", "Рульова рейка"],
    "Вихлоп": ["Глушник", "Каталізатор", "Лямбда-зонд"],
}
BRANDS = ["Bosch", "Brembo", "NGK", "Gates", "Mann", "TRW", "Sachs", "Febi", "SKF", "Valeo"]
STATUSES = ["received"] * 70 + ["in_transit"] * 10 + ["approved"] * 8 + ["draft"] * 7
STATUSES += ["cancelled"] * 5


def _asyncpg_dsn() -> str:
    return settings.database_url.replace("postgresql+asyncpg://", "postgresql://")


def generate() -> dict[str, list[tuple]]:
    rnd = random.Random(SEED)
    now = BASE_DATE
    data: dict[str, list[tuple]] = {k: [] for k in ("warehouses", "stations", "parts", "stock")}
    data.update(transfers=[], transfer_items=[])

    # --- склади: id 1 = центральний, 2..6 = регіональні, 7..206 = СТО ---
    data["warehouses"].append((1, "CENTRAL", "Центральний склад", "central", None, True, now))
    station_wh: list[tuple[int, int]] = []  # (warehouse_id, region_id)
    wh_id, st_id = 1, 0
    region_ids = []
    for code, name, _ in REGIONS:
        wh_id += 1
        region_ids.append(wh_id)
        data["warehouses"].append((wh_id, code, name, "regional", 1, True, now))
    for r_idx, (code, _, cities) in enumerate(REGIONS):
        for i in range(1, STATIONS_PER_REGION + 1):
            wh_id += 1
            st_id += 1
            city = cities[(i - 1) % len(cities)]
            data["warehouses"].append(
                (
                    wh_id,
                    f"{code}-ST{i:02d}",
                    f"Склад СТО {city}-{i}",
                    "station",
                    region_ids[r_idx],
                    True,
                    now,
                )
            )
            data["stations"].append((st_id, f"СТО {city}-{i}", city, wh_id, now))
            station_wh.append((wh_id, region_ids[r_idx]))

    # --- запчастини ---
    for pid in range(1, N_PARTS + 1):
        category = rnd.choice(list(CATEGORIES))
        name = f"{rnd.choice(CATEGORIES[category])} {rnd.choice(BRANDS)} {rnd.randint(100, 999)}"
        price = Decimal(rnd.randint(80, 25_000)).quantize(Decimal("1.00"))
        data["parts"].append((pid, f"P-{pid:06d}", name, rnd.choice(BRANDS), category, price, now))

    # --- залишки ---
    def stock_row(warehouse_id: int, part_id: int, base_qty: int, base_min: int) -> tuple:
        min_level = rnd.randint(base_min // 2, base_min)
        if rnd.random() < LOW_SHARE:
            qty = rnd.randint(0, max(min_level - 1, 0))
        else:
            qty = rnd.randint(min_level, base_qty)
        reserved = rnd.randint(0, qty // 4) if qty else 0
        return (warehouse_id, part_id, qty, reserved, min_level, now)

    all_parts = list(range(1, N_PARTS + 1))
    for pid in all_parts:
        data["stock"].append(stock_row(1, pid, 600, 120))
    for rid in region_ids:
        for pid in sorted(rnd.sample(all_parts, REGIONAL_ASSORTMENT)):
            data["stock"].append(stock_row(rid, pid, 120, 30))
    for wid, _ in station_wh:
        for pid in sorted(rnd.sample(all_parts, STATION_ASSORTMENT)):
            data["stock"].append(stock_row(wid, pid, 15, 4))

    # --- переміщення (переважно батьківський склад -> дочірній) ---
    item_id = 0
    for tid in range(1, N_TRANSFERS + 1):
        if rnd.random() < 0.25:
            src, dst = 1, rnd.choice(region_ids)
        else:
            dst, src = rnd.choice(station_wh)
        created = BASE_DATE - timedelta(minutes=rnd.randint(0, 365 * 24 * 60))
        data["transfers"].append((tid, src, dst, rnd.choice(STATUSES), created, created))
        for pid in rnd.sample(all_parts, rnd.randint(1, 5)):
            item_id += 1
            data["transfer_items"].append((item_id, tid, pid, rnd.randint(1, 20)))
    return data


TABLES = {
    "warehouses": ("id", "code", "name", "level", "parent_id", "is_active", "created_at"),
    "service_stations": ("id", "name", "city", "warehouse_id", "created_at"),
    "parts": ("id", "sku", "name", "brand", "category", "unit_price", "created_at"),
    "stock_items": ("warehouse_id", "part_id", "quantity", "reserved", "min_level", "created_at"),
    "transfers": ("id", "source_id", "destination_id", "status", "created_at", "updated_at"),
    "transfer_items": ("id", "transfer_id", "part_id", "quantity"),
}
KEYS = {
    "warehouses": "warehouses",
    "service_stations": "stations",
    "parts": "parts",
    "stock_items": "stock",
    "transfers": "transfers",
    "transfer_items": "transfer_items",
}


# Лише структура мережі (склади і СТО) — довідник, без тестових запчастин, залишків і заявок.
STRUCTURE_TABLES = ("warehouses", "service_stations")


async def seed(if_empty: bool, structure_only: bool = False) -> None:
    conn = await asyncpg.connect(_asyncpg_dsn())
    try:
        if if_empty and await conn.fetchval("SELECT count(*) FROM warehouses") > 0:
            print("БД вже містить дані — пропускаю.")
            return
        data = generate()
        tables = {t: c for t, c in TABLES.items() if not structure_only or t in STRUCTURE_TABLES}
        async with conn.transaction():
            await conn.execute(
                "TRUNCATE transfer_items, transfers, stock_items, service_stations, parts,"
                " warehouses RESTART IDENTITY CASCADE"
            )
            for table, columns in tables.items():
                await conn.copy_records_to_table(table, records=data[KEYS[table]], columns=columns)
            # Синхронізуємо послідовності з явно вставленими id.
            for table in ("warehouses", "service_stations", "parts", "transfers", "transfer_items"):
                if table in tables:
                    await conn.execute(
                        f"SELECT setval(pg_get_serial_sequence('{table}', 'id'),"
                        f" (SELECT max(id) FROM {table}))"
                    )
        await conn.execute("ANALYZE")
        counts = {t: len(data[KEYS[t]]) for t in tables}
        print("Згенеровано:", ", ".join(f"{t}={n}" for t, n in counts.items()))
    finally:
        await conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--if-empty", action="store_true")
    parser.add_argument("--structure-only", action="store_true", help="лише склади і СТО")
    args = parser.parse_args()
    asyncio.run(seed(args.if_empty, args.structure_only))
