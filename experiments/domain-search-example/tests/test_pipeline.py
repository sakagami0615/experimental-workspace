import pipeline
from fetch import FetchedPage
from pipeline import (
    NO_SOURCES_MESSAGE,
    answer_question,
    build_engines_blocked_message,
    build_follow_up_questions,
)
from search import SearchOutcome, SearchResult
from settings import AppSettings


def test_build_follow_up_questions_returns_three_domain_search_prompts():
    follow_ups = build_follow_up_questions("Azure AI Search の料金を教えて")

    assert follow_ups == [
        "この内容の前提条件を詳しく確認してください",
        "根拠URLごとの差分を比較してください",
        "関連する制限事項や注意点を確認してください",
    ]


def test_no_sources_message_is_user_facing():
    assert NO_SOURCES_MESSAGE == "指定されたWebサイトからは確認できません。"


def test_build_engines_blocked_message_lists_engine_and_reason():
    message = build_engines_blocked_message(
        [("brave", "too many requests"), ("duckduckgo", "CAPTCHA")]
    )

    assert "brave: too many requests" in message
    assert "duckduckgo: CAPTCHA" in message
    assert "しばらく時間をおいてから再度お試しください。" in message


async def test_answer_question_passes_allowed_domains_to_fetch_pages(monkeypatch):
    captured: dict[str, object] = {}

    async def fake_search_searxng(question: str, settings: AppSettings) -> SearchOutcome:
        return SearchOutcome(
            results=[
                SearchResult(title="Allowed", url="https://learn.microsoft.com/a"),
                SearchResult(title="Blocked", url="https://evil.example/b"),
            ],
            unresponsive_engines=(),
        )

    async def fake_fetch_pages(urls, timeout_seconds, allowed_domains):
        captured["urls"] = list(urls)
        captured["allowed_domains"] = tuple(allowed_domains)
        return [
            FetchedPage(
                url="https://learn.microsoft.com/a",
                html="<html><body><article><p>Azure Functions timeout info.</p></article></body></html>",
            )
        ]

    async def fake_generate_answer(question, sources, settings) -> str:
        return "回答本文"

    monkeypatch.setattr(pipeline, "search_searxng", fake_search_searxng)
    monkeypatch.setattr(pipeline, "fetch_pages", fake_fetch_pages)
    monkeypatch.setattr(pipeline, "extract_text", lambda html, max_chars: "Extracted text")
    monkeypatch.setattr(pipeline, "generate_answer", fake_generate_answer)

    settings = AppSettings(allowed_domains="learn.microsoft.com")
    response = await answer_question("Azure Functions", settings)

    assert captured["urls"] == ["https://learn.microsoft.com/a"]
    assert captured["allowed_domains"] == ("learn.microsoft.com",)
    assert response.answer == "回答本文"
    assert response.sources == ["https://learn.microsoft.com/a"]
