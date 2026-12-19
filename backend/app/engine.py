"""Transparent deterministic priority, reliability, duplicate, contradiction, and allocation engine."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import uuid
from typing import Any

from .database import log_audit, parse_json_field, utc_now_iso

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "has", "are", "was", "were",
    "near", "very", "here", "there", "been", "into", "about", "some", "please", "help", "area",
    "road", "water", "flood", "flooding", "flooded", "people", "report", "hyderabad", "in", "at",
    "on", "of", "to", "is", "it", "a", "an", "by", "as", "or", "we", "our", "they", "their",
}

SOURCE_RELIABILITY_WEIGHTS = {
    "official_sensor": (42, "Official automated water-level / telemetry sensor"),
    "field_team": (40, "Trained field response unit report"),
    "emergency_helpline": (30, "Verified emergency helpline intake"),
    "citizen": (18, "Unverified citizen eyewitness report"),
    "social_media": (8, "Unverified social media / forwarded post"),
}

SEVERITY_RANK = {
    "unknown": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two coordinates in kilometers."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(r * c, 2)


def point_to_segment_distance_km(
    p_lat: float,
    p_lng: float,
    a_lat: float,
    a_lng: float,
    b_lat: float,
    b_lng: float,
) -> float:
    """Minimum distance in km from point P to line segment AB using local equirectangular projection."""
    ref_lat = math.radians((a_lat + b_lat + p_lat) / 3.0)
    kx = 111.320 * math.cos(ref_lat)
    ky = 110.574

    px, py = (p_lng - a_lng) * kx, (p_lat - a_lat) * ky
    bx, by = (b_lng - a_lng) * kx, (b_lat - a_lat) * ky
    seg_len_sq = bx * bx + by * by
    if seg_len_sq <= 1e-12:
        return round(math.hypot(px, py), 2)

    t = max(0.0, min(1.0, (px * bx + py * by) / seg_len_sq))
    closest_x = t * bx
    closest_y = t * by
    return round(math.hypot(px - closest_x, py - closest_y), 2)


def distance_to_route_km(
    p_lat: float,
    p_lng: float,
    route_points: list[tuple[float, float]],
) -> float:
    """Minimum distance in km from point P to any segment along a polyline of (lat, lng) waypoints."""
    if not route_points:
        return 9999.0
    if len(route_points) == 1:
        return haversine_km(p_lat, p_lng, route_points[0][0], route_points[0][1])

    best = float("inf")
    for i in range(len(route_points) - 1):
        a_lat, a_lng = route_points[i]
        b_lat, b_lng = route_points[i + 1]
        d = point_to_segment_distance_km(p_lat, p_lng, a_lat, a_lng, b_lat, b_lng)
        if d < best:
            best = d
    return round(best, 2)


def tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) >= 3 and w not in STOP_WORDS}


def calculate_text_similarity(text_a: str, text_b: str) -> float:
    tokens_a = tokenize(text_a)
    tokens_b = tokenize(text_b)
    if not tokens_a or not tokens_b:
        return 0.0
    intersection = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return round(intersection / union, 3)


def normalize_area(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def find_matching_incident(
    conn: sqlite3.Connection,
    raw_text: str,
    area_name: str | None,
    latitude: float | None,
    longitude: float | None,
) -> tuple[sqlite3.Row | None, str, str, float]:
    """Check whether a new report matches an existing canonical incident.

    Returns: (incident_row_or_None, link_type, reason, similarity_score)
    link_type is one of: 'duplicate', 'corroborating', or 'new'.
    Never deletes anything — duplicates are linked to the canonical incident.
    """
    incidents = conn.execute("SELECT * FROM incidents ORDER BY created_at ASC").fetchall()
    norm_new_area = normalize_area(area_name)

    best_match: tuple[float, sqlite3.Row | None, str, str] = (0.0, None, "new", "")

    for inc in incidents:
        reports = conn.execute(
            "SELECT raw_text FROM reports WHERE incident_id = ?",
            (inc["id"],),
        ).fetchall()
        combined_text = " ".join([inc["title"], inc["area_name"], inc["location_text"] or ""] + [r["raw_text"] for r in reports])
        sim = calculate_text_similarity(raw_text, combined_text)

        inc_area = normalize_area(inc["area_name"])
        area_match = bool(
            norm_new_area
            and inc_area
            and (norm_new_area == inc_area or norm_new_area in inc_area or inc_area in norm_new_area)
        )

        # Check text-based mention of the incident's area if user left area_name blank
        if not area_match and inc_area and len(inc_area) >= 5 and inc_area in normalize_area(raw_text):
            area_match = True

        distance_km: float | None = None
        if (
            latitude is not None
            and longitude is not None
            and inc["latitude"] is not None
            and inc["longitude"] is not None
        ):
            distance_km = haversine_km(latitude, longitude, inc["latitude"], inc["longitude"])

        close_geo = distance_km is not None and distance_km <= 1.2

        # Never merge reports from two different named areas unless their GPS coordinates are very close
        if norm_new_area and inc_area and not area_match and not close_geo:
            continue

        # Determine match score deterministically
        score = sim
        if area_match:
            score += 0.35
        if close_geo:
            score += 0.35

        if (sim >= 0.38 and (area_match or close_geo)) or (sim >= 0.55):
            reason = (
                f"Linked as DUPLICATE (text similarity {sim:.0%}"
                + (f", matching area '{inc['area_name']}'" if area_match else "")
                + (f", within {distance_km} km" if close_geo and distance_km is not None else "")
                + "). Preserved for transparency — not deleted."
            )
            if score > best_match[0]:
                best_match = (score, inc, "duplicate", reason)
        elif area_match and (close_geo or distance_km is None) and sim >= 0.08:
            reason = (
                f"Linked to canonical incident in '{inc['area_name']}' "
                + (f"({distance_km} km away, " if distance_km is not None else "(same area, ")
                + f"text similarity {sim:.0%}). Will be checked for corroboration or contradiction."
            )
            if score > best_match[0]:
                best_match = (score, inc, "corroborating", reason)
        elif close_geo and sim >= 0.15:
            reason = f"Linked by geographic proximity ({distance_km} km, text similarity {sim:.0%})."
            if score > best_match[0]:
                best_match = (score, inc, "corroborating", reason)

    if best_match[1] is None:
        return None, "new", "No matching canonical incident found; created new canonical incident.", 0.0

    # Return raw text similarity approximation capped nicely
    return best_match[1], best_match[2], best_match[3], round(min(best_match[0], 0.99), 3)


def _detect_report_access_status(report: sqlite3.Row) -> str:
    extracted = parse_json_field(report["extracted_json"], {})
    if extracted.get("access_status") in {"blocked", "clear"}:
        return extracted["access_status"]
    lower = (report["raw_text"] or "").lower()
    if any(k in lower for k in ["road clear", "clear now", "passable", "receded", "dry", "drained", "open for traffic"]):
        return "clear"
    if any(k in lower for k in ["blocked", "impassable", "submerged", "cut off", "cannot pass", "trapped"]):
        return "blocked"
    return "unknown"


def detect_contradictions(reports: list[sqlite3.Row]) -> list[dict[str, Any]]:
    """Pairwise deterministic contradiction checks across reports linked to one incident."""
    found: list[dict[str, Any]] = []
    if len(reports) < 2:
        return found

    for i in range(len(reports)):
        for j in range(i + 1, len(reports)):
            a, b = reports[i], reports[j]
            ext_a = parse_json_field(a["extracted_json"], {})
            ext_b = parse_json_field(b["extracted_json"], {})

            # 1. Severity mismatch (gap >= 2 levels, e.g. critical/high vs low)
            sev_a = a["reported_severity"] or ext_a.get("severity_estimate") or "unknown"
            sev_b = b["reported_severity"] or ext_b.get("severity_estimate") or "unknown"
            if sev_a != "unknown" and sev_b != "unknown":
                if abs(SEVERITY_RANK.get(sev_a, 0) - SEVERITY_RANK.get(sev_b, 0)) >= 2:
                    found.append({
                        "report_a_id": a["id"],
                        "report_b_id": b["id"],
                        "conflict_type": "severity_mismatch",
                        "summary": f"Severity conflict between {a['reporter_label']} ({sev_a.upper()}) and {b['reporter_label']} ({sev_b.upper()}).",
                        "report_a_value": sev_a.upper(),
                        "report_b_value": sev_b.upper(),
                    })

            # 2. People affected mismatch (difference >= 5 and > 50% relative gap)
            # Automated river/water telemetry sensors do not count trapped people.
            ppl_a = a["reported_people_affected"] if a["reported_people_affected"] is not None else ext_a.get("people_affected_estimate")
            ppl_b = b["reported_people_affected"] if b["reported_people_affected"] is not None else ext_b.get("people_affected_estimate")
            sensor_zero_a = a["source_type"] == "official_sensor" and not ppl_a
            sensor_zero_b = b["source_type"] == "official_sensor" and not ppl_b
            if ppl_a is not None and ppl_b is not None and not sensor_zero_a and not sensor_zero_b:
                diff = abs(int(ppl_a) - int(ppl_b))
                max_p = max(int(ppl_a), int(ppl_b), 1)
                if diff >= 5 and (diff / max_p) >= 0.5:
                    found.append({
                        "report_a_id": a["id"],
                        "report_b_id": b["id"],
                        "conflict_type": "people_count_mismatch",
                        "summary": f"Affected-people estimate conflicts sharply: {ppl_a} vs {ppl_b}.",
                        "report_a_value": f"{ppl_a} people",
                        "report_b_value": f"{ppl_b} people",
                    })

            # 3. Water depth mismatch (difference >= 0.7m)
            dep_a = a["reported_water_depth_m"] if a["reported_water_depth_m"] is not None else ext_a.get("water_depth_m_estimate")
            dep_b = b["reported_water_depth_m"] if b["reported_water_depth_m"] is not None else ext_b.get("water_depth_m_estimate")
            if dep_a is not None and dep_b is not None:
                if abs(float(dep_a) - float(dep_b)) >= 0.7:
                    found.append({
                        "report_a_id": a["id"],
                        "report_b_id": b["id"],
                        "conflict_type": "water_depth_mismatch",
                        "summary": f"Water depth reports disagree significantly: {dep_a}m vs {dep_b}m.",
                        "report_a_value": f"{dep_a} m",
                        "report_b_value": f"{dep_b} m",
                    })

            # 4. Access status mismatch (blocked vs clear)
            acc_a = _detect_report_access_status(a)
            acc_b = _detect_report_access_status(b)
            if {acc_a, acc_b} == {"blocked", "clear"}:
                found.append({
                    "report_a_id": a["id"],
                    "report_b_id": b["id"],
                    "conflict_type": "access_status_mismatch",
                    "summary": f"Access conflict: {a['reporter_label']} reports '{acc_a}', while {b['reporter_label']} reports '{acc_b}'.",
                    "report_a_value": acc_a.upper(),
                    "report_b_value": acc_b.upper(),
                })

    return found


def compute_reliability_score(
    location_status: str,
    reports: list[sqlite3.Row],
    contradictions: list[dict[str, Any]],
    missing_details: list[str],
) -> tuple[float, list[dict[str, Any]]]:
    """Transparent deterministic reliability score (0-100) with itemized reasons."""
    breakdown: list[dict[str, Any]] = []
    score = 0.0

    # 1. Strongest source type among linked reports
    best_source = "social_media"
    best_points = 0
    best_reason = ""
    for r in reports:
        pts, reason = SOURCE_RELIABILITY_WEIGHTS.get(r["source_type"], (10, "Unknown source type"))
        if pts >= best_points:
            best_points = pts
            best_source = r["source_type"]
            best_reason = reason
    score += best_points
    breakdown.append({"factor": f"Strongest Source ({best_source.replace('_', ' ')})", "points": best_points, "reason": best_reason})

    # 2. Independent corroboration bonus
    distinct_sources = {r["reporter_label"].strip().lower() for r in reports}
    corrob_count = max(0, len(distinct_sources) - 1)
    if corrob_count > 0:
        bonus = min(corrob_count * 12, 24)
        score += bonus
        breakdown.append({
            "factor": "Corroborating Reports",
            "points": bonus,
            "reason": f"{corrob_count} additional independent report(s) linked to this incident.",
        })
    else:
        breakdown.append({
            "factor": "Single Report Only",
            "points": 0,
            "reason": "No second independent source has corroborated this claim yet.",
        })

    # 3. Location verification quality
    if location_status == "verified":
        score += 20
        breakdown.append({"factor": "Verified Coordinates", "points": 20, "reason": "Location coordinates are verified."})
    elif location_status == "approximate":
        score += 8
        breakdown.append({"factor": "Approximate Location", "points": 8, "reason": "Approximate area coordinates only; field confirmation advised."})
    else:
        score -= 18
        breakdown.append({"factor": "Location Unknown Penalty", "points": -18, "reason": "No reliable coordinates; excluded from map & geographic dispatch."})

    # 4. Detail completeness
    if len(missing_details) == 0:
        score += 12
        breakdown.append({"factor": "Complete Details", "points": 12, "reason": "Key operational fields (location, depth, people count) are present."})
    elif len(missing_details) <= 2:
        score += 4
        breakdown.append({"factor": "Minor Missing Details", "points": 4, "reason": f"{len(missing_details)} minor field(s) still missing."})
    else:
        penalty = -min(12, len(missing_details) * 3)
        score += penalty
        breakdown.append({"factor": "Incomplete Details Penalty", "points": penalty, "reason": f"{len(missing_details)} important detail(s) missing from reports."})

    # 5. Contradiction penalty
    if contradictions:
        penalty = -min(28, 14 + (len(contradictions) - 1) * 7)
        score += penalty
        breakdown.append({
            "factor": "Contradictory Reports Penalty",
            "points": penalty,
            "reason": f"{len(contradictions)} unresolved conflict(s) detected between linked reports. Officer review required.",
        })

    final_score = round(max(0.0, min(100.0, score)), 1)
    return final_score, breakdown


def compute_priority_score(
    severity: str,
    estimated_people_affected: int,
    water_depth_m: float | None,
    has_vulnerable_groups: bool,
    has_medical_emergency: bool,
    reliability_score: float,
    location_status: str,
    has_contradiction: bool,
) -> tuple[float, list[dict[str, Any]]]:
    """Transparent deterministic priority score (0-100) with itemized formula."""
    breakdown: list[dict[str, Any]] = []
    score = 0.0

    sev_points_map = {
        "critical": 35,
        "high": 26,
        "medium": 16,
        "low": 6,
        "unknown": 10,
    }
    sev_pts = sev_points_map.get(severity, 10)
    score += sev_pts
    breakdown.append({"factor": f"Severity Level ({severity.upper()})", "points": sev_pts, "reason": "Base life-safety severity weight."})

    # People affected (up to 22 pts)
    if estimated_people_affected > 0:
        ppl_pts = min(22.0, round(4.0 + estimated_people_affected * 1.2, 1))
        score += ppl_pts
        breakdown.append({"factor": "People Affected", "points": ppl_pts, "reason": f"Estimated {estimated_people_affected} people impacted."})
    else:
        breakdown.append({"factor": "People Affected", "points": 0, "reason": "No confirmed headcount provided."})

    # Water depth (up to 15 pts)
    if water_depth_m is not None:
        if water_depth_m >= 1.8:
            dep_pts = 15
        elif water_depth_m >= 1.2:
            dep_pts = 12
        elif water_depth_m >= 0.7:
            dep_pts = 8
        elif water_depth_m >= 0.3:
            dep_pts = 4
        else:
            dep_pts = 1
        score += dep_pts
        breakdown.append({"factor": "Water Depth Hazard", "points": dep_pts, "reason": f"Estimated depth of {water_depth_m:.1f}m increases drowning/entrapment risk."})
    else:
        breakdown.append({"factor": "Water Depth Hazard", "points": 0, "reason": "Water depth not reported."})

    if has_medical_emergency:
        score += 14
        breakdown.append({"factor": "Medical Emergency", "points": 14, "reason": "Urgent medical need reported (oxygen/injury/critical care)."})

    if has_vulnerable_groups:
        score += 10
        breakdown.append({"factor": "Vulnerable Groups", "points": 10, "reason": "Elderly, children, infants, or disabled residents involved."})

    # Reliability modifier (-8 to +4) so high-reliability verified events edge out rumors
    rel_mod = round((reliability_score - 60.0) / 10.0, 1)
    rel_mod = max(-8.0, min(4.0, rel_mod))
    score += rel_mod
    breakdown.append({"factor": "Reliability Modifier", "points": rel_mod, "reason": f"Based on reliability score {reliability_score}/100 (capped between -8 and +4)."})

    if has_contradiction:
        breakdown.append({"factor": "Conflict Review Flag", "points": 0, "reason": "Conflicting reports detected; do not suppress incident, require officer verification."})

    if location_status == "unknown":
        breakdown.append({"factor": "Geographic Dispatch Gate", "points": 0, "reason": "EXCLUDED from automated allocation proposal until location is verified."})

    final_score = round(max(0.0, min(100.0, score)), 1)
    return final_score, breakdown


def recompute_incident(conn: sqlite3.Connection, incident_id: str) -> None:
    """Recompute every derived field on an incident from its linked reports."""
    inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
    if not inc:
        return

    reports = conn.execute(
        "SELECT * FROM reports WHERE incident_id = ? ORDER BY created_at ASC",
        (incident_id,),
    ).fetchall()
    if not reports:
        return

    # Refresh contradictions for this incident
    detected = detect_contradictions(reports)
    conn.execute("DELETE FROM contradictions WHERE incident_id = ?", (incident_id,))
    contradictory_report_ids: set[str] = set()
    now = utc_now_iso()
    for c in detected:
        contradictory_report_ids.add(c["report_a_id"])
        contradictory_report_ids.add(c["report_b_id"])
        conn.execute(
            """
            INSERT INTO contradictions (
                id, incident_id, report_a_id, report_b_id, conflict_type,
                summary, report_a_value, report_b_value, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unresolved', ?)
            """,
            (
                f"CONF-{uuid.uuid4().hex[:8].upper()}",
                incident_id,
                c["report_a_id"],
                c["report_b_id"],
                c["conflict_type"],
                c["summary"],
                c["report_a_value"],
                c["report_b_value"],
                now,
            ),
        )

    # Mark non-canonical contradictory reports visibly without deleting anything
    for r in reports:
        if not r["is_canonical"] and r["id"] in contradictory_report_ids and r["link_type"] != "contradictory":
            conn.execute(
                "UPDATE reports SET link_type = 'contradictory' WHERE id = ?",
                (r["id"],),
            )

    # Refresh reports list after link_type updates
    reports = conn.execute(
        "SELECT * FROM reports WHERE incident_id = ? ORDER BY created_at ASC",
        (incident_id,),
    ).fetchall()

    # Aggregate severity/people/depth cautiously (conservative max for life-safety, flagged if conflicting)
    max_sev = "unknown"
    max_people = 0
    max_depth: float | None = None
    any_vulnerable = False
    any_medical = False
    missing_union: list[str] = []
    seen_missing: set[str] = set()
    duplicate_count = 0

    for r in reports:
        ext = parse_json_field(r["extracted_json"], {})
        sev = r["reported_severity"] or ext.get("severity_estimate") or "unknown"
        if SEVERITY_RANK.get(sev, 0) > SEVERITY_RANK.get(max_sev, 0):
            max_sev = sev

        ppl = r["reported_people_affected"] if r["reported_people_affected"] is not None else ext.get("people_affected_estimate")
        if ppl is not None and int(ppl) > max_people:
            max_people = int(ppl)

        dep = r["reported_water_depth_m"] if r["reported_water_depth_m"] is not None else ext.get("water_depth_m_estimate")
        if dep is not None:
            dep_f = float(dep)
            if max_depth is None or dep_f > max_depth:
                max_depth = dep_f

        if r["has_vulnerable_groups"] or ext.get("has_vulnerable_groups"):
            any_vulnerable = True
        if r["has_medical_emergency"] or ext.get("has_medical_emergency"):
            any_medical = True

        if r["link_type"] == "duplicate":
            duplicate_count += 1

        for m in parse_json_field(r["missing_details_json"], []):
            if inc["location_status"] == "verified" and ("coord" in m.lower() or "gps" in m.lower() or "location" in m.lower()):
                continue
            if m not in seen_missing:
                seen_missing.add(m)
                missing_union.append(m)

    if inc["location_status"] == "unknown" and not any("coord" in m.lower() or "gps" in m.lower() for m in missing_union):
        missing_union.insert(0, "Verified GPS coordinates missing (excluded from map & geographic dispatch)")

    reliability_score, reliability_breakdown = compute_reliability_score(
        location_status=inc["location_status"],
        reports=reports,
        contradictions=detected,
        missing_details=missing_union,
    )

    priority_score, priority_breakdown = compute_priority_score(
        severity=max_sev,
        estimated_people_affected=max_people,
        water_depth_m=max_depth,
        has_vulnerable_groups=any_vulnerable,
        has_medical_emergency=any_medical,
        reliability_score=reliability_score,
        location_status=inc["location_status"],
        has_contradiction=bool(detected),
    )

    # Determine required resources deterministically
    needs_boat = 1 if (
        (max_depth is not None and max_depth >= 1.0)
        or (inc["category"] in {"trapped_civilians", "rising_water"} and (max_depth or 0) >= 0.8)
    ) else 0
    needs_team = 1 if max_sev in {"critical", "high", "medium"} or any_medical or max_people >= 3 else 0
    if not needs_boat and not needs_team:
        needs_team = 0  # Low-severity shallow road logging needs monitoring/traffic diversion, not rescue team

    # Preserve active operational statuses; otherwise reflect verification needs honestly
    active_status = inc["status"]
    if active_status not in {"proposal_pending", "dispatched", "resolved"}:
        if inc["location_status"] == "unknown":
            active_status = "needs_location_verification"
        elif detected:
            active_status = "needs_conflict_review"
        else:
            active_status = "open"

    # Use canonical report's summary/source
    canonical = next((r for r in reports if r["is_canonical"]), reports[0])
    canonical_ext = parse_json_field(canonical["extracted_json"], {})
    ai_summary = canonical_ext.get("summary") or inc["ai_summary"] or ""
    ai_source = canonical["analysis_source"]

    conn.execute(
        """
        UPDATE incidents
        SET severity = ?,
            estimated_people_affected = ?,
            water_depth_m = ?,
            has_vulnerable_groups = ?,
            has_medical_emergency = ?,
            priority_score = ?,
            priority_breakdown_json = ?,
            reliability_score = ?,
            reliability_breakdown_json = ?,
            status = ?,
            has_contradiction = ?,
            duplicate_count = ?,
            missing_details_json = ?,
            ai_summary = ?,
            ai_source = ?,
            needs_boat = ?,
            needs_team = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            max_sev,
            max_people,
            max_depth,
            1 if any_vulnerable else 0,
            1 if any_medical else 0,
            priority_score,
            json.dumps(priority_breakdown),
            reliability_score,
            json.dumps(reliability_breakdown),
            active_status,
            1 if detected else 0,
            duplicate_count,
            json.dumps(missing_union),
            ai_summary,
            ai_source,
            needs_boat,
            needs_team,
            now,
            incident_id,
        ),
    )


def generate_proposed_allocations(
    conn: sqlite3.Connection,
    actor: str = "Officer",
    incident_id: str | None = None,
) -> dict[str, Any]:
    """Deterministic greedy priority allocator for limited rescue boats and teams.

    Rules:
    - Processes eligible incidents in strict descending priority_score order.
    - When `incident_id` is provided, creates a targeted proposal for only that incident.
    - EXCLUDES location_unknown incidents (never invents coordinates!).
    - EXCLUDES incidents already dispatched, resolved, or having a pending proposal.
    - Skips low-severity incidents that don't require boats or teams.
    - Assigns nearest available boat/team by Haversine distance.
    - Creates PROPOSED allocations (`pending_approval`) — NEVER dispatches automatically!
    """
    if incident_id:
        incidents = conn.execute(
            "SELECT * FROM incidents WHERE id = ?",
            (incident_id,),
        ).fetchall()
    else:
        incidents = conn.execute(
            "SELECT * FROM incidents ORDER BY priority_score DESC, reliability_score DESC"
        ).fetchall()

    created_proposals: list[dict[str, Any]] = []
    skipped_incidents: list[dict[str, Any]] = []

    for inc in incidents:
        inc_id = inc["id"]
        if inc["status"] in {"dispatched", "resolved", "proposal_pending"}:
            skipped_incidents.append({
                "incident_id": inc_id,
                "title": inc["title"],
                "reason": f"Already in status '{inc['status']}'.",
            })
            continue

        if inc["location_status"] == "unknown" or inc["latitude"] is None or inc["longitude"] is None:
            skipped_incidents.append({
                "incident_id": inc_id,
                "title": inc["title"],
                "reason": "EXCLUDED: Location unknown — missing verified GPS coordinates. Officer must verify location before geographic dispatch.",
            })
            continue

        if not inc["needs_boat"] and not inc["needs_team"]:
            skipped_incidents.append({
                "incident_id": inc_id,
                "title": inc["title"],
                "reason": "No boat/rescue team required by deterministic triage rules (monitor / traffic diversion).",
            })
            continue

        available_boats = conn.execute(
            "SELECT * FROM resources WHERE resource_type = 'boat' AND status = 'available'"
        ).fetchall()
        available_teams = conn.execute(
            "SELECT * FROM resources WHERE resource_type = 'team' AND status = 'available'"
        ).fetchall()

        selected_resources: list[dict[str, Any]] = []
        rationale_parts: list[str] = [
            f"Priority {inc['priority_score']}/100 ({inc['severity'].upper()}), Reliability {inc['reliability_score']}/100."
        ]
        if inc["has_contradiction"]:
            rationale_parts.append(
                "CAUTION: Incident has unresolved conflicting reports — officer should verify before approving."
            )

        max_dist = 0.0
        missing_needs: list[str] = []

        if inc["needs_boat"]:
            if available_boats:
                ranked_boats = sorted(
                    available_boats,
                    key=lambda b: haversine_km(inc["latitude"], inc["longitude"], b["base_lat"], b["base_lng"]),
                )
                boat = ranked_boats[0]
                dist = haversine_km(inc["latitude"], inc["longitude"], boat["base_lat"], boat["base_lng"])
                max_dist = max(max_dist, dist)
                selected_resources.append({
                    "id": boat["id"],
                    "name": boat["name"],
                    "resource_type": "boat",
                    "distance_km": dist,
                })
                rationale_parts.append(
                    f"Boat '{boat['name']}' selected (nearest available, {dist} km from {boat['base_name']}) due to water depth/trapped risk."
                )
            else:
                missing_needs.append("rescue boat (none available)")

        if inc["needs_team"]:
            if available_teams:
                ranked_teams = sorted(
                    available_teams,
                    key=lambda t: haversine_km(inc["latitude"], inc["longitude"], t["base_lat"], t["base_lng"]),
                )
                team = ranked_teams[0]
                dist = haversine_km(inc["latitude"], inc["longitude"], team["base_lat"], team["base_lng"])
                max_dist = max(max_dist, dist)
                selected_resources.append({
                    "id": team["id"],
                    "name": team["name"],
                    "resource_type": "team",
                    "distance_km": dist,
                })
                rationale_parts.append(
                    f"Team '{team['name']}' selected (nearest available, {dist} km from {team['base_name']})."
                )
            else:
                missing_needs.append("rescue team (none available)")

        if not selected_resources:
            skipped_incidents.append({
                "incident_id": inc_id,
                "title": inc["title"],
                "reason": f"Insufficient resources remaining: needed {', '.join(missing_needs)}.",
            })
            continue

        if missing_needs:
            rationale_parts.append(f"PARTIAL PROPOSAL: Could not assign {', '.join(missing_needs)} due to fleet limits.")

        alloc_id = f"ALLOC-{uuid.uuid4().hex[:8].upper()}"
        resource_ids = [r["id"] for r in selected_resources]
        rationale = " ".join(rationale_parts)
        now = utc_now_iso()

        conn.execute(
            """
            INSERT INTO allocations (
                id, incident_id, resource_ids_json, resource_names_json,
                distance_km, priority_score_at_proposal, reliability_score_at_proposal,
                rationale, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending_approval', ?)
            """,
            (
                alloc_id,
                inc_id,
                json.dumps(resource_ids),
                json.dumps(selected_resources),
                round(max_dist, 2),
                inc["priority_score"],
                inc["reliability_score"],
                rationale,
                now,
            ),
        )

        for r_id in resource_ids:
            conn.execute(
                "UPDATE resources SET status = 'proposed', assigned_incident_id = ? WHERE id = ?",
                (inc_id, r_id),
            )

        conn.execute(
            "UPDATE incidents SET status = 'proposal_pending', updated_at = ? WHERE id = ?",
            (now, inc_id),
        )

        log_audit(
            conn,
            event_type="allocation_proposed",
            actor=actor,
            entity_type="allocation",
            entity_id=alloc_id,
            summary=f"Proposed {', '.join(r['name'] for r in selected_resources)} for {inc_id} (awaiting officer approval).",
            details={"incident_id": inc_id, "resources": selected_resources, "priority_score": inc["priority_score"]},
        )

        sim_duration_seconds = max(15, min(36, round(12 + max_dist * 3.0)))
        created_proposals.append({
            "allocation_id": alloc_id,
            "incident_id": inc_id,
            "title": inc["title"],
            "resources": selected_resources,
            "distance_km": round(max_dist, 2),
            "estimated_travel_time_sec": sim_duration_seconds,
            "rationale": rationale,
        })

    return {
        "proposals_created": created_proposals,
        "skipped_incidents": skipped_incidents,
    }
