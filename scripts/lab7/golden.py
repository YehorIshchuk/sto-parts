"""Перевірка, що оптимізації не змінили відповіді API («золоті» відповіді).

На великому детермінованому наборі даних (scripts/seed_large.py) виконує фіксований
набір запитів і зберігає SHA-256 канонічного JSON кожної відповіді.

    python3 scripts/lab7/golden.py record  [BASE_URL]   # у базовій версії
    python3 scripts/lab7/golden.py compare [BASE_URL]   # після кожної оптимізації
"""

import hashlib
import json
import random
import sys
import urllib.request
from pathlib import Path

GOLDEN = Path(__file__).resolve().parents[2] / "docs/lab7/golden.json"
N_PARTS, N_STATIONS, N_WAREHOUSES = 5000, 200, 206
CATEGORIES = ["Фільтри", "Гальма", "Підвіска", "Двигун", "Електрика"]


def build_requests() -> list[str]:
    rnd = random.Random(7)
    sku = lambda: f"P-{rnd.randint(1, N_PARTS):06d}"  # noqa: E731
    paths = []
    for _ in range(120):
        paths.append(
            f"/api/v1/parts/{sku()}/availability?station_id={rnd.randint(1, N_STATIONS)}"
            f"&limit={rnd.choice([5, 20, 50])}"
        )
    for _ in range(100):
        query = f"page={rnd.randint(1, 3)}&size={rnd.choice([20, 50])}"
        if rnd.random() < 0.3:
            query += "&low_only=true"
        if rnd.random() < 0.3:
            query += "&category=" + urllib.request.quote(rnd.choice(CATEGORIES))
        paths.append(f"/api/v1/warehouses/{rnd.randint(1, N_WAREHOUSES)}/stock?{query}")
    for wid in range(1, 7):  # великі склади — окремо, усі
        paths.append(f"/api/v1/warehouses/{wid}/stock?page=2&size=100")
    for _ in range(70):
        paths.append(f"/api/v1/parts/{sku()}/movements?limit={rnd.choice([10, 20, 50])}")
    paths += ["/api/v1/reports/low-stock", "/api/v1/warehouses/tree"]
    paths += ["/api/v1/parts/P-999999/availability?station_id=1", "/api/v1/warehouses/9999/stock"]
    return paths


def fetch(base: str, path: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(base + path, timeout=60) as resp:
            body = json.loads(resp.read())
            status = resp.status
    except urllib.error.HTTPError as err:
        body, status = json.loads(err.read()), err.code
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return status, hashlib.sha256(canonical.encode()).hexdigest()


def main() -> None:
    mode = sys.argv[1]
    base = sys.argv[2] if len(sys.argv) > 2 else "http://localhost"
    paths = build_requests()
    current = {p: fetch(base, p) for p in paths}

    if mode == "record":
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(json.dumps(current, indent=0, ensure_ascii=False) + "\n")
        print(f"Записано {len(current)} еталонних відповідей -> {GOLDEN}")
        return

    expected = {p: tuple(v) for p, v in json.loads(GOLDEN.read_text()).items()}
    mismatches = [p for p in paths if current[p] != expected.get(p)]
    print(f"Перевірено запитів: {len(paths)}, розбіжностей: {len(mismatches)}")
    for p in mismatches[:10]:
        print("  ✗", p, "очікувалось", expected.get(p, ("?",))[0], "отримано", current[p][0])
    sys.exit(1 if mismatches else 0)


if __name__ == "__main__":
    main()
