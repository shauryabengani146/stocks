"""
Pydantic request/response models and the internal ``Article`` container.

Keeping the wire contract in one place makes the FastAPI layer thin and gives
the frontend a stable, self-documenting schema (visible at /docs).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class Article(BaseModel):
    """A single news item, used both internally by scrapers and on the wire."""

    ticker: str
    headline: str
    url: str
    source: str = "Unknown"
    # ISO-8601 date/datetime string (e.g. "2024-01-02T08:00:00+00:00").
    published_at: Optional[str] = None
    # Which scraper produced this row - handy for debugging and for the UI.
    scraper: str = ""


class ScrapeRequest(BaseModel):
    """Body for POST /api/scrape."""

    ticker: str = Field(..., min_length=1, max_length=12, examples=["AAPL"])
    # Optional ISO dates (YYYY-MM-DD).  When omitted the backend defaults to the
    # last DEFAULT_LOOKBACK_DAYS days (~2 years).
    start_date: Optional[date] = None
    end_date: Optional[date] = None

    @field_validator("ticker")
    @classmethod
    def _normalise_ticker(cls, v: str) -> str:
        # Tickers are case-insensitive; store/query them uppercased and stripped.
        return v.strip().upper()


class ScrapeJobStatus(BaseModel):
    """Snapshot of a background scrape job (GET /api/jobs/{id})."""

    job_id: str
    ticker: str
    status: str  # queued | running | done | error
    progress: int = 0  # units of work completed
    total: int = 0  # total units of work
    new_articles: int = 0  # rows inserted so far
    message: str = ""
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class NewsResponse(BaseModel):
    """Payload for GET /api/news/{ticker}."""

    ticker: str
    count: int
    articles: list[Article]


class AnalyticsResponse(BaseModel):
    """Payload for GET /api/analytics/{ticker}."""

    ticker: str
    total_articles: int
    average_sentiment: float
    sentiment_distribution: dict[str, int]
    sentiment_percentages: dict[str, float]
    volume_by_month: dict[str, int]
    top_keywords: list[tuple[str, int]]
    sentiment_pie_chart: dict
    volume_chart: dict
    keywords_chart: dict
