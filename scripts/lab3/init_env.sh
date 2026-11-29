#!/usr/bin/env bash
# ЛР3. Створює .env.sandbox і .env.production з шаблонів, замінюючи __GENERATE__
# випадковими секретами. Наявні файли не перезаписуються (щоб не втратити паролі БД).
# Якщо є старий .env (ЛР5–ЛР8), облікові дані БД для sandbox беруться з нього: том sto-parts_pgdata
# уже ініціалізовано цим паролем, і PostgreSQL не змінює його при наступних запусках.
#
#   bash scripts/lab3/init_env.sh
set -eo pipefail
cd "$(dirname "$0")/../.."

for env in sandbox production; do
    target=".env.$env"
    if [ -f "$target" ]; then
        echo "$target вже існує — пропускаю"
        continue
    fi
    python3 - "$env" <<'PY'
import secrets, sys
import os
env = sys.argv[1]
legacy = {}
if env == "sandbox" and os.path.exists(".env"):
    for raw in open(".env", encoding="utf-8"):
        if raw.startswith(("POSTGRES_USER=", "POSTGRES_PASSWORD=", "POSTGRES_DB=")):
            key, value = raw.strip().split("=", 1)
            legacy[key] = value
    if legacy:
        print("  sandbox: облікові дані БД узято зі старого .env (існуючий том з даними)")
lines = []
for line in open(f".env.{env}.example", encoding="utf-8"):
    key = line.split("=", 1)[0]
    if key in legacy:
        line = f"{key}={legacy[key]}\n"
    elif "=__GENERATE__" in line:
        value = secrets.token_hex(32) if key == "JWT_SECRET" else secrets.token_urlsafe(18)
        line = f"{key}={value}\n"
        if key == "ADMIN_PASSWORD":
            print(f"  Пароль адміністратора {env}: {value}")
    lines.append(line)
with open(f".env.{env}", "w", encoding="utf-8") as f:
    f.writelines(lines)
PY
    chmod 600 "$target"
    echo "$target створено"
done
echo "Готово. Пароль адміністратора production також є у файлі .env.production (ADMIN_PASSWORD)."
