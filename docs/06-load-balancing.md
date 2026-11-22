# Лабораторна робота №6. Балансування навантаження за допомогою Nginx

![Топологія](diagrams/05-load-balancing.png)

## 1. Розгортання кількох реплік

**Docker Compose** (`docker-compose.yml`): три сервіси `api-1`, `api-2`, `api-3` з одного образу.
Спільні налаштування винесено в YAML-якір `x-api`, тож репліки відрізняються лише `INSTANCE_ID`
і `hostname`. Кожна репліка має Docker healthcheck, а Nginx стартує лише тоді, коли всі три
стали `healthy`.

> Замість `deploy.replicas: 3` використано три іменовані сервіси. Так кожна репліка має
> стабільне DNS-ім'я, яке вказується в `upstream`, і ставити на «збій» можна конкретний
> контейнер (`docker compose stop api-2`).

**Ідентифікація сервера у відповіді API:**

| Механізм | Де |
|---|---|
| Заголовок `X-Instance-Id` у **кожній** відповіді | middleware в `app/main.py` |
| `GET /api/v1/whoami` → `instance_id`, `hostname`, `pid`, `uptime_s`, `requests_served` | `app/api/routes/instance.py` |
| Поле `instance_id` у `GET /api/v1/health` | `app/api/routes/health.py` |
| Заголовок `X-Upstream-Addr` (адреса репліки з боку Nginx) | `config/nginx/nginx.conf` |

`INSTANCE_ID` береться зі змінної середовища. Якщо вона не задана, використовується hostname
(у Docker це ID контейнера).

## 2. Nginx як Load Balancer

- `config/nginx/nginx.conf` — блок `server` слухає порт **80** і передає трафік через
  `proxy_pass http://sto_api`. Також тут налаштовано keep-alive до бекендів, заголовки
  `X-Forwarded-*`, таймаути, повтор запиту на іншій репліці та access-лог із полями
  `upstream=` і `instance=`.
- `config/nginx/upstreams/*.conf` — блок `upstream sto_api` з усіма трьома репліками,
  окремий файл на кожен алгоритм. Потрібний файл підключається змінною `LB_ALGO`:

```bash
LB_ALGO=least_conn docker compose up -d --force-recreate nginx
```

```nginx
upstream sto_api {
    zone sto_api 64k;
    server api-1:8000 max_fails=2 fail_timeout=10s;
    server api-2:8000 max_fails=2 fail_timeout=10s;
    server api-3:8000 max_fails=2 fail_timeout=10s;
    keepalive 32;
}
```

### Знахідка: без `zone` Round Robin «збивається»

У першій версії конфігурації `api-1` відповідала двічі поспіль: `1, 1, 2, 3`. Причина в тому,
що `worker_processes auto` запускає кілька воркерів, і кожен з них веде **власний** лічильник
Round Robin. Послідовні запити потрапляють на різні воркери, тому порядок перемішується.
Директива `zone` переносить стан upstream (лічильник RR, кількість з'єднань, позначки збоїв)
у спільну пам'ять. Після цього чергування стало суворим `1 → 2 → 3`, а позначки збоїв стали
спільними для всіх воркерів.

## 3. Round Robin — 18 послідовних запитів

`bash scripts/lab6/demo_round_robin.sh` → повний лог: [`lab6/01-round-robin.log`](lab6/01-round-robin.log)

```
  1  HTTP 200  api-1   upstream=127.0.0.1:8001
  2  HTTP 200  api-2   upstream=127.0.0.1:8002
  3  HTTP 200  api-3   upstream=127.0.0.1:8003
  4  HTTP 200  api-1   upstream=127.0.0.1:8001
  5  HTTP 200  api-2   upstream=127.0.0.1:8002
  6  HTTP 200  api-3   upstream=127.0.0.1:8003
  ...
 18  HTTP 200  api-3   upstream=127.0.0.1:8003

Розподіл:  api-1 → 6   api-2 → 6   api-3 → 6
```

## 4. Відмовостійкість (health checks)

Open-source Nginx має **пасивні** health checks: стан репліки оцінюється за результатами
реальних запитів (активні перевірки `health_check` доступні лише в Nginx Plus).

| Директива | Значення | Ефект |
|---|---|---|
| `max_fails=2 fail_timeout=10s` | `upstream` | 2 невдалі спроби за 10 с → репліка виключається з ротації на 10 с |
| `proxy_next_upstream error timeout http_502 http_503 http_504` | `location` | невдалий запит прозоро повторюється на наступній репліці |
| `proxy_connect_timeout 1s` | `location` | репліку, що «зависла», визнають недоступною за 1 с, а не за 60 с |
| `zone sto_api 64k` | `upstream` | позначка «недоступна» спільна для всіх воркерів |

`bash scripts/lab6/demo_failover.sh` → [`lab6/02-failover.log`](lab6/02-failover.log)

```
=== Етап 3. 12 запитів, поки api-2 недоступна ===
  1  HTTP 200  api-1   upstream=127.0.0.1:8001
  2  HTTP 200  api-3   upstream=127.0.0.1:8002, 127.0.0.1:8003   <- спроба api-2, повтор на api-3
  3  HTTP 200  api-3   upstream=127.0.0.1:8003
  4  HTTP 200  api-1   upstream=127.0.0.1:8001
  5  HTTP 200  api-3   upstream=127.0.0.1:8002, 127.0.0.1:8003   <- 2-га невдача -> api-2 виключено
  6  HTTP 200  api-1   upstream=127.0.0.1:8001
  7  HTTP 200  api-3   upstream=127.0.0.1:8003                   <- далі api-2 навіть не пробується
  ...
Розподіл: api-1 → 6   api-3 → 6
Невдалих відповідей клієнту: 0

[error] connect() failed (111: Connection refused) ... upstream: "http://127.0.0.1:8002/..."
[error] connect() failed (111: Connection refused) ... upstream: "http://127.0.0.1:8002/..."
[warn]  upstream server temporarily disabled ... upstream: "http://127.0.0.1:8002/..."
```

Після перезапуску `api-2` і закінчення `fail_timeout` Nginx знову надсилає їй пробний запит
і повертає в ротацію: етап 5 логу показує розподіл `3 / 3 / 3`.

## 5. Альтернативні алгоритми (додаткове завдання 1)

`bash scripts/lab6/demo_algorithms.sh` → [`lab6/03-algorithms.log`](lab6/03-algorithms.log)

| Алгоритм | Експеримент | Результат |
|---|---|---|
| **Weighted RR** (`weight=3:1:1`) | 20 послідовних запитів | api-1 → **12**, api-2 → 4, api-3 → 4 (точно 3:1:1) |
| **IP Hash** | 10 запитів з однієї IP | усі 10 → **api-3** («липка» сесія) |
| **Least Connections** | див. нижче | повільна репліка отримала лише 2.3% запитів |

### Least Connections vs Round Robin при неоднорідних репліках

Щоб змоделювати слабший сервер, `api-1` запущено з `SIMULATED_LATENCY_MS=150`. Навантаження:
`ab -c 30 -n 900`.

| | Round Robin | Least Connections |
|---|---|---|
| Частка запитів на повільну api-1 | 33.3% | **2.3%** |
| RPS | 514 | **1 909** (×3.7) |
| Середній час запиту | 58.3 мс | **15.7 мс** |
| Помилки | 0 | 0 |

Round Robin не враховує стан репліки, тому кожен третій запит чекає на повільну `api-1`.
Least Connections бачить, що в `api-1` накопичуються незавершені з'єднання, і спрямовує
трафік на швидші репліки. Для нашої системи це актуально: легкий пошук запчастини і важкий
звіт по всій мережі складів відрізняються за тривалістю в рази.

## 6. Порівняльне навантажувальне тестування (додаткове завдання 2)

`bash scripts/lab6/loadtest.sh 20 50` (wrk: 2 потоки, 50 з'єднань, 20 с після 3 с прогріву).
Сирі звіти: [`lab6/loadtest/`](lab6/loadtest/), CSV: [`results.csv`](lab6/loadtest/results.csv).

Три сценарії:
- **direct** — клієнт звертається до однієї репліки напряму;
- **nginx-1** — Nginx і одна репліка (ізолює накладні витрати проксі);
- **nginx-3** — Nginx і три репліки, Round Robin.

![Порівняння](lab6/loadtest/comparison.png)

| Ендпоінт | Сценарій | RPS | avg, мс | p50, мс | p90, мс | p99, мс | Помилки |
|---|---|---:|---:|---:|---:|---:|---:|
| `/warehouses/tree` | direct | 670 | 74.5 | 75.8 | 93.8 | 150.5 | 0 |
| | nginx-1 | 618 | 80.7 | 80.9 | 107.0 | 151.2 | 0 |
| | **nginx-3** | **705** | **74.3** | **69.3** | 145.3 | 215.1 | 0 |
| `/health` | direct | 2 242 | 23.3 | 20.7 | 27.6 | 77.1 | 0 |
| | nginx-1 | 2 273 | 22.8 | 20.5 | 25.9 | 75.2 | 0 |
| | **nginx-3** | **2 962** | **18.4** | **16.5** | 35.4 | 75.6 | 0 |

### Аналіз

**1. Обмеження стенду.** Усі компоненти (wrk, Nginx, 3 репліки, PostgreSQL) працюють на
одному хості з **2 vCPU**. Розподіл CPU під навантаженням
([`lab6/05-cpu-analysis.log`](lab6/05-cpu-analysis.log), `scripts/lab6/cpu_share.py`):

| Сценарій | uvicorn | PostgreSQL | Nginx | Разом |
|---|---:|---:|---:|---:|
| direct, `/tree` | 0.95 | 0.23 | — | **1.20 з 2** |
| nginx-3, `/tree` | 1.47 | 0.39 | 0.08 | **1.95 з 2** |
| direct, `/health` | 1.00 | — | — | **1.05 з 2** |
| nginx-3, `/health` | 1.67 | — | 0.22 | **1.95 з 2** |

Одна репліка uvicorn — це один процес Python. Через GIL вона використовує рівно ~1 ядро,
і друге ядро простоює. Три репліки за Nginx завантажують обидва ядра повністю, тож стеля тут
уже апаратна. Звідси виграш +32% на `/health` і лише +5% на `/tree`: у другому випадку
частину CPU забирає ще й PostgreSQL. На реальному кластері, де кожна репліка має власні ядра,
приріст пропускної здатності буде майже лінійним.

**2. Накладні витрати Nginx** — у межах похибки вимірювань (nginx-1 проти direct: −8% / +1%).

**3. Хвіст затримки p99** для `/tree` з трьома репліками зріс (151 → 215 мс). Причина в
конкуренції за 2 ядра між чотирма активними процесами: окремі запити довше чекають на
планувальник ОС. Медіана при цьому покращилась (75.8 → 69.3 мс).

### Знахідка: пул з'єднань після масштабування

Перший прогін з налаштуваннями пулу з лабораторної №1 (`pool_size=10, max_overflow=20`)
показав, що три репліки працюють **гірше** за одну: 479 RPS проти 605, p99 452 мс.
Діагностика через `pg_stat_database.sessions`:

| Налаштування пулу | Нових сесій PostgreSQL за 10 с (direct → nginx-3) | RPS nginx-3 на `/tree` |
|---|---|---:|
| `pool_size=10, max_overflow=20` | 35 → **391** | 479 |
| `pool_size=20, max_overflow=10` | 11 → **215** | 585 |
| `pool_size=30, max_overflow=0` | 1 → **1** | **705** |

На кожну репліку приходить ~17–25 одночасних запитів, і кожен тримає з'єднання до кінця
обробки. Це більше за `pool_size`, тому SQLAlchemy відкривала тимчасові overflow-з'єднання і
закривала їх одразу після повернення в пул. Кожне таке з'єднання коштує PostgreSQL `fork`
нового процесу та SCRAM-автентифікацію. Виправлення: постійний пул на 30 з'єднань без
overflow (`app/core/config.py`, `.env.example`). Обмеження, яке треба перевіряти при кожному
масштабуванні: **репліки × (pool_size + max_overflow) < max_connections**.
Для трьох реплік це 3 × 30 = 90 з'єднань; у `docker-compose.yml` для PostgreSQL задано
`max_connections=200`.

## 7. Висновки

1. Горизонтальне масштабування реалізовано: три ідентичні stateless-репліки за Nginx.
   Кожна відповідь містить `X-Instance-Id`, тож розподіл видно напряму.
2. Round Robin розподіляє запити суворо по черзі (6/6/6 з 18). Для коректної роботи з
   кількома воркерами Nginx потрібна директива `zone`.
3. Пасивні health checks (`max_fails`, `fail_timeout`, `proxy_next_upstream`) виключають
   недоступну репліку після двох невдалих спроб. Клієнти **не отримали жодної помилки**, а
   після відновлення репліка автоматично повернулась у ротацію.
4. Для реплік різної потужності `least_conn` дає ×3.7 RPS порівняно з Round Robin.
   `weight` дозволяє явно задати пропорції, а `ip_hash` — «липкі» сесії.
5. На стенді з 2 vCPU три репліки дали +32% RPS на легкому ендпоінті та +5% на запиті до БД.
   Межа приросту визначається кількістю ядер, а не балансувальником. Масштабування бекенду
   вимагає перегляду пулу з'єднань до БД: без цього більше реплік працювали повільніше за одну.

## Відтворення

**Docker:**
```bash
docker compose up --build -d                 # db + міграції + seed + 3 репліки + nginx
bash scripts/lab6/demo_round_robin.sh
bash scripts/lab6/demo_failover.sh
bash scripts/lab6/demo_algorithms.sh         # потрібен ab (apache2-utils)
bash scripts/lab6/loadtest.sh 20 50          # потрібен wrk
```

**Без Docker** (PostgreSQL, Nginx, ab і wrk встановлені локально — так знімались результати вище):
```bash
bash scripts/lab6/local_stack.sh up          # 3 x uvicorn :8001-8003 + nginx :80
MODE=local bash scripts/lab6/demo_round_robin.sh
# ... аналогічно інші скрипти з MODE=local
bash scripts/lab6/local_stack.sh down
```
