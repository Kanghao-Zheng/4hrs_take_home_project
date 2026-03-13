from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.clients.llm_client import LLMClient
from app.core.config import get_settings
from app.core.exceptions import CachedAnalysisNotFoundError
from app.models.schemas import AnalysisResponse, ChatAnswer, ChatRequest, ChatResolvedRequest, ChatResponse
from app.services.cache_service import CacheService
from app.services.explanation_service import ExplanationService


class ChatService:
    def __init__(
        self,
        *,
        cache_service: CacheService | None = None,
        llm_client: LLMClient | None = None,
    ) -> None:
        settings = get_settings()
        self._cache_service = cache_service or CacheService()
        self._llm_client = llm_client or LLMClient()
        self._default_threshold = settings.default_movement_threshold
        self._explanation_service = ExplanationService()

    def answer_question(self, db: Session, *, request: ChatRequest) -> ChatResponse:
        effective_end_date = request.end_date or date.today()
        effective_start_date = request.start_date or (effective_end_date - timedelta(days=29))
        effective_threshold = request.threshold if request.threshold is not None else self._default_threshold

        if effective_start_date > effective_end_date:
            raise ValueError("start_date must be on or before end_date.")
        if effective_threshold <= 0:
            raise ValueError("threshold must be greater than zero.")

        request_key = self._cache_service.build_request_key(
            ticker=request.ticker,
            start_date=effective_start_date,
            end_date=effective_end_date,
            threshold=effective_threshold,
            direction=request.direction,
        )
        cached_analysis = self._cache_service.get_cached_analysis(
            db,
            ticker=request.ticker,
            request_key=request_key,
        )
        if cached_analysis is None:
            raise CachedAnalysisNotFoundError(
                "No cached analysis was found for this request. Call /analyze with the same ticker and filters first."
            )

        answer = self._llm_client.answer_question(
            question=request.question,
            analysis=cached_analysis,
        )
        validated_answer = self._validate_answer_references(answer=answer, analysis=cached_analysis)
        return ChatResponse(
            request=ChatResolvedRequest(
                ticker=request.ticker.upper(),
                question=request.question,
                start_date=effective_start_date,
                end_date=effective_end_date,
                threshold=effective_threshold,
                direction=request.direction,
                request_key=request_key,
            ),
            response=validated_answer,
            cache={"hit": True},
        )

    def _validate_answer_references(self, *, answer: ChatAnswer, analysis: AnalysisResponse) -> ChatAnswer:
        valid_event_dates = {event.movement.date for event in analysis.events}
        valid_article_urls = {
            article.url
            for event in analysis.events
            for article in event.related_articles
        }

        filtered_event_dates = [event_date for event_date in answer.referenced_event_dates if event_date in valid_event_dates]
        filtered_article_urls = [url for url in answer.referenced_article_urls if url in valid_article_urls]
        insufficient_context = answer.insufficient_context
        confidence = answer.confidence
        referenced_articles = [
            article
            for event in analysis.events
            for article in event.related_articles
            if article.url in filtered_article_urls
        ]

        if not filtered_event_dates and not filtered_article_urls:
            insufficient_context = True
            confidence = "weak"
        elif confidence == "strong" and len(filtered_article_urls) < 1:
            confidence = "medium"
        elif confidence in {"strong", "medium"} and len(filtered_event_dates) < 1:
            confidence = "weak"
            insufficient_context = True

        strong_causal_allowed = (
            confidence == "strong"
            and any(self._explanation_service.article_looks_like_likely_catalyst(article) for article in referenced_articles)
        )

        if insufficient_context:
            answer_text = "I could not find enough validated supporting evidence in the cached analysis to answer this confidently."
            evidence_summary = "The cached analysis did not contain enough validated supporting references for this question."
        elif not strong_causal_allowed:
            answer_text = (
                "The system found contemporaneous related articles, but the evidence is limited and does not "
                "establish a clear causal driver."
            )
            evidence_summary = (
                "The cached analysis includes related coverage near the stock move, but the surfaced articles do not "
                "clearly indicate a likely catalyst."
            )
            if confidence == "strong":
                confidence = "medium"
        else:
            answer_text = answer.answer_text
            evidence_summary = answer.evidence_summary

        return answer.model_copy(
            update={
                "answer_text": answer_text,
                "evidence_summary": evidence_summary,
                "referenced_event_dates": filtered_event_dates,
                "referenced_article_urls": filtered_article_urls,
                "confidence": confidence,
                "insufficient_context": insufficient_context,
            }
        )
