# 3. Контроль якості коду

## Інструменти

| Інструмент | Призначення | Конфігурація |
|---|---|---|
| **Ruff** | Лінтер: pycodestyle, pyflakes, isort, bugbear, pyupgrade, pep8-naming | `pyproject.toml` → `[tool.ruff]` |
| **Black** | Детерміноване форматування коду | `pyproject.toml` → `[tool.black]` |
| **pre-commit** | Запуск перевірок автоматично перед кожним `git commit` | `.pre-commit-config.yaml` |

Довжина рядка — 100 символів для обох інструментів, щоб вони не конфліктували.

## Хуки pre-commit

- `check-ast` — блокує коміт із синтаксичною помилкою Python;
- `ruff` — порушення стилю, невикористані імпорти, невизначені імена тощо;
- `black` — неправильне форматування;
- службові: `trailing-whitespace`, `end-of-file-fixer`, `check-yaml`, `check-toml`, `check-merge-conflict`, `detect-private-key`, `check-added-large-files`.

## Встановлення

```bash
pip install -r requirements-dev.txt
pre-commit install          # реєструє хук у .git/hooks/pre-commit
pre-commit run --all-files  # ручна перевірка всього проєкту
```

## Демонстрація

Повний лог демонстрації — [`precommit-demo.log`](precommit-demo.log). Сценарій:

1. Додаємо файл із синтаксичною помилкою → `git commit` **відхилено** хуком `check-ast` (і `ruff`).
2. Додаємо файл без синтаксичних помилок, але з порушеннями стилю (невикористаний імпорт, погане форматування) → коміт **відхилено** хуками `ruff` та `black`.
3. Виправляємо код → коміт **проходить**.

Відтворити самостійно: `bash scripts/precommit_demo.sh`.
