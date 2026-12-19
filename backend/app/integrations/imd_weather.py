"""IMD weather and rainfall data integration module (honest credential check)."""

from __future__ import annotations

from typing import Any

from ..config import get_imd_api_key
from .common import CommonFloodRecord


def check_imd_status() -> dict[str, Any]:
    configured = bool(get_imd_api_key())
    return {
        "source": "imd_weather",
        "label": "IMD Weather & Rainfall",
        "configured": configured,
        "status": "configured" if configured else "not_configured",
        "env_vars": ["IMD_API_KEY"],
        "message": (
            "IMD API key detected (backend only)."
            if configured
            else "IMD_API_KEY not set in backend .env. Live IMD weather polling is disabled."
        ),
    }


def fetch_imd_updates() -> tuple[list[CommonFloodRecord], str]:
    """Attempt live IMD fetch only when authorised credentials are provided."""
    if not get_imd_api_key():
        return [], "not_configured"
    # Placeholder for authorised IMD machine-readable endpoint once provisioned by user
    return [], "configured_endpoint_pending"
