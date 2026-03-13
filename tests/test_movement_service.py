from datetime import date

import pytest

from app.clients.stock_client import StockClient
from app.core.exceptions import InvalidTickerError, NoPriceHistoryError
from app.models.schemas import StockHistory, StockHistoryPoint
from app.services.movement_service import MovementService


def build_history(adjusted_closes: list[float]) -> StockHistory:
    points = [
        StockHistoryPoint(
            date=date(2026, 1, day + 1),
            open=value,
            high=value,
            low=value,
            close=value,
            adjusted_close=value,
            volume=1_000_000,
        )
        for day, value in enumerate(adjusted_closes)
    ]
    return StockHistory(ticker="TEST", company_name="Test Corp", history=points)


def test_detect_major_movements_uses_default_threshold() -> None:
    service = MovementService(default_threshold=2.0)
    history = build_history([100.0, 102.5, 101.0, 98.0])

    analysis = service.detect_major_movements(history)

    assert len(analysis.events) == 2
    assert analysis.events[0].direction == "up"
    assert analysis.events[0].change_pct == 2.5
    assert analysis.events[1].direction == "down"
    assert analysis.events[1].change_pct == -2.9703


def test_detect_major_movements_returns_empty_when_below_threshold() -> None:
    service = MovementService(default_threshold=2.0)
    history = build_history([100.0, 101.0, 101.5])

    analysis = service.detect_major_movements(history)

    assert analysis.events == []


def test_detect_major_movements_rejects_non_positive_threshold() -> None:
    service = MovementService(default_threshold=2.0)
    history = build_history([100.0, 103.0])

    with pytest.raises(ValueError, match="greater than zero"):
        service.detect_major_movements(history, threshold=0)


class FakeTicker:
    def __init__(self, history_df, info=None):
        self._history_df = history_df
        self.info = info or {}

    def history(self, period: str, interval: str, auto_adjust: bool):
        assert period == "30d"
        assert interval == "1d"
        assert auto_adjust is False
        return self._history_df


def test_stock_client_rejects_invalid_ticker() -> None:
    client = StockClient()

    with pytest.raises(InvalidTickerError, match="Ticker must contain"):
        client.get_history("bad ticker!")


def test_stock_client_raises_when_history_is_empty() -> None:
    pandas = pytest.importorskip("pandas")
    empty_df = pandas.DataFrame()
    client = StockClient(ticker_factory=lambda _: FakeTicker(empty_df))

    with pytest.raises(NoPriceHistoryError, match="No price history available"):
        client.get_history("AAPL")


def test_stock_client_falls_back_to_close_when_adj_close_is_missing() -> None:
    pandas = pytest.importorskip("pandas")
    history_df = pandas.DataFrame(
        [
            {"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.5, "Volume": 1000},
            {"Open": 101.0, "High": 103.0, "Low": 100.0, "Close": 102.0, "Volume": 1200},
        ],
        index=pandas.to_datetime(["2026-01-02", "2026-01-03"]),
    )
    client = StockClient(ticker_factory=lambda _: FakeTicker(history_df, info={"longName": "Example Inc."}))

    stock_history = client.get_history("AAPL")

    assert stock_history.company_name == "Example Inc."
    assert [point.adjusted_close for point in stock_history.history] == [100.5, 102.0]
