"""Supabase REST connectivity helper (backend only, certifi SSL verified)."""

from __future__ import annotations

import ssl
import urllib.request
from typing import Any

from ..config import get_supabase_publishable_key, get_supabase_url


def _ssl_ctx() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def check_supabase_status() -> dict[str, Any]:
    url = get_supabase_url()
    key = get_supabase_publishable_key()
    if not url or not key:
        return {
            "configured": False,
            "status": "not_configured",
            "url": url or None,
            "message": "Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in backend .env.",
        }
    try:
        req = urllib.request.Request(
            f"{url}/rest/v1/",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
        )
        with urllib.request.urlopen(req, timeout=8, context=_ssl_ctx()) as resp:
            ok = 200 <= resp.status < 300
        return {
            "configured": True,
            "status": "connected" if ok else "error",
            "url": url,
            "message": "Connected to Supabase REST API." if ok else f"Unexpected HTTP status {resp.status}.",
        }
    except Exception as exc:
        return {
            "configured": True,
            "status": "connection_failed",
            "url": url,
            "message": f"Supabase connection check failed: {exc}",
        }
