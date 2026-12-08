WITH days_t AS ( 
    SELECT generate_series(
        (SELECT min(moved_at)::date FROM {{ ref("stg_stock_movements") }}),
        (SELECT max(moved_at)::date FROM {{ ref("stg_stock_movements") }}),
        interval '1 day'
    )::date AS date_day
)
SELECT
    date_day,
    extract(year from date_day) as day_year,
    extract(month from date_day) as day_month,
    extract(isodow from date_day) as  day_of_week,
    extract(isodow from date_day) in (6, 7) as is_day_off,
    date_trunc('month', date_day)::date as month_first_day
FROM days_t
