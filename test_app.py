from fastapi.testclient import TestClient
from app import app

client = TestClient(app)
base = {"location": "杭州", "degree": "本科", "major": "统计学"}


def test_page():
    assert "职位条件核对" in client.get("/").text


def test_evidence_and_trace():
    data = client.post("/api/search", json=base).json()
    assert data["candidates"][0]["groups"] == [1]
    assert len(data["candidates"][0]["key"]) == 4
    assert data["evidence"][0]["source"] == "fixtures.json"
    assert data["tools"] == ["search_positions", "get_evidence"]


def test_cross_group():
    response = client.post("/api/search", json={**base, "major": "计算机科学与技术"})
    assert response.json()["candidates"] == []


def test_required_fields():
    assert client.post("/api/search", json={"location": "杭州"}).status_code == 422
