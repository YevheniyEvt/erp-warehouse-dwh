SELECT
    id AS product_id,
    sku,
    name AS product_name,
    category,
    updated_at
FROM
    {{ source('raw', 'products') }}
