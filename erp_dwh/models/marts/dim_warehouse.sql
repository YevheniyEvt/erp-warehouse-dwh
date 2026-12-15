SELECT
    warehouse_id,
    warehouse_name,
    city
FROM {{ ref("stg_warehouses") }}
