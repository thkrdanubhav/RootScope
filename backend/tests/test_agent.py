"""Exercise LangGraph against the real warehouse with scripted and live decisions."""

import json
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app, get_engine
from investigator import generation
from investigator.agent import EXAMPLES, MAX_CALLS
from investigator.index import INDEX
from investigator.planning import Request
from investigator.warehouse import QueryError, checked, eligible, measure, warehouse

archive = pytest.mark.skipif(
    not (INDEX / "manifest.json").exists(), reason="Prepare the archive and index first"
)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM orders",
        "SELECT COUNT(*) FROM orders; SELECT 2",
        "COPY orders TO 'output.csv'",
        "SELECT COUNT(*) FROM read_csv('orders.csv')",
        "SELECT COUNT(*) FROM information_schema.tables",
        "SELECT COUNT(*) FROM orders JOIN payments USING (order_id)",
        "SELECT COUNT(*) FROM (SELECT * FROM orders)",
        "SELECT COUNT(*) FROM orders UNION SELECT COUNT(*) FROM orders",
        "SELECT COUNT(*), current_setting('threads') FROM orders",
        "SELECT COUNT(*) FROM orders LIMIT 200000",
        "SELECT * FROM orders",
        "SELECT order_id FROM orders",
        "SELECT COUNT(*) FROM orders WHERE state IN (SELECT state FROM orders)",
        "SELECT COUNT(*) FROM 'orders.csv'",
    ],
)
def test_read_only_aggregate_subset(sql):
    with pytest.raises(QueryError):
        checked(sql)


@archive
def test_database_isolation():
    with warehouse(get_engine().db, Request(question="Counts", state="SP")) as (
        db,
        count,
    ):
        assert count == 41746
        assert measure(db, "SELECT COUNT(*) FROM orders WHERE state <> 'SP'")[
            "rows"
        ] == [[0]]
        assert measure(db, "SELECT COUNT(DISTINCT state) FROM items")["rows"] == [[1]]
        assert measure(db, "SELECT COUNT(DISTINCT state) FROM payments")["rows"] == [
            [1]
        ]
        assert db.sql(
            "select current_setting('enable_external_access')"
        ).fetchone() == (False,)
        with pytest.raises(duckdb.Error):
            db.execute("CREATE TABLE scratch(value INTEGER)")
        with pytest.raises(QueryError):
            eligible(db, "TRUE); SELECT 123; --")
        with pytest.raises(QueryError):
            measure(db, "SELECT AVG(nonexistent) FROM orders")
        dates = measure(
            db, "SELECT purchased,COUNT(*) FROM orders GROUP BY 1 ORDER BY 1"
        )
        assert dates["truncated"] and len(dates["rows"]) == 100


@archive
def test_simultaneous_requests():
    service = get_engine()

    def snapshot(code):
        with warehouse(service.db, Request(question="orders", state=code)) as (db, _):
            return measure(db, "SELECT state, COUNT(*) FROM orders GROUP BY state")[
                "rows"
            ][0][0]

    with ThreadPoolExecutor(max_workers=3) as pool:
        states = ["SP", "RJ", "BA"]
        assert list(pool.map(snapshot, states)) == states


def script(monkeypatch, goal, *steps):
    calls = []
    replies = iter(
        [
            {"evidence": goal, "objective": "Check order data."},
            *[
                {
                    "action": action,
                    "input": arg,
                    "review_filter": condition[0] if condition else "",
                }
                for action, arg, *condition in steps
            ],
        ]
    )

    def respond(prompt, schema, system):
        calls.append(prompt)
        return next(replies)

    monkeypatch.setattr(generation, "ready", lambda: True)
    monkeypatch.setattr(generation, "respond", respond)
    return calls


@archive
def test_agent_repairs_sql_then_checks_answer(monkeypatch):
    calls = script(
        monkeypatch,
        "measurements",
        ("sql", "SELECT AVG(bad_column) FROM orders"),
        ("sql", "SELECT COUNT(*) FROM orders"),
        ("finish", "There were 99999 orders."),
        ("finish", "There were 41,746 orders."),
    )
    with TestClient(app) as client:
        result = client.post(
            "/api/investigate", json={"question": "Order volume", "state": "SP"}
        )
    assert result.status_code == 200
    data = result.json()
    assert data["mode"] == "agent" and data["headline"] == "There were 41,746 orders."
    assert "bad_column" in calls[2] and "error" in calls[2]
    assert "41746" in calls[3]
    assert "revision" in calls[4]
    assert len(data["results"]) == 1 and data["results"][0]["rows"] == [[41746]]


@archive
def test_combined_question_stream(monkeypatch):
    calls = script(
        monkeypatch,
        "both",
        ("reviews", "late delivery", "days_late > 0 AND score <= 2"),
        ("sql", "SELECT COUNT(*) FROM orders WHERE days_late > 0"),
        ("finish", "Reviewers describe delivery delays."),
    )
    monkeypatch.setattr(
        generation,
        "synthesize",
        lambda *args: ([{"source": 1, "text": "Delivery was late."}], "generated"),
    )
    with TestClient(app) as client:
        result = client.post(
            "/api/investigate/stream",
            json={"question": "Count late orders and show reviews", "state": "RJ"},
        )
    assert result.status_code == 200
    events = [json.loads(line) for line in result.iter_lines()]
    report = events[-1]["report"]
    assert report["trace"] == [e["step"] for e in events[:-1]]
    assert report["reviews"] and report["results"]
    assert all(
        row["state"] == "RJ" and row["days_late"] > 0 and row["score"] <= 2
        for row in report["reviews"]
    )
    assert "Delivery was late." in calls[2]
    assert report["findings"][0]["source"] == 1


@archive
def test_no_silent_fallback(monkeypatch):
    monkeypatch.setattr(generation, "ready", lambda: False)
    with TestClient(app) as client:
        assert (
            client.post("/api/investigate", json={"question": "Sales"}).status_code
            == 503
        )
        assert client.get("/health").status_code == 200
        script(monkeypatch, "unavailable")
        assert (
            client.post(
                "/api/investigate", json={"question": "Live outage?"}
            ).status_code
            == 422
        )
        calls = script(
            monkeypatch,
            "measurements",
            *[("sql", f"DROP TABLE bad_{i}") for i in range(MAX_CALLS)],
            ("unavailable", "No safe query."),
        )
        assert (
            client.post("/api/investigate", json={"question": "Counts"}).status_code
            == 422
        )
        assert len(calls) == MAX_CALLS + 1


@archive
@pytest.mark.skipif(not generation.ready(), reason="Local model stopped")
def test_live_quarterly_freight():
    service = get_engine()
    report = service.investigate(Request(question=EXAMPLES[0]))
    expected = service.db.sql("""SELECT quarter(purchased),round(avg(freight),2)
        FROM facts WHERE year(purchased)=2017 GROUP BY 1 ORDER BY 1""").fetchall()
    assert report["results"]
    assert any(
        len(result["rows"]) == 4
        and all(
            any(
                q in row
                and any(type(v) in (int, float) and round(v, 2) == avg for v in row)
                for row in result["rows"]
            )
            for q, avg in expected
        )
        for result in report["results"]
    )
