"""
Sentiment analysis utility using VADER (Valence Aware Dictionary and sEntiment Reasoner).

VADER is specifically tuned for social media and short texts, making it ideal for
news headlines. It provides both compound (normalized -1 to 1) and category scores.
"""

from __future__ import annotations

from nltk.sentiment import SentimentIntensityAnalyzer

# Lazy initialization on first use
_analyzer: SentimentIntensityAnalyzer | None = None


def _get_analyzer() -> SentimentIntensityAnalyzer:
    """Initialize VADER sentiment analyzer lazily."""
    global _analyzer
    if _analyzer is None:
        try:
            _analyzer = SentimentIntensityAnalyzer()
        except LookupError:
            # VADER data not found; try to download it
            import nltk
            nltk.download("vader_lexicon", quiet=True)
            _analyzer = SentimentIntensityAnalyzer()
    return _analyzer


def get_sentiment(text: str) -> dict[str, float | str]:
    """
    Analyze sentiment of a text string (typically a headline).

    Args:
        text: The text to analyze (e.g., a news headline).

    Returns:
        A dictionary with:
        - compound: float in [-1, 1]. Normalized composite score.
          -1 very negative, 0 neutral, +1 very positive.
        - positive: float in [0, 1]. Proportion of positive tokens.
        - neutral: float in [0, 1]. Proportion of neutral tokens.
        - negative: float in [0, 1]. Proportion of negative tokens.
        - label: str. One of 'positive', 'neutral', or 'negative'.
    """
    if not text or not isinstance(text, str):
        return {
            "compound": 0.0,
            "positive": 0.0,
            "neutral": 1.0,
            "negative": 0.0,
            "label": "neutral",
        }

    analyzer = _get_analyzer()
    scores = analyzer.polarity_scores(text)

    # Classify based on compound score.
    # These thresholds are tuned for general text (not strict social media tuning).
    if scores["compound"] >= 0.05:
        label = "positive"
    elif scores["compound"] <= -0.05:
        label = "negative"
    else:
        label = "neutral"

    return {
        "compound": scores["compound"],
        "positive": scores["pos"],
        "neutral": scores["neu"],
        "negative": scores["neg"],
        "label": label,
    }


def batch_sentiment(texts: list[str]) -> list[dict[str, float | str]]:
    """
    Analyze sentiment for multiple texts efficiently.

    Args:
        texts: List of text strings to analyze.

    Returns:
        List of sentiment dictionaries (same format as get_sentiment).
    """
    return [get_sentiment(text) for text in texts]
