{{ config(severity='warn') }}
SELECT
    product_id,
    warehouse_id,
    stock_end
FROM {{ ref("mart_daily_stock") }}
WHERE stock_end < 0
