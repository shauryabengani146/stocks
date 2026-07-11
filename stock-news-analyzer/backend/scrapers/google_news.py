"""
Google News RSS scraper - the primary, history-capable source.

Why this is the backbone
------------------------
Google News exposes a *free, key-less* RSS search endpoint that honours Google
search operators, including ``after:`` / ``before:`` date filters.  By issuing
one query per calendar month we coax it into surfacing articles from across the
whole 2-year look-back instead of only the latest few - something no other free
source does nearly as well.  The response is plain RSS/XML, so BeautifulSoup
(with the ``xml`` parser) is all we need; no browser required.

Endpoint shape:
    https://news.google.com/rss/search?q=<query>&hl=en-US&gl=US&ceid=US:en

Maintenance note: if Google ever changes the feed structure, the only thing you
need to touch is ``_parse_feed`` below - each field extraction is on its own
line and commented.
"""

from __future__ import annotations

import logging
from datetime import date
from urllib.parse import quote_plus

from bs4 import BeautifulSoup
from dateutil import parser as dateparser

from ..models import Article
from .base import BaseScraper

log = logging.getLogger("scraper.google_news")

_BASE_URL = "https://news.google.com/rss/search"
# Locale params: US English results.  hl=language, gl=country, ceid=country:lang.
_LOCALE = "hl=en-US&gl=US&ceid=US:en"


class GoogleNewsScraper(BaseScraper):
    name = "google_news"
    source_label = "Google News"
    supports_history = True

    def scrape_window(
        self, ticker: str, company: str | None, win_start: date, win_end: date
    ) -> list[Article]:
        # Build "<company> OR <ticker> stock after:YYYY-MM-DD before:YYYY-MM-DD".
        from ..utils.tickers import search_query  # local import avoids a cycle

        query = f"{search_query(ticker)} after:{win_start.isoformat()} " \
                f"before:{win_end.isoformat()}"
        url = f"{_BASE_URL}?q={quote_plus(query)}&{_LOCALE}"

        resp = self.http_get(url)
        return self._parse_feed(resp.text, ticker)

    # ------------------------------------------------------------------ #
    # Parsing - the ONE place to edit if the feed format ever changes.
    # ------------------------------------------------------------------ #
    def _parse_feed(self, xml_text: str, ticker: str) -> list[Article]:
        soup = BeautifulSoup(xml_text, "xml")
        articles: list[Article] = []

        for item in soup.find_all("item"):
            title_el = item.find("title")
            link_el = item.find("link")
            if not title_el or not link_el:
                continue

            headline = title_el.get_text(strip=True)
            url = link_el.get_text(strip=True)
            if not headline or not url:
                continue

            # <source url="...">Publisher Name</source> - the real outlet.
            source_el = item.find("source")
            source = source_el.get_text(strip=True) if source_el else self.source_label

            # <pubDate> is RFC-822 (e.g. "Tue, 02 Jan 2024 08:00:00 GMT").
            published_at = None
            pub_el = item.find("pubDate")
            if pub_el and pub_el.get_text(strip=True):
                try:
                    published_at = dateparser.parse(pub_el.get_text(strip=True))
                except (ValueError, OverflowError):
                    published_at = None  # keep the article, just without a date

            articles.append(
                self._article(
                    ticker=ticker,
                    headline=headline,
                    url=url,
                    source=source,
                    published_at=published_at,
                )
            )

        log.info("Google News: %d items for %s", len(articles), ticker)
        return articles
