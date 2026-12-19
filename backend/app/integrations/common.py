"""Common normalized record format shared across all flood intelligence sources."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Optional


def compute_data_freshness(received_at_iso: str) -> str:
    """Classify record age cleanly so officers can spot stale reports."""
    try:
        ts = datetime.fromisoformat(received_at_iso.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        age_minutes = (datetime.now(timezone.utc) - ts).total_seconds() / 60.0
        if age_minutes <= 30:
            return "fresh"
        if age_minutes <= 180:
            return "recent"
        return "stale"
    except Exception:
        return "unknown"


@dataclass
class CommonFloodRecord:
    source_name: str
    original_report_id: str
    description: str
    received_at: str
    location_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    rainfall_mm: Optional[float] = None
    water_level_m: Optional[float] = None
    people_affected: Optional[int] = None
    source_url: Optional[str] = None
    verification_status: str = "unverified"  # official | verified | citizen_claim | unverified
    data_freshness: str = "fresh"
    is_warning: bool = False
    is_demo_data: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
