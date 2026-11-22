"""Ідентифікація репліки застосунку.

Потрібна, щоб за відповіддю API бачити, який саме екземпляр за
балансувальником обробив запит.
"""

import os
import socket
import time
from itertools import count

from app.core.config import settings

STARTED_AT = time.time()
_request_counter = count(1)


def next_request_number() -> int:
    """Порядковий номер запиту в межах цього процесу."""
    return next(_request_counter)


def instance_info() -> dict:
    return {
        "instance_id": settings.instance_id,
        "hostname": socket.gethostname(),
        "pid": os.getpid(),
        "uptime_s": round(time.time() - STARTED_AT, 1),
    }
