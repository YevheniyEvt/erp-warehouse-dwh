SELECT
    COUNT(*) as count_version
FROM {{ref("dim_product")}}
GROUP BY product_id
HAVING COUNT(*) FILTER (WHERE is_current) <> 1