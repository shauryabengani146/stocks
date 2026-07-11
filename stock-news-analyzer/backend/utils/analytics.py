"""
Analytics aggregation: sentiment trends, volume over time, top keywords.

This module processes a batch of articles to compute:
- Sentiment distribution (positive/neutral/negative counts & percentages).
- Article volume over time (month-by-month trend).
- Top keywords (word frequency from headlines).

All aggregations are done in-memory; the output is JSON-serializable.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from typing import Any

from .sentiment import get_sentiment


def extract_keywords(text: str, min_length: int = 3) -> list[str]:
    """
    Extract simple keywords from text (headlines).

    Removes stop words, punctuation, and common articles/prepositions.
    Filters to words of min_length+ characters.

    Args:
        text: The headline text to extract keywords from.
        min_length: Minimum character length for a keyword.

    Returns:
        List of lowercased keyword strings.
    """
    # Common stop words (expanded set for finance/news context).
    stop_words = {
        "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
        "of", "with", "by", "from", "is", "are", "was", "were", "be", "been",
        "have", "has", "had", "do", "does", "did", "will", "would", "should",
        "could", "may", "might", "must", "can", "just", "new", "report",
        "says", "said", "source", "data", "market", "stock", "up", "down",
    }

    # Remove URLs and email addresses.
    text = re.sub(r"https?://\S+|www\.\S+|\S+@\S+", "", text, flags=re.IGNORECASE)

    # Lowercase, remove punctuation, split on whitespace/punctuation.
    text = text.lower()
    # Keep alphanumerics, hyphens, and spaces; replace other punctuation.
    words = re.findall(r"\b[\w'-]+\b", text)

    # Filter: remove stop words, short words, numbers only.
    keywords = [
        w for w in words
        if w not in stop_words
        and len(w) >= min_length
        and not w.isdigit()
    ]

    return keywords


def analyze_articles(articles: list[Any]) -> dict[str, Any]:
    """
    Compute aggregated analytics for a set of articles.

    Args:
        articles: List of Article objects (or dicts) with 'headline' and 'published_at'.

    Returns:
        A dictionary with:
        - sentiment_distribution: dict with 'positive', 'neutral', 'negative' counts
        - sentiment_percentages: dict with percentage breakdown
        - volume_by_month: dict mapping 'YYYY-MM' to article count
        - top_keywords: list of (keyword, count) tuples, sorted by frequency
        - average_sentiment: float (mean of compound scores)
        - total_articles: int
    """
    if not articles:
        return {
            "sentiment_distribution": {"positive": 0, "neutral": 0, "negative": 0},
            "sentiment_percentages": {"positive": 0, "neutral": 0, "negative": 0},
            "volume_by_month": {},
            "top_keywords": [],
            "average_sentiment": 0.0,
            "total_articles": 0,
        }

    # --- Sentiment analysis ---
    sentiment_counts = {"positive": 0, "neutral": 0, "negative": 0}
    sentiment_scores = []
    all_keywords = []
    month_counts: dict[str, int] = {}

    for article in articles:
        headline = article.get("headline", "") if isinstance(article, dict) else article.headline
        published_at = article.get("published_at", None) if isinstance(article, dict) else article.published_at

        # Sentiment
        sentiment = get_sentiment(headline)
        label = sentiment["label"]
        sentiment_counts[label] += 1
        sentiment_scores.append(sentiment["compound"])

        # Keywords
        keywords = extract_keywords(headline)
        all_keywords.extend(keywords)

        # Volume by month
        if published_at:
            try:
                # Handle ISO date strings (e.g., "2024-01-15T10:30:00")
                dt = datetime.fromisoformat(published_at.replace("Z", "+00:00")) if isinstance(published_at, str) else published_at
                month_key = dt.strftime("%Y-%m")
                month_counts[month_key] = month_counts.get(month_key, 0) + 1
            except (ValueError, AttributeError):
                # Skip articles with unparseable dates.
                pass

    # --- Compute percentages ---
    total = len(articles)
    sentiment_percentages = {
        label: round((count / total * 100) if total > 0 else 0, 1)
        for label, count in sentiment_counts.items()
    }

    # --- Average sentiment ---
    avg_sentiment = round(sum(sentiment_scores) / len(sentiment_scores), 3) if sentiment_scores else 0.0

    # --- Top keywords (limit to top 20) ---
    keyword_counts = Counter(all_keywords)
    top_keywords = keyword_counts.most_common(20)

    return {
        "sentiment_distribution": sentiment_counts,
        "sentiment_percentages": sentiment_percentages,
        "volume_by_month": dict(sorted(month_counts.items())),
        "top_keywords": top_keywords,  # list of (word, count) tuples
        "average_sentiment": avg_sentiment,
        "total_articles": total,
    }


def build_plotly_sentiment_pie(analytics: dict[str, Any]) -> dict[str, Any]:
    """
    Build a Plotly pie chart JSON for sentiment distribution.

    Args:
        analytics: Output from analyze_articles().

    Returns:
        Plotly figure JSON object (data + layout).
    """
    dist = analytics["sentiment_distribution"]
    labels = list(dist.keys())
    values = list(dist.values())

    # Color mapping for sentiment
    colors = {"positive": "#34d399", "neutral": "#818cf8", "negative": "#f87171"}
    marker_colors = [colors.get(label, "#999") for label in labels]

    return {
        "data": [
            {
                "type": "pie",
                "labels": labels,
                "values": values,
                "marker": {"colors": marker_colors},
                "textposition": "inside",
                "textinfo": "label+percent",
                "hovertemplate": "<b>%{label}</b><br>Count: %{value}<br>Percentage: %{percent}<extra></extra>",
            }
        ],
        "layout": {
            "title": {"text": "Sentiment Distribution", "font": {"size": 16}},
            "showlegend": False,
            "height": 350,
            "margin": {"l": 20, "r": 20, "t": 40, "b": 20},
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "font": {"color": "#e8ecf4", "family": "Inter, sans-serif"},
        },
    }


def build_plotly_volume_chart(analytics: dict[str, Any]) -> dict[str, Any]:
    """
    Build a Plotly bar chart JSON for article volume over time.

    Args:
        analytics: Output from analyze_articles().

    Returns:
        Plotly figure JSON object (data + layout).
    """
    volume = analytics["volume_by_month"]
    months = sorted(volume.keys())
    counts = [volume[m] for m in months]

    return {
        "data": [
            {
                "type": "bar",
                "x": months,
                "y": counts,
                "marker": {
                    "color": "#818cf8",
                    "opacity": 0.8,
                    "line": {"color": "#6366f1", "width": 1},
                },
                "hovertemplate": "<b>%{x}</b><br>Articles: %{y}<extra></extra>",
            }
        ],
        "layout": {
            "title": {"text": "Article Volume Over Time", "font": {"size": 16}},
            "xaxis": {"title": "Month"},
            "yaxis": {"title": "Article Count"},
            "height": 350,
            "margin": {"l": 40, "r": 20, "t": 40, "b": 40},
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "font": {"color": "#e8ecf4", "family": "Inter, sans-serif"},
            "xaxis_font": {"color": "#8b95b0", "size": 10},
            "yaxis_font": {"color": "#8b95b0", "size": 10},
        },
    }


def build_plotly_keywords_chart(analytics: dict[str, Any]) -> dict[str, Any]:
    """
    Build a Plotly horizontal bar chart for top keywords.

    Args:
        analytics: Output from analyze_articles().

    Returns:
        Plotly figure JSON object (data + layout).
    """
    top_keywords = analytics["top_keywords"]
    if not top_keywords:
        # Return empty chart if no keywords
        return {
            "data": [{"type": "bar", "x": [], "y": []}],
            "layout": {
                "title": {"text": "Top Keywords", "font": {"size": 16}},
                "height": 350,
            },
        }

    # Unzip into separate lists
    words, counts = zip(*top_keywords)

    return {
        "data": [
            {
                "type": "bar",
                "x": list(counts),
                "y": list(words),
                "orientation": "h",
                "marker": {
                    "color": "#fbbf24",
                    "opacity": 0.85,
                    "line": {"color": "#f59e0b", "width": 1},
                },
                "hovertemplate": "<b>%{y}</b><br>Count: %{x}<extra></extra>",
            }
        ],
        "layout": {
            "title": {"text": "Top Keywords", "font": {"size": 16}},
            "xaxis": {"title": "Frequency"},
            "height": 350,
            "margin": {"l": 100, "r": 20, "t": 40, "b": 40},
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "font": {"color": "#e8ecf4", "family": "Inter, sans-serif"},
            "xaxis_font": {"color": "#8b95b0", "size": 10},
            "yaxis_font": {"color": "#8b95b0", "size": 10},
        },
    }
