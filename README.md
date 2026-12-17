# ERP Warehouse DWH

[![dbt CI](https://github.com/YevheniyEvt/erp-warehouse-dwh/actions/workflows/dbt.yml/badge.svg)](https://github.com/YevheniyEvt/erp-warehouse-dwh/actions/workflows/dbt.yml)

Навчальний проєкт зі сховища даних: з рухів товарів у ERP рахуємо **залишок кожного товару на кожному складі на кінець кожного дня**.

Дані синтетичні: їх створює генератор, реальних даних ERP тут немає.

Стек: PostgreSQL 16 (Docker), dbt-core + dbt-postgres, Python (генератор даних).

## Схема

```
генератор -> raw            -> staging / intermediate        -> факт і виміри        -> вітрина
             сирі таблиці      чистка і відбір браку            зіркова схема           залишки по днях
```

![Lineage](docs/lineage.png)

| Шар | Моделі | Що робить |
|---|---|---|
| raw | `products`, `warehouses`, `stock_movements` | сирі дані як прийшли, без PK і FK, з дефектами |
| staging | `stg_products`, `stg_warehouses`, `stg_stock_movements` | назви й типи колонок; у `stg_stock_movements` лише придатні рухи |
| intermediate | `int_movements_classified` | кожному сирому руху дає `reject_reason` (NULL, якщо рядок придатний) |
| marts | `rejected_movements` | відхилені рядки з причиною |
| marts | `dim_product`, `dim_warehouse`, `dim_date` | виміри: товар, склад, календар (`generate_series`, разом із днями без рухів) |
| marts | `fct_stock_movements` | факт, один рядок = один рух; `signed_qty`: +qty для `in`, −qty для `out`; **incremental** |
| marts | `mart_daily_stock` | вітрина, один рядок = товар × склад × день; `stock_end` — залишок на кінець дня |

Як будується вітрина `mart_daily_stock`:
1. прихід і видаток з факту групуються по товару, складу і дню;
2. сітка всіх комбінацій товар × склад × день (`CROSS JOIN` вимірів);
3. `LEFT JOIN` сітки з рухами, порожні дні заповнюються нулями;
4. залишок рахується накопичувальною сумою `sum() over (partition by product_id, warehouse_id order by date_day)`.

Дні без рухів потрібні, щоб аналітик міг отримати залишок на будь-яку дату і просумувати його по всіх складах.

## Запуск

Потрібні Docker Desktop і Python 3.12. Команди для PowerShell, запускати з кореня проєкту.

```powershell
copy .env.example .env              # задати власний пароль у .env
docker compose up -d                # PostgreSQL 16

python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
. .\load-env.ps1                    # змінні з .env у сесію (з крапкою на початку)

python scripts\generate_raw.py      # raw: 500 товарів, 5 складів, 200 000 рухів
cd erp_dwh
dbt build                           # моделі + тести
```

Догрузка нової партії для перевірки incremental:

```powershell
python ..\scripts\append_movements.py
dbt build
```

## CI (GitHub Actions)

Workflow `.github/workflows/dbt.yml` запускається на кожен push у `main` і на кожен pull request. Runner — чиста машина з власною PostgreSQL 16 (service container), тому перевірка не залежить від того, що є на локальному комп'ютері.

- **lint:** `sqlfluff` з dbt-templater (конфіг `.sqlfluff`): ключові слова й функції великими, аліаси через `AS`, відступи 4 пробіли.
- **build:** `generate_raw.py` → `dbt deps` → `dbt build` (snapshot-и, моделі, тести).
- **Slim CI у pull request:** будується лише `@state:modified` — змінені моделі, їхні нащадки і предки нащадків. Стан `main` для порівняння: `dbt parse` коду `main` → `manifest.json`. Push у `main` завжди робить повний build.

Локальна перевірка стилю перед комітом:

```powershell
pip install -r requirements-dev.txt
sqlfluff lint erp_dwh/models erp_dwh/tests   # або sqlfluff fix …
```

## Дефекти в сирих даних

Генератор навмисно додає дефекти, що не перетинаються між собою (один рядок має щонайбільше один дефект). Числа для першого завантаження, 200 000 рядків:

| Дефект | Рядків | `reject_reason` | Як визначається |
|---|---|---|---|
| повний дубль рядка | 1 000 | `dubl_defect` | `row_number()` за `id`; копія отримує rn > 1 |
| порожній `warehouse_id` | 400 | `no_warehouse_id` | `warehouse_id IS NULL` |
| неіснуючий `product_id` | 400 | `wrong_product_id` | немає в `stg_products` |
| від'ємний `qty` | 200 | `negative_qty` | `qty < 0` |

Нічого не зникає мовчки: **raw 200 000 = stg 198 000 + rejected 2 000**.

Чому не `SELECT DISTINCT`: він прибирає дублі мовчки, тому їх не видно у rejected. До того ж він ловить лише повністю однакові рядки, а `row_number()` знаходить дубль за `id` і сам обирає, який рядок лишити.

## Тести

- Generic-тести у `models/marts/schema.yml`: `unique` і `not_null` на ключах, `relationships` факту і вітрини на виміри, `accepted_values` для `movement_type` і `reject_reason`.
- `tests/assert_mart_matches_stg.sql`: залишок останнього дня у вітрині по кожній парі товар + склад дорівнює сумі руху зі `stg_stock_movements`. Звіряємо саме зі stg, а не з фактом: якщо знак у факті зламаний, факт і вітрина будуть хибні однаково, і звірка між ними цього не помітить. Перевірено навмисною поломкою знаку `signed_qty`: тест впав на 2 499 з 2 500 пар (одна пара має сумарний рух 0, а −0 = 0).
- `tests/warn_negative_stock.sql` (`severity: warn`): від'ємні залишки. Вони є, бо генератор не стежить за наявністю товару: 86 966 рядків вітрини з 912 500 (перше завантаження).

## Інкрементальне завантаження

`fct_stock_movements` має `materialized='incremental'` і `unique_key='movement_id'`. При повторному запуску беруться лише рядки з `loaded_at` пізніше за максимальний `loaded_at` у самому факті.

Фільтр саме за `loaded_at` (коли рядок з'явився в raw), а не за `moved_at` (коли рух стався в бізнесі). Документ можуть провести заднім числом, і фільтр за `moved_at` такі рядки загубив би.

Перевірка скриптом `scripts/append_movements.py`: 1 000 нових рядків з `loaded_at` 03.12.2026; з них 300 мають `moved_at` на тиждень раніше, 20 містять дефекти.
- факт: 198 000 → **198 980** (1 000 − 20 відхилених), запізнілі рядки потрапили у факт;
- повторний `dbt build` нічого не додає.

## EXPLAIN ANALYZE

Запит до `mart_daily_stock` по одному товару (`product_id = 7`, 1 825 рядків = 5 складів × 365 днів):

| | План | Час |
|---|---|---|
| без індексу | Parallel Seq Scan | 17,4 мс |
| з індексом `ix_mart_daily_stock_product_id` | Index Scan | 0,26 мс |

Індекс створювався вручну. `dbt run` перестворює таблицю, тому такий індекс зникає. Щоб він зберігався, його треба оголосити в конфігурації моделі (`indexes` у dbt-postgres).

## Обмеження

- Оновлення старого руху (той самий `id` з новим `loaded_at`) зараз потрапить у rejected як `dubl_defect`, бо `row_number()` лишає найстарішу версію. Для оновлень потрібне сортування `loaded_at DESC` і відрізнення повних дублів від нових версій рядка.
- Видалення в ERP інкремент не бачить: потрібен прапорець `is_deleted` від джерела або періодичний `--full-refresh`.

## Використання AI

Генератор даних (`scripts/generate_raw.py`), скрипт догрузки (`scripts/append_movements.py`), Docker і налаштування проєкту, `sources.yml` і частину YAML з тестами написав Claude (Anthropic). Моделі staging, зіркову схему, вітрину, звірки, singular-тести та інкрементальну модель писав я, Claude робив рев'ю.
