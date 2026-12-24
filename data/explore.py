"""A first investigation using SQL and literal text search, with no model calls."""

import argparse

import duckdb

from data.collect import OUTPUT, ROOT


def load_delivery(db):
    for view, table in [
        ("orders", "orders"),
        ("order_reviews", "order_reviews"),
        ("documents", "review_documents"),
    ]:
        db.read_parquet(str(OUTPUT / f"{table}.parquet")).create_view(view)
    db.sql((ROOT / "delivery.sql").read_text()).create_view("deliveries")


def compare(db):
    return db.sql("""
        SELECT delivery,
               count(*) AS reviewed_orders,
               countif(review_score <= 2) AS low_ratings,
               round(100.0 * countif(review_score <= 2) / count(*), 1) AS low_pct,
               count(text) AS written_reviews
        FROM deliveries GROUP BY delivery ORDER BY delivery
    """).fetchall()


def search(db, term):
    # Parameters keep typed input separate from the SQL. This is literal search only.
    return db.execute(
        """
        SELECT doc_id, review_score, text FROM deliveries
        WHERE delivery = 'Late' AND review_score <= 2
          AND contains(strip_accents(lower(text)), strip_accents(lower(?)))
        ORDER BY doc_id LIMIT 3
    """,
        [term],
    ).fetchall()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--term", default="atraso", help="Portuguese search term")
    args = parser.parse_args()
    if not (OUTPUT / "profile.json").exists():
        parser.error("First run uv run python -m data.collect")
    with duckdb.connect() as db:
        load_delivery(db)
        print("Delivered orders with known dates and a rating (latest per order)")
        for label, orders, low, pct, written in compare(db):
            print(
                f"{label}: {low:,}/{orders:,} rated 1–2 stars ({pct}%). "
                f"{written:,} have text."
            )
        print(f"\nSample low ratings on late deliveries containing {args.term!r}:")
        matches = search(db, args.term)
        for doc_id, score, text in matches:
            print(f"[{doc_id}] {score}/5  {text}")
        if not matches:
            print("No literal matches. Try 'atraso' or 'demora'.")
