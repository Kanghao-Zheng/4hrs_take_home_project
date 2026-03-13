from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StockHistoryPoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    date: date
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    adjusted_close: float = Field(..., description="Adjusted close when available; otherwise close.")
    volume: int | None = None


class StockHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    company_name: str | None = None
    history: list[StockHistoryPoint]


class MovementEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    date: date
    previous_date: date
    adjusted_close: float
    previous_adjusted_close: float
    change_pct: float
    direction: Literal["up", "down"]


class MovementAnalysis(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    threshold: float
    events: list[MovementEvent]


class NewsArticle(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    description: str | None = None
    url: str
    source_name: str | None = None
    published_at: datetime | None = None
    query_type: Literal["company", "macro"]


class RankedNewsArticle(NewsArticle):
    relevance_score: float
    relevance_signals: list[str] = Field(default_factory=list)


class EventNewsSearchResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    event_date: date
    query_strategy: Literal["company_only", "company_plus_macro_fallback"]
    company_query: str
    macro_query: str | None = None
    articles: list[NewsArticle]


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    start_date: date
    end_date: date
    threshold: float
    direction: Literal["up", "down", "all"] = "all"


class EventExplanation(BaseModel):
    model_config = ConfigDict(frozen=True)

    summary: str
    confidence: Literal["strong", "medium", "weak"]


class AnalyzedMovementEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    movement: MovementEvent
    related_articles: list[RankedNewsArticle]
    explanation: EventExplanation
    query_metadata: EventNewsSearchResult


class AnalysisSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    company_name: str | None = None
    start_date: date
    end_date: date
    threshold: float
    direction: Literal["up", "down", "all"]
    total_history_points: int
    total_major_movements: int
    generated_at: datetime


class AnalysisResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    request: AnalyzeRequest
    summary: AnalysisSummary
    events: list[AnalyzedMovementEvent]
    cache: dict[str, bool]


class ChatRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    question: str
    start_date: date | None = None
    end_date: date | None = None
    threshold: float | None = None
    direction: Literal["up", "down", "all"] = "all"


class ChatResolvedRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    question: str
    start_date: date
    end_date: date
    threshold: float
    direction: Literal["up", "down", "all"]
    request_key: str


class ChatAnswer(BaseModel):
    model_config = ConfigDict(frozen=True)

    answer_text: str
    evidence_summary: str
    confidence: Literal["strong", "medium", "weak"]
    referenced_event_dates: list[date] = Field(default_factory=list)
    referenced_article_urls: list[str] = Field(default_factory=list)
    insufficient_context: bool


class ChatResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    request: ChatResolvedRequest
    response: ChatAnswer
    cache: dict[str, bool]
