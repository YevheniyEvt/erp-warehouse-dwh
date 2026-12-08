WITH t1 AS (SELECT
    SUM(qty_in) - SUM(qty_out) AS qty1
FROM {{ ref("mart_daily_stock") }}
),

t2 AS (SELECT
    SUM(signed_qty) AS qty2
FROM {{ ref("fct_stock_movements") }}
),
t3 AS (SELECT
    SUM(stock_end) AS sum_stock_end
FROM {{ ref("mart_daily_stock") }}
WHERE date_day = (SELECT max(date_day) FROM {{ref("dim_date")}})
)

SELECT
    t1.qty1,
    t2.qty2,
    t1.qty1 - t2.qty2 AS  qty_dif,
    t3.sum_stock_end,
    t3.sum_stock_end - t2.qty2 AS  sum_stock_dif
FROM t1
CROSS JOIN t2
CROSS JOIN t3