"""Optional WhatsApp Business incoming report integration module."""

from __future__ import annotations

from typing import Any

from ..config import get_whatsapp_access_token, get_whatsapp_phone_number_id


def check_whatsapp_status() -> dict[str, Any]:
    has_token = bool(get_whatsapp_access_token())
    has_phone = bool(get_whatsapp_phone_number_id())
    configured = has_token and has_phone
    return {
        "source": "whatsapp_business",
        "label": "WhatsApp Business (Optional)",
        "configured": configured,
        "status": "configured" if configured else "not_configured",
        "env_vars": ["WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"],
        "message": (
            "WhatsApp Business credentials detected (backend only)."
            if configured
            else "WHATSAPP_ACCESS_TOKEN / WHATSAPP_PHONE_NUMBER_ID not set in backend .env."
        ),
    }


def fetch_whatsapp_updates() -> tuple[list, str]:
    if not (get_whatsapp_access_token() and get_whatsapp_phone_number_id()):
        return [], "not_configured"
    return [], "webhook_ready"
