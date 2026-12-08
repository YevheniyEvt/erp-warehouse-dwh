"""Генератор синтетичних даних для схеми raw (PostgreSQL).

Таблиці (без PK і FK, як у сирому шарі):
  raw.products         500 рядків
  raw.warehouses         5 рядків
  raw.stock_movements  200 000 рядків за 12 місяців, з навмисними дефектами

Дефекти в stock_movements не перетинаються (кожен рядок має щонайбільше один):
  0,5 % повних дублів рядка   (копії чистих рядків)
  0,2 % порожніх warehouse_id (NULL)
  0,2 % неіснуючих product_id
  0,1 % від'ємних qty

Детермінований: фіксований seed і фіксоване вікно дат, тож однаковий seed
дає побайтово однакові дані. Повторний запуск очищує таблиці (TRUNCATE) і
заповнює заново в одній транзакції; залежні view dbt не зачіпаються.

Запуск:  .venv\\Scripts\\python scripts\\generate_raw.py [--seed 42]
Підключення: змінні POSTGRES_* з .env у корені проєкту.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv

# ---------------------------------------------------------------- параметри
DEFAULT_SEED = 42
N_PRODUCTS = 500
N_MOVEMENTS = 200_000  # підсумкова кількість рядків, разом із дублями

# Частки дефектів від N_MOVEMENTS
DUP_RATE = 0.005
NULL_WAREHOUSE_RATE = 0.002
BAD_PRODUCT_RATE = 0.002
NEGATIVE_QTY_RATE = 0.001

# Фіксоване вікно (не now()), щоб дані не залежали від дня запуску
PERIOD_START = datetime(2025, 12, 1, tzinfo=timezone.utc)
PERIOD_END = datetime(2026, 12, 1, tzinfo=timezone.utc)  # не включно

# Неіснуючі product_id беремо з діапазону, що не перетинається з 1..N_PRODUCTS
BAD_PRODUCT_ID_RANGE = (N_PRODUCTS + 1, N_PRODUCTS + 500)

WAREHOUSES = [
    # id, name, city, вага (частка руху)
    (1, "Центральний склад", "Київ", 0.35),
    (2, "Західний хаб", "Львів", 0.20),
    (3, "Південний хаб", "Одеса", 0.18),
    (4, "Дніпровський склад", "Дніпро", 0.15),
    (5, "Східний склад", "Харків", 0.12),
]

CATEGORIES = {
    # категорія: (типи товарів, діапазон собівартості, грн)
    "Електроінструмент": (["Дриль", "Шуруповерт", "Болгарка", "Перфоратор", "Лобзик"], (900, 9000)),
    "Ручний інструмент": (["Молоток", "Викрутка", "Ключ", "Плоскогубці", "Рулетка"], (60, 900)),
    "Кріплення": (["Саморіз", "Дюбель", "Анкер", "Болт", "Шуруп"], (5, 120)),
    "Електрика": (["Кабель", "Розетка", "Вимикач", "Автомат", "Подовжувач"], (40, 1500)),
    "Сантехніка": (["Змішувач", "Сифон", "Кран", "Шланг", "Фітинг"], (50, 3500)),
    "Фарби": (["Фарба", "Ґрунтовка", "Лак", "Емаль", "Шпаклівка"], (120, 2200)),
    "Будматеріали": (["Цемент", "Клей", "Гіпсокартон", "Штукатурка", "Профіль"], (80, 900)),
    "Садові товари": (["Лопата", "Секатор", "Граблі", "Шланг поливальний", "Тачка"], (150, 4000)),
}
ADJECTIVES = ["Pro", "Basic", "Max", "Lite", "Plus", "Expert", "Eco", "Strong"]

STOCK_COLUMNS = (
    "id", "product_id", "warehouse_id", "movement_type",
    "qty", "unit_cost", "moved_at", "loaded_at",
)

DDL = """
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.products (
    id          integer,
    sku         text,
    name        text,
    category    text,
    updated_at  timestamptz
);

CREATE TABLE IF NOT EXISTS raw.warehouses (
    id    integer,
    name  text,
    city  text
);

CREATE TABLE IF NOT EXISTS raw.stock_movements (
    id             bigint,
    product_id     integer,
    warehouse_id   integer,
    movement_type  text,
    qty            integer,
    unit_cost      numeric(12, 2),
    moved_at       timestamptz,
    loaded_at      timestamptz
);
"""

# Перевірка, що рахує дефекти з самої бази, а не з пам'яті генератора
CHECK_SQL = """
WITH grp AS (
    SELECT id, product_id, warehouse_id, movement_type, qty, unit_cost,
           moved_at, loaded_at, count(*) AS cnt
    FROM raw.stock_movements
    GROUP BY id, product_id, warehouse_id, movement_type, qty, unit_cost,
             moved_at, loaded_at
),
flags AS (
    SELECT g.cnt,
           (g.cnt > 1)::int                                   AS is_dup,
           (g.warehouse_id IS NULL)::int                      AS is_null_wh,
           (g.product_id IS NOT NULL AND p.id IS NULL)::int   AS is_bad_prod,
           (g.qty < 0)::int                                   AS is_neg_qty
    FROM grp g
    LEFT JOIN (SELECT DISTINCT id FROM raw.products) p ON p.id = g.product_id
)
SELECT
    (SELECT count(*) FROM raw.products)                        AS products,
    (SELECT count(*) FROM raw.warehouses)                      AS warehouses,
    sum(cnt)                                                   AS movements,
    sum(cnt - 1)                                               AS dup_extra_rows,
    sum(cnt * is_null_wh)                                      AS null_warehouse,
    sum(cnt * is_bad_prod)                                     AS bad_product,
    sum(cnt * is_neg_qty)                                      AS negative_qty,
    sum(cnt) FILTER (WHERE is_dup + is_null_wh + is_bad_prod + is_neg_qty > 1)
                                                               AS overlapping_rows,
    (SELECT count(*) - count(DISTINCT id) FROM raw.stock_movements) AS dup_ids,
    max(cnt)                                                   AS max_copies
FROM flags;
"""


# ---------------------------------------------------------------- генерація
def gen_products(rng: random.Random) -> list[tuple]:
    rows = []
    cat_names = list(CATEGORIES)
    span = int((PERIOD_END - PERIOD_START).total_seconds())
    for pid in range(1, N_PRODUCTS + 1):
        category = rng.choice(cat_names)
        kinds, _ = CATEGORIES[category]
        name = f"{rng.choice(kinds)} {rng.choice(ADJECTIVES)} {rng.randint(10, 999)}"
        # Частина довідника оновлювалась ще до початку періоду руху
        updated_at = PERIOD_START - timedelta(days=180) + timedelta(
            seconds=rng.randrange(span + 180 * 86400)
        )
        rows.append((pid, f"SKU-{pid:06d}", name, category, updated_at))
    return rows


def gen_movements(rng: random.Random, products: list[tuple]) -> tuple[list[list], dict]:
    n_dup = round(N_MOVEMENTS * DUP_RATE)
    n_null_wh = round(N_MOVEMENTS * NULL_WAREHOUSE_RATE)
    n_bad_prod = round(N_MOVEMENTS * BAD_PRODUCT_RATE)
    n_neg = round(N_MOVEMENTS * NEGATIVE_QTY_RATE)
    n_base = N_MOVEMENTS - n_dup  # унікальних рядків до дублювання

    # Базова собівартість товару — з діапазону його категорії
    base_cost = {}
    for pid, _sku, _name, category, _upd in products:
        lo, hi = CATEGORIES[category][1]
        base_cost[pid] = rng.uniform(lo, hi)

    # Нерівномірна популярність товарів і складів
    product_ids = [p[0] for p in products]
    popularity = [1 / (rank ** 0.8) for rank in range(1, N_PRODUCTS + 1)]
    rng.shuffle(popularity)
    wh_ids = [w[0] for w in WAREHOUSES]
    wh_weights = [w[3] for w in WAREHOUSES]

    days = (PERIOD_END - PERIOD_START).days
    moments = []
    for _ in range(n_base):
        day = PERIOD_START + timedelta(days=rng.randrange(days))
        moments.append(day + timedelta(seconds=rng.randrange(7 * 3600, 21 * 3600)))
    moments.sort()

    pids = rng.choices(product_ids, weights=popularity, k=n_base)
    whs = rng.choices(wh_ids, weights=wh_weights, k=n_base)

    rows: list[list] = []
    for i in range(n_base):
        pid = pids[i]
        if rng.random() < 0.45:
            mtype, qty = "in", rng.randint(10, 400)
            cost = base_cost[pid] * rng.uniform(0.92, 1.08)
        else:
            mtype, qty = "out", rng.randint(1, 120)
            cost = base_cost[pid] * rng.uniform(0.97, 1.03)
        moved_at = moments[i]
        # Пакетне завантаження: від 5 хвилин до 36 годин після події
        loaded_at = moved_at + timedelta(seconds=rng.randrange(300, 36 * 3600))
        rows.append([
            i + 1, pid, whs[i], mtype, qty,
            Decimal(f"{cost:.2f}"), moved_at, loaded_at,
        ])

    # Незалежні множини рядків для кожного дефекту => перетинів немає
    picked = rng.sample(range(n_base), n_dup + n_null_wh + n_bad_prod + n_neg)
    dup_src = picked[:n_dup]
    null_wh_idx = picked[n_dup:n_dup + n_null_wh]
    bad_prod_idx = picked[n_dup + n_null_wh:n_dup + n_null_wh + n_bad_prod]
    neg_idx = picked[n_dup + n_null_wh + n_bad_prod:]

    for i in null_wh_idx:
        rows[i][2] = None
    for i in bad_prod_idx:
        rows[i][1] = rng.randint(*BAD_PRODUCT_ID_RANGE)
    for i in neg_idx:
        rows[i][4] = -rows[i][4]

    # Дублікат — точна копія (той самий id і loaded_at, як при повторному
    # завантаженні пакета), вставлена в довільне місце після оригіналу
    inserts: dict[int, list[list]] = {}
    for i in dup_src:
        pos = rng.randrange(i, n_base)
        inserts.setdefault(pos, []).append(list(rows[i]))

    final: list[list] = []
    for i, row in enumerate(rows):
        final.append(row)
        final.extend(inserts.get(i, ()))

    assert len(final) == N_MOVEMENTS
    expected = {
        "movements": len(final),
        "dup_extra_rows": n_dup,
        "null_warehouse": n_null_wh,
        "bad_product": n_bad_prod,
        "negative_qty": n_neg,
        "overlapping_rows": 0,
    }
    return final, expected


# ---------------------------------------------------------------- завантаження
def copy_rows(cur: psycopg.Cursor, table: str, columns: tuple[str, ...], rows) -> None:
    sql = f"COPY {table} ({', '.join(columns)}) FROM STDIN"
    with cur.copy(sql) as copy:
        for row in rows:
            copy.write_row(row)


def connect() -> psycopg.Connection:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    missing = [v for v in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB") if not os.getenv(v)]
    if missing:
        sys.exit(f"Не задано змінні середовища: {', '.join(missing)} (див. .env.example)")
    host = os.getenv("POSTGRES_HOST", "127.0.0.1")
    # docker-compose публікує порт лише на 127.0.0.1; "localhost" на Windows
    # спершу пробує IPv6 ::1 і чекає таймаут (~2 хв на підключення)
    if host == "localhost":
        host = "127.0.0.1"
    return psycopg.connect(
        host=host,
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DB"],
    )


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"seed (за замовчуванням {DEFAULT_SEED})")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    products = gen_products(rng)
    warehouses = [w[:3] for w in WAREHOUSES]
    movements, expected = gen_movements(rng, products)

    with connect() as conn:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(DDL)
            cur.execute("TRUNCATE raw.products, raw.warehouses, raw.stock_movements")
            copy_rows(cur, "raw.products", ("id", "sku", "name", "category", "updated_at"), products)
            copy_rows(cur, "raw.warehouses", ("id", "name", "city"), warehouses)
            copy_rows(cur, "raw.stock_movements", STOCK_COLUMNS, movements)
        with conn.cursor() as cur:
            cur.execute("ANALYZE raw.products, raw.warehouses, raw.stock_movements")
            cur.execute(CHECK_SQL)
            actual = dict(zip([d.name for d in cur.description], cur.fetchone()))

    print(f"seed={args.seed}, період {PERIOD_START:%Y-%m-%d} .. {PERIOD_END - timedelta(days=1):%Y-%m-%d}")
    print(f"raw.products: {actual['products']}, raw.warehouses: {actual['warehouses']}, "
          f"raw.stock_movements: {actual['movements']}\n")

    labels = [
        ("dup_extra_rows", "Повні дублі рядка (зайві копії)"),
        ("null_warehouse", "Порожній warehouse_id"),
        ("bad_product", "Неіснуючий product_id"),
        ("negative_qty", "Від'ємний qty"),
        ("overlapping_rows", "Рядки з кількома дефектами"),
    ]
    total = actual["movements"]
    print(f"{'Дефект':<34}{'Очікувано':>10}{'У базі':>10}{'Частка':>9}")
    ok = actual["movements"] == expected["movements"]
    for key, label in labels:
        exp, got = expected[key], int(actual[key] or 0)
        ok &= exp == got
        print(f"{label:<34}{exp:>10}{got:>10}{got / total:>9.2%}")

    # Дублі мають бути саме двійками, а дубльовані id — лише від повних дублів
    ok &= actual["max_copies"] == 2 and actual["dup_ids"] == expected["dup_extra_rows"]
    print("\nПеревірка:", "OK" if ok else "РОЗБІЖНІСТЬ")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
