# Lesson 5 — Let the question determine the next step

Open **New investigation** and ask **Compare average freight by quarter in 2017.** Then open **SQL** and **Investigation steps**.

This question needs four groups. A prewritten monthly sales chart would answer a different question. The new path gives the model a description of the available tables and lets it choose the grouping, filters and calculation.

## What each part does

- **Qwen3 4B Instruct** reads the question, plans the evidence, proposes a query or search, reads the observations and writes the answer. Ollama runs it locally.
- **LangGraph** keeps the plan, completed searches, results and errors together for one investigation. Its conditional edges determine which Python function runs next based on the model’s action.
- **SQLGlot** parses a proposed query into a tree. The application checks that tree and generates DuckDB SQL from the accepted structure.
- **DuckDB** calculates on real records. It does the counting and arithmetic.
- **Multilingual MiniLM and BM25** match ideas and words in the original comments. The application keeps the link between each selected review and its source.

## Follow a question

1. [The API](../backend/app/main.py) accepts a question and optional filters. The browser reads newline-delimited JSON from `/api/investigate/stream`. The ordinary `/api/investigate` route returns just the completed report.
2. [The warehouse](../investigator/warehouse.py) applies the selected filters first and builds an isolated database. This matters when someone chooses SP in the form and the generated query forgets the state. Only SP orders are available to that query.
3. [The graph](../investigator/agent.py) starts with a planning call. The model chooses measurements, comments, both or unavailable. The last choice gives a brief explanation and ends the request.
4. The decision node passes the question, objective and observations to the model. The response has a constrained JSON shape. The model supplies the SQL or the search phrase and an optional condition for the review cohort.
5. A tool returns observations to the decision node. Errors go back too. A query with an unknown column can be rewritten. After the required evidence has arrived, the agent can investigate further, answer or report insufficient data.
6. The final check compares numeric tokens against the question, chosen period and returned values, allowing two-decimal rounding. An unrecognized number can trigger a revision. If it remains, the app withholds the summary and shows the results.

```mermaid
flowchart LR
  Start --> Plan --> Decide
  Decide -->|query| SQL[Check and run SQL]
  Decide -->|search| Reviews[Retrieve and cite reviews]
  SQL -->|rows or error| Decide
  Reviews -->|examples or error| Decide
  Decide -->|answer| Check[Check numbers]
  Check -->|revise| Decide
  Check --> Report
  Plan -->|unavailable| Stop
  Decide -->|insufficient evidence| Stop
```

## Check the answer independently

A correct query for the opening question can look like this. The model may use different aliases or an equivalent date range.

```sql
SELECT QUARTER(purchased) AS quarter_number,
       ROUND(AVG(freight), 2) AS average_freight
FROM orders
WHERE YEAR(purchased) = 2017
GROUP BY 1
ORDER BY 1
```

| Quarter | Average freight per order with a recorded amount |
| --- | ---: |
| 1 | R$ 21.99 |
| 2 | R$ 21.85 |
| 3 | R$ 22.16 |
| 4 | R$ 22.31 |

Quarter two had the lowest average. Quarter four had the highest. Averaging the freight column of the items table would give a different answer because some orders have multiple items.

## Try a question that needs two tools

Ask **Compare average ratings for late and on-time deliveries and include examples from customer reviews.** Look for a grouped query over rated deliveries and a search of the review index. Either tool can run first. For all dates and states the mean scores are 2.27 for late deliveries and 4.29 for on-time or early deliveries. Read the comments to understand individual experiences. A few quotations cannot establish how common an issue is or prove what caused the ratings.

The review tool searches orders whose latest rating has text. It can narrow this set with a checked condition on the orders table. The dedicated Review search page includes earlier comments too. The index and ranking algorithm are described in [Lesson 4](04-retrieval.md).

## Tables and limits

| Table | One row represents | Examples of fields |
| --- | --- | --- |
| orders | One purchase | freight, sales, delivery_days, days_late, delivery_group, score |
| items | One item | category, seller_id, price, freight, sales |
| payments | One payment record | payment_type, payment_installments, payment_value |

All three include order_id, purchased, state, status, days_late and score. Use count of distinct orders when calculating order counts on the other tables. Sales means delivered goods excluding freight. Category selection in the form includes whole orders containing that category. For a breakdown of sales by category, sum sales on the items table.

The temporary database opens read-only with external access disabled and a locked configuration. The query checker permits a single aggregate SELECT over one table. It rejects writes, table functions, joins, nested queries and unsupported expressions. The review tool uses a separate fixed projection of document IDs. Queries have a four-second interrupt timer, one worker and a 128 MB database memory setting. Up to 100 result rows reach the report. The model receives a shorter preview. The graph allows five tool or revision steps. The temporary database is removed when the request ends.

A syntactically valid query can still count the wrong thing. A summary can associate a correct value with the wrong group. Review the SQL and rows, especially for multi-part questions. The local service is for a single user on loopback.

## Run the checks

```sh
uv run --locked python -m pytest -q backend/tests/test_agent.py
uv run --locked python -m investigator.evaluate_agent
```

The first command checks isolation, query validation, the tool loop and a live quarterly calculation when the model is available. Scripted decisions make error paths reproducible. The second command runs example questions against the local model. It checks selected result values, review links and an unsupported question. These are development fixtures. They cannot establish accuracy on unseen questions or validate the wording of every answer.
