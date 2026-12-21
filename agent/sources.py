"""Transparent domain-quality rules for ranking search hits. Judgement, not measurement: edit freely."""
import re
from urllib.parse import urlparse

PRIMARY_SUFFIXES = (".gov", ".edu", ".int", ".mil", ".gov.uk", ".ac.uk", ".europa.eu")
PRIMARY_DOMAINS = {
    "europa.eu", "arxiv.org", "nature.com", "science.org", "who.int", "oecd.org", "imf.org",
    "worldbank.org", "iea.org", "nih.gov", "sec.gov", "bls.gov", "iso.org", "ieee.org", "acm.org",
    "nber.org", "congress.gov", "eur-lex.europa.eu",
}
REPUTABLE_DOMAINS = {
    "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "ft.com", "wsj.com", "economist.com",
    "nytimes.com", "bloomberg.com", "wikipedia.org", "mckinsey.com", "brookings.edu", "mit.edu",
}
LOW_DOMAINS = {
    "medium.com", "substack.com", "quora.com", "reddit.com", "linkedin.com", "facebook.com",
    "x.com", "twitter.com", "pinterest.com", "blogspot.com", "wordpress.com", "tumblr.com",
}

BONUS = {"primary": 0.15, "reputable": 0.05, "general": 0.0, "low": -0.2}

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "for",
    "from", "how", "in", "is", "it", "its", "of", "on", "or", "that", "the",
    "their", "this", "to", "was", "were", "what", "when", "where", "which",
    "who", "why", "with", "would",
}

_WORDS = re.compile(r"[a-z0-9]+")


def _host(url):
    try:
        h = (urlparse(url).hostname or "").lower()
    except Exception:
        return ""
    return h[4:] if h.startswith("www.") else h


def _matches(host, domains):
    return any(host == d or host.endswith("." + d) for d in domains)


def tier(url):
    """'primary' | 'reputable' | 'general' | 'low' for a URL. Never raises."""
    host = _host(url)
    if not host:
        return "general"
    if _matches(host, LOW_DOMAINS):
        return "low"
    if _matches(host, PRIMARY_DOMAINS) or host.endswith(PRIMARY_SUFFIXES):
        return "primary"
    if _matches(host, REPUTABLE_DOMAINS):
        return "reputable"
    return "general"


def adjusted_score(hit):
    """Tavily score plus the tier bonus; None when the hit has no score."""
    score = hit.get("score")
    if score is None:
        return None
    return score + BONUS[tier(hit.get("url", ""))]


def _meaningful_words(text):
    return {
        word
        for word in _WORDS.findall((text or "").lower())
        if len(word) > 1 and word not in STOPWORDS
    }


def relevance_filter(hits, question, topic):
    """Drop hits with no whole-word keyword overlap with the question or topic."""
    if not hits:
        return []

    expected = _meaningful_words(question) | _meaningful_words(topic)
    kept = []
    for hit in hits:
        page_words = _meaningful_words(hit.get("title", "")) | _meaningful_words(
            hit.get("content", "")
        )
        if expected & page_words:
            kept.append(hit)

    if kept:
        return kept
    return [max(hits, key=lambda hit: hit.get("score") or 0)]