"""Метрики Prometheus (ЛР8): HTTP, пул з'єднань до БД, кеш, ресурси процесу.

Кожна репліка віддає власні метрики на `GET /metrics`; Prometheus опитує репліки
напряму (не через Nginx), а мітку `instance` додає сам.
Стандартні колектори prometheus_client дають process_resident_memory_bytes,
process_cpu_seconds_total, process_open_fds, python_gc_* — основу для пошуку
витоків пам'яті та дескрипторів під час тривалого тестування.
"""

from prometheus_client import Counter, Gauge, Histogram, Info
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import REGISTRY, Collector

from app.core.config import settings

HTTP_REQUESTS = Counter(
    "http_requests_total", "Кількість HTTP-запитів", ["method", "route", "status"]
)
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "Час обробки HTTP-запиту реплікою",
    ["route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
HTTP_IN_PROGRESS = Gauge("http_requests_in_progress", "Запити, що обробляються зараз")
CACHE_REQUESTS = Counter("cache_requests_total", "Звернення до кешу Redis", ["key", "result"])
APP_INFO = Info("app", "Інформація про репліку")
APP_INFO.info({"instance_id": settings.instance_id, "version": settings.app_version})


class DbPoolCollector(Collector):
    """Стан пулу SQLAlchemy: накопичення «позичених» з'єднань = витік з'єднань."""

    def __init__(self, engine) -> None:
        self.engine = engine

    def collect(self):
        pool = self.engine.sync_engine.pool
        for name, doc, value in (
            ("db_pool_size", "Розмір постійного пулу", pool.size()),
            ("db_pool_checked_out", "З'єднання, видані запитам", pool.checkedout()),
            ("db_pool_checked_in", "Вільні з'єднання в пулі", pool.checkedin()),
            ("db_pool_overflow", "Тимчасові overflow-з'єднання", max(pool.overflow(), 0)),
        ):
            yield GaugeMetricFamily(name, doc, value=value)


_registered = False


def register_db_pool(engine) -> None:
    global _registered
    if not _registered:
        REGISTRY.register(DbPoolCollector(engine))
        _registered = True
