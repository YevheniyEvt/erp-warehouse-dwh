{{ config(materialized='incremental', unique_key='movement_id') }}

WITH movements AS (
    SELECT
        movement_id,
        product_id,
        warehouse_id,
        movement_type,
        qty,
        CASE
            WHEN movement_type = 'in' THEN qty
            WHEN movement_type = 'out' THEN -qty
        END AS signed_qty,
        unit_cost,
        moved_at,
        moved_at::DATE AS date_day,
        loaded_at
    FROM {{ ref("stg_stock_movements") }}

    {% if is_incremental() %}
        WHERE loaded_at > (SELECT MAX(fct.loaded_at) FROM {{ this }} AS fct)
    {% endif %}
),

product_versions AS (
    SELECT
        product_sk,
        product_id,
        valid_from,
        valid_to
    FROM {{ ref("dim_product") }}
)

SELECT
    movements.*,
    product_versions.product_sk
FROM movements
LEFT JOIN product_versions
    ON
        movements.product_id = product_versions.product_id
        AND (movements.moved_at >= product_versions.valid_from AND movements.moved_at < product_versions.valid_to)
