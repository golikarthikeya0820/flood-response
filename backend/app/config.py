"""Environment configuration loaded strictly on the backend."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# Resolve project root (/FloodResponseAI) regardless of where uvicorn is launched from
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"

if ENV_PATH.exists():
    load_dotenv(ENV_PATH)


def get_gemini_api_key() -> str:
    return (os.getenv("GEMINI_API_KEY") or "").strip()


def get_gemini_model() -> str:
    return (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()


def get_database_path() -> Path:
    raw = (os.getenv("DATABASE_PATH") or "backend/floodresponse.db").strip()
    path = Path(raw)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_frontend_origin() -> str:
    return (os.getenv("FRONTEND_ORIGIN") or "http://localhost:5173").strip()


def get_imd_api_key() -> str:
    return (os.getenv("IMD_API_KEY") or "").strip()


def get_cwc_feed_url() -> str:
    return (os.getenv("CWC_FEED_URL") or "").strip()


def get_telegram_bot_token() -> str:
    return (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()


def get_whatsapp_access_token() -> str:
    return (os.getenv("WHATSAPP_ACCESS_TOKEN") or "").strip()


def get_whatsapp_phone_number_id() -> str:
    return (os.getenv("WHATSAPP_PHONE_NUMBER_ID") or "").strip()


def get_maps_api_key() -> str:
    return (os.getenv("MAPS_API_KEY") or "").strip()


def get_x_api_key() -> str:
    return (os.getenv("X_API_KEY") or "").strip()


def get_x_api_secret() -> str:
    return (os.getenv("X_API_SECRET") or "").strip()


def get_x_bearer_token() -> str:
    return (os.getenv("X_BEARER_TOKEN") or "").strip()


def get_news_api_key() -> str:
    return (os.getenv("NEWS_API_KEY") or "").strip()


def get_openweather_api_key() -> str:
    return (os.getenv("OPENWEATHER_API_KEY") or "").strip()


def get_supabase_url() -> str:
    return (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")


def get_supabase_publishable_key() -> str:
    return (os.getenv("SUPABASE_PUBLISHABLE_KEY") or "").strip()
