"""
Background scrape orchestration.

A full 2-year scrape can involve ~24 windowed Google-News requests plus the
recent sources, and with polite delays that easily exceeds a single HTTP
request's lifetime.  So scraping runs in a background thread and the frontend
polls a lightweight status object.

Flow for one job
-----------------
1. Build the *work list*: every (scraper, window) unit needed to cover the
   requested range - whole calendar months for history-capable scrapers, plus a
   single ``recent`` unit for live sources.
2. Drop units that ``database.is_window_fresh`` says we already have (this is
   the "don't re-scrape the same data twice" guarantee at the window level).
3. Run the remaining units one at a time (polite + predictable), inserting
   articles as we go and recording each completed window.

Per-unit failures are logged and skipped so one flaky source never sinks the
whole job.
"""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Optional

from dateutil.relativedelta import relativedelta

from . import config, database
from .models import ScrapeJobStatus
from .scrapers import get_enabled_scrapers
from .scrapers.base import BaseScraper
from .utils.tickers import company_name

log = logging.getLogger("jobs")


# --------------------------------------------------------------------------- #
# Window maths
# --------------------------------------------------------------------------- #
def month_windows(start: date, end: date) -> list[tuple[date, date, str]]:
    """
    Split [start, end] into whole-calendar-month windows.

    We deliberately scrape *whole* months (not the exact requested sub-range) so
    a month cached once is complete regardless of which day range asked for it;
    the requested start/end only narrows what we later *display*.

    Returns a list of ``(after, before, label)`` where ``label`` is 'YYYY-MM'
    and the query range is the half-open interval [after, before).
    """
    windows: list[tuple[date, date, str]] = []
    cur = date(start.year, start.month, 1)
    step = relativedelta(months=max(1, config.HISTORY_WINDOW_MONTHS))
    while cur <= end:
        nxt = cur + step
        windows.append((cur, nxt, cur.strftime("%Y-%m")))
        cur = nxt
    return windows


# --------------------------------------------------------------------------- #
# Job state
# --------------------------------------------------------------------------- #
@dataclass
class _Job:
    job_id: str
    ticker: str
    start: date
    end: date
    status: str = "queued"  # queued | running | done | error
    progress: int = 0
    total: int = 0
    new_articles: int = 0
    message: str = ""
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    def snapshot(self) -> ScrapeJobStatus:
        return ScrapeJobStatus(
            job_id=self.job_id,
            ticker=self.ticker,
            status=self.status,
            progress=self.progress,
            total=self.total,
            new_articles=self.new_articles,
            message=self.message,
            error=self.error,
            started_at=self.started_at,
            finished_at=self.finished_at,
        )


class JobManager:
    """Thread-safe registry + runner for background scrape jobs."""

    def __init__(self) -> None:
        self._jobs: dict[str, _Job] = {}
        self._lock = threading.Lock()

    # -- public API ---------------------------------------------------- #
    def start(self, ticker: str, start: date, end: date) -> str:
        job = _Job(job_id=uuid.uuid4().hex, ticker=ticker, start=start, end=end)
        with self._lock:
            self._jobs[job.job_id] = job
        # daemon=True so a shutdown never hangs on an in-flight scrape.
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job.job_id

    def get(self, job_id: str) -> Optional[ScrapeJobStatus]:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.snapshot() if job else None

    # -- internals ----------------------------------------------------- #
    def _run(self, job: _Job) -> None:
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        try:
            scrapers = get_enabled_scrapers()
            worklist = self._build_worklist(job, scrapers)
            job.total = len(worklist)

            if not worklist:
                job.message = "Everything requested is already cached - nothing to fetch."
            for unit in worklist:
                self._run_unit(job, *unit)
                job.progress += 1

            job.status = "done"
            job.message = job.message or f"Done. {job.new_articles} new article(s)."
        except Exception as exc:  # never let a worker thread die silently
            log.exception("Scrape job %s failed", job.job_id)
            job.status = "error"
            job.error = str(exc)
        finally:
            job.finished_at = datetime.now(timezone.utc)

    def _build_worklist(
        self, job: _Job, scrapers: list[BaseScraper]
    ) -> list[tuple[BaseScraper, str, Optional[date], Optional[date]]]:
        """Return the (scraper, window_label, after, before) units still needed."""
        units: list[tuple[BaseScraper, str, Optional[date], Optional[date]]] = []
        windows = month_windows(job.start, job.end)

        for scraper in scrapers:
            if scraper.supports_history:
                for after, before, label in windows:
                    if database.is_window_fresh(job.ticker, scraper.name, label):
                        continue
                    units.append((scraper, label, after, before))
            else:
                if not database.is_window_fresh(job.ticker, scraper.name, "recent"):
                    units.append((scraper, "recent", None, None))
        return units

    def _run_unit(
        self,
        job: _Job,
        scraper: BaseScraper,
        label: str,
        after: Optional[date],
        before: Optional[date],
    ) -> None:
        """Execute a single scrape unit, persist results, record the window."""
        company = company_name(job.ticker)
        job.message = f"{scraper.source_label}: {label}"
        try:
            if label == "recent":
                articles = scraper.scrape_recent(job.ticker, company)
            else:
                assert after is not None and before is not None
                articles = scraper.scrape_window(job.ticker, company, after, before)
        except Exception as exc:
            # One bad window/source must not abort the whole job.
            log.warning("%s window %s failed: %s", scraper.name, label, exc)
            return

        inserted = database.insert_articles(articles)
        job.new_articles += inserted
        database.mark_window_scraped(job.ticker, scraper.name, label, len(articles))
        log.info(
            "%s %s: %d found, %d new", scraper.name, label, len(articles), inserted
        )


# A single shared manager for the whole process.
manager = JobManager()
