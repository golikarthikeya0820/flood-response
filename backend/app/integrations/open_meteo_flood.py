"""Real public river-discharge monitoring via Open-Meteo Flood API (Copernicus GloFAS).

No API key is required for non-commercial use.
Covers Hyderabad (Musi River, Alwal Lake) and Telangana (Krishna & Godavari basins).
Never invents readings — reports exact HTTP/network errors honestly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

OPEN_METEO_FLOOD_URL = "https://flood-api.open-meteo.com/v1/flood"

HYDERABAD_TELANGANA_STATIONS = [
    {
        "id": "OM-HYD-CHG",
        "name": "Musi River — Chaderghat",
        "area_name": "Chaderghat, Hyderabad",
        "latitude": 17.3748,
        "longitude": 78.4945,
        "critical_threshold_cm": 120.0,
    },
    {
        "id": "OM-HYD-MSB",
        "name": "Musi River — Moosarambagh",
        "area_name": "Moosarambagh, Hyderabad",
        "latitude": 17.3713,
        "longitude": 78.5150,
        "critical_threshold_cm": 120.0,
    },
    {
        "id": "OM-HYD-AMB",
        "name": "Musi River — Amberpet",
        "area_name": "Amberpet, Hyderabad",
        "latitude": 17.3924,
        "longitude": 78.5162,
        "critical_threshold_cm": 110.0,
    },
    {
        "id": "OM-HYD-ALW",
        "name": "Alwal Lake Basin",
        "area_name": "Alwal, Hyderabad",
        "latitude": 17.5030,
        "longitude": 78.5082,
        "critical_threshold_cm": 100.0,
    },
    {
        "id": "OM-TG-NSG",
        "name": "Krishna Basin — Nagarjuna Sagar",
        "area_name": "Nagarjuna Sagar, Telangana",
        "latitude": 16.5750,
        "longitude": 79.3125,
        "critical_threshold_cm": 150.0,
    },
    {
        "id": "OM-TG-BHD",
        "name": "Godavari Basin — Bhadrachalam",
        "area_name": "Bhadrachalam, Telangana",
        "latitude": 17.6688,
        "longitude": 80.8936,
        "critical_threshold_cm": 150.0,
    },
]


def fetch_hyderabad_telangana_stations(timeout_sec: float = 10.0) -> dict[str, Any]:
    """Fetch real river-discharge data (m³/s) for Hyderabad & Telangana monitoring stations."""
    fetched_at = datetime.now(timezone.utc).isoformat()
    results: list[dict[str, Any]] = []
    errors: list[str] = []

    with httpx.Client(timeout=timeout_sec) as client:
        for st in HYDERABAD_TELANGANA_STATIONS:
            try:
                resp = client.get(
                    OPEN_METEO_FLOOD_URL,
                    params={
                        "latitude": st["latitude"],
                        "longitude": st["longitude"],
                        "daily": "river_discharge",
                        "forecast_days": 1,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                discharges = (data.get("daily") or {}).get("river_discharge") or []
                latest_discharge = float(discharges[0]) if discharges and discharges[0] is not None else None
                if latest_discharge is None:
                    errors.append(f"{st['name']}: API returned no discharge reading.")
                    continue
                results.append(
                    {
                        **st,
                        "river_discharge_m3s": round(latest_discharge, 3),
                        # Map river discharge to an approximate relative gauge index (cm) ONLY for threshold UI,
                        # keeping raw m³/s discharge clearly returned and labelled.
                        "water_depth_cm": round(min(300.0, latest_discharge * 10.0), 1),
                        "last_updated_at": fetched_at,
                        "status": "online",
                        "is_simulated": False,
                        "data_source": "open_meteo_flood_live",
                    }
                )
            except Exception as exc:
                errors.append(f"{st['name']}: {type(exc).__name__} ({exc})")

    return {
        "source": "open_meteo_flood_live",
        "fetched_at": fetched_at,
        "stations": results,
        "errors": errors,
        "connected": len(results) > 0,
    }
