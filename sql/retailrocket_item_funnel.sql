-- SQLite, on the local qualified-event ledger. Bind :month to 2015-07 or 2015-08.
WITH development(month, role, starts, ends) AS (
    VALUES ('2015-07', 'train', 1435708800000, 1438387200000),
           ('2015-08', 'validation', 1438387200000, 1441065600000)
), anchored AS (
    SELECT q.v, q.i, q.t, q.e, d.ends,
           MIN(CASE WHEN q.e = 'view' THEN q.t END) OVER (PARTITION BY q.v, q.i) AS first_view
    FROM qualified AS q
    JOIN development AS d ON d.month = :month AND d.role = q.role
    WHERE q.t >= d.starts AND q.t < d.ends AND q.e IN ('view', 'addtocart', 'transaction')
), actions AS (
    SELECT *, MIN(CASE WHEN e = 'addtocart' AND t > first_view THEN t END)
              OVER (PARTITION BY v, i) AS first_cart
    FROM anchored
    WHERE t BETWEEN first_view AND first_view + 86400000
), pairs AS (
    SELECT v, i, first_view, ends,
           MIN(first_cart) - first_view AS cart_ms,
           MIN(CASE WHEN e = 'transaction' AND t > first_view THEN t END) - first_view AS purchase_ms,
           MIN(CASE WHEN e = 'transaction' AND t > first_cart THEN t END) - first_view AS ordered_ms
    FROM actions
    GROUP BY v, i, first_view, ends
), horizons(label, limit_ms) AS (
    VALUES ('30_minutes', 1800000), ('24_hours', 86400000)
), outcomes AS (
    SELECT v, label, first_view + 86400000 < ends AS complete,
           cart_ms <= limit_ms AS cart, purchase_ms <= limit_ms AS bought,
           COALESCE(ordered_ms <= limit_ms, 0) AS ordered
    FROM pairs CROSS JOIN horizons
)
SELECT horizons.label, COUNT(outcomes.v) AS viewed_pairs, COALESCE(SUM(complete), 0) AS eligible_pairs,
       COUNT(*) FILTER (WHERE complete AND cart) AS cart_pairs,
       COUNT(*) FILTER (WHERE complete AND bought) AS purchase_pairs,
       COUNT(*) FILTER (WHERE complete AND ordered) AS ordered_pairs,
       COUNT(*) FILTER (WHERE complete AND bought AND NOT ordered) AS other_purchase_pairs,
       COUNT(DISTINCT v) FILTER (WHERE complete) AS viewing_visitors,
       COUNT(DISTINCT v) FILTER (WHERE complete AND cart) AS cart_visitors,
       COUNT(DISTINCT v) FILTER (WHERE complete AND bought) AS purchasing_visitors,
       COUNT(DISTINCT v) FILTER (WHERE complete AND ordered) AS ordered_visitors,
       COUNT(DISTINCT v) FILTER (WHERE complete AND bought AND NOT ordered) AS other_purchase_visitors
FROM horizons LEFT JOIN outcomes ON horizons.label = outcomes.label
GROUP BY horizons.label;
