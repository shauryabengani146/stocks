"""
Ticker -> company-name helpers.

Search relevance improves dramatically when we query for the *company name* in
addition to the raw symbol (a bare "F" matches far too much noise, whereas
"Ford Motor" is unambiguous).  We ship a small built-in map of popular tickers
and gracefully fall back to the symbol itself for anything unknown, so the tool
still works for every ticker - it is just a little more precise for the common
ones.  Extend COMPANY_NAMES freely; it is intentionally plain data.
"""

from __future__ import annotations

COMPANY_NAMES: dict[str, str] = {
    "AAPL": "Apple",
    "MSFT": "Microsoft",
    "GOOGL": "Google Alphabet",
    "GOOG": "Google Alphabet",
    "AMZN": "Amazon",
    "META": "Meta Platforms",
    "NVDA": "Nvidia",
    "TSLA": "Tesla",
    "AMD": "AMD Advanced Micro Devices",
    "INTC": "Intel",
    "NFLX": "Netflix",
    "DIS": "Disney",
    "BABA": "Alibaba",
    "F": "Ford Motor",
    "GM": "General Motors",
    "JPM": "JPMorgan Chase",
    "BAC": "Bank of America",
    "GS": "Goldman Sachs",
    "V": "Visa",
    "MA": "Mastercard",
    "PYPL": "PayPal",
    "KO": "Coca-Cola",
    "PEP": "PepsiCo",
    "WMT": "Walmart",
    "COST": "Costco",
    "NKE": "Nike",
    "BA": "Boeing",
    "XOM": "Exxon Mobil",
    "CVX": "Chevron",
    "PFE": "Pfizer",
    "JNJ": "Johnson & Johnson",
    "UBER": "Uber",
    "ABNB": "Airbnb",
    "COIN": "Coinbase",
    "SHOP": "Shopify",
    "PLTR": "Palantir",
    "SNOW": "Snowflake",
    "CRM": "Salesforce",
    "ORCL": "Oracle",
    "IBM": "IBM",
    "T": "AT&T",
    "VZ": "Verizon",
}


def company_name(ticker: str) -> str | None:
    """Return the friendly company name for *ticker*, or ``None`` if unknown."""
    return COMPANY_NAMES.get(ticker.strip().upper())


def search_query(ticker: str) -> str:
    """
    Build a news-search query for *ticker*.

    Uses the company name when we know it (quoted for phrase matching) OR-ed
    with the raw symbol, and always appends "stock" to bias results toward the
    equity rather than, say, a same-named consumer product.
    """
    ticker = ticker.strip().upper()
    name = company_name(ticker)
    if name:
        return f'"{name}" OR "{ticker}" stock'
    return f'"{ticker}" stock'
