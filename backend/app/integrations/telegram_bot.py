"""Telegram Bot incoming flood report integration module."""

from __future__ import annotations

from typing import Any

from ..config import get_telegram_bot_token


def check_telegram_status() -> dict[str, Any]:
    configured = bool(get_telegram_bot_token())
    return {
        "source": "telegram_bot",
        "label": "Telegram Bot Reports",
        "configured": configured,
        "status": "configured" if configured else "not_configured",
        "env_vars": ["TELEGRAM_BOT_TOKEN"],
        "message": (
            "TELEGRAM_BOT_TOKEN detected (backend only)."
            if configured
            else "TELEGRAM_BOT_TOKEN not set in backend .env. Live Telegram polling is disabled."
        ),
    }


def fetch_telegram_updates() -> tuple[list, str]:
    if not get_telegram_bot_token():
        return [], "not_configured"
    return [], "configured_ready"
