"""Live weather integration using certifi CA bundle (never disables SSL verification).

Supports:
1. OpenWeather Current Weather API (when OPENWEATHER_API_KEY is set in backend .env)
2. Open-Meteo Forecast/Past-48h API (free, no key required)
"""

from __future__ import annotations

import json
import ssl
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from ..config import get_openweather_api_key

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPENWEATHER_CURRENT_URL = "https://api.openweathermap.org/data/2.5/weather"

WMO_WEATHER_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


def _build_ssl_context() -> ssl.SSLContext:
    """Use certifi's CA bundle so macOS Python verifies HTTPS certificates properly."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _fetch_openweather(latitude: float, longitude: float, api_key: str) -> dict[str, Any]:
    params = urllib.parse.urlencode(
        {
            "lat": f"{latitude:.5f}",
            "lon": f"{longitude:.5f}",
            "appid": api_key,
            "units": "metric",
        }
    )
    url = f"{OPENWEATHER_CURRENT_URL}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "FloodResponseAI/1.0"})
    ctx = _build_ssl_context()
    with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    main = data.get("main") or {}
    wind = data.get("wind") or {}
    clouds = data.get("clouds") or {}
    rain = data.get("rain") or {}
    weather_list = data.get("weather") or [{}]
    desc = (weather_list[0].get("description") or "Unknown").capitalize()
    obs_ts = data.get("dt")
    obs_iso = datetime.fromtimestamp(obs_ts, tz=timezone.utc).isoformat() if obs_ts else datetime.now(timezone.utc).isoformat()
    rain_1h = rain.get("1h")
    return {
        "available": True,
        "provider": "OpenWeather Current Weather API",
        "source": "OpenWeather API (live)",
        "fetched_at": obs_iso,
        "temperature_c": main.get("temp"),
        "humidity_pct": main.get("humidity"),
        "pressure_hpa": main.get("pressure"),
        "cloud_pct": clouds.get("all"),
        "current_precipitation_mm": rain_1h,
        "current_rain_mm": rain_1h,
        "wind_speed_kmh": round(float(wind.get("speed") or 0) * 3.6, 1) if wind.get("speed") is not None else None,
        "weather_code": weather_list[0].get("id"),
        "weather_condition": desc,
        "recent_24h_rain_mm": None,
        "recent_48h_precip_mm": None,
        "peak_hourly_rain_mm": None,
        "historical_note": "INSUFFICIENT HISTORICAL DATA — OpenWeather free tier provides current observations only.",
        "error": None,
    }


def _fetch_open_meteo(latitude: float, longitude: float) -> dict[str, Any]:
    params = urllib.parse.urlencode(
        {
            "latitude": f"{latitude:.5f}",
            "longitude": f"{longitude:.5f}",
            "current": "temperature_2m,relative_humidity_2m,precipitation,rain,pressure_msl,cloud_cover,weather_code,wind_speed_10m",
            "hourly": "precipitation,rain,temperature_2m,weather_code",
            "past_days": "2",
            "forecast_days": "1",
            "timezone": "auto",
        }
    )
    url = f"{OPEN_METEO_FORECAST_URL}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "FloodResponseAI/1.0"})
    ctx = _build_ssl_context()
    with urllib.request.urlopen(req, timeout=8, context=ctx) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    current = data.get("current") or {}
    hourly = data.get("hourly") or {}
    hourly_rain = [float(x) for x in (hourly.get("rain") or []) if x is not None]
    hourly_precip = [float(x) for x in (hourly.get("precipitation") or []) if x is not None]
    wcode = current.get("weather_code")
    return {
        "available": True,
        "provider": "Open-Meteo API (certifi SSL verified)",
        "source": "Open-Meteo API (live)",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "temperature_c": current.get("temperature_2m"),
        "humidity_pct": current.get("relative_humidity_2m"),
        "pressure_hpa": current.get("pressure_msl"),
        "cloud_pct": current.get("cloud_cover"),
        "current_precipitation_mm": current.get("precipitation"),
        "current_rain_mm": current.get("rain"),
        "wind_speed_kmh": current.get("wind_speed_10m"),
        "weather_code": wcode,
        "weather_condition": WMO_WEATHER_CODES.get(int(wcode), f"Code {wcode}") if wcode is not None else "Unknown",
        "recent_24h_rain_mm": round(sum(hourly_rain[-24:]), 2) if hourly_rain else None,
        "recent_48h_precip_mm": round(sum(hourly_precip[-48:]), 2) if hourly_precip else None,
        "peak_hourly_rain_mm": round(max(hourly_rain), 2) if hourly_rain else None,
        "historical_note": "Includes past 48h hourly precipitation observations from Open-Meteo.",
        "error": None,
    }


def fetch_weather_evidence(latitude: float, longitude: float) -> dict[str, Any]:
    """Fetch real weather observations using OpenWeather (if key set) or Open-Meteo (certifi SSL)."""
    api_key = get_openweather_api_key()
    if api_key and api_key != "your_actual_key_here":
        try:
            return _fetch_openweather(latitude, longitude, api_key)
        except Exception as exc:
            ow_err = f"OpenWeather API error: {exc}"
            try:
                res = _fetch_open_meteo(latitude, longitude)
                res["error"] = f"{ow_err} (used Open-Meteo live fallback)"
                return res
            except Exception as om_exc:
                return _unavailable_response(f"{ow_err}; Open-Meteo error: {om_exc}")

    try:
        return _fetch_open_meteo(latitude, longitude)
    except Exception as exc:
        return _unavailable_response(f"Weather API unavailable: {exc}")


def _unavailable_response(error_msg: str) -> dict[str, Any]:
    return {
        "available": False,
        "provider": "OpenWeather / Open-Meteo",
        "source": "Weather API (unavailable)",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "temperature_c": None,
        "humidity_pct": None,
        "pressure_hpa": None,
        "cloud_pct": None,
        "current_precipitation_mm": None,
        "current_rain_mm": None,
        "wind_speed_kmh": None,
        "weather_code": None,
        "weather_condition": "Data unavailable",
        "recent_24h_rain_mm": None,
        "recent_48h_precip_mm": None,
        "peak_hourly_rain_mm": None,
        "historical_note": "INSUFFICIENT HISTORICAL DATA",
        "error": error_msg,
    }


def evaluate_weather_outcome(weather: dict[str, Any]) -> tuple[str, str, str]:
    """Return (outcome, confidence, explanation) conservatively without auto-rejecting reports."""
    if not weather.get("available"):
        return (
            "INCONCLUSIVE – INSUFFICIENT DATA",
            "LOW",
            "Weather observations could not be retrieved. Do not reject this report — flooding may still occur from river overflow, drainage blockage, or upstream water release.",
        )
    rain_24 = weather.get("recent_24h_rain_mm") or 0.0
    precip_48 = weather.get("recent_48h_precip_mm") or 0.0
    peak = weather.get("peak_hourly_rain_mm") or 0.0
    curr_rain = weather.get("current_rain_mm") or 0.0

    if curr_rain >= 2.0 or peak >= 5.0 or rain_24 >= 15.0 or precip_48 >= 25.0:
        return (
            "SUPPORTED BY WEATHER DATA",
            "HIGH",
            f"Observed rainfall supports flooding risk (current rain {curr_rain} mm, 24h rain {rain_24} mm, peak hourly {peak} mm).",
        )
    if rain_24 >= 3.0 or precip_48 >= 8.0:
        return (
            "INCONCLUSIVE – INSUFFICIENT DATA",
            "MEDIUM",
            f"Light-to-moderate rainfall recorded (24h rain {rain_24} mm, 48h precip {precip_48} mm). Local flooding could still be driven by drainage blockage, river overflow, or upstream water release.",
        )
    return (
        "NOT CORROBORATED BY WEATHER DATA",
        "MEDIUM",
        f"Low recent local rainfall recorded (current rain {curr_rain} mm, 24h rain {rain_24} mm). NOTE: Low local rain does NOT disprove a flood report — verify manually for river overflow, drainage blockage, or upstream release.",
    )
