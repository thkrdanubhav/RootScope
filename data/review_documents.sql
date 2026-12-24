-- Keep original language and accents. Collapse line breaks and repeated whitespace.
WITH comments AS (
    SELECT *,
        trim(regexp_replace(
            concat_ws(' ', review_comment_title, review_comment_message),
            '[\s\p{Z}]+', ' ', 'g'
        )) AS body
    FROM order_reviews
)
SELECT
    'olist:' || review_id || ':' || order_id AS doc_id,
    review_id,
    order_id,
    review_score,
    review_answer_timestamp AS reviewed_at,
    body AS text
FROM comments
WHERE body <> ''
ORDER BY doc_id
