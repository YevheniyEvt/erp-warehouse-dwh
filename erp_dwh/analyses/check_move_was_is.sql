WITH was AS (
   SELECT
        dp.category,
        SUM(CASE
            WHEN fcm.movement_type = 'out'
            THEN (fcm.qty*fcm.unit_cost)
        ELSE 0 END) AS total_out_was
    FROM
        {{ ref("dim_product") }} dp
    LEFT JOIN {{ ref("fct_stock_movements") }} fcm
    ON dp.product_sk = fcm.product_sk
    GROUP BY dp.category
),
now AS (
    SELECT
        dp.category,
        SUM(CASE
            WHEN fcm.movement_type = 'out'
            THEN (fcm.qty*fcm.unit_cost)
        ELSE 0 END) AS total_out_now
    FROM
        {{ ref("dim_product") }} dp
    LEFT JOIN {{ ref("fct_stock_movements") }} fcm
    ON dp.product_id = fcm.product_id
    WHERE dp.is_current
    GROUP BY dp.category
)
SELECT
    COALESCE(was.category, now.category),
    was.total_out_was,
    now.total_out_now,
    (now.total_out_now - was.total_out_was) AS diff,
    SUM(was.total_out_was) OVER () AS total_was,
    SUM(now.total_out_now) OVER () AS total_now
FROM was
FULL JOIN now
ON was.category = now.category


