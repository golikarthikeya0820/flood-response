"""X (Twitter) authorised API connector (no scraping)."""

from __future__ import annotations

from typing import Any

from ..config import get_x_api_key, get_x_api_secret, get_x_bearer_token


def check_x_status() -> dict[str, Any]:
    bearer = bool(get_x_bearer_token())
    key_pair = bool(get_x_api_key() and get_x_api_secret())
    configured = bearer or key_pair
    return {
        "source": "x_twitter",
        "label": "X (Twitter) Flood Posts",
        "configured": configured,
        "status": "configured" if configured else "not_configured",
        "env_vars": ["X_API_KEY", "X_API_SECRET", "X_BEARER_TOKEN"],
        "message": (
            "X API credentials found on backend. Authorised search ready (no scraping)."
            if configured
            else "X_BEARER_TOKEN / X_API_KEY not set in backend .env. Use Load Demo Sources for fictional X posts."
        ),
    }


def fetch_x_flood_posts(query: str = "Hyderabad flood") -> tuple[list[dict[str, Any]], str | None]:
    """Fetch public flood-related posts only via authorised X API v2 when configured."""
    token = get_x_bearer_token()
    if not token:
        return [], "X_BEARER_TOKEN not configured in backend .env."
    try:
        import urllib.parse
        import urllib.request
        import json

        params = urllib.parse.urlencode({"query": f"{query} -is:retweet", "max_results": "10"})
        url = f"https://api.twitter.com/2/tweets/search/recent?{params}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload.get("data") or [], None
    except Exception as exc:
        return [], f"X API connection failed: {exc}"
