WITH sm AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY
                id,
                warehouse_id,
                unit_cost,
                product_id,
                movement_type,
                moved_at,
                qty
            ORDER BY loaded_at DESC
        ) AS row_n
    FROM {{ source('raw', 'stock_movements') }}
)

SELECT
    sm.*,
    CASE
        WHEN ROW_NUMBER() OVER (
            PARTITION BY
                sm.id, sm.row_n
            ORDER BY sm.loaded_at DESC
        ) != 1 THEN 'old_version'
        WHEN sm.row_n > 1 THEN 'dubl_defect'
        WHEN sm.warehouse_id IS NULL THEN 'no_warehouse_id'
        WHEN sm.qty < 0 THEN 'negative_qty'
        WHEN
            NOT EXISTS (
                SELECT 1 FROM {{ ref('stg_products') }} AS p
                WHERE p.product_id = sm.product_id
            )
            THEN 'wrong_product_id'
    END AS reject_reason
FROM
    sm
