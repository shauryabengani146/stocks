"""
Yahoo Finance scraper - demonstrates handling a JavaScript-heavy site.

Yahoo's quote/news page hydrates its article list client-side, so a plain HTTP
GET returns an empty shell.  We therefore drive a real headless browser with
Playwright, let the page render, then hand the resulting HTML to BeautifulSoup
for parsing.  Like Finviz it only surfaces recent stories (no history), so
``supports_history = False``.

Graceful degradation
---------------------
Playwright needs a one-time ``playwright install chromium`` to download its
browser binary.  If Playwright is not importable, or the browser has not been
installed, this scraper logs a clear message and returns an empty list instead
of crashing the whole scrape job - the other sources keep working.
"""

from __future__ import annotations

import logging

from bs4 import BeautifulSoup

from .. import config
from ..models import Article
from .base import BaseScraper

log = logging.getLogger("scraper.yahoo_finance")

# Import Playwright lazily/defensively so the app runs even if it is absent.
try:
    from playwright.sync_api import TimeoutError as PWTimeout  # noqa: F401
    from playwright.sync_api import sync_playwright

    _PLAYWRIGHT_AVAILABLE = True
except ImportError:  # pragma: no cover - depends on the environment
    _PLAYWRIGHT_AVAILABLE = False


_URL = "https://finance.yahoo.com/quote/{ticker}/news"


class YahooFinanceScraper(BaseScraper):
    name = "yahoo_finance"
    source_label = "Yahoo Finance"
    supports_history = False

    def scrape_recent(self, ticker: str, company: str | None) -> list[Article]:
        if not _PLAYWRIGHT_AVAILABLE:
            log.warning(
                "Playwright not installed - skipping Yahoo Finance. "
                "Install it with `pip install playwright && playwright install chromium`."
            )
            return []

        url = _URL.format(ticker=ticker.upper())
        try:
            html = self._render(url)
        except Exception as exc:  # broad: browser launch/navigation is fragile
            log.warning("Yahoo Finance render failed for %s: %s", ticker, exc)
            return []

        return self._parse(html, ticker)

    # ------------------------------------------------------------------ #
    # Browser rendering
    # ------------------------------------------------------------------ #
    def _render(self, url: str) -> str:
        """Load *url* in headless Chromium and return the rendered HTML."""
        import random

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=config.PLAYWRIGHT_HEADLESS)
            try:
                context = browser.new_context(
                    user_agent=random.choice(config.USER_AGENTS),
                    locale="en-US",
                    viewport={"width": 1366, "height": 900},
                )
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded",
                          timeout=int(config.REQUEST_TIMEOUT * 1000))
                # Give the client-side news stream a moment to hydrate.  We wait
                # for *any* news link rather than a brittle exact selector.
                try:
                    page.wait_for_selector("a[href*='/news/']", timeout=8000)
                except Exception:
                    pass  # fall through - _parse handles an empty result
                return page.content()
            finally:
                browser.close()

    # ------------------------------------------------------------------ #
    # Parsing - edit here if Yahoo restructures its markup.
    # ------------------------------------------------------------------ #
    def _parse(self, html: str, ticker: str) -> list[Article]:
        soup = BeautifulSoup(html, "lxml")
        seen: set[str] = set()
        articles: list[Article] = []

        # Yahoo's class names are hashed and change often, so we anchor on the
        # stable signal instead: links whose href points at a news article and
        # which carry a non-trivial headline as their text.
        for a in soup.select("a[href*='/news/']"):
            href = a.get("href", "")
            headline = a.get_text(strip=True)
            if not href or len(headline) < 25:  # skip nav / "More" style links
                continue

            # Normalise protocol-relative / relative hrefs to absolute URLs.
            if href.startswith("//"):
                href = "https:" + href
            elif href.startswith("/"):
                href = "https://finance.yahoo.com" + href

            if href in seen:
                continue
            seen.add(href)

            articles.append(
                self._article(
                    ticker=ticker,
                    headline=headline,
                    url=href,
                    source=self.source_label,
                    published_at=None,  # Yahoo shows relative times; leave undated
                )
            )

        log.info("Yahoo Finance: %d items for %s", len(articles), ticker)
        return articles
