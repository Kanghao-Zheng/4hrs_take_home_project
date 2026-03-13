from datetime import date, timedelta
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.exceptions import NewsProviderError
from app.models.schemas import EventNewsSearchResult, NewsArticle


class NewsClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        http_client: httpx.Client | None = None,
        weak_result_count: int = 2,
    ) -> None:
        settings = get_settings()
        self._api_key = api_key if api_key is not None else settings.news_api_key
        self._base_url = (base_url if base_url is not None else settings.news_api_base_url).rstrip("/")
        self._http_client = http_client or httpx.Client(timeout=10.0)
        self._owns_http_client = http_client is None
        self._weak_result_count = weak_result_count

    def __del__(self) -> None:
        if self._owns_http_client:
            self._http_client.close()

    def get_event_articles(
        self,
        *,
        ticker: str,
        company_name: str | None,
        event_date: date,
    ) -> EventNewsSearchResult:
        if not self._api_key:
            raise NewsProviderError("NEWS_API_KEY is not configured.")

        date_from = event_date - timedelta(days=1)
        date_to = event_date + timedelta(days=1)
        company_query = self._build_company_query(ticker=ticker, company_name=company_name)
        company_articles = self._fetch_articles(
            query=company_query,
            query_type="company",
            date_from=date_from,
            date_to=date_to,
        )

        query_strategy = "company_only"
        macro_query: str | None = None
        articles = company_articles

        if len(company_articles) < self._weak_result_count:
            query_strategy = "company_plus_macro_fallback"
            macro_query = self._build_macro_query()
            macro_articles = self._fetch_articles(
                query=macro_query,
                query_type="macro",
                date_from=date_from,
                date_to=date_to,
            )
            articles = self._dedupe_articles(company_articles + macro_articles)

        return EventNewsSearchResult(
            event_date=event_date,
            query_strategy=query_strategy,
            company_query=company_query,
            macro_query=macro_query,
            articles=articles,
        )

    def _fetch_articles(
        self,
        *,
        query: str,
        query_type: str,
        date_from: date,
        date_to: date,
    ) -> list[NewsArticle]:
        response = self._http_client.get(
            f"{self._base_url}/everything",
            params={
                "q": query,
                "searchIn": "title,description",
                "from": date_from.isoformat(),
                "to": date_to.isoformat(),
                "language": "en",
                "sortBy": "publishedAt",
                "pageSize": 10,
                "page": 1,
            },
            headers={"X-Api-Key": self._api_key},
        )

        try:
            payload = response.json()
        except ValueError as exc:
            raise NewsProviderError("News provider returned a non-JSON response.") from exc

        if response.status_code >= 400 or payload.get("status") != "ok":
            raise NewsProviderError(payload.get("message", "News provider request failed."))

        return [
            NewsArticle(
                title=article.get("title") or "Untitled article",
                description=article.get("description"),
                url=article["url"],
                source_name=(article.get("source") or {}).get("name"),
                published_at=article.get("publishedAt"),
                query_type=query_type,
            )
            for article in payload.get("articles", [])
            if article.get("url")
        ]

    @staticmethod
    def _build_company_query(*, ticker: str, company_name: str | None) -> str:
        if company_name:
            return f"\"{company_name}\" OR {ticker}"
        return ticker

    @staticmethod
    def _build_macro_query() -> str:
        return "\"stock market\" OR \"Federal Reserve\" OR inflation OR tariffs OR regulation"

    @staticmethod
    def _dedupe_articles(articles: list[NewsArticle]) -> list[NewsArticle]:
        seen_urls: set[str] = set()
        deduped_articles: list[NewsArticle] = []
        for article in articles:
            if article.url in seen_urls:
                continue
            seen_urls.add(article.url)
            deduped_articles.append(article)
        return deduped_articles
