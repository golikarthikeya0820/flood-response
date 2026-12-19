"""Seed clearly labelled FICTIONAL Hyderabad demo data for FloodResponseAI."""

from __future__ import annotations

import json
import sqlite3

from .database import log_audit, utc_now_iso
from .engine import recompute_incident
from .gemini_service import fallback_extract_report


def ensure_demo_admin(conn: sqlite3.Connection) -> None:
    """Seed one default demo admin officer account if missing (no public admin registration)."""
    import os
    from .auth import hash_password

    email = (os.getenv("ADMIN_EMAIL") or "admin@floodresponse.local").strip().lower()
    password = os.getenv("ADMIN_PASSWORD") or "AdminDemo@123"
    existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if not existing:
        conn.execute(
            """
            INSERT INTO users (id, name, mobile, email, password_hash, role, created_at)
            VALUES (?, ?, NULL, ?, ?, 'admin', ?)
            """,
            ("USR-ADMIN-01", "Duty Officer Admin [DEMO]", email, hash_password(password), utc_now_iso()),
        )

    # Secondary local admin requested by user
    extra_email = "admin@gmail.com"
    extra_existing = conn.execute("SELECT id FROM users WHERE email = ?", (extra_email,)).fetchone()
    if not extra_existing:
        conn.execute(
            """
            INSERT INTO users (id, name, mobile, email, password_hash, role, created_at)
            VALUES (?, ?, NULL, ?, ?, 'admin', ?)
            """,
            ("USR-ADMIN-02", "Admin Officer", extra_email, hash_password("admin123"), utc_now_iso()),
        )


def seed_demo_data(conn: sqlite3.Connection, force: bool = False) -> bool:
    """Seed fictional Hyderabad incidents, reports, and limited fleet.

    Returns True if data was seeded, False if database already had records (unless force=True).
    """
    existing = conn.execute("SELECT COUNT(*) AS cnt FROM incidents").fetchone()["cnt"]
    if existing > 0 and not force:
        return False

    if force:
        conn.execute("DELETE FROM shelter_checkins")
        conn.execute("DELETE FROM rescue_stops")
        conn.execute("DELETE FROM allocations")
        conn.execute("DELETE FROM contradictions")
        conn.execute("DELETE FROM reports")
        conn.execute("DELETE FROM incidents")
        conn.execute("DELETE FROM resources")
        conn.execute("DELETE FROM shelters")
        conn.execute("DELETE FROM water_sensors")
        conn.execute("DELETE FROM audit_logs")

    now = utc_now_iso()

    # 1. Limited Rescue Fleet (4 boats + 5 teams) — intentionally constrained for triage demo
    resources = [
        ("BOAT-01", "Rescue Boat Alpha [DEMO]", "boat", "Hussain Sagar Base", 17.4239, 78.4738, 10, "available", "Inflatable motor rescue boat (fictional)"),
        ("BOAT-02", "Rescue Boat Bravo [DEMO]", "boat", "Amberpet Flood Depot", 17.3924, 78.5162, 8, "available", "Flat-bottom shallow-draft boat (fictional)"),
        ("BOAT-03", "Rescue Boat Charlie [DEMO]", "boat", "Saroornagar Lake Station", 17.3547, 78.5332, 12, "available", "High-capacity inflatable boat (fictional)"),
        ("BOAT-04", "Rescue Boat Delta [DEMO]", "boat", "Kukatpally Staging Yard", 17.4948, 78.3996, 8, "available", "Motorized rescue dinghy (fictional)"),
        ("TEAM-01", "Swift Response Team 1 [DEMO]", "team", "Begumpet Command Post", 17.4447, 78.4664, 15, "available", "4-person water rescue + basic first aid (fictional)"),
        ("TEAM-02", "Swift Response Team 2 [DEMO]", "team", "Charminar Fire Station", 17.3616, 78.4747, 15, "available", "4-person evacuation unit (fictional)"),
        ("TEAM-03", "Swift Response Team 3 [DEMO]", "team", "LB Nagar Response Hub", 17.3457, 78.5522, 12, "available", "4-person urban search & medical kit (fictional)"),
        ("TEAM-04", "Swift Response Team 4 [DEMO]", "team", "Mehdipatnam Base", 17.3950, 78.4312, 12, "available", "4-person flood rescue unit (fictional)"),
        ("TEAM-05", "Swift Response Team 5 [DEMO]", "team", "Secunderabad Depot", 17.4399, 78.4983, 15, "available", "4-person swift-water & logistics unit (fictional)"),
    ]
    conn.executemany(
        """
        INSERT INTO resources (
            id, name, resource_type, base_name, base_lat, base_lng,
            capacity_people, status, notes, is_demo_data
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
        """,
        resources,
    )

    # 2. Fictional Canonical Incidents in Hyderabad
    incidents = [
        (
            "INC-HYD-001",
            "[FICTIONAL] Moosarambagh Low-Lying Colony Trapped Residents",
            "Moosarambagh",
            "Near Moosarambagh Bridge approach, Lane 4",
            "verified",
            17.3713,
            78.5150,
            "trapped_civilians",
        ),
        (
            "INC-HYD-002",
            "[FICTIONAL] Nadeem Colony Tolichowki — Conflicting Flood Reports",
            "Tolichowki",
            "Nadeem Colony main lane, Tolichowki",
            "verified",
            17.4008,
            78.4146,
            "trapped_civilians",
        ),
        (
            "INC-HYD-003",
            "[FICTIONAL] Chaderghat Musi Riverbank Rapid Rise",
            "Chaderghat",
            "Chaderghat causeway riverbank apartments",
            "verified",
            17.3748,
            78.4945,
            "medical_emergency",
        ),
        (
            "INC-HYD-004",
            "[FICTIONAL] Kukatpally Underpass Stalled Vehicles",
            "Kukatpally",
            "Near Kukatpally Y-junction underpass (approx.)",
            "approximate",
            17.4849,
            78.4138,
            "road_flooding",
        ),
        (
            "INC-HYD-005",
            "[FICTIONAL] LB Nagar Colony — Exact Location Missing",
            "LB Nagar",
            "Reported as 'near old water tank behind colony' (no coordinates)",
            "unknown",
            None,
            None,
            "trapped_civilians",
        ),
        (
            "INC-HYD-006",
            "[FICTIONAL] Alwal Lake Overflow Residential Street",
            "Alwal",
            "Old Alwal lakeside road, Block B",
            "verified",
            17.5030,
            78.5082,
            "rising_water",
        ),
        (
            "INC-HYD-007",
            "[FICTIONAL] Begumpet Flyover Service Road Waterlogging",
            "Begumpet",
            "Begumpet flyover west service road",
            "verified",
            17.4426,
            78.4614,
            "road_flooding",
        ),
        (
            "INC-HYD-008",
            "[FICTIONAL] Old Malakpet Unverified Social Forward",
            "Malakpet",
            "Forwarded message says 'Malakpet market flooded' (unverified)",
            "unknown",
            None,
            None,
            "unverified_claim",
        ),
    ]

    for inc_id, title, area, loc_text, loc_status, lat, lng, cat in incidents:
        conn.execute(
            """
            INSERT INTO incidents (
                id, title, area_name, location_text, location_status,
                latitude, longitude, category, severity, is_demo_data,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unknown', 1, ?, ?)
            """,
            (inc_id, title, area, loc_text, loc_status, lat, lng, cat, now, now),
        )

    # 3. Fictional Reports (covering duplicates, contradictions, verified sensors, unknown locations)
    demo_reports = [
        # INC-HYD-001: canonical + 1 duplicate linked!
        {
            "id": "RPT-HYD-001",
            "incident_id": "INC-HYD-001",
            "is_canonical": 1,
            "link_type": "canonical",
            "link_reason": "Primary verified helpline report creating canonical incident.",
            "similarity_score": 1.0,
            "reporter_label": "Emergency Helpline Intake #104 [DEMO]",
            "source_type": "emergency_helpline",
            "raw_text": "14 residents including 3 elderly citizens and a diabetic patient are trapped on the first floor in Moosarambagh Lane 4 near the bridge. Water is 1.8m deep and road is completely blocked.",
            "area_name": "Moosarambagh",
            "location_text": "Near Moosarambagh Bridge approach, Lane 4",
            "location_status": "verified",
            "lat": 17.3713,
            "lng": 78.5150,
            "people": 14,
            "depth": 1.8,
            "severity": "critical",
            "vulnerable": True,
            "medical": True,
        },
        {
            "id": "RPT-HYD-002",
            "incident_id": "INC-HYD-001",
            "is_canonical": 0,
            "link_type": "duplicate",
            "link_reason": "Linked as DUPLICATE (text similarity 64%, matching area 'Moosarambagh', 0.1 km away). Preserved for transparency — not deleted.",
            "similarity_score": 0.64,
            "reporter_label": "Citizen Call — Ravi K. [DEMO]",
            "source_type": "citizen",
            "raw_text": "Same emergency at Moosarambagh Lane 4 near bridge! About 14 people stuck on first floor with elderly residents, water is chest deep 1.7m, road completely blocked.",
            "area_name": "Moosarambagh",
            "location_text": "Moosarambagh Lane 4 near bridge",
            "location_status": "verified",
            "lat": 17.3715,
            "lng": 78.5154,
            "people": 14,
            "depth": 1.7,
            "severity": "critical",
            "vulnerable": True,
            "medical": False,
        },
        # INC-HYD-002: CONTRADICTORY REPORTS (kept visible side-by-side!)
        {
            "id": "RPT-HYD-003",
            "incident_id": "INC-HYD-002",
            "is_canonical": 1,
            "link_type": "canonical",
            "link_reason": "Primary citizen report for Nadeem Colony Tolichowki.",
            "similarity_score": 1.0,
            "reporter_label": "Citizen Forward — Colony Group [DEMO]",
            "source_type": "citizen",
            "raw_text": "URGENT: 18 people trapped in Nadeem Colony main lane Tolichowki. Water is 1.2m waist deep and road is completely blocked and impassable.",
            "area_name": "Tolichowki",
            "location_text": "Nadeem Colony main lane, Tolichowki",
            "location_status": "verified",
            "lat": 17.4008,
            "lng": 78.4146,
            "people": 18,
            "depth": 1.2,
            "severity": "high",
            "vulnerable": False,
            "medical": False,
        },
        {
            "id": "RPT-HYD-004",
            "incident_id": "INC-HYD-002",
            "is_canonical": 0,
            "link_type": "contradictory",
            "link_reason": "Same area 'Tolichowki' with conflicting severity, water depth, headcount, and road access status.",
            "similarity_score": 0.45,
            "reporter_label": "Field Scout Unit 2 [DEMO]",
            "source_type": "field_team",
            "raw_text": "Checked Nadeem Colony main lane Tolichowki 10 mins ago. Water has receded to 0.15m ankle deep. Road clear and passable, only 2 shopkeepers sweeping out water.",
            "area_name": "Tolichowki",
            "location_text": "Nadeem Colony main lane, Tolichowki",
            "location_status": "verified",
            "lat": 17.4009,
            "lng": 78.4147,
            "people": 2,
            "depth": 0.15,
            "severity": "low",
            "vulnerable": False,
            "medical": False,
        },
        # INC-HYD-003: Official Sensor + Helpline corroboration (highest reliability)
        {
            "id": "RPT-HYD-005",
            "incident_id": "INC-HYD-003",
            "is_canonical": 1,
            "link_type": "canonical",
            "link_reason": "Official river telemetry sensor alert.",
            "similarity_score": 1.0,
            "reporter_label": "Musi Sensor Station CH-07 [DEMO]",
            "source_type": "official_sensor",
            "raw_text": "Chaderghat causeway gauge reached 2.2m above warning baseline. Road submerged and blocked. Rapid rising trend detected.",
            "area_name": "Chaderghat",
            "location_text": "Chaderghat causeway riverbank",
            "location_status": "verified",
            "lat": 17.3748,
            "lng": 78.4945,
            "people": None,
            "depth": 2.2,
            "severity": "critical",
            "vulnerable": False,
            "medical": False,
        },
        {
            "id": "RPT-HYD-006",
            "incident_id": "INC-HYD-003",
            "is_canonical": 0,
            "link_type": "corroborating",
            "link_reason": "Independent helpline call corroborating Chaderghat flooding with evacuation details.",
            "similarity_score": 0.34,
            "reporter_label": "Helpline Call #112-B [DEMO]",
            "source_type": "emergency_helpline",
            "raw_text": "9 people including 2 children and an elderly man needing oxygen cylinder are stranded on the rooftop of a riverbank apartment in Chaderghat. Water is 2.1m below.",
            "area_name": "Chaderghat",
            "location_text": "Chaderghat riverbank apartments",
            "location_status": "verified",
            "lat": 17.3750,
            "lng": 78.4942,
            "people": 9,
            "depth": 2.1,
            "severity": "critical",
            "vulnerable": True,
            "medical": True,
        },
        # INC-HYD-004: Approximate location, medium priority
        {
            "id": "RPT-HYD-007",
            "incident_id": "INC-HYD-004",
            "is_canonical": 1,
            "link_type": "canonical",
            "link_reason": "Single social media post with approximate underpass coordinates.",
            "similarity_score": 1.0,
            "reporter_label": "Social Post @hyd_traffic_watch [DEMO]",
            "source_type": "social_media",
            "raw_text": "Kukatpally underpass flooded about 0.6m knee deep. 3 commuters waiting near stalled car on divider.",
            "area_name": "Kukatpally",
            "location_text": "Near Kukatpally Y-junction underpass (approx.)",
            "location_status": "approximate",
            "lat": 17.4849,
            "lng": 78.4138,
            "people": 3,
            "depth": 0.6,
            "severity": "medium",
            "vulnerable": False,
            "medical": False,
        },
        # INC-HYD-005: LOCATION UNKNOWN (excluded from map & dispatch!)
        {
            "id": "RPT-HYD-008",
            "incident_id": "INC-HYD-005",
            "is_canonical": 1,
            "link_type": "canonical",
            "link_reason": "Primary report — held back because coordinates are unknown.",
            "similarity_score": 1.0,
            "reporter_label": "Citizen Call — Meena S. [DEMO]",
            "source_type": "citizen",
            "raw_text": "Please send boat! 7 people including 2 kids stuck on ground floor near old water tank behind LB Nagar colony. Water waist deep 1.1m and rising. Caller disconnected before sharing pin.",
            "area_name": "LB Nagar",
            "location_text": "Near old water tank behind colony (exact street/GPS unknown)",
            "location_status": "unknown",
            "lat": None,
            "lng": None,
            "people": 7,
            "depth": 1.1,
            "severity": "high",
            "vulnerable": True,
            "medical": False,
        },
        # INC-HYD-006: Alwal Lake Overflow
        {
            "id": "RPT-HYD-009",
            "incident_id": "INC-HYD-006",
            "is_canonical": 1,
            "link_type": "canonical",
            "link_reason": "Field team alert for Alwal lakeside street.",
            "similarity_score": 1.0,
            "reporter_label": "Field Team Alpha-3 [DEMO]",
            "source_type": "field_team",
            "raw_text": "Old Alwal lakeside road Block B flooded 1.1m after overflow. 6 residents including 2 children awaiting safe boat transfer. Road blocked.",
            "area_name": "Alwal",
            "location_text": "Old Alwal lakeside road, Block B",
            "location_status": "verified",
            "lat": 17.5030,
            "lng": 78.5082,
            "people": 6,
            "depth": 1.1,
            "severity": "high",
            "vulnerable": True,
            "medical": False,
        },
        # INC-HYD-007: Low severity shallow road waterlogging
        {
            "id": "RPT-HYD-010",
            "incident_id": "INC-HYD-007",
            "is_canonical": 1,
            "link_type": "canonical",
            "link_reason": "Routine field monitoring report.",
            "similarity_score": 1.0,
            "reporter_label": "Traffic Patrol Post #19 [DEMO]",
            "source_type": "field_team",
            "raw_text": "Begumpet flyover west service road has shallow 0.25m waterlogging. Traffic moving slowly, no trapped residents or injuries. Diversion cones placed.",
            "area_name": "Begumpet",
            "location_text": "Begumpet flyover west service road",
            "location_status": "verified",
            "lat": 17.4426,
            "lng": 78.4614,
            "people": 0,
            "depth": 0.25,
            "severity": "low",
            "vulnerable": False,
            "medical": False,
        },
        # INC-HYD-008: Vague unverified forward, LOCATION UNKNOWN
        {
            "id": "RPT-HYD-011",
            "incident_id": "INC-HYD-008",
            "is_canonical": 1,
            "link_type": "canonical",
            "link_reason": "Unverified forwarded message with no GPS coordinates or depth details.",
            "similarity_score": 1.0,
            "reporter_label": "Anonymous Social Forward [DEMO]",
            "source_type": "social_media",
            "raw_text": "Heard Malakpet market side completely submerged since morning! Someone send rescue boats immediately.",
            "area_name": "Malakpet",
            "location_text": "Old Malakpet market (unverified, no landmark/GPS)",
            "location_status": "unknown",
            "lat": None,
            "lng": None,
            "people": None,
            "depth": None,
            "severity": "unknown",
            "vulnerable": False,
            "medical": False,
        },
    ]

    for r in demo_reports:
        has_coords = r["lat"] is not None and r["lng"] is not None
        analysis = fallback_extract_report(
            raw_text=r["raw_text"],
            area_name=r["area_name"],
            location_text=r["location_text"],
            has_coords=has_coords,
            reported_people_affected=r["people"],
            reported_water_depth_m=r["depth"],
            reported_severity=r["severity"],
            has_vulnerable_groups=r["vulnerable"],
            has_medical_emergency=r["medical"],
            reason_note="Pre-seeded fictional Hyderabad demo report analyzed deterministically (no live API call during seed).",
        )
        conn.execute(
            """
            INSERT INTO reports (
                id, incident_id, is_canonical, link_type, link_reason, similarity_score,
                reporter_label, source_type, raw_text, area_name, location_text,
                location_status, latitude, longitude, reported_people_affected,
                reported_water_depth_m, reported_severity, has_vulnerable_groups,
                has_medical_emergency, extracted_json, missing_details_json,
                analysis_explanation, analysis_source, analysis_note, is_demo_data, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                r["id"],
                r["incident_id"],
                r["is_canonical"],
                r["link_type"],
                r["link_reason"],
                r["similarity_score"],
                r["reporter_label"],
                r["source_type"],
                r["raw_text"],
                r["area_name"],
                r["location_text"],
                r["location_status"],
                r["lat"],
                r["lng"],
                r["people"],
                r["depth"],
                r["severity"],
                1 if r["vulnerable"] else 0,
                1 if r["medical"] else 0,
                json.dumps(analysis["extracted"]),
                json.dumps(analysis["missing_details"]),
                analysis["analysis_explanation"],
                analysis["analysis_source"],
                analysis["analysis_note"],
                now,
            ),
        )

    # Recompute every canonical incident through the real deterministic engine
    for inc_id, *_ in incidents:
        recompute_incident(conn, inc_id)

    # 4. Fictional Safe Shelters in Hyderabad (≥ 2.5–5.5 km from flooded demo incidents; restored on Reset Demo)
    shelters = [
        ("SHL-HYD-01", "Hyderabad Relief Camp A [DEMO]", "Abids / Public Gardens", "Near Public Gardens Gate 2 (fictional)", 17.3925, 78.4685, 100, 32, "open", "Medical desk & dry rations (fictional)"),
        ("SHL-HYD-02", "Kothapet Safe Centre [DEMO]", "Kothapet High Ground", "Community Hall, East Block (fictional)", 17.3675, 78.5450, 80, 45, "open", "Elevated school building (fictional)"),
        ("SHL-HYD-03", "Santoshnagar Emergency Shelter [DEMO]", "Santoshnagar / Champapet", "Sector 1 High Ground Hall (fictional)", 17.3420, 78.5080, 60, 18, "open", "Drinking water & blankets (fictional)"),
        ("SHL-HYD-04", "Habsiguda Relief Centre [DEMO]", "Habsiguda / Uppal", "Civic Grounds Shelter Wing (fictional)", 17.4060, 78.5420, 50, 10, "open", "First aid & family space (fictional)"),
    ]
    conn.executemany(
        """
        INSERT INTO shelters (
            id, name, area_name, location_text, latitude, longitude,
            total_capacity, current_occupancy, status, notes, is_demo_data, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
        """,
        [(*s, now) for s in shelters],
    )

    # 5. Fictional Water-Level Sensors in Hyderabad (SIMULATED)
    sensors = [
        ("SNS-HYD-01", "Chaderghat Musi Gauge", "Chaderghat", 17.3748, 78.4945, 165.0, 120.0, "online", "CRITICAL", 1),
        ("SNS-HYD-02", "Moosarambagh Bridge Sensor", "Moosarambagh", 17.3713, 78.5150, 138.0, 120.0, "online", "CRITICAL", 1),
        ("SNS-HYD-03", "Amberpet Causeway Sensor", "Amberpet", 17.3924, 78.5162, 86.0, 110.0, "online", "HIGH", 1),
        ("SNS-HYD-04", "Alwal Lake Overflow Gauge", "Alwal", 17.5030, 78.5082, 42.0, 100.0, "offline", "MODERATE", 1),
    ]
    conn.executemany(
        """
        INSERT INTO water_sensors (
            id, name, area_name, latitude, longitude, water_depth_cm,
            critical_threshold_cm, status, severity, is_simulated, last_updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [(*s, now) for s in sensors],
    )

    log_audit(
        conn,
        event_type="demo_seeded",
        actor="System",
        entity_type="system",
        entity_id="HYD-SIM",
        summary="Seeded 8 fictional Hyderabad demo incidents (11 linked reports, 2 unknown-location, 1 contradictory, 1 duplicate) and limited fleet (4 boats, 5 teams).",
        details={"is_demo_data": True, "incidents": 8, "reports": 11, "boats": 4, "teams": 5},
    )
    return True
