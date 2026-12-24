# RootScope

Investigate orders, sales, delivery performance and customer feedback in Olist’s Brazilian retail archive. Select a period, state or product category. Inspect the calculation, trace a summary to its original review and export the report with its evidence.

## Start on a Mac

Double-click **Start RootScope.command** in this folder. Keep its terminal open while you work. Open [RootScope](http://127.0.0.1:8000/) if the browser does not open automatically. Press Control+C in the launcher terminal to stop the services it started.

The equivalent terminal command, from this folder, is:

```sh
./Start\ RootScope.command
```

Install Python 3.13, uv, curl and Ollama before starting a fresh checkout. The dataset, search index and model weights are kept locally and excluded from Git. The launcher uses the Python lockfile, verifies the index and obtains missing resources on first use. Allow about 4 GB for the environment, data and cached models. The first installation requires internet access. Normal questions run on this machine and require no external API key.

Use `uv run python run.py --no-browser` to start without opening a tab, or `uv run python run.py --prepare` to install resources only. The web service and local model listener bind to loopback on ports 8000 and 11548.

## Try these investigations

Use **New investigation** to ask a question in everyday language. A local Qwen3 4B Instruct model chooses the evidence and writes SQL. A LangGraph workflow sends query results, retrieval results and errors back to the model so it can decide what to do next. The interface shows each completed step as it runs.

| Ask | Inspect |
| --- | --- |
| Compare average freight by quarter in 2017. | Open SQL to inspect the grouping and year filter. |
| Which five states placed the most orders in July 2018? | Check the order counts and ranking. |
| Compare median delivery days in SP and RJ for 2017. | Check that the query measures elapsed time from purchase to arrival. |
| Compare average ratings for late and on-time deliveries and include examples from customer reviews. | Check the calculated comparison and follow the review citations. |
| What do customers say about damaged products? | Compare the English readings with their Portuguese sources. |

**Review search** accepts free text in English and Portuguese. Try “missing parts” or “cor errada”. **Standard reports** in the sidebar preserve the earlier predefined charts and calculations, including sales attribution and comparison searches. Editing a question opens a new agent investigation.

## Scope and interpretation

- The archive covers 99,441 orders from September 2016 through October 2018. Boundary months are sparse. Purchase dates determine the reporting period. Full-period trend charts in the standard reports focus on January 2017 through August 2018.
- Each investigation uses a filtered read-only database. The SQL tool supports aggregate queries over orders, items or payments. Each query uses one table. Joins, subqueries, writes and external reads are unavailable. The model can choose the wrong measure or misinterpret the results. Inspect the actual SQL, preview limits and values before relying on the answer.
- Sales are the item prices of delivered orders in Brazilian reais. Freight and undelivered orders are excluded. Refunds and net profit cannot be reconstructed. A category filter selects whole orders containing that category. Grouped merchandise is allocated by item.
- A late delivery occurred after the promised calendar date. The latest review per order is used for rating comparisons. Review search covers all 42,687 written responses. Some customers reviewed an order before it arrived.
- Review snippets are illustrative. Word counts include praise, negations and complaints. Similarity and wording checks reduce unsupported summaries but cannot prove a translation is correct. Review the numbered sources. Correlation alone does not identify a cause.
- Reports use real Olist records. The fictional exercise in Lesson 2 is separate. The dataset contains no live traffic, payment outage logs or deployment events.

## Learn the implementation

1. [Follow an HTTP request](docs/01-first-request.md)
2. [Check a structured response against its sources](docs/02-evidence.md)
3. [Prepare the Olist tables and review collection](docs/03-collect-data.md)
4. [Trace hybrid retrieval, local generation and evaluation](docs/04-retrieval.md)
5. [Trace the LangGraph workflow and check generated SQL](docs/05-agent.md)

FastAPI serves the workspace and investigation endpoints. [API documentation](http://127.0.0.1:8000/docs) is available while the launcher is running. The core investigation code is independent of the web framework.

| Location | Purpose |
| --- | --- |
| `data/` | Verified downloads, table conversion, original CSV files and compressed Parquet data |
| `investigator/` | Planning, SQL, hybrid retrieval, comparison searches, generation and evaluation |
| `frontend/` | Browser interface and charts with no build step |
| `backend/` | API and integration tests |
| `.local/` | Downloaded model weights, local index and cached review summaries |
| `docs/` | Lessons, source examples and measured retrieval results |

## Verify or rebuild

From the project folder, with the local engine running, use the following commands.

```sh
uv run --locked python -m pytest -q -W error
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m investigator.evaluate
uv run --locked python -m investigator.evaluate_agent
```

The live generation test bypasses cached text. It skips when the local engine is stopped. Data and index checks skip if the corresponding resources have not been prepared. Stop the app before refreshing the archive or index, then restart it.

```sh
uv run --locked python -m data.collect
uv run --locked python -m investigator.index
```

If the archive download is unavailable, put the original Kaggle ZIP in `data/raw/olist.zip` and run the collector. File checksums must match the recorded release. When the model process is unavailable, standard reports and review search remain available. Restart the launcher to restore new investigations.

## Data and privacy

[Olist’s Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) is provided under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Local derivatives include type conversions, whitespace normalization, vector representations and English summaries. Preserve attribution and applicable licensing conditions when sharing. The code repository excludes local downloads, indexes and model weights.

The browser retains the last five questions in local storage. Clear them in Data & methods. Local summary caches can be regenerated. Review text may contain personal details despite basic masking. Check exports before sharing. The local server has no account system and is intended for a single user on loopback.
