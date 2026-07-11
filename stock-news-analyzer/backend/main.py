"""
FastAPI application: HTTP surface + static frontend hosting.

Endpoints
---------
GET  /                       -> the single-page frontend (frontend/index.html)
POST /api/scrape             -> start a background scrape, returns a job id
GET  /api/jobs/{job_id}      -> poll a scrape job's status/progress
GET  /api/news/{ticker}      -> read stored articles for a ticker (from SQLite)
GET  /api/analytics/{ticker} -> analytics dashboard data (sentiment, volume, keywords)
GET  /api/health             -> liveness probe

The handlers stay intentionally thin: they validate input and delegate to the
database / job manager.  Interactive API docs are auto-generated at /docs.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, database
from .jobs import manager
from .models import AnalyticsResponse, NewsResponse, ScrapeJobStatus, ScrapeRequest
from .utils.analytics import analyze_articles, build_plotly_keywords_chart, build_plotly_sentiment_pie, build_plotly_volume_chart

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger("app")

app = FastAPI(
    title="Stock News Analyzer",
    version="1.0.0",
    description="Free, self-hosted stock-news aggregation via polite scraping.",
)

# CORS is permissive because this is a local developer tool.  Lock the origins
# down before exposing it anywhere real.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    database.init_db()
    log.info("Database ready at %s", config.DB_PATH)
    log.info("Enabled scrapers: %s", ", ".join(config.ENABLED_SCRAPERS) or "(none)")


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/scrape", response_model=ScrapeJobStatus)
def start_scrape(req: ScrapeRequest) -> ScrapeJobStatus:
    """
    Kick off a background scrape for a ticker over a date range.

    Missing dates default to the last ~2 years.  Returns the initial job status;
    poll ``/api/jobs/{job_id}`` for progress.  Because scraped windows are
    cached, calling this repeatedly is cheap - only genuinely-missing windows
    are fetched.
    """
    today = date.today()
    end = req.end_date or today
    start = req.start_date or (end - timedelta(days=config.DEFAULT_LOOKBACK_DAYS))

    if start > end:
        raise HTTPException(400, "start_date must be on or before end_date")
    if end > today:
        end = today  # nothing to scrape in the future

    job_id = manager.start(req.ticker, start, end)
    status = manager.get(job_id)
    assert status is not None
    return status


@app.get("/api/jobs/{job_id}", response_model=ScrapeJobStatus)
def job_status(job_id: str) -> ScrapeJobStatus:
    status = manager.get(job_id)
    if status is None:
        raise HTTPException(404, "Unknown job id")
    return status


@app.get("/api/news/{ticker}", response_model=NewsResponse)
def get_news(
    ticker: str,
    start: str | None = Query(None, description="Inclusive ISO date YYYY-MM-DD"),
    end: str | None = Query(None, description="Inclusive ISO date YYYY-MM-DD"),
    limit: int = Query(2000, ge=1, le=10000),
) -> NewsResponse:
    """Return stored articles for *ticker* (newest first).  Reads only the DB."""
    ticker = ticker.strip().upper()
    articles = database.get_articles(ticker, start=start, end=end, limit=limit)
    return NewsResponse(ticker=ticker, count=len(articles), articles=articles)


@app.get("/api/analytics/{ticker}", response_model=AnalyticsResponse)
def get_analytics(
    ticker: str,
    start: str | None = Query(None, description="Inclusive ISO date YYYY-MM-DD"),
    end: str | None = Query(None, description="Inclusive ISO date YYYY-MM-DD"),
    limit: int = Query(2000, ge=1, le=10000),
) -> AnalyticsResponse:
    """
    Return analytics dashboard data for *ticker*.

    Includes sentiment distribution, article volume over time, top keywords,
    and Plotly chart JSON objects ready for frontend rendering.
    """
    ticker = ticker.strip().upper()
    articles = database.get_articles(ticker, start=start, end=end, limit=limit)

    # Convert Article objects to dicts for analytics processing.
    article_dicts = [a.model_dump() for a in articles]

    # Compute aggregated analytics.
    analytics = analyze_articles(article_dicts)

    # Build Plotly charts as JSON.
    sentiment_chart = build_plotly_sentiment_pie(analytics)
    volume_chart = build_plotly_volume_chart(analytics)
    keywords_chart = build_plotly_keywords_chart(analytics)

    return AnalyticsResponse(
        ticker=ticker,
        total_articles=analytics["total_articles"],
        average_sentiment=analytics["average_sentiment"],
        sentiment_distribution=analytics["sentiment_distribution"],
        sentiment_percentages=analytics["sentiment_percentages"],
        volume_by_month=analytics["volume_by_month"],
        top_keywords=analytics["top_keywords"],
        sentiment_pie_chart=sentiment_chart,
        volume_chart=volume_chart,
        keywords_chart=keywords_chart,
    )


# --------------------------------------------------------------------------- #
# Frontend (served last so /api/* routes win)
# --------------------------------------------------------------------------- #
@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(config.FRONTEND_DIR / "index.html")


# Any additional static assets (none by default, but future-proofed).
if config.FRONTEND_DIR.exists():
    app.mount(
        "/static",
        StaticFiles(directory=config.FRONTEND_DIR),
        name="static",
    )
