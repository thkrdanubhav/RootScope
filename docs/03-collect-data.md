# Lesson 3 — Give RootScope real evidence

**Question** — Are late deliveries more likely to receive low ratings? What do the customers actually say?

Try the commands below from the RootScope folder. They run locally without a web server or model key. The first import needs an internet connection and curl. A cached copy is already on this machine.

```sh
uv sync --locked
uv run python -m data.collect
uv run python -m data.explore --term atraso
```

## 1. Choose a source that can answer the question

We used Olist's [Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), released under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The purchase dates span 4 September 2016 through 17 October 2018. Monetary amounts are in Brazilian reais. Reviews are primarily in Portuguese.

The order ID connects a delivery promise to the actual delivery date and a customer's feedback. This lets us study delivery performance and satisfaction together. The payment records do not contain a failed-attempt history or gateway logs. The UPI outage in Lesson 2 is a separate fictional example.

The local conversions and review documents are derived from Olist. Keep attribution, noncommercial use and share-alike conditions in mind when sharing adaptations. The downloaded files and derived data stay out of Git. Run the collector to reproduce them. Review text is free-form and may include personal details. Keep it local and check for sensitive information before publishing examples or using an external model.

## 2. Understand what a row represents

Open [the generated profile](../data/processed/profile.json). The collector measures these counts after conversion.

| Table | Rows | What one row represents |
| --- | ---: | --- |
| orders | 99,441 | One order with purchase time, status and shipping milestones |
| order_items | 112,650 | One item in an order, linked to a product and a seller |
| order_payments | 103,886 | One payment record, possibly part of a split payment |
| order_reviews | 99,224 | One review response, sometimes just a rating |
| customers | 99,441 | An order's customer record. There are 96,096 distinct customer IDs across purchases using customer_unique_id |
| products | 32,951 | A product and its attributes |
| sellers | 3,095 | A seller |
| geolocation | 1,000,163 | A recorded location for a postcode prefix. Prefixes repeat |
| product_category_name_translation | 71 | A Portuguese category and English translation |

The 1,550,922 source rows include 550,759 rows outside geolocation. Counting all rows as sales would inflate the scale of the business.

**Try this mentally.** An order has two items and two payments. Joining both tables directly on order_id creates four rows. Summing payment amounts would count the money twice. Aggregate each table to one row per order before combining totals.

## 3. Follow the collector

Read [collect.py](../data/collect.py) from the bottom up. The function named `collect` calls the steps in order.

1. **Download and verify.** The first run stores the Kaggle archive in `data/raw/olist.zip`. Later runs reuse it. A SHA-256 checksum is a fingerprint of the contents of a file. We recorded [the nine fingerprints](../data/olist_checksums.json) from the original download. A changed file stops the import for inspection. The extracted CSVs in `data/raw/olist/` are regenerated from the archive on every run.
2. **Convert.** DuckDB is a SQL engine running inside Python. It reads the CSVs and writes compressed Parquet files under `data/processed/`. Parquet stores columns with their data types. A query can read just the two dates it needs. Prices use exact decimal cents. Postal prefixes stay as text.
3. **Prepare review documents.** [The SQL](../data/review_documents.sql) combines the title and body, normalizes whitespace and preserves accents. Of the 99,224 ratings, 56,537 have no written content. We keep them for statistics. The other 42,687 become searchable documents. The median length is only 53 characters, so each review stays whole.
4. **Check identity.** A review ID can appear on more than one order. The combination of review ID and order ID is unique in this snapshot. A citation like `olist:<review_id>:<order_id>` points back to one source. Checks also catch missing orders and empty documents.

A document has text plus metadata. The text is what we'll search. The metadata lets us filter by time or rating, join to order data and trace a result back to its source. Two people can write the same comment, so we keep both records.

## 4. Reproduce the first investigation

Read [delivery.sql](../data/delivery.sql) alongside [explore.py](../data/explore.py). We count only delivered orders with both dates and a rating. We use the latest response per order. Delivery on the promised calendar day counts as on time, even if the recorded hour is after midnight. A left join keeps ratings that have no written text.

| Delivery | Reviewed orders | One or two stars | Share |
| --- | ---: | ---: | ---: |
| Late | 6,381 | 3,983 | 62.4% |
| On time or early | 89,443 | 8,289 | 9.3% |

For late orders, divide 3,983 by 6,381 and multiply by 100. The on-time group is much larger, so it has more low ratings in absolute terms even though its rate is much lower.

The association is strong. It does not isolate the cause. One retrieved reviewer reports both a delay and a printer cartridge that failed to work. The review may also have been written before the package arrived. Avoid attributing every negative rating to shipping.

## 5. Discover a problem that retrieval can solve

Run the same search in English and Portuguese.

```sh
uv run python -m data.explore --term delay
uv run python -m data.explore --term atraso
uv run python -m data.explore --term demora
```

The command searches only low-rated, late deliveries. It prints up to three examples in stable ID order. This is a literal substring search. It ignores case and accents, but has no knowledge of meaning. The English search for “delay” finds nothing in this group. The Portuguese search for “atraso” returns relevant examples. They illustrate complaints and cannot estimate how common each cause is.

**Compare retrieval.** Run `uv run python -m investigator.evaluate` to compare keywords, embeddings and hybrid search. The [retrieval guide](04-retrieval.md) explains how to interpret the scores.

To verify the local snapshot and the rest of the project, run `uv run python -m pytest -q`. The full dataset check skips on machines that have not yet run the collector.
