-- MySQL 8. Run in olist_ecommerce. One row per approval month; no order or customer IDs leave the query.
WITH dev_orders AS (
    SELECT order_id, DATE_FORMAT(order_approved_at, '%Y-%m') AS approval_month,
           order_approved_at AS approval, DATE_ADD(order_approved_at, INTERVAL 60 DAY) AS deadline,
           order_delivered_customer_date AS delivered, order_estimated_delivery_date AS promised
    FROM orders
    WHERE order_purchase_timestamp <= order_approved_at
      AND ((order_approved_at >= '2017-12-01' AND order_approved_at < '2018-01-01')
        OR (order_approved_at >= '2018-02-01' AND order_approved_at < '2018-03-01')
        OR (order_approved_at >= '2018-04-01' AND order_approved_at < '2018-05-01'))
), review_clock AS (
    SELECT r.order_id, MAX(r.review_answer_timestamp IS NULL) AS unpositionable,
           MIN(CASE WHEN r.review_answer_timestamp < '2018-07-01'
                    THEN r.review_answer_timestamp END) AS first_answer
    FROM order_reviews r JOIN dev_orders o ON o.order_id = r.order_id
    GROUP BY r.order_id
), window_reviews AS (
    SELECT r.order_id, r.review_id, r.review_score, r.review_creation_date, r.review_answer_timestamp, c.first_answer,
           COUNT(*) OVER (PARTITION BY r.order_id, r.review_id) AS id_copies
    FROM order_reviews r
    JOIN dev_orders o ON o.order_id = r.order_id
    JOIN review_clock c ON c.order_id = r.order_id
    WHERE r.review_answer_timestamp < '2018-07-01' AND r.review_answer_timestamp <= o.deadline
), review_quality AS (
    SELECT order_id, SUM(review_answer_timestamp = first_answer) AS first_count,
           MAX(CASE WHEN review_answer_timestamp = first_answer THEN review_score END) AS first_score,
           MAX(review_id IS NULL OR review_id = '' OR id_copies > 1
               OR review_score IS NULL OR review_score NOT IN (1,2,3,4,5)
               OR review_creation_date IS NULL OR review_creation_date > review_answer_timestamp) AS bad
    FROM window_reviews GROUP BY order_id
), order_states AS (
    SELECT o.approval_month, o.delivered, c.first_answer, DATEDIFF(o.delivered, o.promised) AS late_days,
           CASE WHEN c.unpositionable = 0 AND q.bad = 0 AND q.first_count = 1
                   AND o.deadline < '2018-07-01' AND c.first_answer > o.approval AND c.first_answer <= o.deadline
                THEN q.first_score END AS stars,
           CASE WHEN o.delivered IS NULL THEN 'no_delivery_timestamp'
                WHEN o.delivered < o.approval THEN 'delivery_before_approval'
                WHEN o.delivered >= o.deadline THEN 'delivery_at_or_after_h60'
                WHEN o.promised IS NULL THEN 'no_promised_date'
                WHEN c.unpositionable = 1 THEN 'unpositionable_answer_clock'
                WHEN c.first_answer <= o.delivered THEN 'answer_at_or_before_delivery'
                ELSE 'eligible_at_delivery' END AS delivery_state
    FROM dev_orders o
    LEFT JOIN review_clock c ON c.order_id = o.order_id
    LEFT JOIN review_quality q ON q.order_id = o.order_id
), outcomes AS (
    SELECT approval_month, delivery_state, delivery_state = 'eligible_at_delivery' AS eligible,
           COALESCE(stars IN (1,2), 0) AS low_star, COALESCE(stars IN (4,5), 0) AS high_star,
           COALESCE(stars = 3, 0) AS neutral, stars IS NULL AS unknown_star, late_days,
           TIMESTAMPDIFF(SECOND, delivered, first_answer) AS remaining_seconds
    FROM order_states
)
SELECT approval_month, COUNT(*) AS approval_orders, SUM(low_star) AS approval_low,
       SUM(eligible) AS delivery_opportunities, SUM(eligible * low_star) AS eligible_low,
       SUM(eligible * high_star) AS eligible_high, SUM(eligible * neutral) AS eligible_neutral,
       SUM(eligible * unknown_star) AS eligible_unknown,
       SUM((delivery_state = 'answer_at_or_before_delivery') * low_star) AS low_already_answered,
       SUM((delivery_state = 'no_delivery_timestamp') * low_star) AS low_no_delivery,
       SUM((delivery_state = 'delivery_before_approval') * low_star) AS low_before_approval,
       SUM((delivery_state = 'delivery_at_or_after_h60') * low_star) AS low_after_window,
       SUM(CASE WHEN eligible AND late_days > 0 THEN low_star + high_star ELSE 0 END) AS late_known,
       SUM(CASE WHEN eligible AND late_days > 0 THEN low_star ELSE 0 END) AS late_low,
       SUM(CASE WHEN eligible AND remaining_seconds > 0 AND remaining_seconds <= 3600 THEN low_star ELSE 0 END) AS low_in_one_hour,
       SUM(CASE WHEN eligible AND remaining_seconds > 3600 AND remaining_seconds <= 86400 THEN low_star ELSE 0 END) AS low_in_rest_of_day,
       SUM(CASE WHEN eligible AND remaining_seconds > 86400 AND remaining_seconds <= 259200 THEN low_star ELSE 0 END) AS low_in_days_two_three,
       SUM(CASE WHEN eligible AND remaining_seconds > 259200 THEN low_star ELSE 0 END) AS low_after_three_days
FROM outcomes
GROUP BY approval_month
ORDER BY approval_month;
