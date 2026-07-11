"""
SQLite persistence layer.

Design goals
------------
* **Never scrape the same thing twice.**  Two mechanisms cooperate:
  1. ``articles.url`` is UNIQUE, so re-inserting a known article is a no-op
     (``INSERT OR IGNORE``).  This dedupes across *sources* as well - the same
     story syndicated on two sites collapses to one row only if the URL is
     identical, which is the safe behaviour.
  2. ``scraped_windows`` records which (ticker, source, window) combinations we
     have already fetched.  A "window" is a month string like ``2024-03`` for
     historical sources, or the sentinel ``recent`` for live sources.  Past
     months are immutable and skipped forever; the current month and ``recent``
     windows expire after ``RECENT_REFRESH_HOURS`` so fresh news still flows in.

* **Thread-safe by construction.**  Background scrape jobs run in worker threads
  while HTTP handlers read on the main thread.  Rather than share one
  connection, every call opens a short-lived connection.  WAL journalling plus a
  ``busy_timeout`` lets readers and a single writer coexist without
  "database is locked" errors.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterable, Iterator

from . import config
from .models import Article

# --------------------------------------------------------------------------- #
# Connection handling
# --------------------------------------------------------------------------- #


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Yield a configured connection and guarantee commit/rollback + close."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        config.DB_PATH,
        timeout=30,  # seconds to wait on a locked db before raising
        detect_types=0,
    )
    conn.row_factory = sqlite3.Row
    # WAL lets one writer + many readers proceed concurrently; busy_timeout
    # makes the (rare) writer contention block-and-retry instead of erroring.
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- #
# Schema
# --------------------------------------------------------------------------- #

_SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker        TEXT NOT NULL,
    headline      TEXT NOT NULL,
    url           TEXT NOT NULL UNIQUE,          -- dedupe key
    source        TEXT NOT NULL DEFAULT 'Unknown',
    published_at  TEXT,                          -- ISO-8601, may be NULL
    scraper       TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_articles_ticker_date
    ON articles (ticker, published_at DESC);

-- Bookkeeping of which (ticker, source, window) slices are already fetched.
CREATE TABLE IF NOT EXISTS scraped_windows (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker        TEXT NOT NULL,
    source        TEXT NOT NULL,
    window        TEXT NOT NULL,                 -- 'YYYY-MM' or 'recent'
    article_count INTEGER NOT NULL DEFAULT 0,
    scraped_at    TEXT NOT NULL,
    UNIQUE (ticker, source, window)
);
"""


def init_db() -> None:
    """Create tables/indexes if they do not exist.  Safe to call repeatedly."""
    with _connect() as conn:
        conn.executescript(_SCHEMA)


# --------------------------------------------------------------------------- #
# Article writes / reads
# --------------------------------------------------------------------------- #


def insert_articles(articles: Iterable[Article]) -> int:
    """
    Insert articles, ignoring any whose URL we already have.

    Returns the number of *new* rows actually written.
    """
    rows = [
        (
            a.ticker.strip().upper(),
            a.headline.strip(),
            a.url.strip(),
            (a.source or "Unknown").strip(),
            a.published_at,
            a.scraper,
            _now_iso(),
        )
        for a in articles
        if a.url and a.headline  # never store empty junk
    ]
    if not rows:
        return 0

    with _connect() as conn:
        before = conn.total_changes
        conn.executemany(
            """
            INSERT OR IGNORE INTO articles
                (ticker, headline, url, source, published_at, scraper, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        # total_changes counts rows actually inserted (IGNORE'd rows don't count).
        return conn.total_changes - before


def get_articles(
    ticker: str,
    start: str | None = None,
    end: str | None = None,
    limit: int = 2000,
) -> list[Article]:
    """
    Return stored articles for *ticker*, newest first.

    ``start``/``end`` are inclusive ISO date strings (YYYY-MM-DD).  Rows with a
    NULL ``published_at`` are always included so undated items are never hidden.
    """
    clauses = ["ticker = ?"]
    params: list[object] = [ticker.strip().upper()]

    if start:
        clauses.append("(published_at IS NULL OR published_at >= ?)")
        params.append(start)
    if end:
        # Compare against end-of-day so an inclusive end date behaves intuitively.
        clauses.append("(published_at IS NULL OR published_at <= ?)")
        params.append(f"{end}T23:59:59+00:00")

    where = " AND ".join(clauses)
    params.append(limit)

    with _connect() as conn:
        cur = conn.execute(
            f"""
            SELECT ticker, headline, url, source, published_at, scraper
            FROM articles
            WHERE {where}
            ORDER BY (published_at IS NULL), published_at DESC
            LIMIT ?
            """,
            params,
        )
        return [
            Article(
                ticker=r["ticker"],
                headline=r["headline"],
                url=r["url"],
                source=r["source"],
                published_at=r["published_at"],
                scraper=r["scraper"],
            )
            for r in cur.fetchall()
        ]


def count_articles(ticker: str) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "SELECT COUNT(*) AS n FROM articles WHERE ticker = ?",
            (ticker.strip().upper(),),
        )
        return int(cur.fetchone()["n"])


# --------------------------------------------------------------------------- #
# Window bookkeeping
# --------------------------------------------------------------------------- #


def is_window_fresh(ticker: str, source: str, window: str) -> bool:
    """
    Has (ticker, source, window) already been scraped *and still valid*?

    Past-month windows are immutable -> always fresh once recorded.
    The ``recent`` sentinel and the current month expire after
    ``RECENT_REFRESH_HOURS`` so we keep picking up newly published stories.
    """
    with _connect() as conn:
        cur = conn.execute(
            """
            SELECT scraped_at FROM scraped_windows
            WHERE ticker = ? AND source = ? AND window = ?
            """,
            (ticker.strip().upper(), source, window),
        )
        row = cur.fetchone()

    if row is None:
        return False

    current_month = datetime.now(timezone.utc).strftime("%Y-%m")
    expires = window == "recent" or window == current_month
    if not expires:
        return True  # a completed past month never needs refreshing

    try:
        scraped_at = datetime.fromisoformat(row["scraped_at"])
    except (TypeError, ValueError):
        return False
    age_hours = (datetime.now(timezone.utc) - scraped_at).total_seconds() / 3600.0
    return age_hours < config.RECENT_REFRESH_HOURS


def mark_window_scraped(ticker: str, source: str, window: str, count: int) -> None:
    """Record (or refresh) a scraped window with the number of articles found."""
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO scraped_windows (ticker, source, window, article_count, scraped_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (ticker, source, window)
            DO UPDATE SET article_count = excluded.article_count,
                          scraped_at    = excluded.scraped_at
            """,
            (ticker.strip().upper(), source, window, count, _now_iso()),
        )
