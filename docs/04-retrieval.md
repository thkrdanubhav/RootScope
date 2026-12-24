# Lesson 4 — From a question to its evidence

Open **Delivery & ratings** under **Standard reports**. This lesson follows the predefined report. For new questions, [Lesson 5](05-agent.md) covers the LangGraph workflow and generated SQL.

## 1. Measure a defined population

[The planner](../investigator/planning.py) identifies a delivery and ratings comparison. It validates explicit filters and detects state, category and date mentions. The question does not become executable SQL.

[The order table](../investigator/facts.sql) aggregates items before joining reviews. The latest review gives each order one vote. A second table keeps all written feedback. [The measurement](../investigator/metrics.py) calculates low-rating shares. Compare 3,983 out of 6,381 late orders with 8,289 out of 89,443 orders delivered on time or early. The two denominators matter.

For sales, [the change calculation](../investigator/diagnosis.py) uses the previous month’s average basket value to measure the volume effect. It assigns the remainder to the change in average basket value. The two effects sum to the total change before rounding. This is an arithmetic decomposition, not proof of an underlying cause.

## 2. Retrieve comments

[The index builder](../investigator/index.py) encodes each short review with [multilingual MiniLM](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2) using a pinned quantized ONNX export. It averages token vectors while excluding padding, then normalizes the resulting 384 numbers. Repeated text is encoded once but keeps each document identity. Fingerprints protect the mapping between the sorted document IDs and the saved matrix.

[The search engine](../investigator/retrieval.py) applies the eligibility filter before ranking. The vector score is the dot product of two unit vectors. At this scale an exact scan is fast enough and requires no external database. The second retriever uses BM25 to reward matching terms according to their rarity and frequency while adjusting for length. A small vocabulary expands common English complaints to Portuguese.

The two top-120 lists are combined using reciprocal rank fusion. A document at position one contributes 1/45 per list. The reranker also considers cosine similarity, normalized lexical score and repetition. A diversity penalty reduces near copies. Scores are ranking signals, not probabilities.

## 3. Check alternatives

[The coordinator](../investigator/engine.py) first retrieves low ratings on late purchases. It also looks for product issues in poorly rated orders that arrived on time. Those records are marked as comparisons. The search for a counterexample is deliberate and cannot estimate how often a problem occurred.

[The follow-up tool](../investigator/checks.py) offers the local model a restricted list of topics actually mentioned in retrieved comments. If only one is available, it uses that topic directly. DuckDB counts the chosen word stems across the latest written reviews in the selected purchase filters. Inspect the exact expressions in Calculation. A positive review can mention a delay that never happened, so interpret this as a mention rate.

## 4. Generate and verify

[The local generator](../investigator/generation.py) runs Qwen3 4B Instruct through Ollama. It receives one review at a time for a short English rendering. The application attaches the source ID, checks for unsupported details and compares the result against the source vector. It tries another retrieved record when a rendering fails. It never asks the generator to calculate sales or invent source references. If no rendering passes, inspect the original comments.

Cache hits reuse validated text. The uncached test forces a fresh generation. A high similarity score can still miss negation or ambiguous product names. Read the original when a decision depends on a specific claim.

## 5. Measure retrieval

Run `uv run python -m investigator.evaluate`. The [test queries](../investigator/evaluate.py) pair twelve English and Portuguese phrases with specific known relevant review IDs. The [results](retrieval-results.json) include each first-match rank. A null rank means none of the designated records appeared in the first ten.

| Method | Queries with a known match in the first ten | Mean reciprocal rank at ten |
| --- | ---: | ---: |
| BM25 without expansion | 3 of 12 | 0.167 |
| Dense vectors | 5 of 12 | 0.319 |
| Hybrid with expansion and reranking | 10 of 12 | 0.508 |

The first relevant result at rank two contributes 0.5 to reciprocal rank. A miss contributes zero. The examples were selected during development and other valid results are unjudged. This small regression set illustrates changes in retrieval. It cannot estimate accuracy over all questions or evaluate summary faithfulness.
