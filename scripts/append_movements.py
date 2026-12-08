"""Догрузка нової партії рухів у raw.stock_movements (для кроку 7, incremental).

Імітує нове пакетне завантаження з ERP:
  1000 рядків з id 200001..201000, усі з однаковим loaded_at = BATCH_LOADED_AT
  (пізніше за будь-який loaded_at першого завантаження).
  700 "свіжих": moved_at = 30.11.2026 (останній день даних).
  300 "запізнілих": moved_at = 23.11.2026, тобто на тиждень раніше.
  Серед них дефекти: 10 з порожнім warehouse_id, 10 з від'ємним qty
  => у факт має потрапити 980 рядків, 20 підуть у rejected_movements.

Дати moved_at лежать усередині наявного періоду (01.12.2025-30.11.2026),
тому dim_date не змінюється.

Повторний запуск не дублює партію: спершу видаляє рядки з id 200001..201000,
потім вставляє ті самі рядки заново (фіксований seed).

Запуск:  .venv\\Scripts\\python scripts\\append_movements.py
"""

from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from generate_raw import STOCK_COLUMNS, connect, copy_rows

SEED = 7
FIRST_ID = 200_001
N_FRESH = 700
N_LATE = 300
N_NULL_WAREHOUSE = 10
N_NEGATIVE_QTY = 10

BATCH_LOADED_AT = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)
FRESH_DAY = datetime(2026, 11, 30, tzinfo=timezone.utc)
LATE_DAY = FRESH_DAY - timedelta(days=7)  # 23.11.2026


def build_rows(rng: random.Random, product_ids: list[int], warehouse_ids: list[int]) -> list[list]:
    days = [FRESH_DAY] * N_FRESH + [LATE_DAY] * N_LATE
    rows = []
    for i, day in enumerate(days):
        moved_at = day + timedelta(seconds=rng.randrange(6 * 3600, 20 * 3600))
        if rng.random() < 0.45:
            mtype, qty = "in", rng.randint(10, 400)
        else:
            mtype, qty = "out", rng.randint(1, 120)
        rows.append([
            FIRST_ID + i, rng.choice(product_ids), rng.choice(warehouse_ids),
            mtype, qty, Decimal(f"{rng.uniform(20, 3000):.2f}"), moved_at, BATCH_LOADED_AT,
        ])

    # Дефекти на різних рядках, без перетинів
    bad = rng.sample(range(len(rows)), N_NULL_WAREHOUSE + N_NEGATIVE_QTY)
    for idx in bad[:N_NULL_WAREHOUSE]:
        rows[idx][2] = None
    for idx in bad[N_NULL_WAREHOUSE:]:
        rows[idx][4] = -rows[idx][4]
    return rows


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    rng = random.Random(SEED)
    last_id = FIRST_ID + N_FRESH + N_LATE - 1

    with connect() as conn:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT DISTINCT id FROM raw.products ORDER BY id")
            product_ids = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT id FROM raw.warehouses ORDER BY id")
            warehouse_ids = [r[0] for r in cur.fetchall()]
            if not product_ids or not warehouse_ids:
                sys.exit("raw.products або raw.warehouses порожні: спершу запустіть generate_raw.py")

            rows = build_rows(rng, product_ids, warehouse_ids)
            cur.execute("DELETE FROM raw.stock_movements WHERE id BETWEEN %s AND %s", (FIRST_ID, last_id))
            deleted = cur.rowcount
            copy_rows(cur, "raw.stock_movements", STOCK_COLUMNS, rows)

        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM raw.stock_movements")
            total = cur.fetchone()[0]

    print(f"Партія id {FIRST_ID}..{last_id}, loaded_at = {BATCH_LOADED_AT:%Y-%m-%d %H:%M} UTC")
    if deleted:
        print(f"Повторний запуск: видалено попередню копію партії ({deleted} рядків)")
    print(f"Вставлено: {len(rows)} (свіжих {N_FRESH} з moved_at {FRESH_DAY:%d.%m}, "
          f"запізнілих {N_LATE} з moved_at {LATE_DAY:%d.%m})")
    print(f"Дефекти: порожній warehouse_id {N_NULL_WAREHOUSE}, від'ємний qty {N_NEGATIVE_QTY}")
    print(f"Очікувано у факті: +{len(rows) - N_NULL_WAREHOUSE - N_NEGATIVE_QTY}")
    print(f"raw.stock_movements тепер: {total}")


if __name__ == "__main__":
    main()
