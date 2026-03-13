from datetime import date, datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes import get_chat_service
from app.core.exceptions import LLMServiceError
from app.db.base import Base
from app.db.session import get_db_session
from app.main import app
from app.models.schemas import (
    AnalysisResponse,
    AnalysisSummary,
    AnalyzeRequest,
    AnalyzedMovementEvent,
    ChatAnswer,
    EventExplanation,
    EventNewsSearchResult,
    MovementEvent,
    RankedNewsArticle,
)
from app.services.cache_service import CacheService
from app.services.chat_service import ChatService


class FakeLLMClient:
    def __init__(self) -> None:
        self.call_count = 0

    def answer_question(self, *, question: str, analysis: AnalysisResponse) -> ChatAnswer:
        self.call_count += 1
        assert question == "Why did AAPL move?"
        assert analysis.summary.ticker == "AAPL"
        return ChatAnswer(
            answer_text="AAPL rose on February 2, 2026 alongside a strongly relevant earnings article.",
            evidence_summary="The cached analysis includes one strong same-day company-specific article tied to the move.",
            confidence="strong",
            referenced_event_dates=[date(2026, 2, 2)],
            referenced_article_urls=["https://example.com/apple-earnings"],
            insufficient_context=False,
        )


class FailingLLMClient:
    def answer_question(self, *, question: str, analysis: AnalysisResponse) -> ChatAnswer:
        raise LLMServiceError("OpenAI chat request failed.")


class InvalidReferenceLLMClient:
    def answer_question(self, *, question: str, analysis: AnalysisResponse) -> ChatAnswer:
        return ChatAnswer(
            answer_text="AAPL moved for reasons suggested by the analysis.",
            evidence_summary="The model attempted to cite events and articles.",
            confidence="strong",
            referenced_event_dates=[date(2026, 2, 2), date(2026, 2, 5)],
            referenced_article_urls=[
                "https://example.com/apple-earnings",
                "https://example.com/not-in-cache",
            ],
            insufficient_context=False,
        )


def build_cached_analysis() -> AnalysisResponse:
    return AnalysisResponse(
        request=AnalyzeRequest(
            ticker="AAPL",
            start_date=date(2026, 2, 1),
            end_date=date(2026, 2, 2),
            threshold=2.0,
            direction="all",
        ),
        summary=AnalysisSummary(
            ticker="AAPL",
            company_name="Apple Inc.",
            start_date=date(2026, 2, 1),
            end_date=date(2026, 2, 2),
            threshold=2.0,
            direction="all",
            total_history_points=2,
            total_major_movements=1,
            generated_at=datetime(2026, 2, 2, 16, 0, tzinfo=timezone.utc),
        ),
        events=[
            AnalyzedMovementEvent(
                movement=MovementEvent(
                    date=date(2026, 2, 2),
                    previous_date=date(2026, 2, 1),
                    adjusted_close=104.0,
                    previous_adjusted_close=100.0,
                    change_pct=4.0,
                    direction="up",
                ),
                related_articles=[
                    RankedNewsArticle(
                        title="Apple rises after earnings beat",
                        description="Apple shares rose after results topped expectations.",
                        url="https://example.com/apple-earnings",
                        source_name="Example",
                        published_at=datetime(2026, 2, 2, 15, 0, tzinfo=timezone.utc),
                        query_type="company",
                        relevance_score=8.0,
                        relevance_signals=[
                            "title_mentions_company_or_ticker",
                            "description_mentions_company_or_ticker",
                            "published_same_day",
                        ],
                    )
                ],
                explanation=EventExplanation(
                    summary="Apple Inc. rose 4.00% on 2026-02-02. Top related article: Apple rises after earnings beat",
                    confidence="strong",
                ),
                query_metadata=EventNewsSearchResult(
                    event_date=date(2026, 2, 2),
                    query_strategy="company_only",
                    company_query="\"Apple Inc.\" OR AAPL",
                    macro_query=None,
                    articles=[],
                ),
            )
        ],
        cache={"hit": False},
    )


def build_indirect_cached_analysis() -> AnalysisResponse:
    return AnalysisResponse(
        request=AnalyzeRequest(
            ticker="AAPL",
            start_date=date(2026, 2, 1),
            end_date=date(2026, 2, 2),
            threshold=2.0,
            direction="all",
        ),
        summary=AnalysisSummary(
            ticker="AAPL",
            company_name="Apple Inc.",
            start_date=date(2026, 2, 1),
            end_date=date(2026, 2, 2),
            threshold=2.0,
            direction="all",
            total_history_points=2,
            total_major_movements=1,
            generated_at=datetime(2026, 2, 2, 16, 0, tzinfo=timezone.utc),
        ),
        events=[
            AnalyzedMovementEvent(
                movement=MovementEvent(
                    date=date(2026, 2, 2),
                    previous_date=date(2026, 2, 1),
                    adjusted_close=104.0,
                    previous_adjusted_close=100.0,
                    change_pct=4.0,
                    direction="up",
                ),
                related_articles=[
                    RankedNewsArticle(
                        title="Apple at 50: Tim Cook pens thank you note",
                        description="Apple reflected on its anniversary and company history.",
                        url="https://example.com/apple-50",
                        source_name="Example",
                        published_at=datetime(2026, 2, 2, 15, 0, tzinfo=timezone.utc),
                        query_type="company",
                        relevance_score=7.0,
                        relevance_signals=[
                            "title_mentions_company_or_ticker",
                            "description_mentions_company_or_ticker",
                            "published_same_day",
                        ],
                    )
                ],
                explanation=EventExplanation(
                    summary="Apple Inc. rose 4.00% on 2026-02-02. The system found contemporaneous related coverage, but the evidence is limited and does not establish a clear causal driver. Top related article: Apple at 50: Tim Cook pens thank you note",
                    confidence="medium",
                ),
                query_metadata=EventNewsSearchResult(
                    event_date=date(2026, 2, 2),
                    query_strategy="company_only",
                    company_query="\"Apple Inc.\" OR AAPL",
                    macro_query=None,
                    articles=[],
                ),
            )
        ],
        cache={"hit": False},
    )


def build_test_client(llm_client, preload_cache: bool, analysis: AnalysisResponse | None = None):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)
    Base.metadata.create_all(bind=engine)

    if preload_cache:
        with TestingSessionLocal() as db:
            analysis = analysis or build_cached_analysis()
            request_key = CacheService().build_request_key(
                ticker="AAPL",
                start_date=date(2026, 2, 1),
                end_date=date(2026, 2, 2),
                threshold=2.0,
                direction="all",
            )
            CacheService().upsert_cached_analysis(
                db,
                ticker="AAPL",
                request_key=request_key,
                analysis=analysis,
            )

    def override_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    chat_service = ChatService(cache_service=CacheService(), llm_client=llm_client)

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_chat_service] = lambda: chat_service
    return TestClient(app)


def test_chat_endpoint_returns_structured_answer_from_cached_analysis() -> None:
    fake_llm = FakeLLMClient()
    client = build_test_client(fake_llm, preload_cache=True)
    try:
        response = client.post(
            "/chat",
            json={
                "ticker": "AAPL",
                "question": "Why did AAPL move?",
                "start_date": "2026-02-01",
                "end_date": "2026-02-02",
                "threshold": 2.0,
                "direction": "all",
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["cache"]["hit"] is True
        assert payload["response"]["confidence"] == "strong"
        assert payload["response"]["referenced_event_dates"] == ["2026-02-02"]
        assert payload["response"]["referenced_article_urls"] == ["https://example.com/apple-earnings"]
        assert payload["response"]["insufficient_context"] is False
        assert fake_llm.call_count == 1
    finally:
        app.dependency_overrides.clear()
        client.close()


def test_chat_endpoint_requires_cached_analysis_first() -> None:
    fake_llm = FakeLLMClient()
    client = build_test_client(fake_llm, preload_cache=False)
    try:
        response = client.post(
            "/chat",
            json={
                "ticker": "AAPL",
                "question": "Why did AAPL move?",
                "start_date": "2026-02-01",
                "end_date": "2026-02-02",
                "threshold": 2.0,
                "direction": "all",
            },
        )

        assert response.status_code == 404
        assert "Call /analyze" in response.json()["detail"]
        assert fake_llm.call_count == 0
    finally:
        app.dependency_overrides.clear()
        client.close()


def test_chat_endpoint_returns_503_when_openai_call_fails() -> None:
    client = build_test_client(FailingLLMClient(), preload_cache=True)
    try:
        response = client.post(
            "/chat",
            json={
                "ticker": "AAPL",
                "question": "Why did AAPL move?",
                "start_date": "2026-02-01",
                "end_date": "2026-02-02",
                "threshold": 2.0,
                "direction": "all",
            },
        )

        assert response.status_code == 503
        assert response.json()["detail"] == "OpenAI chat request failed."
    finally:
        app.dependency_overrides.clear()
        client.close()


def test_chat_endpoint_prunes_invalid_references_and_downgrades_confidence() -> None:
    client = build_test_client(InvalidReferenceLLMClient(), preload_cache=True)
    try:
        response = client.post(
            "/chat",
            json={
                "ticker": "AAPL",
                "question": "Why did AAPL move?",
                "start_date": "2026-02-01",
                "end_date": "2026-02-02",
                "threshold": 2.0,
                "direction": "all",
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["response"]["referenced_event_dates"] == ["2026-02-02"]
        assert payload["response"]["referenced_article_urls"] == ["https://example.com/apple-earnings"]
        assert payload["response"]["confidence"] == "strong"
        assert payload["response"]["insufficient_context"] is False
    finally:
        app.dependency_overrides.clear()
        client.close()


class NoValidReferenceLLMClient:
    def answer_question(self, *, question: str, analysis: AnalysisResponse) -> ChatAnswer:
        return ChatAnswer(
            answer_text="AAPL may have moved for reasons mentioned in the context.",
            evidence_summary="The model returned unsupported references.",
            confidence="strong",
            referenced_event_dates=[date(2026, 2, 5)],
            referenced_article_urls=["https://example.com/not-in-cache"],
            insufficient_context=False,
        )


def test_chat_endpoint_marks_insufficient_context_when_all_references_are_invalid() -> None:
    client = build_test_client(NoValidReferenceLLMClient(), preload_cache=True)
    try:
        response = client.post(
            "/chat",
            json={
                "ticker": "AAPL",
                "question": "Why did AAPL move?",
                "start_date": "2026-02-01",
                "end_date": "2026-02-02",
                "threshold": 2.0,
                "direction": "all",
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["response"]["referenced_event_dates"] == []
        assert payload["response"]["referenced_article_urls"] == []
        assert payload["response"]["confidence"] == "weak"
        assert payload["response"]["insufficient_context"] is True
        assert (
            payload["response"]["answer_text"]
            == "I could not find enough validated supporting evidence in the cached analysis to answer this confidently."
        )
        assert (
            payload["response"]["evidence_summary"]
            == "The cached analysis did not contain enough validated supporting references for this question."
        )
    finally:
        app.dependency_overrides.clear()
        client.close()


class OverclaimingLLMClient:
    def answer_question(self, *, question: str, analysis: AnalysisResponse) -> ChatAnswer:
        return ChatAnswer(
            answer_text="AAPL moved primarily due to this article.",
            evidence_summary="The article directly explains the move.",
            confidence="strong",
            referenced_event_dates=[date(2026, 2, 2)],
            referenced_article_urls=["https://example.com/apple-50"],
            insufficient_context=False,
        )


def test_chat_endpoint_uses_cautious_wording_when_references_are_indirect() -> None:
    client = build_test_client(
        OverclaimingLLMClient(),
        preload_cache=True,
        analysis=build_indirect_cached_analysis(),
    )
    try:
        response = client.post(
            "/chat",
            json={
                "ticker": "AAPL",
                "question": "Why did AAPL move?",
                "start_date": "2026-02-01",
                "end_date": "2026-02-02",
                "threshold": 2.0,
                "direction": "all",
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["response"]["confidence"] == "medium"
        assert payload["response"]["insufficient_context"] is False
        assert payload["response"]["answer_text"] == (
            "The system found contemporaneous related articles, but the evidence is limited and does not establish "
            "a clear causal driver."
        )
    finally:
        app.dependency_overrides.clear()
        client.close()
