import re
from typing import Any

import yfinance as yf

from app.core.exceptions import InvalidTickerError, NoPriceHistoryError, StockDataError
from app.models.schemas import StockHistory, StockHistoryPoint

TICKER_PATTERN = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


class StockClient:
    def __init__(self, ticker_factory: Any = yf.Ticker) -> None:
        self._ticker_factory = ticker_factory

    def get_history(self, ticker: str, period: str = "30d") -> StockHistory:
        normalized_ticker = self._normalize_ticker(ticker)
        ticker_client = self._ticker_factory(normalized_ticker)

        try:
            history_df = ticker_client.history(period=period, interval="1d", auto_adjust=False)
        except Exception as exc:
            raise StockDataError(f"Failed to fetch price history for {normalized_ticker}.") from exc

        if history_df.empty:
            raise NoPriceHistoryError(
                f"No price history available for {normalized_ticker}. The ticker may be invalid or have no recent data."
            )

        adjusted_close_series = self._get_adjusted_close_series(history_df)
        company_name = self._get_company_name(ticker_client)
        history_points: list[StockHistoryPoint] = []

        for index, row in history_df.iterrows():
            adjusted_close = self._to_float(adjusted_close_series.loc[index])
            if adjusted_close is None:
                continue

            history_points.append(
                StockHistoryPoint(
                    date=index.date(),
                    open=self._to_float(row.get("Open")),
                    high=self._to_float(row.get("High")),
                    low=self._to_float(row.get("Low")),
                    close=self._to_float(row.get("Close")),
                    adjusted_close=adjusted_close,
                    volume=self._to_int(row.get("Volume")),
                )
            )

        if not history_points:
            raise NoPriceHistoryError(f"No usable price history rows were available for {normalized_ticker}.")

        return StockHistory(
            ticker=normalized_ticker,
            company_name=company_name,
            history=history_points,
        )

    def _normalize_ticker(self, ticker: str) -> str:
        normalized_ticker = ticker.strip().upper()
        if not normalized_ticker or not TICKER_PATTERN.match(normalized_ticker):
            raise InvalidTickerError("Ticker must contain only letters, numbers, periods, or hyphens.")
        return normalized_ticker

    def _get_adjusted_close_series(self, history_df: Any) -> Any:
        if "Adj Close" in history_df.columns:
            close_series = history_df["Close"] if "Close" in history_df.columns else None
            adjusted_close = history_df["Adj Close"].where(history_df["Adj Close"].notna(), close_series)
        elif "Close" in history_df.columns:
            adjusted_close = history_df["Close"]
        else:
            raise NoPriceHistoryError("Price history is missing both 'Adj Close' and 'Close' columns.")

        return adjusted_close

    def _get_company_name(self, ticker_client: Any) -> str | None:
        try:
            info = getattr(ticker_client, "info", None)
        except Exception:
            return None
        if not isinstance(info, dict):
            return None

        company_name = info.get("longName") or info.get("shortName")
        return company_name.strip() if isinstance(company_name, str) and company_name.strip() else None

    @staticmethod
    def _to_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            if value != value:
                return None
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _to_int(value: Any) -> int | None:
        if value is None:
            return None
        try:
            if value != value:
                return None
            return int(value)
        except (TypeError, ValueError):
            return None
