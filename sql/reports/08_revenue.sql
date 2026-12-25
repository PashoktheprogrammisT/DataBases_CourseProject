WITH days AS (
    SELECT generate_series(
        min(day)::timestamp, max(day)::timestamp, INTERVAL '1 day'
    )::date AS day
    FROM mv_daily_revenue
), daily AS (
    SELECT day, COALESCE(deliveries, 0) AS qty, COALESCE(revenue, 0) AS total
    FROM days
    LEFT JOIN mv_daily_revenue USING (day)
), comparison AS (
    SELECT day, qty, total,
           lag(total) OVER (ORDER BY day) AS previous,
           sum(total) OVER (ORDER BY day) AS cumulative
    FROM daily
)
SELECT day AS "Дата", qty AS "Доставок", total AS "Выручка, ₽",
       total - previous AS "За сутки, ± ₽", cumulative AS "Накоплено, ₽"
FROM comparison
