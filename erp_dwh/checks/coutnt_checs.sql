
WITH smcc AS(
    SELECT
        COUNT(*) as stock_movements_count_correct
    FROM {{ ref("stg_stock_movements") }}
),
rmc AS(
    SELECT
        COUNT(*) as rejected_movements_count
    FROM {{ ref("rejected_movements") }}
),
smc AS(
    SELECT
        COUNT(*) as stock_movements_count
    FROM {{ source("raw", "stock_movements") }}
    )

SELECT
    *,
    (rmc.rejected_movements_count - smc.stock_movements_count + smcc.stock_movements_count_correct) as diff
FROM
    smcc
CROSS JOIN rmc
CROSS JOIN smc