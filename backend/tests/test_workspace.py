"""Regression cases use real rows and, when available, fresh local generation."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app, get_engine
from investigator import generation
from investigator.engine import EXAMPLES
from investigator.generation import ready
from investigator.index import INDEX
from investigator.planning import Request, Unsupported, plan
from investigator.retrieval import redact

has_index = pytest.mark.skipif(
    not (INDEX / "manifest.json").exists(), reason="Build the review index first"
)


@pytest.mark.parametrize(
    "question",
    [
        "Why did UPI payments fail?",
        "Revenue in 2026?",
        "Show all weather data",
        "Why were sales low yesterday?",
        "What are profits?",
        "Sales last month",
        "Order volume in January",
    ],
)
def test_out_of_scope(question):
    with pytest.raises(Unsupported):
        plan(Request(question=question), [])


def test_filters_and_conflicts():
    request, mode, _ = plan(Request(question="Sales in São Paulo in June 2018"), [])
    assert (request.state, request.period, mode) == ("SP", "2018-06", "sales")
    with pytest.raises(Unsupported):
        plan(Request(question="Sales in São Paulo", state="RJ"), [])


def test_sensitive_text():
    assert "@" not in redact("Contact test@example.org or 123456789")
    assert "123456789" not in redact("Contact test@example.org or 123456789")


def test_api_boundaries():
    with TestClient(app) as client:
        for path in [
            "/data/raw/olist.zip",
            "/.local/index/vectors.npy",
            "/backend/app/main.py",
            "/docs/examples/payment-incident.json",
        ]:
            assert client.get(path).status_code == 404
        for payload in [
            {"question": " "},
            {"question": "a" * 400},
            {"question": "sales", "sql": "select 1"},
            {"question": "sales", "state": "XX"},
        ]:
            assert client.post("/api/investigate", json=payload).status_code == 422


@has_index
def test_late_orders_and_citations():
    with TestClient(app) as client:
        catalog = client.get("/api/catalog").json()
        assert catalog["orders"] == 99441 and catalog["reviews"] == 42687
        report = client.post("/api/standard", json={"question": EXAMPLES[0]}).json()
        assert [r["count"] for r in report["compare"]] == [3983, 8289]
        assert [r["value"] for r in report["compare"]] == [62.4, 9.3]
        assert len(report["chart"]["points"]) == 20
        for row in report["reviews"]:
            assert row["score"] <= 2
            assert row["contrast"] == (row["days_late"] <= 0)
            assert row["id"].endswith(row["order_id"])
        for item in report["findings"]:
            assert 1 <= item["source"] <= len(report["reviews"])


@has_index
def test_search_and_filters():
    with TestClient(app) as client:
        payload = {
            "question": "missing parts",
            "period": "2018",
            "rating": "low",
            "state": "SP",
        }
        result = client.post("/api/search", json=payload).json()
        assert 0 < len(result["reviews"]) <= 16
        assert all(
            r["state"] == "SP" and r["purchased"].startswith("2018") and r["score"] <= 2
            for r in result["reviews"]
        )
        assert len({r["id"] for r in result["reviews"]}) == len(result["reviews"])
        assert (
            client.post(
                "/api/search", json={"question": "delay", "category": "unknown);--"}
            ).status_code
            == 422
        )


@has_index
def test_sales_attribution():
    result = get_engine().standard(Request(question="Sales in June 2018"))
    change = result["change"]
    assert change["from"] == "2018-05" and change["to"] == "2018-06"
    assert abs(change["volume"] + change["basket"] - change["delta"]) < 0.02
    assert change["delta"] < 0 and len(result["chart"]["points"]) == 30


@has_index
def test_concurrent_filters():
    service = get_engine()

    def lookup(state):
        return service.lookup(Request(question="late delivery", state=state))["reviews"]

    states = ["SP", "RJ", "MG", "BA"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for state, rows in zip(states, pool.map(lookup, states), strict=True):
            assert rows and all(row["state"] == state for row in rows)


@has_index
def test_generation_guardrails(monkeypatch):
    service = get_engine()
    rows = service.lookup(Request(question="late delivery"))["reviews"][:1]
    rows[0]["contrast"] = False
    monkeypatch.setattr(generation, "ready", lambda: False)
    assert generation.synthesize(rows, service.search, "late delivery", True) == (
        [],
        "offline",
    )
    monkeypatch.setattr(generation, "ready", lambda: True)
    monkeypatch.setattr(
        generation, "respond", lambda *a: {"english": "All customers lost 500 orders."}
    )
    assert generation.synthesize(rows, service.search, "late delivery", True) == (
        [],
        "unverified",
    )
    assert not generation.validated(
        "The box arrived damaged.", {"text": "Produto quebrado"}, service.search
    )


@has_index
@pytest.mark.parametrize(
    "question",
    [*EXAMPLES, "How often were deliveries late?", "What was the average rating?"],
)
def test_each_investigation(question):
    report = get_engine().standard(Request(question=question))
    assert report["orders"] > 0 and report["chart"]["points"]
    assert report["reviews"]
    if "topic_check" in report:
        assert all(
            0 <= g["mentions"] <= g["n"] for g in report["topic_check"]["groups"]
        )


@has_index
@pytest.mark.skipif(not ready(), reason="Local model is stopped")
def test_uncached_generation():
    report = get_engine().standard(Request(question=EXAMPLES[0]), force=True)
    assert report["generation"] == "generated" and report["findings"]
    assert report["topic_check"]["topic"] == "delivery delays"
    for item in report["findings"]:
        source = report["reviews"][item["source"] - 1]
        assert generation.validated(item["text"], source, get_engine().search)


@has_index
@pytest.mark.parametrize(
    ("question", "key", "value"),
    [
        ("Sales by state", "SP", 5067633.16),
        ("Which categories led sales in 2017?", None, None),
        ("Which states have the most orders?", "SP", 41746),
        ("Which seller has the highest sales?", "4869f7a5", 226987.93),
    ],
)
def test_orders_and_sales_rankings(question, key, value):
    from investigator.metrics import measure

    service = get_engine()
    request, mode, _ = plan(Request(question=question), service.categories)
    data, _, _ = measure(service.db, request, mode)
    first = data["chart"]["points"][0]
    if key:
        assert first["key"].startswith(key)
        assert first["values"][0] == pytest.approx(value, abs=0.005)
    else:
        assert data["chart"]["unit"] == "currency"
        assert request.period == "2017"
