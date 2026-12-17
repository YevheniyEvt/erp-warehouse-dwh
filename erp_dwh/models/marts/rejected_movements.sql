SELECT
    imc.id AS movement_id,
    imc.product_id,
    imc.warehouse_id,
    imc.movement_type,
    imc.qty,
    imc.unit_cost,
    imc.moved_at,
    imc.loaded_at,
    imc.reject_reason
FROM
    {{ ref("int_movements_classified") }} AS imc
WHERE
    imc.reject_reason IS NOT NULL
