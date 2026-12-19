from fastapi.testclient import TestClient

import api
from pipeline import AnswerResponse
from settings import AppSettings


def test_answer_endpoint_rejects_empty_question(monkeypatch):
    monkeypatch.delenv("SEARCH_SERVICE_API_KEY", raising=False)
    client = TestClient(api.app)

    response = client.post("/answer", json={"question": ""})

    assert response.status_code == 422


def test_answer_endpoint_requires_bearer_token_when_api_key_configured(monkeypatch):
    monkeypatch.setenv("SEARCH_SERVICE_API_KEY", "test-secret-token")
    client = TestClient(api.app)

    missing_response = client.post("/answer", json={"question": "test"})
    wrong_response = client.post(
        "/answer",
        json={"question": "test"},
        headers={"Authorization": "Bearer wrong-token"},
    )

    assert missing_response.status_code == 401
    assert wrong_response.status_code == 401


def test_answer_endpoint_accepts_valid_bearer_token(monkeypatch):
    monkeypatch.setenv("SEARCH_SERVICE_API_KEY", "test-secret-token")

    async def fake_answer_question(question: str, settings: AppSettings) -> AnswerResponse:
        return AnswerResponse(
            answer=f"echo: {question}",
            sources=["https://learn.microsoft.com/doc"],
            follow_ups=[],
        )

    monkeypatch.setattr(api, "answer_question", fake_answer_question)
    monkeypatch.setattr(
        api,
        "load_settings",
        lambda: AppSettings(allowed_domains="learn.microsoft.com"),
    )
    client = TestClient(api.app)

    response = client.post(
        "/answer",
        json={"question": "Azure Functions"},
        headers={"Authorization": "Bearer test-secret-token"},
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "echo: Azure Functions"
