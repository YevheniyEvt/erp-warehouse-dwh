WITH t1 AS (
    SELECT
        SUM(
            CASE
                WHEN movement_type = 'in' THEN qty
                WHEN movement_type = 'out' THEN -qty
                ELSE 0
            END
        ) AS qty_sum,
        product_id,
        warehouse_id
    FROM {{ ref("stg_stock_movements") }}
    GROUP BY product_id, warehouse_id
),

t2 AS (
    SELECT
        stock_end,
        product_id,
        warehouse_id
    FROM {{ ref("mart_daily_stock") }}
    WHERE date_day = (SELECT MAX(dd.date_day) FROM {{ ref("dim_date") }} AS dd)
)

SELECT
    t1.product_id,
    t1.warehouse_id,
    t1.qty_sum - t2.stock_end AS sum_with_diff
FROM t1
LEFT JOIN t2
    ON t1.product_id = t2.product_id AND t1.warehouse_id = t2.warehouse_id
WHERE t1.qty_sum IS DISTINCT FROM t2.stock_end
