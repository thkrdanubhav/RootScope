-- One vote per order. In case of a repeat review, use the latest response.
WITH latest AS (
    SELECT order_id, review_id, review_score
    FROM order_reviews
    QUALIFY row_number() OVER (
        PARTITION BY order_id
        ORDER BY review_answer_timestamp DESC, review_id
    ) = 1
)
SELECT
    o.order_id,
    r.review_score,
    d.doc_id,
    d.text,
    CASE WHEN o.order_delivered_customer_date::DATE > o.order_estimated_delivery_date::DATE
         THEN 'Late' ELSE 'On time or early' END AS delivery
FROM orders AS o
JOIN latest AS r USING (order_id)
LEFT JOIN documents AS d USING (order_id, review_id)
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_estimated_delivery_date IS NOT NULL
