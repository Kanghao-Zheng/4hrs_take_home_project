from app.core.config import get_settings
from app.models.schemas import MovementAnalysis, MovementEvent, StockHistory


class MovementService:
    def __init__(self, default_threshold: float | None = None) -> None:
        settings = get_settings()
        self._default_threshold = (
            default_threshold if default_threshold is not None else settings.default_movement_threshold
        )

    def detect_major_movements(
        self,
        stock_history: StockHistory,
        threshold: float | None = None,
    ) -> MovementAnalysis:
        effective_threshold = threshold if threshold is not None else self._default_threshold
        if effective_threshold <= 0:
            raise ValueError("Movement threshold must be greater than zero.")

        sorted_history = sorted(stock_history.history, key=lambda item: item.date)
        events: list[MovementEvent] = []

        for previous_point, current_point in zip(sorted_history, sorted_history[1:]):
            previous_adjusted_close = previous_point.adjusted_close
            current_adjusted_close = current_point.adjusted_close
            if previous_adjusted_close == 0:
                continue

            # TODO: A production trigger could normalize moves with a rolling 20-day return z-score.
            change_pct = ((current_adjusted_close - previous_adjusted_close) / previous_adjusted_close) * 100
            if abs(change_pct) < effective_threshold:
                continue

            events.append(
                MovementEvent(
                    date=current_point.date,
                    previous_date=previous_point.date,
                    adjusted_close=round(current_adjusted_close, 4),
                    previous_adjusted_close=round(previous_adjusted_close, 4),
                    change_pct=round(change_pct, 4),
                    direction="up" if change_pct > 0 else "down",
                )
            )

        return MovementAnalysis(
            ticker=stock_history.ticker,
            threshold=effective_threshold,
            events=events,
        )
