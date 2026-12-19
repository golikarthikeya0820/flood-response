"""CWC flood forecast integration module (honest endpoint check)."""

from __future__ import annotations

from typing import Any

from ..config import get_cwc_feed_url


def check_cwc_status() -> dict[str, Any]:
    url = get_cwc_feed_url()
    configured = bool(url)
    return {
        "source": "cwc_flood",
        "label": "CWC Flood Forecast",
        "configured": configured,
        "status": "configured" if configured else "not_configured",
        "env_vars": ["CWC_FEED_URL"],
        "message": (
            "Authorised CWC feed URL configured."
            if configured
            else "CWC_FEED_URL not set in backend .env. Live CWC forecast polling is disabled."
        ),
    }


def fetch_cwc_updates() -> tuple[list, str]:
    if not get_cwc_feed_url():
        return [], "not_configured"
    return [], "configured_endpoint_pending"
