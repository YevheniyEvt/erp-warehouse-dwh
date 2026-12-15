SELECT
    dp1.product_id,
    dp1.valid_from AS valid_from1,
    dp1.valid_to AS valid_to1,
    dp2.valid_from AS valid_from2,
    dp2.valid_to AS valid_to2,
    dp1.product_name
FROM {{ ref("dim_product") }} AS dp1
INNER JOIN {{ ref("dim_product") }} AS dp2
    ON dp1.product_id = dp2.product_id AND dp1.product_sk <> dp2.product_sk
WHERE
    dp1.valid_to > dp2.valid_from
    AND dp2.valid_to > dp1.valid_from
