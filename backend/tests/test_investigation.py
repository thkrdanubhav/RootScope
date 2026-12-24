import json

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from investigator.baseline import SAMPLE, build_prompt, validate_report


@pytest.fixture
def case():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def test_lesson_is_separate_from_real_app(case):
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/sample.json").status_code == 404
    assert validate_report(case["report"], case["evidence"]).verdict == "likely"


def test_prompt_withholds_answer_and_missing_payment_logs(case):
    prompt = build_prompt(case["question"], case["evidence"][::2])
    assert case["question"] in prompt
    assert case["report"]["headline"] not in prompt
    assert "64%" not in prompt


def test_cannot_cite_missing_payment_logs(case):
    with pytest.raises(ValueError, match="Unknown sources"):
        validate_report(case["report"], case["evidence"][::2])


def test_every_claim_needs_evidence(case):
    case["report"]["claims"][0]["sources"] = []
    with pytest.raises(ValueError, match="sources"):
        validate_report(case["report"], case["evidence"])


def test_inconclusive_report(case):
    answer = {
        "verdict": "insufficient",
        "headline": "The cause is unclear",
        "claims": [
            {"text": "Revenue fell while traffic held steady.", "sources": [1, 3]}
        ],
        "next_check": "Check payment failure rates by method.",
    }
    assert validate_report(answer, case["evidence"][::2]).verdict == "insufficient"
