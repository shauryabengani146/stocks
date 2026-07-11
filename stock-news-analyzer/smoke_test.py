"""Offline smoke test: exercises parsers, DB dedupe/windows, and window maths.

Run with the venv python. Uses a throwaway DB via STOCK_NEWS_DB so it never
touches real data. This is a verification harness, not part of the app.
"""
import os, tempfile
os.environ["STOCK_NEWS_DB"] = os.path.join(tempfile.gettempdir(), "smoke_news.db")
if os.path.exists(os.environ["STOCK_NEWS_DB"]):
    os.remove(os.environ["STOCK_NEWS_DB"])

from datetime import date
from backend import database
from backend.models import Article
from backend.jobs import month_windows
from backend.scrapers.google_news import GoogleNewsScraper
from backend.scrapers.finviz import FinvizScraper

ok = True
def check(name, cond):
    global ok
    print(("PASS" if cond else "FAIL"), name)
    ok = ok and cond

# --- 1. Google News RSS parser -------------------------------------------
RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<item><title>Apple hits record high</title>
<link>https://news.google.com/rss/articles/ABC123</link>
<guid isPermaLink="false">g1</guid>
<pubDate>Tue, 02 Jan 2024 08:00:00 GMT</pubDate>
<source url="https://ibd.com">Investor's Business Daily</source></item>
<item><title>Apple faces headwinds</title>
<link>https://news.google.com/rss/articles/DEF456</link>
<pubDate>Thu, 04 Jan 2024 08:00:00 GMT</pubDate>
<source url="https://nasdaq.com">Nasdaq</source></item>
</channel></rss>"""
g = GoogleNewsScraper()
arts = g._parse_feed(RSS, "AAPL")
check("google: 2 articles parsed", len(arts) == 2)
check("google: headline", arts[0].headline == "Apple hits record high")
check("google: source", arts[0].source == "Investor's Business Daily")
check("google: pubdate iso", arts[0].published_at.startswith("2024-01-02T08:00:00"))
check("google: ticker upper", arts[0].ticker == "AAPL")
check("google: scraper tag", arts[0].scraper == "google_news")

# --- 2. Finviz parser incl. date carry-forward ---------------------------
FINVIZ = """<html><body>
<table id="news-table">
<tr><td align="right">Nov-10-26 10:46PM</td>
    <td><a class="tab-link-news" href="https://ex.com/a">Apple sues OpenAI</a><span> (Reuters)</span></td></tr>
<tr><td align="right">07:19PM</td>
    <td><a class="tab-link-news" href="https://ex.com/b">Apple earnings beat</a><span> (Barrons)</span></td></tr>
</table></body></html>"""
f = FinvizScraper()
farts = f._parse(FINVIZ, "AAPL")
check("finviz: 2 articles parsed", len(farts) == 2)
check("finviz: source stripped parens", farts[0].source == "Reuters")
check("finviz: full date parsed", farts[0].published_at.startswith("2026-11-10"))
# Second row has only a time -> should inherit 2026-11-10 from the row above.
check("finviz: carry-forward date", farts[1].published_at.startswith("2026-11-10"))

# --- 3. month_windows ----------------------------------------------------
w = month_windows(date(2024, 1, 15), date(2024, 3, 5))
labels = [x[2] for x in w]
check("windows: covers Jan-Mar", labels == ["2024-01", "2024-02", "2024-03"], )
check("windows: half-open ranges", w[0][0] == date(2024,1,1) and w[0][1] == date(2024,2,1))

# --- 4. Database: init, insert, dedupe, filter, windows ------------------
database.init_db()
n1 = database.insert_articles(arts)
check("db: inserted 2 new", n1 == 2)
n2 = database.insert_articles(arts)  # same URLs again
check("db: dedupe on re-insert (0 new)", n2 == 0)
stored = database.get_articles("AAPL")
check("db: read back 2", len(stored) == 2)
check("db: newest first", stored[0].published_at >= stored[1].published_at)
# date filter: only >= 2024-01-03 -> excludes the Jan-02 item
filtered = database.get_articles("AAPL", start="2024-01-03")
check("db: start filter", len(filtered) == 1 and filtered[0].headline == "Apple faces headwinds")
# window freshness
check("db: window not fresh initially", database.is_window_fresh("AAPL","google_news","2024-01") is False)
database.mark_window_scraped("AAPL","google_news","2024-01", 2)
check("db: past window fresh after mark", database.is_window_fresh("AAPL","google_news","2024-01") is True)
check("db: unknown recent not fresh", database.is_window_fresh("AAPL","finviz","recent") is False)

print("\nRESULT:", "ALL PASS" if ok else "SOME FAILED")
raise SystemExit(0 if ok else 1)
