"""
Central configuration for the stock-news-analyzer backend.

Everything that a maintainer might reasonably want to tune lives here so that
the rest of the code base can stay focused on behaviour rather than magic
numbers.  Values can be overridden at runtime via environment variables, which
keeps the code 12-factor friendly without pulling in an extra settings library.
"""

from __future__ import annotations

import os
from pathlib import Path

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
# <repo>/backend/config.py  ->  parents[1] == <repo root: stock-news-analyzer/>
BASE_DIR: Path = Path(__file__).resolve().parents[1]
DATA_DIR: Path = BASE_DIR / "data"
FRONTEND_DIR: Path = BASE_DIR / "frontend"

# The SQLite file.  Override with STOCK_NEWS_DB to point at another location.
DB_PATH: Path = Path(os.getenv("STOCK_NEWS_DB", str(DATA_DIR / "news.db")))

# --------------------------------------------------------------------------- #
# Politeness / anti-blocking knobs
# --------------------------------------------------------------------------- #
# A random delay in [MIN, MAX] seconds is applied *per domain* before every
# outbound request.  This is the single most important lever for not getting
# your IP blocked, so keep it conservative.
POLITENESS_MIN_DELAY: float = float(os.getenv("POLITENESS_MIN_DELAY", "1.5"))
POLITENESS_MAX_DELAY: float = float(os.getenv("POLITENESS_MAX_DELAY", "4.0"))

# HTTP request timeout (seconds) for the `requests`-based scrapers.
REQUEST_TIMEOUT: float = float(os.getenv("REQUEST_TIMEOUT", "20"))

# How many times to retry a failed HTTP GET before giving up on a request.
MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "3"))

# A rotating pool of realistic desktop User-Agent strings.  One is chosen at
# random per request (see scrapers/base.py).  Keeping several major
# browser/OS combinations makes the traffic look organic.
USER_AGENTS: list[str] = [
    # Chrome / Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    # Chrome / macOS
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    # Firefox / Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) "
    "Gecko/20100101 Firefox/126.0",
    # Firefox / Linux
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:125.0) "
    "Gecko/20100101 Firefox/125.0",
    # Safari / macOS
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    # Edge / Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
]

# --------------------------------------------------------------------------- #
# Scraping behaviour
# --------------------------------------------------------------------------- #
# Historical coverage is fetched one calendar month at a time so that Google
# News actually surfaces older articles instead of only the latest handful.
# Two years therefore expands to ~24 windowed requests per historical source.
HISTORY_WINDOW_MONTHS: int = int(os.getenv("HISTORY_WINDOW_MONTHS", "1"))

# The default look-back when a caller does not supply an explicit date range.
DEFAULT_LOOKBACK_DAYS: int = int(os.getenv("DEFAULT_LOOKBACK_DAYS", str(365 * 2)))

# "Recent" sources (and the current, still-growing month of historical
# sources) are considered stale after this many hours and will be re-scraped.
# Past months are treated as immutable and are never re-fetched.
RECENT_REFRESH_HOURS: float = float(os.getenv("RECENT_REFRESH_HOURS", "12"))

# Which scrapers are active.  Comma-separated env override, e.g.
# STOCK_NEWS_SCRAPERS="google_news,finviz".  Empty entries are ignored.
_enabled = os.getenv("STOCK_NEWS_SCRAPERS", "google_news,finviz,yahoo_finance")
ENABLED_SCRAPERS: list[str] = [s.strip() for s in _enabled.split(",") if s.strip()]

# Run Playwright's Chromium headless.  Set to "0" to watch it work while
# debugging selector changes.
PLAYWRIGHT_HEADLESS: bool = os.getenv("PLAYWRIGHT_HEADLESS", "1") != "0"
