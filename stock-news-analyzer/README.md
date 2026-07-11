# 📈 Stock News Analyzer

A self-hosted web tool that aggregates up to **~2 years of news** for any stock
ticker (e.g. `AAPL`) using **only free sources** — no paid APIs, no API keys.
It scrapes politely, caches everything in a local SQLite database so the same
data is never fetched twice, and shows the results in a clean, searchable list.

---

## ✨ Features

- **FastAPI** backend + a zero-build **HTML/Tailwind** single-page frontend.
- **Modular scraper service** — each source is a small, self-contained class:
  - `google_news` — **history-capable** RSS scraper (BeautifulSoup). Queries one
    month at a time with Google's `after:`/`before:` operators to reach back ~2
    years. This is the backbone of historical coverage.
  - `finviz` — recent headlines from static HTML (BeautifulSoup).
  - `yahoo_finance` — recent headlines from a **JavaScript-rendered** page,
    driven by **Playwright** (degrades gracefully if Playwright isn't set up).
- **Analytics Dashboard** with **sentiment analysis** and **interactive charts**:
  - **Sentiment Distribution (Pie Chart):** positive/negative/neutral breakdown using VADER NLP.
  - **Article Volume Over Time (Bar Chart):** month-by-month trend of article frequency.
  - **Top Keywords (Horizontal Bar Chart):** most-mentioned terms extracted from headlines.
  - Average sentiment score and overall tone indicator.
  - Powered by **Plotly.js** for responsive, interactive visualizations.
- **Robust SQLite schema** with a `UNIQUE` URL constraint (dedupe) plus a
  `scraped_windows` table so completed months are never re-scraped.
- **Good-citizen scraping**: rotating User-Agents, randomised **per-domain
  politeness delays**, exponential-backoff retries, and connection reuse.
- **Background jobs** with a progress bar — long 2-year scrapes don't block the
  request; the UI polls for status.
- Auto-generated interactive API docs at **`/docs`**.

---

## 🚀 Quick start

> Requires **Python 3.10+** (developed on 3.11).

### 1. Create & activate a virtual environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Windows (Git Bash) / macOS / Linux:**
```bash
python -m venv .venv
source .venv/bin/activate        # Windows Git Bash: source .venv/Scripts/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Install the Playwright browser (one time)

The Yahoo Finance scraper drives a headless Chromium. Download it with:

```bash
playwright install chromium
```

> **Skipping this is fine.** If Chromium isn't installed, the Yahoo scraper
> logs a warning and is skipped — Google News + Finviz still work.

### 4. Run the development server

```bash
python run.py
```
…or equivalently:
```bash
uvicorn backend.main:app --reload
```

Open **http://127.0.0.1:8000** in your browser. API docs live at
**http://127.0.0.1:8000/docs**.

---

## 🖱️ Using it

1. Enter a ticker (e.g. `AAPL`) and optionally adjust the date range
   (defaults to the last 2 years).
2. Click **Fetch**. Any already-cached articles appear immediately while a
   background job fills in missing months — watch the progress bar.
3. Use the **filter box** and **source dropdown** to slice the results.
4. Fetch the same ticker again later — cached months are skipped, so it's fast,
   and only the current month + live sources are refreshed.

---

## 🧱 Architecture

```
stock-news-analyzer/
├─ backend/
│  ├─ main.py            # FastAPI app + routes + static hosting
│  ├─ config.py          # all tunables (delays, UAs, sources, paths)
│  ├─ models.py          # Pydantic request/response + Article
│  ├─ database.py        # SQLite schema, dedupe, window bookkeeping
│  ├─ jobs.py            # background scrape orchestration + progress
│  ├─ scrapers/
│  │  ├─ base.py         # BaseScraper: UA rotation, politeness, retries
│  │  ├─ google_news.py  # historical RSS source  (BeautifulSoup)
│  │  ├─ finviz.py       # recent static-HTML source (BeautifulSoup)
│  │  ├─ yahoo_finance.py# recent JS source (Playwright)
│  │  └─ registry.py     # name -> scraper wiring
│  └─ utils/
│     ├─ tickers.py      # ticker → company-name query helper
│     ├─ sentiment.py    # VADER sentiment analysis for headlines
│     └─ analytics.py    # aggregation & Plotly chart generation
├─ frontend/index.html   # Tailwind + vanilla JS SPA
├─ data/news.db          # SQLite (auto-created, git-ignored)
├─ run.py                # `python run.py` launcher
├─ requirements.txt
└─ README.md
```

### Request flow

```
Browser ──POST /api/scrape──▶ JobManager (background thread)
   │                              │
   │                              ├─ build work list (months × sources)
   │                              ├─ skip windows already cached
   │                              ├─ run each scraper politely
   │                              └─ INSERT OR IGNORE into SQLite
   │
   └──poll GET /api/jobs/{id}──▶ progress %  ──done──▶ GET /api/news/{ticker}
```

### Database schema

| Table             | Purpose                                                        |
|-------------------|----------------------------------------------------------------|
| `articles`        | `ticker, headline, url (UNIQUE), source, published_at, scraper`|
| `scraped_windows` | which `(ticker, source, 'YYYY-MM'|'recent')` slices are cached |

---

## 🔧 Maintaining scrapers when HTML changes

Websites change their markup — that's expected. The design isolates the fragile
part so a fix is small and local:

- **Where to look:** each scraper has exactly one parsing method
  (`_parse_feed` / `_parse` / `_render` + `_parse`) with the DOM contract
  documented in the module docstring.
- **What to change:** only the CSS selector / tag lookup in that method. The
  politeness, retry, UA-rotation, dedupe and storage logic never need touching.
- **Tip:** open the target URL in your browser's DevTools, find the new
  selector, and update the one line. Set `PLAYWRIGHT_HEADLESS=0` to watch the
  Yahoo scraper run.

### Configuration knobs (env vars)

| Variable                | Default              | Meaning                                |
|-------------------------|----------------------|----------------------------------------|
| `STOCK_NEWS_SCRAPERS`   | `google_news,finviz,yahoo_finance` | Which sources run           |
| `POLITENESS_MIN_DELAY`  | `1.5`                | Min seconds between requests per domain|
| `POLITENESS_MAX_DELAY`  | `4.0`                | Max seconds between requests per domain|
| `DEFAULT_LOOKBACK_DAYS` | `730`                | Default range when none given          |
| `RECENT_REFRESH_HOURS`  | `12`                 | How long a `recent`/current-month cache stays fresh |
| `PLAYWRIGHT_HEADLESS`   | `1`                  | `0` shows the browser window           |
| `STOCK_NEWS_DB`         | `data/news.db`       | SQLite location                        |

---

## ⚠️ Limitations & responsible use

- **Historical depth is best-effort.** Google News RSS is the only free source
  that reaches back years, and even it does not guarantee complete coverage of
  every month — expect good breadth, not an exhaustive archive. Finviz and
  Yahoo contribute only recent headlines.
- **Scraping is brittle by nature.** Sites change and may rate-limit; the polite
  delays and retries reduce, but can't eliminate, the chance of being blocked.
- **Respect each site's Terms of Service and `robots.txt`.** This tool is for
  personal research/educational use. Keep the politeness delays generous, don't
  hammer sources, and don't redistribute scraped content.
- Article links from Google News are redirect URLs (`news.google.com/...`) —
  they resolve to the publisher when clicked.

---

## 🧪 Troubleshooting

| Symptom | Fix |
|---|---|
| Yahoo returns nothing / "Playwright not installed" | Run `playwright install chromium`. |
| A source suddenly returns 0 articles | Its HTML likely changed — update the selector in that scraper's `_parse` (see above). |
| `database is locked` | Rare; WAL + retry handle it. Ensure only one server instance writes to the same `data/news.db`. |
| Few historical results | Some tickers/months simply have little coverage; try a broader range or a well-known ticker. |

---

## 📊 Analytics Dashboard

The application now includes an interactive **Analytics Dashboard** for deeper
insights into news sentiment and trends.

### Features

- **Sentiment Analysis** — Uses **VADER** (Valence Aware Dictionary and
  sEntiment Reasoner) to score each headline as positive, neutral, or negative.
  VADER is tuned for social media and short text, making it ideal for news titles.
  
- **Interactive Visualizations** — Powered by **Plotly.js** for responsive,
  zoomable charts:
  - **Sentiment Distribution** — Pie chart showing the ratio of positive/neutral/negative articles.
  - **Article Volume Over Time** — Bar chart of monthly article counts over the past 2 years.
  - **Top Keywords** — Most frequently occurring terms in headlines for quick topic overview.

- **Summary Stats** — Total articles analyzed, average sentiment score (-1 to +1),
  and overall tone classification (Positive/Neutral/Negative).

### New Dependencies

The analytics features require two additional Python packages:

```bash
pip install nltk vaderSentiment plotly
```

Or let them install automatically via the updated `requirements.txt`:

```bash
pip install -r requirements.txt
```

| Package | Version | Purpose |
|---------|---------|---------|
| `nltk` | `3.8.1` | Natural Language Toolkit (required by vaderSentiment) |
| `vaderSentiment` | `3.3.2` | VADER sentiment analysis engine |
| `plotly` | `5.18.0` | Interactive chart generation (outputs JSON for frontend rendering) |

### How It Works

1. **Backend Processing:** When you fetch news for a ticker, the `/api/analytics/{ticker}` endpoint:
   - Retrieves all cached articles for that ticker.
   - Scores each headline's sentiment using VADER.
   - Aggregates sentiment by month and counts keywords.
   - Generates Plotly chart specifications as JSON objects.

2. **Frontend Rendering:** The analytics dashboard (new tab) uses `Plotly.js` to
   render the charts client-side with no additional server load.

3. **On First Run:** The first time you load the analytics, VADER data files
   are automatically downloaded and cached by the `nltk` library (~5 MB).

### API Endpoint

**GET `/api/analytics/{ticker}`**

Query parameters: `start` (ISO date), `end` (ISO date), `limit` (int, default 2000)

Response includes:
- `total_articles`, `average_sentiment`
- `sentiment_distribution`, `sentiment_percentages`
- `volume_by_month` (dict of month→count)
- `top_keywords` (list of (word, frequency) tuples)
- `sentiment_pie_chart`, `volume_chart`, `keywords_chart` (Plotly JSON)
