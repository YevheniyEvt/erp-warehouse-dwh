"""Хвилі змін довідника товарів у raw.products (тема 01, SCD2 / snapshots).

Імітує, що в ERP змінювали картки товарів. Одна хвиля = один день змін:
  хвиля 1, 01.03.2026: 50 товарів;
  хвиля 2, 01.09.2026: 40 товарів, з них 20 уже змінювались у хвилі 1
                       (у snapshot у них буде 3 версії).
У кожній хвилі зміни трьох видів: тільки категорія, тільки назва, обидві.
Кожен змінений товар отримує updated_at = дата хвилі (00:00 UTC).

Чому товари вибираються саме так:
  Для хвилі беремо лише товари, чий початковий updated_at раніший за дату
  хвилі. Інакше updated_at "поїхав би назад у часі", і dbt snapshot зі
  стратегією timestamp не побачив би зміну: він вважає рядок зміненим,
  лише коли updated_at у джерелі новіший за той, що вже в snapshot.

Детермінованість і повторний запуск:
  Початковий стан довідника відтворюється так само, як у generate_raw.py
  (seed 42), а вибір товарів і нових значень задає власний seed. Тому склад
  хвиль завжди однаковий. Перед змінами скрипт звіряє базу з очікуваним
  станом "до хвилі 1 / після 1 / після 2":
    повторний запуск тієї самої хвилі нічого не змінює;
    хвиля 2 без хвилі 1 і хвиля 1 після хвилі 2 відхиляються.
  Почати з чистого довідника: запустити generate_raw.py (він перезаливає
  всі raw-таблиці; партію append_movements.py потім треба догрузити знову).

Запуск:  .venv\\Scripts\\python scripts\\change_products.py --wave 1
         .venv\\Scripts\\python scripts\\change_products.py --wave 2
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime, timezone

from generate_raw import ADJECTIVES, CATEGORIES, DEFAULT_SEED, connect, gen_products

SEED = 2026

WAVE_DATES = {
    1: datetime(2026, 3, 1, tzinfo=timezone.utc),
    2: datetime(2026, 9, 1, tzinfo=timezone.utc),
}
N_WAVE1 = 50
N_WAVE2_REPEAT = 20  # з тих, що змінились у хвилі 1 -> 3 версії
N_WAVE2_NEW = 20     # змінюються вперше -> 2 версії

# Частки видів змін у хвилі: (лише категорія, лише назва, обидві)
KIND_SHARES = (0.6, 0.2, 0.2)
KIND_LABELS = {"category": "лише категорія", "name": "лише назва", "both": "категорія і назва"}

# Стан товару: id -> (name, category, updated_at)
State = dict[int, tuple[str, str, datetime]]


def split_kinds(rng: random.Random, ids: list[int]) -> dict[int, str]:
    """Розподіляє товари хвилі за видами змін у фіксованих частках."""
    shuffled = ids[:]
    rng.shuffle(shuffled)
    n_cat = round(len(ids) * KIND_SHARES[0])
    n_name = round(len(ids) * KIND_SHARES[1])
    kinds = {}
    for i, pid in enumerate(shuffled):
        kinds[pid] = "category" if i < n_cat else "name" if i < n_cat + n_name else "both"
    return kinds


def new_name(rng: random.Random, name: str) -> str:
    """'Дюбель Pro 123' -> 'Дюбель Max 123': інша модифікація, той самий номер."""
    kind, adj, num = name.rsplit(" ", 2)
    return f"{kind} {rng.choice([a for a in ADJECTIVES if a != adj])} {num}"


def apply_wave(rng: random.Random, state: State, ids: list[int], wave: int) -> tuple[State, dict[int, str]]:
    kinds = split_kinds(rng, ids)
    result = dict(state)
    for pid in sorted(ids):
        name, category, _ = state[pid]
        if kinds[pid] in ("name", "both"):
            name = new_name(rng, name)
        if kinds[pid] in ("category", "both"):
            category = rng.choice([c for c in CATEGORIES if c != category])
        result[pid] = (name, category, WAVE_DATES[wave])
    return result, kinds


def build_states() -> tuple[list[State], list[dict[int, str]]]:
    """Стани довідника: [початковий, після хвилі 1, після хвилі 2] і види змін хвиль."""
    original = {pid: (name, cat, upd) for pid, _sku, name, cat, upd in gen_products(random.Random(DEFAULT_SEED))}
    rng = random.Random(SEED)

    cand1 = sorted(pid for pid, (_, _, upd) in original.items() if upd < WAVE_DATES[1])
    ids1 = sorted(rng.sample(cand1, N_WAVE1))
    state1, kinds1 = apply_wave(rng, original, ids1, 1)

    repeat = rng.sample(ids1, N_WAVE2_REPEAT)
    cand2 = sorted(
        pid for pid, (_, _, upd) in original.items()
        if upd < WAVE_DATES[2] and pid not in set(ids1)
    )
    fresh = rng.sample(cand2, N_WAVE2_NEW)
    state2, kinds2 = apply_wave(rng, state1, sorted(repeat + fresh), 2)

    return [original, state1, state2], [kinds1, kinds2]


def read_db_state(cur) -> State:
    cur.execute("SELECT id, name, category, updated_at FROM raw.products")
    rows = cur.fetchall()
    state = {pid: (name, cat, upd) for pid, name, cat, upd in rows}
    if len(state) != len(rows):
        sys.exit("У raw.products є дублі id: довідник не з generate_raw.py.")
    return state


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wave", type=int, choices=(1, 2), required=True, help="номер хвилі змін")
    wave = parser.parse_args().wave

    states, kinds = build_states()
    target = states[wave]

    with connect() as conn:
        with conn.transaction(), conn.cursor() as cur:
            db = read_db_state(cur)
            stage = next((i for i, s in enumerate(states) if s == db), None)
            if stage is None:
                sys.exit("raw.products не збігається з жодним очікуваним станом (до хвиль, після 1, після 2).\n"
                         "Перезалийте дані: .venv\\Scripts\\python scripts\\generate_raw.py")
            if stage > wave:
                sys.exit(f"Уже застосовано хвилю {stage}: хвиля {wave} переписала б історію назад. Нічого не змінено.")
            if stage < wave - 1:
                sys.exit(f"Спершу запустіть хвилю {wave - 1}. Нічого не змінено.")

            changed = sorted(pid for pid in target if target[pid] != db[pid])
            cur.executemany(
                "UPDATE raw.products SET name = %s, category = %s, updated_at = %s WHERE id = %s",
                [(*target[pid], pid) for pid in changed],
            )

    wave_kinds = kinds[wave - 1]
    print(f"Хвиля {wave}, updated_at = {WAVE_DATES[wave]:%Y-%m-%d} UTC")
    if not changed:
        print("Уже застосована раніше: у базі нічого не змінено.")
    else:
        print(f"Змінено товарів: {len(changed)}")
    for kind, label in KIND_LABELS.items():
        print(f"  {label:<18}{sum(1 for k in wave_kinds.values() if k == kind):>4}")
    if wave == 2:
        print(f"  з них уже змінювались у хвилі 1: {N_WAVE2_REPEAT} (у snapshot матимуть 3 версії)")

    n_products = len(target)
    n_changes = sum(len(k) for k in kinds[:wave])
    print(f"\nОчікувано рядків у snapshot, якщо запускати його після кожної хвилі: "
          f"{n_products} + {n_changes} = {n_products + n_changes}")


if __name__ == "__main__":
    main()
