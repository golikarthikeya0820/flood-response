"""Authorised News API & RSS feed connector (no unauthorized scraping)."""

from __future__ import annotations

from typing import Any

from ..config import get_news_api_key


def check_news_status() -> dict[str, Any]:
    configured = bool(get_news_api_key())
    return {
        "source": "news",
        "label": "News Websites & RSS Feeds",
        "configured": configured,
        "status": "configured" if configured else "not_configured",
        "env_vars": ["NEWS_API_KEY"],
        "message": (
            "NEWS_API_KEY configured on backend. Ready to fetch authorised flood news."
            if configured
            else "NEWS_API_KEY not set in backend .env. Use Load Demo Sources for fictional news articles."
        ),
    }


def fetch_news_articles(query: str = "Hyderabad flood") -> tuple[list[dict[str, Any]], str | None]:
    """Fetch flood news via NewsAPI only when NEWS_API_KEY is configured."""
    api_key = get_news_api_key()
    if not api_key:
        return [], "NEWS_API_KEY not configured in backend .env."
    try:
        import json
        import urllib.parse
        import urllib.request

        params = urllib.parse.urlencode(
            {"q": query, "language": "en", "pageSize": "10", "sortBy": "publishedAt"}
        )
        url = f"https://newsapi.org/v2/everything?{params}"
        req = urllib.request.Request(url, headers={"X-Api-Key": api_key})
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload.get("articles") or [], None
    except Exception as exc:
        return [], f"News API connection failed: {exc}"
