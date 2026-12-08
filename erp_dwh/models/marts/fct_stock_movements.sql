{{ config(materialized='incremental', unique_key='movement_id') }}

SELECT
    movement_id,
    product_id,
    warehouse_id,
    movement_type,
    qty,
    CASE 
        WHEN movement_type = 'in' THEN qty
        WHEN movement_type = 'out' THEN -qty
    END signed_qty,
    unit_cost,
    moved_at::DATE as date_day,
    loaded_at
FROM {{ ref("stg_stock_movements") }}
{% if is_incremental() %}
WHERE loaded_at > (SELECT max(loaded_at) FROM {{ this }})
{% endif %}