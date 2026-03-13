import json

from openai import OpenAI

from app.core.config import get_settings
from app.core.exceptions import LLMServiceError
from app.models.schemas import AnalysisResponse, ChatAnswer


class LLMClient:
    # This client boundary is the future seam for provider abstraction if the take-home were expanded.
    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        openai_client: OpenAI | None = None,
    ) -> None:
        settings = get_settings()
        self._api_key = api_key if api_key is not None else settings.openai_api_key
        self._model = model if model is not None else settings.openai_model
        self._client = openai_client or (OpenAI(api_key=self._api_key) if self._api_key else None)

    def answer_question(self, *, question: str, analysis: AnalysisResponse) -> ChatAnswer:
        if not self._api_key or self._client is None:
            raise LLMServiceError("OpenAI is not configured.")

        try:
            response = self._client.responses.parse(
                model=self._model,
                instructions=self._build_instructions(),
                input=self._build_input(question=question, analysis=analysis),
                text_format=ChatAnswer,
                temperature=0,
                max_output_tokens=400,
            )
        except Exception as exc:
            raise LLMServiceError("OpenAI chat request failed.") from exc

        parsed_output = response.output_parsed
        if parsed_output is None:
            raise LLMServiceError("OpenAI returned an empty structured response.")
        return parsed_output

    @staticmethod
    def _build_instructions() -> str:
        return (
            "You answer questions about stock-movement analysis using only the provided cached analysis context. "
            "Do not use outside knowledge. Do not invent causes, dates, or article references. "
            "If the context is weak or missing for the question, say so clearly and set insufficient_context to true. "
            "Keep answer_text and evidence_summary concise. "
            "Confidence must reflect only the strength of evidence in the cached analysis, not certainty of real-world causality."
        )

    @staticmethod
    def _build_input(*, question: str, analysis: AnalysisResponse) -> str:
        compact_context = {
            "request": analysis.request.model_dump(mode="json"),
            "summary": analysis.summary.model_dump(mode="json"),
            "events": [
                {
                    "event_date": event.movement.date.isoformat(),
                    "change_pct": event.movement.change_pct,
                    "direction": event.movement.direction,
                    "explanation": event.explanation.model_dump(mode="json"),
                    "articles": [
                        {
                            "title": article.title,
                            "url": article.url,
                            "source_name": article.source_name,
                            "published_at": article.published_at.isoformat() if article.published_at else None,
                            "relevance_score": article.relevance_score,
                            "relevance_signals": article.relevance_signals,
                        }
                        for article in event.related_articles
                    ],
                }
                for event in analysis.events
            ],
        }

        return json.dumps(
            {
                "question": question,
                "analysis_context": compact_context,
                "required_response_fields": [
                    "answer_text",
                    "evidence_summary",
                    "confidence",
                    "referenced_event_dates",
                    "referenced_article_urls",
                    "insufficient_context",
                ],
            },
            separators=(",", ":"),
        )
