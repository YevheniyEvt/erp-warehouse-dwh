WITH daily_move AS (
    SELECT
        date_day,
        product_id,
        warehouse_id,
        SUM(CASE
            WHEN signed_qty > 0
                THEN qty
            ELSE 0
        END) AS qty_in,
        SUM(CASE
            WHEN signed_qty < 0
                THEN qty
            ELSE 0
        END) AS qty_out
    FROM {{ ref("fct_stock_movements") }}
    GROUP BY date_day, product_id, warehouse_id
),

grid AS (
    SELECT
        dd.date_day,
        dp.product_id,
        dw.warehouse_id
    FROM {{ ref("dim_date") }} AS dd
    CROSS JOIN {{ ref("dim_product") }} AS dp
    CROSS JOIN {{ ref("dim_warehouse") }} AS dw
    WHERE dp.is_current
),

filled AS (
    SELECT
        g.date_day,
        g.product_id,
        g.warehouse_id,
        COALESCE(dm.qty_in, 0) AS qty_in,
        COALESCE(dm.qty_out, 0) AS qty_out
    FROM grid AS g
    LEFT JOIN daily_move AS dm
        ON g.date_day = dm.date_day AND g.product_id = dm.product_id AND g.warehouse_id = dm.warehouse_id
)

SELECT
    date_day,
    product_id,
    warehouse_id,
    qty_in,
    qty_out,
    SUM(qty_in - qty_out) OVER (PARTITION BY product_id, warehouse_id ORDER BY date_day) AS stock_end
FROM filled
