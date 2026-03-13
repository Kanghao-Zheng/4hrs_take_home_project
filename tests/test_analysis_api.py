from datetime import date, datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes import get_analysis_service
from app.db.base import Base
from app.db.session import get_db_session
from app.main import app
from app.models.schemas import (
    EventNewsSearchResult,
    MovementAnalysis,
    MovementEvent,
    NewsArticle,
    StockHistory,
    StockHistoryPoint,
)
from app.services.analysis_service import AnalysisService
from app.services.cache_service import CacheService
from app.services.explanation_service import ExplanationService
from app.services.relevance_service import RelevanceService


class FakeStockClient:
    def get_history(self, ticker: str, period: str = "30d") -> StockHistory:
        assert ticker == "AAPL"
        assert period == "30d"
        return StockHistory(
            ticker="AAPL",
            company_name="Apple Inc.",
            history=[
                StockHistoryPoint(
                    date=date(2026, 2, 1),
                    open=100.0,
                    high=101.0,
                    low=99.0,
                    close=100.0,
                    adjusted_close=100.0,
                    volume=1000,
                ),
                StockHistoryPoint(
                    date=date(2026, 2, 2),
                    open=104.0,
                    high=105.0,
                    low=103.0,
                    close=104.0,
                    adjusted_close=104.0,
                    volume=1500,
                ),
            ],
        )


class FakeMovementService:
    _default_threshold = 2.0

    def detect_major_movements(self, stock_history: StockHistory, threshold: float | None = None) -> MovementAnalysis:
        assert threshold == 2.0
        assert len(stock_history.history) == 2
        return MovementAnalysis(
            ticker=stock_history.ticker,
            threshold=2.0,
            events=[
                MovementEvent(
                    date=date(2026, 2, 2),
                    previous_date=date(2026, 2, 1),
                    adjusted_close=104.0,
                    previous_adjusted_close=100.0,
                    change_pct=4.0,
                    direction="up",
                )
            ],
        )


class FakeNewsClient:
    def __init__(self) -> None:
        self.call_count = 0

    def get_event_articles(self, *, ticker: str, company_name: str | None, event_date: date) -> EventNewsSearchResult:
        self.call_count += 1
        assert ticker == "AAPL"
        assert company_name == "Apple Inc."
        assert event_date == date(2026, 2, 2)
        return EventNewsSearchResult(
            event_date=event_date,
            query_strategy="company_only",
            company_query="\"Apple Inc.\" OR AAPL",
            macro_query=None,
            articles=[
                NewsArticle(
                    title="Apple rises after earnings beat",
                    description="Apple shares rose after results topped expectations.",
                    url="https://example.com/apple-earnings",
                    source_name="Example",
                    published_at=datetime(2026, 2, 2, 15, 0, tzinfo=timezone.utc),
                    query_type="company",
                )
            ],
        )


class GenericNewsClient:
    def get_event_articles(self, *, ticker: str, company_name: str | None, event_date: date) -> EventNewsSearchResult:
        return EventNewsSearchResult(
            event_date=event_date,
            query_strategy="company_only",
            company_query="\"Apple Inc.\" OR AAPL",
            macro_query=None,
            articles=[
                NewsArticle(
                    title="Apple at 50: Tim Cook pens thank you note",
                    description="Apple reflected on its anniversary and company history.",
                    url="https://example.com/apple-50",
                    source_name="Example",
                    published_at=datetime(2026, 2, 2, 15, 0, tzinfo=timezone.utc),
                    query_type="company",
                )
            ],
        )


def build_test_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)
    Base.metadata.create_all(bind=engine)

    def override_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    fake_news_client = FakeNewsClient()
    analysis_service = AnalysisService(
        stock_client=FakeStockClient(),
        movement_service=FakeMovementService(),
        news_client=fake_news_client,
        relevance_service=RelevanceService(),
        explanation_service=ExplanationService(),
        cache_service=CacheService(),
    )

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_analysis_service] = lambda: analysis_service
    return TestClient(app), fake_news_client


def test_analyze_endpoint_returns_ranked_events_and_writes_cache() -> None:
    client, fake_news_client = build_test_client()
    try:
        response = client.get(
            "/analyze",
            params={
                "ticker": "AAPL",
                "start_date": "2026-02-01",
                "end_date": "2026-02-02",
                "threshold": 2.0,
                "direction": "all",
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["cache"]["hit"] is False
        assert payload["summary"]["ticker"] == "AAPL"
        assert payload["summary"]["total_major_movements"] == 1
        assert payload["events"][0]["movement"]["direction"] == "up"
        assert payload["events"][0]["related_articles"][0]["relevance_score"] == 8.0
        assert payload["events"][0]["explanation"]["confidence"] == "strong"
        assert payload["events"][0]["query_metadata"]["company_query"] == "\"Apple Inc.\" OR AAPL"
        assert fake_news_client.call_count == 1
    finally:
        app.dependency_overrides.clear()
        client.close()


def test_analyze_endpoint_reads_from_cache_on_second_identical_request() -> None:
    client, fake_news_client = build_test_client()
    try:
        params = {
            "ticker": "AAPL",
            "start_date": "2026-02-01",
            "end_date": "2026-02-02",
            "threshold": 2.0,
            "direction": "all",
        }

        first_response = client.get("/analyze", params=params)
        second_response = client.get("/analyze", params=params)

        assert first_response.status_code == 200
        assert second_response.status_code == 200
        assert first_response.json()["cache"]["hit"] is False
        assert second_response.json()["cache"]["hit"] is True
        assert fake_news_client.call_count == 1
    finally:
        app.dependency_overrides.clear()
        client.close()


def test_analysis_cache_request_key_changes_when_filters_change() -> None:
    cache_service = CacheService()

    base_key = cache_service.build_request_key(
        ticker="AAPL",
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 2),
        threshold=2.0,
        direction="all",
    )
    changed_threshold_key = cache_service.build_request_key(
        ticker="AAPL",
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 2),
        threshold=3.0,
        direction="all",
    )
    changed_direction_key = cache_service.build_request_key(
        ticker="AAPL",
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 2),
        threshold=2.0,
        direction="up",
    )

    assert base_key != changed_threshold_key
    assert base_key != changed_direction_key


def test_analyze_endpoint_uses_cautious_summary_when_top_article_is_not_a_clear_catalyst() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)
    Base.metadata.create_all(bind=engine)

    def override_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    analysis_service = AnalysisService(
        stock_client=FakeStockClient(),
        movement_service=FakeMovementService(),
        news_client=GenericNewsClient(),
        relevance_service=RelevanceService(),
        explanation_service=ExplanationService(),
        cache_service=CacheService(),
    )

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_analysis_service] = lambda: analysis_service
    client = TestClient(app)
    try:
        response = client.get(
            "/analyze",
            params={
                "ticker": "AAPL",
                "start_date": "2026-02-01",
                "end_date": "2026-02-02",
                "threshold": 2.0,
                "direction": "all",
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["events"][0]["explanation"]["confidence"] == "medium"
        assert "does not establish a clear causal driver" in payload["events"][0]["explanation"]["summary"]
    finally:
        app.dependency_overrides.clear()
        client.close()
