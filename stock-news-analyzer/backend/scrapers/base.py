"""
Scraper framework: the ``BaseScraper`` contract plus shared "good citizen"
machinery (User-Agent rotation, per-domain politeness delays, retrying HTTP).

Every concrete scraper subclasses ``BaseScraper`` and implements *one* of:

* ``scrape_window(ticker, company, win_start, win_end)`` - for sources that can
  be queried by an explicit historical date range (set ``supports_history =
  True``).  Called once per calendar month.
* ``scrape_recent(ticker, company)`` - for sources that only expose the latest
  headlines (set ``supports_history = False``).  Called once per refresh.

The base class deliberately owns the *how* (being polite, looking like a
browser, retrying transient failures) so that subclasses only deal with the
*what* (turning a page into ``Article`` objects).  When a site's HTML changes,
you edit exactly one small, well-commented ``_parse`` method - nothing else.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from abc import ABC
from datetime import date, datetime
from urllib.parse import urlparse

import requests

from .. import config
from ..models import Article

log = logging.getLogger("scraper")

# --------------------------------------------------------------------------- #
# Per-domain rate limiting
# --------------------------------------------------------------------------- #
# We track the timestamp of the last request *per hostname* in a module-level
# map guarded by a lock.  Because scrape jobs run in worker threads, this lock
# ensures two concurrent jobs hitting the same host still space their requests
# out, rather than both firing at once.
_last_request_at: dict[str, float] = {}
_rate_lock = threading.Lock()


def _polite_wait(host: str) -> None:
    """Block until it is polite to hit *host* again, then reserve the slot."""
    delay = random.uniform(config.POLITENESS_MIN_DELAY, config.POLITENESS_MAX_DELAY)
    with _rate_lock:
        now = time.monotonic()
        last = _last_request_at.get(host, 0.0)
        wait = (last + delay) - now
        if wait > 0:
            time.sleep(wait)
        # Reserve *now* (post-sleep) so overlapping callers queue behind us.
        _last_request_at[host] = time.monotonic()


class BaseScraper(ABC):
    """Common behaviour shared by every concrete scraper."""

    #: Stable identifier - used as the DB ``source``/``scraper`` value, the
    #: config key in ENABLED_SCRAPERS, and the label shown in the UI.
    name: str = "base"

    #: Human-friendly source label stored on each article.
    source_label: str = "Base"

    #: Whether this source can be queried by historical month window.
    supports_history: bool = False

    def __init__(self) -> None:
        # A persistent session reuses TCP connections and cookies, which both
        # speeds things up and looks more like a real browser.
        self.session = requests.Session()

    # ------------------------------------------------------------------ #
    # Polite HTTP helper (used by requests-based scrapers)
    # ------------------------------------------------------------------ #
    def http_get(self, url: str, **kwargs) -> requests.Response:
        """
        GET *url* politely: random UA, per-domain delay, timeout, and retry on
        transient failures with exponential backoff.

        Raises ``requests.RequestException`` if every attempt fails.
        """
        host = urlparse(url).netloc
        headers = {
            "User-Agent": random.choice(config.USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Connection": "keep-alive",
        }
        headers.update(kwargs.pop("headers", {}))

        last_exc: Exception | None = None
        for attempt in range(1, config.MAX_RETRIES + 1):
            _polite_wait(host)  # politeness applies to every attempt
            try:
                resp = self.session.get(
                    url,
                    headers=headers,
                    timeout=config.REQUEST_TIMEOUT,
                    **kwargs,
                )
                # 429/5xx are worth retrying; 4xx (except 429) are not.
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise requests.HTTPError(
                        f"{resp.status_code} from {host}", response=resp
                    )
                resp.raise_for_status()
                return resp
            except requests.RequestException as exc:
                last_exc = exc
                backoff = min(2 ** attempt, 30)
                log.warning(
                    "GET %s failed (attempt %d/%d): %s - retrying in %ds",
                    url, attempt, config.MAX_RETRIES, exc, backoff,
                )
                if attempt < config.MAX_RETRIES:
                    time.sleep(backoff)

        assert last_exc is not None
        raise last_exc

    # ------------------------------------------------------------------ #
    # Subclass hooks - override the one that matches ``supports_history``.
    # ------------------------------------------------------------------ #
    def scrape_window(
        self, ticker: str, company: str | None, win_start: date, win_end: date
    ) -> list[Article]:
        """Fetch articles for one historical [win_start, win_end) window."""
        raise NotImplementedError

    def scrape_recent(self, ticker: str, company: str | None) -> list[Article]:
        """Fetch the latest available headlines (no date filtering)."""
        raise NotImplementedError

    # ------------------------------------------------------------------ #
    # Small shared helpers
    # ------------------------------------------------------------------ #
    def _article(
        self,
        ticker: str,
        headline: str,
        url: str,
        source: str | None = None,
        published_at: datetime | str | None = None,
    ) -> Article:
        """Build a normalised ``Article`` tagged with this scraper's name."""
        if isinstance(published_at, datetime):
            published_at = published_at.isoformat()
        return Article(
            ticker=ticker.strip().upper(),
            headline=headline.strip(),
            url=url.strip(),
            source=(source or self.source_label).strip(),
            published_at=published_at,
            scraper=self.name,
        )
