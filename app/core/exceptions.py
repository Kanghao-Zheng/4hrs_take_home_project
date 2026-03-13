class AppError(Exception):
    """Base application error."""


class InvalidTickerError(AppError):
    """Raised when the ticker format is invalid."""


class NoPriceHistoryError(AppError):
    """Raised when no historical price data is available."""


class StockDataError(AppError):
    """Raised when an upstream stock data call fails."""


class NewsProviderError(AppError):
    """Raised when a news provider call fails."""


class CachedAnalysisNotFoundError(AppError):
    """Raised when a cached analysis payload is required but missing."""


class LLMServiceError(AppError):
    """Raised when the LLM service is unavailable or returns an invalid result."""
