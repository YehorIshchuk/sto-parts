#!/usr/bin/env bash
# Демонстрація: pre-commit блокує коміт із синтаксичною помилкою або порушенням стилю.
# Запуск з кореня репозиторію: bash scripts/precommit_demo.sh
set -u

DEMO=app/services/demo_check.py

step() { printf '\n========== %s ==========\n' "$1"; }

cleanup() {
    git reset -q HEAD -- "$DEMO" 2>/dev/null || true
    rm -f "$DEMO"
}
trap cleanup EXIT

if [ -n "$(git status --porcelain)" ]; then
    echo "Робоче дерево не чисте — закомітьте або сховайте зміни (git stash) перед демо."
    exit 1
fi

pre-commit install >/dev/null

step "КРОК 1: синтаксична помилка"
cat > "$DEMO" <<'EOF'
def reserve(stock, qty)
    return stock - qty
EOF
cat -n "$DEMO"
git add "$DEMO"
if git commit -m "demo: syntax error"; then
    echo ">>> НЕОЧІКУВАНО: коміт пройшов"; exit 1
else
    echo ">>> РЕЗУЛЬТАТ: коміт ЗАБЛОКОВАНО (exit $?)"
fi

step "КРОК 2: синтаксис коректний, але порушено стиль"
cat > "$DEMO" <<'EOF'
import os
def reserve( stock,qty ):
    return stock-qty
EOF
cat -n "$DEMO"
git add "$DEMO"
if git commit -m "demo: style violations"; then
    echo ">>> НЕОЧІКУВАНО: коміт пройшов"; exit 1
else
    echo ">>> РЕЗУЛЬТАТ: коміт ЗАБЛОКОВАНО (exit $?)"
fi

step "КРОК 3: виправлений код"
cat > "$DEMO" <<'EOF'
def reserve(stock: int, qty: int) -> int:
    return stock - qty
EOF
cat -n "$DEMO"
git add "$DEMO"
if git commit -m "demo: clean code"; then
    echo ">>> РЕЗУЛЬТАТ: коміт ПРОЙШОВ"
    git log --oneline -1
    # Прибираємо демонстраційний коміт, щоб не засмічувати історію.
    git reset -q --soft HEAD~1
    echo ">>> (демо-коміт відкочено)"
else
    echo ">>> НЕОЧІКУВАНО: коміт заблоковано"; exit 1
fi
