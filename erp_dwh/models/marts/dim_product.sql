SELECT
    product_id,
    sku,
    product_name,
    category,
    updated_at
FROM {{ ref("stg_products") }}