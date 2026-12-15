SELECT
    sp.dbt_scd_id AS product_sk,
    sp.id AS product_id,
    sp.sku,
    sp.name AS product_name,
    sp.category,
    CASE
        WHEN ROW_NUMBER() OVER (PARTITION BY sp.id ORDER BY sp.dbt_valid_from) = 1
            THEN '1900-01-01'
        ELSE sp.dbt_valid_from
    END
        AS valid_from,
    COALESCE(sp.dbt_valid_to, '9999-12-31') AS valid_to,
    sp.dbt_valid_to IS NULL AS is_current

FROM {{ ref("snap_products") }} AS sp
