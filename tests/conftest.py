"""Спільні налаштування тестів (ЛР3).

Застосунок не має значень за замовчуванням для паролів і секретів, тому тестове середовище
задається тут — до імпорту коду застосунку. Справжні змінні оточення (наприклад, у CI)
мають пріоритет: setdefault їх не перезаписує.
"""

import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("POSTGRES_USER", "sto_test")
os.environ.setdefault("POSTGRES_PASSWORD", "test-only-password")
os.environ.setdefault("POSTGRES_DB", "sto_test")
os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret")
os.environ.setdefault("DEBUG", "false")
