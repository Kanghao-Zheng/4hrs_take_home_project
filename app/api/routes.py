from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    CachedAnalysisNotFoundError,
    InvalidTickerError,
    LLMServiceError,
    NewsProviderError,
    NoPriceHistoryError,
    StockDataError,
)
from app.db.session import get_db_session
from app.models.schemas import AnalysisResponse, ChatRequest, ChatResponse
from app.services.analysis_service import AnalysisService
from app.services.chat_service import ChatService

router = APIRouter()


def get_analysis_service() -> AnalysisService:
    return AnalysisService()


def get_chat_service() -> ChatService:
    return ChatService()


@router.get("/health")
def health_check(
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "app": settings.app_name,
        "environment": settings.app_env,
    }


@router.get("/analyze", response_model=AnalysisResponse)
def analyze_ticker(
    ticker: str = Query(..., min_length=1),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    threshold: float | None = Query(default=None, gt=0),
    direction: str = Query(default="all", pattern="^(up|down|all)$"),
    db: Session = Depends(get_db_session),
    analysis_service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisResponse:
    try:
        return analysis_service.analyze(
            db,
            ticker=ticker,
            start_date=start_date,
            end_date=end_date,
            threshold=threshold,
            direction=direction,
        )
    except InvalidTickerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except NoPriceHistoryError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (StockDataError, NewsProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/chat", response_model=ChatResponse)
def chat_with_analysis(
    request: ChatRequest,
    db: Session = Depends(get_db_session),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    try:
        return chat_service.answer_question(db, request=request)
    except CachedAnalysisNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMServiceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
