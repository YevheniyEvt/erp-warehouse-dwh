SELECT
    id as movement_id,
    product_id,
    warehouse_id,
    movement_type,
    qty,
    unit_cost,
    moved_at,
    loaded_at
FROM
    {{ ref("int_movements_classified") }} imc
WHERE
    imc.reject_reason IS NULL