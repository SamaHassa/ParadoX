import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import recovery_plan_service as service

client = TestClient(app)

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample_decision.json"
DECISION = json.loads(SAMPLE.read_text(encoding="utf-8"))
URL = "/api/v1/decisions/MAT-009/recovery-plan"


@pytest.fixture(autouse=True)
def clean_cache():
    service._CACHE.clear()
    yield
    service._CACHE.clear()


def post(**overrides):
    body = {"decision_data": DECISION, "use_llm": False}
    body.update(overrides)
    return client.post(URL, json=body)


def fake_llm_returning_valid_json():
    """A fake LLM that answers with valid JSON built from the real facts, and counts its calls."""
    facts = service.build_facts(DECISION)
    answer = json.dumps({
        "summary": "Short explanation.",
        "why_chosen": ["It protects the most profit."],
        "alternatives": [{"plan_name": a["plan_name"], "trade_off": "Costs more.", "prefer_if": "Stock is short."}
                         for a in facts["alternatives"]],
        "risks": ["Supplier delay."],
        "reviewer_note": "Check the supplier lead time.",
    })
    calls = []

    def call(prompt):
        calls.append(prompt)
        return answer

    return call, calls


# ---- basic behaviour (no LLM) ----
def test_returns_plan_without_llm():
    r = post()
    assert r.status_code == 200
    plan = r.json()["recovery_plan"]
    assert r.json()["material_id"] == "MAT-009"
    assert plan["generated_by"] == "fallback_template"
    assert plan["summary"] and plan["actions"] and plan["alternatives"]


def test_arabic_language_is_accepted():
    assert post(language="ar").json()["recovery_plan"]["language"] == "ar"


# ---- errors use the contract shape ----
def test_material_mismatch():
    r = client.post("/api/v1/decisions/MAT-001/recovery-plan",
                    json={"decision_data": DECISION, "use_llm": False})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "BAD_REQUEST"


def test_incomplete_package_is_validation_error_not_500():
    r = client.post(URL, json={"decision_data": {"material_id": "MAT-009"}, "use_llm": False})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unsupported_language_is_rejected():
    assert post(language="fr").status_code == 422


# ---- LLM path (faked: no network, no API key) ----
def test_llm_answer_is_used_and_cached(monkeypatch):
    call, calls = fake_llm_returning_valid_json()
    monkeypatch.setattr(service, "_default_llm", lambda: (call, "fake-model"))

    first = post(use_llm=True).json()["recovery_plan"]
    second = post(use_llm=True).json()["recovery_plan"]

    assert first["generated_by"] == "llm:fake-model"
    assert second["generated_by"] == "llm:fake-model"
    assert len(calls) == 1            # second request came from the cache


def test_refresh_asks_the_llm_again(monkeypatch):
    call, calls = fake_llm_returning_valid_json()
    monkeypatch.setattr(service, "_default_llm", lambda: (call, "fake-model"))

    post(use_llm=True)
    post(use_llm=True, refresh=True)
    assert len(calls) == 2


def test_changed_decision_does_not_reuse_old_explanation(monkeypatch):
    call, calls = fake_llm_returning_valid_json()
    monkeypatch.setattr(service, "_default_llm", lambda: (call, "fake-model"))

    post(use_llm=True)
    changed = deepcopy(DECISION)
    changed["allocation"][0]["units"] += 1
    post(use_llm=True, decision_data=changed)
    assert len(calls) == 2


def test_broken_llm_falls_back_instead_of_failing(monkeypatch):
    def broken(prompt):
        raise RuntimeError("rate limit")

    monkeypatch.setattr(service, "_default_llm", lambda: (broken, "fake-model"))
    plan = post(use_llm=True).json()["recovery_plan"]
    assert plan["generated_by"] == "fallback_template"
    assert "rate limit" in plan["llm_error"]


def test_llm_invented_numbers_are_reported(monkeypatch):
    facts = service.build_facts(DECISION)
    answer = json.dumps({
        "summary": "Saves 987654 dollars.",
        "why_chosen": ["x"],
        "alternatives": [{"plan_name": a["plan_name"], "trade_off": "t", "prefer_if": "p"}
                         for a in facts["alternatives"]],
        "risks": ["r"], "reviewer_note": "n",
    })
    monkeypatch.setattr(service, "_default_llm", lambda: ((lambda prompt: answer), "fake-model"))
    plan = post(use_llm=True).json()["recovery_plan"]
    assert "987654" in plan["unverified_numbers"]