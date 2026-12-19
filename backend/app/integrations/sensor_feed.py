"""Authorised external sensor feed interface (future integration point)."""

from __future__ import annotations

from typing import Any


def check_sensor_status() -> dict[str, Any]:
    return {
        "source": "authorised_sensor",
        "label": "Authorised Water Sensors",
        "configured": False,
        "status": "not_configured",
        "env_vars": [],
        "message": "No live external sensor gateway attached yet (simulated demo telemetry available).",
    }
