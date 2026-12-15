WITH days_t AS (
    SELECT GENERATE_SERIES(
        (SELECT MIN(moved_at)::DATE FROM {{ ref("stg_stock_movements") }}),
        (SELECT MAX(moved_at)::DATE FROM {{ ref("stg_stock_movements") }}),
        INTERVAL '1 day'
    )::DATE AS date_day
)

SELECT
    date_day,
    EXTRACT(YEAR FROM date_day) AS day_year,
    EXTRACT(MONTH FROM date_day) AS day_month,
    EXTRACT(ISODOW FROM date_day) AS day_of_week,
    EXTRACT(ISODOW FROM date_day) IN (6, 7) AS is_day_off,
    DATE_TRUNC('month', date_day)::DATE AS month_first_day
FROM days_t
