from fastapi.testclient import TestClient
from backend.app import app
from backend import chat


def test_guest_and_switched_account_denied(monkeypatch):
    client = TestClient(app)
    url = "/api/chat/stream"
    assert client.post(url, json={"question":"查岗"}).status_code == 401
    monkeypatch.setattr(chat,"account_for_session",lambda token:"first")
    assert client.post(url, json={"question":"查岗"}, headers={"x-active-account":"other"}).status_code == 401
    assert client.post(url, json={"question":"查岗","web_search":True}).status_code == 422
    assert "web-search" not in client.get("/").text
    assert client.post("/api/policy/answer").status_code == 404
    assert "一句话找岗" not in client.get("/positions").text
