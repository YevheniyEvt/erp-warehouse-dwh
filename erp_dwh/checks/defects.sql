
with dubl_defect as (SELECT
    COUNT(*)
FROM (
    SELECT
        ROW_NUMBER() OVER (
            PARTITION BY
                id,
                product_id,
                warehouse_id,
                movement_type,
                qty,
                unit_cost,
                moved_at,
                loaded_at
            ORDER BY id
        ) AS rn
    FROM stock_movements
) t
WHERE rn > 1)

SELECT
max(dd.count) as dubl_defect_count,
count(*) filter(WHERE sm.warehouse_id IS NULL) as warehouse_defect_count,
count(*) filter(WHERE NOT EXISTS (SELECT 1 FROM products p WHERE p.id = sm.product_id)) as product_defect_count,
count(*) filter(WHERE sm.qty < 0) as qty_defect_count

FROM stock_movements sm
CROSS JOIN dubl_defect dd


