"""ЛР4. Сценарій навантажувального тестування Locust для мережі СТО.

Два типи віртуальних користувачів імітують реальну роботу системи:

* MechanicUser (75% користувачів) — механік СТО: перевіряє залишки свого
  складу, шукає, на якому найближчому складі є потрібна запчастина, і дивиться
  історію її переміщень;
* LogisticianUser (25%) — логіст мережі: дашборд з деревом складів, звіт про
  дефіцит, залишки регіональних і центрального складів з фільтрами.

Між діями користувач «думає» 0,5–1,5 с (wait_time), тому один VUser дає
приблизно 1 запит за секунду.

Профіль навантаження — сходинки (StepLoad, нижче): кількість VUsers
зростає ступенями, на кожному ступені тримається STEP_TIME секунд. Параметри
задаються змінними оточення, тож один файл використовується і для
контрольного (smoke), і для основного запуску:

    STEPS="50"            STEP_TIME=60  locust -f locustfile.py --headless ...  # smoke
    STEPS="100,250,500,750,1000,1250" STEP_TIME=60 locust ...                   # основний

Без STEPS профіль не створюється — користувачів задають у веб-інтерфейсі
(http://localhost:8089) або параметрами -u/-r.
"""

import atexit
import os
import random
import time

from locust import FastHttpUser, LoadTestShape, between, events, tag, task

N_PARTS = 5000  # P-000001 … P-005000
N_STATIONS = 200  # СТО 1 … 200
STATION_WAREHOUSES = (7, 206)  # склади при СТО
UPPER_WAREHOUSES = (1, 6)  # центральний (1) і регіональні (2–6)
CATEGORIES = (
    "Фільтри",
    "Гальма",
    "Двигун",
    "Підвіска",
    "Електрика",
    "Охолодження",
    "Трансмісія",
)


# ---------- журнал запитів (для точних перцентилів на кожному ступені) ----------
# REQUEST_LOG=/шлях/requests.csv — кожен запит: час, ендпоінт, затримка, статус, VUsers.
_LOG_PATH = os.getenv("REQUEST_LOG")
_log = open(_LOG_PATH, "w", buffering=1 << 20) if _LOG_PATH else None  # noqa: SIM115
if _log:
    _log.write("ts,name,ms,ok,status,users\n")
    atexit.register(_log.close)
_runner = None


@events.init.add_listener
def _on_init(environment, **_):
    global _runner
    _runner = environment.runner


@events.request.add_listener
def _on_request(name, response_time, response, exception, **_):
    if _log:
        users = _runner.user_count if _runner else 0
        status = getattr(response, "status_code", 0) or 0
        ok = 0 if exception else 1
        _log.write(f"{time.time():.3f},{name},{response_time:.2f},{ok},{status},{users}\n")


def random_sku() -> str:
    return f"P-{random.randint(1, N_PARTS):06d}"


class MechanicUser(FastHttpUser):
    """Механік: працює зі «своєю» СТО і шукає запчастини для ремонту."""

    weight = 3
    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        # Кожен віртуальний механік закріплений за однією СТО (як у реальності).
        self.station_id = random.randint(1, N_STATIONS)
        self.warehouse_id = random.randint(*STATION_WAREHOUSES)
        self.last_sku = random_sku()

    @tag("availability")
    @task(8)
    def find_part(self) -> None:
        """Найчастіша дія: де є запчастина, від найближчого складу."""
        self.last_sku = random_sku()
        self.client.get(
            f"/api/v1/parts/{self.last_sku}/availability?station_id={self.station_id}&limit=20",
            name="/parts/[sku]/availability",
        )

    @tag("movements")
    @task(4)
    def part_history(self) -> None:
        """Після пошуку механік відкриває історію переміщень тієї ж деталі."""
        self.client.get(
            f"/api/v1/parts/{self.last_sku}/movements?limit=20",
            name="/parts/[sku]/movements",
        )

    @tag("stock")
    @task(3)
    def my_stock(self) -> None:
        """Залишки складу своєї СТО: іноді лише дефіцитні позиції або категорія."""
        params = {"page": random.randint(1, 3), "size": 50}
        r = random.random()
        if r < 0.2:
            params["low_only"] = "true"
        elif r < 0.4:
            params["category"] = random.choice(CATEGORIES)
        self.client.get(
            f"/api/v1/warehouses/{self.warehouse_id}/stock",
            params=params,
            name="/warehouses/[id]/stock",
        )


class LogisticianUser(FastHttpUser):
    """Логіст: аналітика по всій мережі складів."""

    weight = 1
    wait_time = between(0.5, 1.5)

    def on_start(self) -> None:
        # Вхід у систему = відкриття дашборда з деревом складів.
        self.tree()

    @tag("tree")
    @task(3)
    def tree(self) -> None:
        self.client.get("/api/v1/warehouses/tree", name="/warehouses/tree")

    @tag("report")
    @task(2)
    def low_stock_report(self) -> None:
        self.client.get("/api/v1/reports/low-stock", name="/reports/low-stock")

    @tag("stock")
    @task(4)
    def upper_stock(self) -> None:
        """Залишки центрального/регіональних складів (5000 позицій, пагінація)."""
        params = {"page": random.randint(1, 100), "size": 50}
        if random.random() < 0.5:
            params["low_only"] = "true"
        self.client.get(
            f"/api/v1/warehouses/{random.randint(*UPPER_WAREHOUSES)}/stock",
            params=params,
            name="/warehouses/[id]/stock",
        )

    @tag("availability")
    @task(1)
    def check_part(self) -> None:
        self.client.get(
            f"/api/v1/parts/{random_sku()}/availability?station_id={random.randint(1, N_STATIONS)}",
            name="/parts/[sku]/availability",
        )


_STEPS = [int(s) for s in os.getenv("STEPS", "").split(",") if s.strip()]

if _STEPS:  # клас профілю існує лише якщо задано STEPS (інакше Locust ігнорує -u/-r)

    class StepLoad(LoadTestShape):
        """Сходинковий профіль: STEPS — кількість VUsers на кожному ступені.

        Розгін між ступенями — SPAWN_RATE користувачів за секунду (Ramp-Up).
        Після останнього ступеня тест завершується.
        """

        steps = _STEPS
        step_time = int(os.getenv("STEP_TIME", "60"))
        spawn_rate = float(os.getenv("SPAWN_RATE", "50"))

        def tick(self):
            idx = int(self.get_run_time() // self.step_time)
            if idx >= len(self.steps):
                return None
            return self.steps[idx], self.spawn_rate
