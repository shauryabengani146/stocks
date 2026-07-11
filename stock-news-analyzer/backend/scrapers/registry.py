"""
Scraper registry.

A single place that maps a scraper ``name`` to its class and returns the set of
scrapers enabled via ``config.ENABLED_SCRAPERS``.  Adding a new source is a
two-line change here plus the scraper module itself - nothing else in the code
base needs to know the concrete types.
"""

from __future__ import annotations

import logging

from .. import config
from .base import BaseScraper
from .finviz import FinvizScraper
from .google_news import GoogleNewsScraper
from .yahoo_finance import YahooFinanceScraper

log = logging.getLogger("scraper.registry")

# name -> class.  Order here is also the order scrapers run in.
_ALL: dict[str, type[BaseScraper]] = {
    GoogleNewsScraper.name: GoogleNewsScraper,
    FinvizScraper.name: FinvizScraper,
    YahooFinanceScraper.name: YahooFinanceScraper,
}


def get_enabled_scrapers() -> list[BaseScraper]:
    """Instantiate the scrapers named in ``config.ENABLED_SCRAPERS``."""
    scrapers: list[BaseScraper] = []
    for name in config.ENABLED_SCRAPERS:
        cls = _ALL.get(name)
        if cls is None:
            log.warning("Unknown scraper '%s' in config - ignoring.", name)
            continue
        scrapers.append(cls())
    if not scrapers:
        log.warning("No scrapers enabled! Check STOCK_NEWS_SCRAPERS / config.")
    return scrapers
