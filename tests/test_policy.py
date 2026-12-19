import json

import pytest
from fastapi.testclient import TestClient

from backend import policy_model, policy
from domain.projects import PROJECT_ANNOUNCEMENTS


PROJECT = next(iter(PROJECT_ANNOUNCEMENTS))
TEXT = "本次报名时间为10月15日8:00至10月24日18:00。"


@pytest.mark.parametrize(("quote", "number", "verified", "status"), [
    (TEXT, 1, True, "answered"),
    (TEXT, 1, False, "insufficient_evidence"),
    ("本次报名时间为10月16日8:00至10月24日18:00。", 1, True, "invalid_evidence"),
    (TEXT, 2, True, "invalid_evidence"),
    (None, 1, True, "insufficient_evidence"),
])
def test_policy_endpoint_checks_quote_and_project(monkeypatch, quote, number, verified, status):
    own = {"id": "own", "text": TEXT, "project": PROJECT, "title": "官方公告",
           "url": PROJECT_ANNOUNCEMENTS[PROJECT], "section": "报名", "page": 1}
    other = {**own, "id": "other", "project": "另一招录项目"}
    monkeypatch.setattr(policy, "search", lambda *args: {
        "results": [other, own], "effective_mode": "hybrid",
    })

    def select(question, project, candidates):
        assert project == PROJECT
        assert len(candidates) == 1
        excerpts = [{"quote": quote, "evidence": number}] if quote else []
        return json.dumps({"excerpts": excerpts})

    response = policy.answer_policy("何时报名", PROJECT, select, lambda *args: verified)
    assert response["status"] == status
    assert response["candidates"] == [own]
    expected = [{"quote": TEXT, "citation": own}] if status == "answered" else []
    assert response["excerpts"] == expected


def test_missing_model_preserves_candidates(monkeypatch):
    row = {"project": PROJECT, "title": "公告", "section": "报名", "text": TEXT}
    monkeypatch.setattr(policy, "search", lambda *args: {"results": [row], "effective_mode": "keyword"})
    monkeypatch.delenv("GROUP8_POLICY_MODEL", raising=False)
    response = policy.answer_policy("何时报名", PROJECT, policy_model.select_excerpts, policy_model.verify_excerpts)
    assert response["status"] == "generator_unavailable"
    assert response["candidates"] == [row]


def test_invalid_generation_can_only_fall_back_to_verified_original_text(monkeypatch):
    row = {"project": PROJECT, "title": "报考指南", "section": "报名", "id": "p1",
           "text": "报名时间为11月12日上午9时。"}
    monkeypatch.setattr(policy, "search", lambda *args: {"results": [row], "effective_mode": "hybrid"})
    invalid = lambda *args: "not-json"
    accepted = policy.answer_policy("报名时间", PROJECT, invalid, lambda *args: True)
    rejected = policy.answer_policy("报名时间", PROJECT, invalid, lambda *args: False)
    assert accepted["excerpts"] == [{"quote": row["text"], "citation": row}]
    assert rejected["status"] == "invalid_evidence"
    assert rejected["excerpts"] == []
