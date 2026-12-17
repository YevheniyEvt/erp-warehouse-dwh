"""Виправлення наявних рухів у raw.stock_movements (тема 01, крок 1.7).

Імітує ситуацію: в ERP виправили кількість у вже вивантажених рухах, і
наступне вивантаження приносить ті самі id ще раз, з новою qty і новим loaded_at.

  30 виправлених версій: беруться 30 чистих рухів (id трапляється в raw рівно
     раз, склад є, qty > 0, товар існує). Копія з тим самим id, qty змінена
     на ±1..5 (не нижче 1), усе інше як було, loaded_at = CORR_LOADED_AT.
  10 з цих 30 виправлень приходять двічі: повний дубль, тобто всі 8 колонок
     однакові, включно з loaded_at (ERP відправив той самий рядок двічі).

Разом +40 рядків у raw. Очікувано після кроку 1.7:
  факт: кількість рядків не змінюється (198 980), у 30 рухів нова qty;
  rejected dubl_defect: +10 (копії виправлень);
  старі 30 версій у факт не потрапляють.

Повторний запуск не дублює: спершу видаляє всі рядки з loaded_at = CORR_LOADED_AT,
тоді вибір кандидатів бачить ту саму базу і (фіксований seed) обирає ті самі рухи.

Запуск:  .venv\\Scripts\\python scripts\\correct_movements.py
"""

from __future__ import annotations

import random
import sys
from datetime import datetime, timezone

from generate_raw import STOCK_COLUMNS, connect, copy_rows

SEED = 17
N_CORRECTIONS = 30
N_DOUBLED = 10  # скільки з виправлень приходять двома однаковими рядками

CORR_LOADED_AT = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)

# Кандидати: рухи, які зараз чисто лежать у факті (одна версія, без дефектів)
CANDIDATES_SQL = f"""
SELECT sm.{', sm.'.join(STOCK_COLUMNS)}
FROM raw.stock_movements AS sm
WHERE sm.id IN (SELECT id FROM raw.stock_movements GROUP BY id HAVING count(*) = 1)
  AND sm.warehouse_id IS NOT NULL
  AND sm.qty > 0
  AND EXISTS (SELECT 1 FROM raw.products AS p WHERE p.id = sm.product_id)
ORDER BY sm.id
"""


def correct(rng: random.Random, row: tuple) -> list:
    new = list(row)
    qty = new[4]
    deltas = [d for d in (-5, -4, -3, -2, -1, 1, 2, 3, 4, 5) if qty + d >= 1]
    new[4] = qty + rng.choice(deltas)
    new[7] = CORR_LOADED_AT
    return new


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    rng = random.Random(SEED)

    with connect() as conn:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("DELETE FROM raw.stock_movements WHERE loaded_at = %s", (CORR_LOADED_AT,))
            deleted = cur.rowcount

            cur.execute(CANDIDATES_SQL)
            candidates = cur.fetchall()
            originals = rng.sample(candidates, N_CORRECTIONS)
            originals.sort(key=lambda r: r[0])

            corrections = [correct(rng, r) for r in originals]
            doubled = rng.sample(corrections, N_DOUBLED)
            rows = corrections + [list(r) for r in doubled]
            copy_rows(cur, "raw.stock_movements", STOCK_COLUMNS, rows)

    print(f"loaded_at виправлень = {CORR_LOADED_AT:%Y-%m-%d %H:%M} UTC")
    if deleted:
        print(f"Повторний запуск: видалено попередні виправлення ({deleted} рядків)")
    print(f"Виправлено рухів: {N_CORRECTIONS}, з них прийшли двічі (повний дубль): {N_DOUBLED}")
    print(f"Вставлено в raw: {len(rows)}")
    print("Приклади (id: стара qty -> нова qty):")
    doubled_ids = {r[0] for r in doubled}
    for old, new in list(zip(originals, corrections))[:5]:
        mark = "  [+ повний дубль]" if new[0] in doubled_ids else ""
        print(f"  {old[0]}: {old[4]} -> {new[4]}{mark}")
    print("Id з повними дублями:", ", ".join(str(i) for i in sorted(doubled_ids)))


if __name__ == "__main__":
    main()
