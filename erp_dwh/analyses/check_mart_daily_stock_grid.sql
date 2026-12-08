WITH prod AS(
    SELECT
        COUNT(*) AS prod_count
    FROM {{ref("dim_product")}}
),
warhouse AS(
    SELECT
        COUNT(*) AS warhouse_count
    FROM {{ref("dim_warehouse")}}
),
date_t AS(
    SELECT
        COUNT(*) AS date_count
    FROM {{ref("dim_date")}}
),
dayly AS (SELECT
    COUNT(*) AS dayly_stock_count
FROM {{ ref("mart_daily_stock") }}
)
SELECT
    d.dayly_stock_count AS grid_count,
    p.prod_count * w.warhouse_count * dt.date_count AS count,
    d.dayly_stock_count - (p.prod_count * w.warhouse_count * dt.date_count) AS dif_count
FROM dayly d
CROSS JOIN prod p
CROSS JOIN warhouse w
CROSS JOIN date_t dt