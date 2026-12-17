WITH sm AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY
                id
            ORDER BY loaded_at
        ) AS row_n
    FROM {{ source('raw', 'stock_movements') }}
)

SELECT
    sm.*,
    CASE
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
