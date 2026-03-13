from datetime import date, datetime, timedelta, timezone
from typing import Literal

from sqlalchemy.orm import Session

from app.clients.news_client import NewsClient
from app.clients.stock_client import StockClient
from app.core.config import get_settings
from app.models.schemas import (
    AnalysisResponse,
    AnalysisSummary,
    AnalyzeRequest,
    AnalyzedMovementEvent,
    EventNewsSearchResult,
)
from app.services.cache_service import CacheService
from app.services.explanation_service import ExplanationService
from app.services.movement_service import MovementService
from app.services.relevance_service import RelevanceService

DirectionFilter = Literal["up", "down", "all"]


class AnalysisService:
    def __init__(
        self,
        *,
        stock_client: StockClient | None = None,
        movement_service: MovementService | None = None,
        news_client: NewsClient | None = None,
        relevance_service: RelevanceService | None = None,
        explanation_service: ExplanationService | None = None,
        cache_service: CacheService | None = None,
    ) -> None:
        settings = get_settings()
        self._stock_client = stock_client or StockClient()
        self._movement_service = movement_service or MovementService()
        self._news_client = news_client or NewsClient()
        self._relevance_service = relevance_service or RelevanceService()
        self._explanation_service = explanation_service or ExplanationService()
        self._cache_service = cache_service or CacheService()
        self._default_threshold = settings.default_movement_threshold

    def analyze(
        self,
        db: Session,
        *,
        ticker: str,
        start_date: date | None = None,
        end_date: date | None = None,
        threshold: float | None = None,
        direction: DirectionFilter = "all",
    ) -> AnalysisResponse:
        effective_end_date = end_date or date.today()
        effective_start_date = start_date or (effective_end_date - timedelta(days=29))
        effective_threshold = threshold if threshold is not None else self._default_threshold

        if effective_start_date > effective_end_date:
            raise ValueError("start_date must be on or before end_date.")

        request_key = self._cache_service.build_request_key(
            ticker=ticker,
            start_date=effective_start_date,
            end_date=effective_end_date,
            threshold=effective_threshold,
            direction=direction,
        )
        cached_analysis = self._cache_service.get_cached_analysis(
            db,
            ticker=ticker,
            request_key=request_key,
        )
        if cached_analysis:
            return cached_analysis

        stock_history = self._stock_client.get_history(ticker=ticker, period="30d")
        filtered_history = stock_history.model_copy(
            update={
                "history": [
                    point
                    for point in stock_history.history
                    if effective_start_date <= point.date <= effective_end_date
                ]
            }
        )
        if not filtered_history.history:
            raise ValueError("No price history is available for the requested date range.")
        movement_analysis = self._movement_service.detect_major_movements(
            filtered_history,
            threshold=effective_threshold,
        )

        filtered_movements = [
            movement
            for movement in movement_analysis.events
            if direction == "all" or movement.direction == direction
        ]

        analyzed_events: list[AnalyzedMovementEvent] = []
        for movement in filtered_movements:
            news_result = self._news_client.get_event_articles(
                ticker=stock_history.ticker,
                company_name=stock_history.company_name,
                event_date=movement.date,
            )
            ranked_articles = self._relevance_service.rank_articles(
                event=movement,
                articles=news_result.articles,
                ticker=stock_history.ticker,
                company_name=stock_history.company_name,
                limit=3,
            )
            explanation = self._explanation_service.build_event_explanation(
                movement=movement,
                related_articles=ranked_articles,
                company_name=stock_history.company_name,
            )

            analyzed_events.append(
                AnalyzedMovementEvent(
                    movement=movement,
                    related_articles=ranked_articles,
                    explanation=explanation,
                    query_metadata=self._trim_query_metadata(news_result),
                )
            )

        response = AnalysisResponse(
            request=AnalyzeRequest(
                ticker=stock_history.ticker,
                start_date=effective_start_date,
                end_date=effective_end_date,
                threshold=effective_threshold,
                direction=direction,
            ),
            summary=AnalysisSummary(
                ticker=stock_history.ticker,
                company_name=stock_history.company_name,
                start_date=effective_start_date,
                end_date=effective_end_date,
                threshold=effective_threshold,
                direction=direction,
                total_history_points=len(filtered_history.history),
                total_major_movements=len(analyzed_events),
                generated_at=datetime.now(timezone.utc),
            ),
            events=analyzed_events,
            cache={"hit": False},
        )
        return self._cache_service.upsert_cached_analysis(
            db,
            ticker=stock_history.ticker,
            request_key=request_key,
            analysis=response,
        )

    @staticmethod
    def _trim_query_metadata(search_result: EventNewsSearchResult) -> EventNewsSearchResult:
        return search_result.model_copy(update={"articles": []})
