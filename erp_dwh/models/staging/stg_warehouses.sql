SELECT
    id AS warehouse_id,
    name AS warehouse_name,
    city
FROM
    {{ source('raw', 'warehouses') }}
