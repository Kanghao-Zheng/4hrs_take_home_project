import hashlib
import json
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.models.analysis_cache import AnalysisCache
from app.models.schemas import AnalysisResponse


class CacheService:
    def build_request_key(
        self,
        *,
        ticker: str,
        start_date: date,
        end_date: date,
        threshold: float,
        direction: str,
    ) -> str:
        signature = {
            "ticker": ticker.upper(),
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "threshold": round(threshold, 4),
            "direction": direction,
        }
        serialized_signature = json.dumps(signature, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(serialized_signature.encode("utf-8")).hexdigest()

    def get_cached_analysis(self, db: Session, *, ticker: str, request_key: str) -> AnalysisResponse | None:
        cache_row = (
            db.query(AnalysisCache)
            .filter(AnalysisCache.ticker == ticker.upper(), AnalysisCache.request_key == request_key)
            .one_or_none()
        )
        if not cache_row:
            return None

        payload = json.loads(cache_row.payload_json)
        analysis = AnalysisResponse.model_validate(payload)
        return analysis.model_copy(update={"cache": {"hit": True}})

    def upsert_cached_analysis(
        self,
        db: Session,
        *,
        ticker: str,
        request_key: str,
        analysis: AnalysisResponse,
    ) -> AnalysisResponse:
        payload = analysis.model_dump(mode="json")
        cache_row = (
            db.query(AnalysisCache)
            .filter(AnalysisCache.ticker == ticker.upper(), AnalysisCache.request_key == request_key)
            .one_or_none()
        )

        if cache_row is None:
            cache_row = AnalysisCache(
                ticker=ticker.upper(),
                request_key=request_key,
                payload_json=json.dumps(payload),
                updated_at=datetime.now(timezone.utc),
            )
            db.add(cache_row)
        else:
            cache_row.payload_json = json.dumps(payload)
            cache_row.updated_at = datetime.now(timezone.utc)

        db.commit()
        return analysis.model_copy(update={"cache": {"hit": False}})
