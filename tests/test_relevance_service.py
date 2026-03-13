from datetime import date, datetime, timezone

import httpx

from app.clients.news_client import NewsClient
from app.models.schemas import MovementEvent, NewsArticle
from app.services.relevance_service import RelevanceService


def test_relevance_service_prioritizes_company_mentions_and_date_proximity() -> None:
    service = RelevanceService()
    event = MovementEvent(
        date=date(2026, 2, 2),
        previous_date=date(2026, 1, 30),
        adjusted_close=100.0,
        previous_adjusted_close=96.0,
        change_pct=4.1667,
        direction="up",
    )
    articles = [
        NewsArticle(
            title="Apple rallies after earnings beat",
            description="Apple stock jumps as investors react to results.",
            url="https://example.com/apple-earnings",
            source_name="Example",
            published_at=datetime(2026, 2, 2, 15, 0, tzinfo=timezone.utc),
            query_type="company",
        ),
        NewsArticle(
            title="Markets rise on inflation data",
            description="Stocks move higher after inflation cools.",
            url="https://example.com/macro",
            source_name="Example",
            published_at=datetime(2026, 2, 2, 18, 0, tzinfo=timezone.utc),
            query_type="macro",
        ),
    ]

    ranked = service.rank_articles(event=event, articles=articles, ticker="AAPL", company_name="Apple Inc.")

    assert len(ranked) == 2
    assert ranked[0].url == "https://example.com/apple-earnings"
    assert ranked[0].relevance_signals == [
        "title_mentions_company_or_ticker",
        "description_mentions_company_or_ticker",
        "published_same_day",
    ]


def test_news_client_uses_macro_fallback_when_company_results_are_weak() -> None:
    requests_seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        query = request.url.params["q"]
        if "Apple Inc." in query:
            payload = {
                "status": "ok",
                "articles": [
                    {
                        "source": {"name": "Example"},
                        "title": "Apple event draws attention",
                        "description": "A short company-specific mention.",
                        "url": "https://example.com/company",
                        "publishedAt": "2026-02-02T15:00:00Z",
                    }
                ],
            }
        else:
            payload = {
                "status": "ok",
                "articles": [
                    {
                        "source": {"name": "Macro Source"},
                        "title": "Stocks move on Fed remarks",
                        "description": "Markets react to rate commentary.",
                        "url": "https://example.com/macro",
                        "publishedAt": "2026-02-02T16:00:00Z",
                    }
                ],
            }
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    client = NewsClient(api_key="test-key", http_client=http_client, weak_result_count=2)

    result = client.get_event_articles(ticker="AAPL", company_name="Apple Inc.", event_date=date(2026, 2, 2))

    assert result.query_strategy == "company_plus_macro_fallback"
    assert result.company_query == "\"Apple Inc.\" OR AAPL"
    assert result.macro_query == "\"stock market\" OR \"Federal Reserve\" OR inflation OR tariffs OR regulation"
    assert len(result.articles) == 2
    assert len(requests_seen) == 2
