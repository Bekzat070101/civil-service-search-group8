import json

from fastapi.testclient import TestClient

from backend import job_intent, policy_model
from backend.app import app
from domain.projects import source_config


def test_position_suggestion_only_returns_explicit_supported_fields(monkeypatch):
    monkeypatch.setattr(job_intent, "chat", lambda *args: json.dumps({
        "keyword": "财会", "location": "上海", "degree": "本科", "major": "法学",
    }))
    result = TestClient(app).post("/api/positions/suggest", json={
        "question": "2026京考，本科法学，想找财会职位",
    })
    assert result.json()["filters"] == {
        "keyword": "财会", "degree": "本科", "major": "法学",
        "project": source_config("beijing_2026")["project"]["name"],
    }


def test_ambiguous_intent_does_not_call_model(monkeypatch):
    def unexpected(*args):
        raise AssertionError("不应把选择条件交给单值筛选")

    monkeypatch.setattr(job_intent, "chat", unexpected)
    assert job_intent.suggest_filters("北京或上海的职位") == {}
    assert job_intent.suggest_filters("本科法学，硕士统计") == {}


def test_model_disabled_leaves_standard_position_api_available(monkeypatch):
    monkeypatch.delenv("GROUP8_POLICY_MODEL", raising=False)
    assert job_intent.chat is policy_model.chat
    client = TestClient(app)
    response = client.post("/api/positions/suggest", json={"question": "查本科职位"})
    assert response.status_code == 503
    assert client.get("/").status_code == 200
