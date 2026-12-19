"""Multi-source flood intelligence integration registry."""

from __future__ import annotations

from typing import Any

from ..config import get_gemini_api_key, get_maps_api_key
from .cwc_flood import check_cwc_status
from .imd_weather import check_imd_status
from .news_rss import check_news_status
from .sensor_feed import check_sensor_status
from .telegram_bot import check_telegram_status
from .whatsapp_business import check_whatsapp_status
from .x_twitter import check_x_status


def get_all_integration_statuses() -> list[dict[str, Any]]:
    gemini_ok = bool(get_gemini_api_key())
    maps_ok = bool(get_maps_api_key())
    return [
        {
            "source": "website_reports",
            "label": "Website Citizen Reports",
            "configured": True,
            "status": "connected",
            "env_vars": [],
            "message": "Active local SQLite intake (existing system).",
        },
        {
            "source": "gemini_ai",
            "label": "Google Gemini AI",
            "configured": gemini_ok,
            "status": "connected" if gemini_ok else "not_configured",
            "env_vars": ["GEMINI_API_KEY"],
            "message": (
                "GEMINI_API_KEY configured on backend."
                if gemini_ok
                else "GEMINI_API_KEY not set in backend .env; using built-in fallback checker."
            ),
        },
        check_imd_status(),
        check_cwc_status(),
        check_x_status(),
        check_news_status(),
        check_telegram_status(),
        check_whatsapp_status(),
        check_sensor_status(),
        {
            "source": "maps_api",
            "label": "Maps API (Optional)",
            "configured": maps_ok,
            "status": "configured" if maps_ok else "not_configured",
            "env_vars": ["MAPS_API_KEY"],
            "message": (
                "MAPS_API_KEY configured (backend only)."
                if maps_ok
                else "Using free Leaflet + OpenStreetMap tiles (MAPS_API_KEY optional)."
            ),
        },
    ]
