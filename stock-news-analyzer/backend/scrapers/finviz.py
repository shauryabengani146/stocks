"""
Finviz scraper - a static-HTML "recent headlines" source.

Finviz renders a compact per-ticker news table server-side, so a single polite
``requests`` GET plus BeautifulSoup is enough - no browser needed.  It only
exposes the most recent ~100 headlines (no historical range), hence
``supports_history = False``.

DOM contract (edit ``_parse`` if Finviz changes it)
---------------------------------------------------
    <table id="news-table" class="fullview-news-outer">
      <tr>
        <td ...>Nov-10-26 10:46PM</td>     <!-- date, or bare time on same day -->
        <td>
          <a class="tab-link-news" href="...">Headline text</a>
          <span> (Publisher)</span>
        </td>
      </tr>
      ...
    </table>

Finviz collapses the date on consecutive same-day rows to just a time
("07:19PM"), so we carry the most recently seen date forward.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

from bs4 import BeautifulSoup
from dateutil import parser as dateparser

from ..models import Article
from .base import BaseScraper

log = logging.getLogger("scraper.finviz")

_URL = "https://finviz.com/quote.ashx?t={ticker}"


class FinvizScraper(BaseScraper):
    name = "finviz"
    source_label = "Finviz"
    supports_history = False

    def scrape_recent(self, ticker: str, company: str | None) -> list[Article]:
        url = _URL.format(ticker=ticker.upper())
        # Finviz is picky about clients; a Referer + our rotating UA help.
        resp = self.http_get(url, headers={"Referer": "https://finviz.com/"})
        return self._parse(resp.text, ticker)

    def _parse(self, html: str, ticker: str) -> list[Article]:
        soup = BeautifulSoup(html, "lxml")
        table = soup.find(id="news-table")
        if table is None:
            log.warning("Finviz: #news-table not found for %s (layout change?)", ticker)
            return []

        articles: list[Article] = []
        last_date: date | None = None

        for row in table.find_all("tr"):
            cells = row.find_all("td")
            if len(cells) < 2:
                continue

            # --- Column 1: timestamp (full "Mon-DD-YY hh:mmAM" or bare time) ---
            stamp = cells[0].get_text(" ", strip=True)
            published_at = self._parse_timestamp(stamp, last_date)
            if published_at is not None:
                last_date = published_at.date()

            # --- Column 2: the headline anchor + publisher span ---
            link = cells[1].find("a")
            if link is None or not link.get("href"):
                continue
            headline = link.get_text(strip=True)
            url = link["href"]

            span = cells[1].find("span")
            source = span.get_text(strip=True).strip("()") if span else self.source_label
            source = source or self.source_label

            articles.append(
                self._article(
                    ticker=ticker,
                    headline=headline,
                    url=url,
                    source=source,
                    published_at=published_at,
                )
            )

        log.info("Finviz: %d items for %s", len(articles), ticker)
        return articles

    @staticmethod
    def _parse_timestamp(stamp: str, last_date: date | None) -> datetime | None:
        """
        Turn a Finviz timestamp into a datetime.

        ``stamp`` is either a full "Nov-10-26 10:46PM" or a bare "07:19PM" that
        implicitly belongs to ``last_date`` (the previous row's date).
        """
        if not stamp:
            return None
        try:
            parts = stamp.split()
            if len(parts) == 2:
                # Full date + time.
                return dateparser.parse(stamp)
            # Bare time - attach it to the carried-forward date.
            if last_date is not None:
                return dateparser.parse(f"{last_date.isoformat()} {stamp}")
        except (ValueError, OverflowError):
            return None
        return None
