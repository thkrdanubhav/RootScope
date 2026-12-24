-- One row per purchase. Pre-aggregate one-to-many tables before joining.
CREATE TABLE facts AS
WITH items AS (
    SELECT i.order_id, sum(i.price) AS goods, sum(i.freight_value) AS freight,
           list(DISTINCT coalesce(t.product_category_name_english, p.product_category_name, 'unknown')) AS categories,
           list(DISTINCT i.seller_id) AS merchants
    FROM order_items i JOIN products p USING (product_id)
    LEFT JOIN product_category_name_translation t USING (product_category_name)
    GROUP BY i.order_id
), reviews AS (
    SELECT order_id, review_id, review_score AS score
    FROM order_reviews
    QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY review_answer_timestamp DESC, review_id) = 1
)
SELECT o.order_id, o.order_purchase_timestamp::DATE AS purchased,
       c.customer_state AS state, o.order_status AS status,
       i.goods, i.freight, i.categories, i.merchants, r.score, d.doc_id,
       CASE WHEN o.order_status = 'delivered' THEN
           o.order_delivered_customer_date::DATE - o.order_estimated_delivery_date::DATE
       END AS days_late
FROM orders o
JOIN customers c USING (customer_id)
LEFT JOIN items i USING (order_id)
LEFT JOIN reviews r USING (order_id)
LEFT JOIN review_documents d USING (order_id, review_id);

CREATE TABLE feedback AS
SELECT f.* EXCLUDE (score, doc_id), d.doc_id, (d.doc_id = f.doc_id) AS latest, d.review_score AS score, d.reviewed_at::DATE AS reviewed
FROM review_documents d JOIN facts f USING (order_id);
