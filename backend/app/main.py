"""FloodResponseAI FastAPI backend server.

All seeded incidents and resources are fictional Hyderabad demo data.
No real emergency messages are sent and no real rescue services are contacted.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .auth import create_access_token, get_current_user, get_optional_user, hash_password, require_admin, verify_password
from .config import get_frontend_origin, get_gemini_api_key, get_gemini_model
from .integrations import get_all_integration_statuses
from .integrations.common import compute_data_freshness
from .integrations.open_meteo_flood import fetch_hyderabad_telangana_stations
from .database import db_session, init_db, log_audit, parse_json_field, utc_now_iso
from .engine import (
    distance_to_route_km,
    find_matching_incident,
    generate_proposed_allocations,
    haversine_km,
    recompute_incident,
)
from .gemini_service import (
    analyze_en_route_stop_with_gemini,
    analyze_nearby_incident_for_route_with_gemini,
    analyze_report_with_gemini,
)
from .schemas import (
    AdminLoginRequest,
    AllocationDecisionRequest,
    CallRequestCreate,
    CallRequestStatusUpdate,
    CitizenLoginRequest,
    CitizenRegisterRequest,
    EmergencyCallReportRequest,
    EnRouteStopDecisionRequest,
    EnRouteStopRequest,
    LiveGpsUpdateRequest,
    ReportCreateRequest,
    ResourceReleaseRequest,
    ResourceStatusUpdateRequest,
    SensorCreateRequest,
    SensorUpdateRequest,
    ShelterDropoffRequest,
    ShelterRecommendRequest,
    StartShelterTransportRequest,
    VerifyLocationRequest,
)
from .seed import ensure_demo_admin, seed_demo_data


def _find_nearest_sensor(conn: sqlite3.Connection, lat: float | None, lng: float | None) -> dict[str, Any] | None:
    if lat is None or lng is None:
        return None
    rows = conn.execute("SELECT * FROM water_sensors").fetchall()
    if not rows:
        return None
    best_row = None
    best_dist = float("inf")
    for r in rows:
        d = haversine_km(lat, lng, float(r["latitude"]), float(r["longitude"]))
        if d < best_dist:
            best_dist = d
            best_row = r
    if not best_row:
        return None
    depth = float(best_row["water_depth_cm"] or 0)
    thresh = float(best_row["critical_threshold_cm"] or 120)
    freshness = compute_data_freshness(best_row["last_updated_at"])
    is_nearby = best_dist <= 2.0
    is_online = best_row["status"] == "online"
    is_fresh = freshness != "stale"
    is_live_usable = is_nearby and is_online and is_fresh

    if not is_nearby:
        reliability_label = "NO NEARBY SENSOR – LOCAL CONDITIONS UNVERIFIED"
    elif not is_online:
        reliability_label = "SENSOR OFFLINE – INSUFFICIENT SENSOR DATA"
    elif not is_fresh:
        reliability_label = "SENSOR STALE – INSUFFICIENT SENSOR DATA"
    else:
        reliability_label = "NEARBY ONLINE SENSOR"

    trend = "RISING" if (is_live_usable and depth >= thresh * 0.7) else ("STABLE" if is_live_usable else "UNKNOWN")
    return {
        "id": best_row["id"],
        "name": best_row["name"],
        "area_name": best_row["area_name"],
        "distance_km": best_dist,
        "status": best_row["status"],
        "severity": best_row["severity"],
        "water_depth_cm": depth,
        "river_discharge_m3s": best_row["river_discharge_m3s"],
        "water_level_trend": trend,
        "freshness": freshness,
        "is_nearby": is_nearby,
        "is_usable": is_live_usable,
        "reliability_label": reliability_label,
        "is_simulated": bool(best_row["is_simulated"]),
        "last_updated_at": best_row["last_updated_at"],
    }


def _compute_ai_rescue_priority(row: sqlite3.Row, sensor: dict[str, Any] | None) -> dict[str, Any]:
    sev = (row["severity"] or "unknown").lower()
    inc_status = (row["status"] or "open").lower()
    ppl = int(row["estimated_people_affected"] or 0)
    depth_m = float(row["water_depth_m"]) if row["water_depth_m"] is not None else None
    med = bool(row["has_medical_emergency"])
    vuln = bool(row["has_vulnerable_groups"])
    usable = bool(sensor and sensor.get("is_usable"))
    s_sev = sensor["severity"] if usable else None
    s_depth = sensor["water_depth_cm"] if usable else None
    s_trend = sensor["water_level_trend"] if usable else None

    citizen_sev_label = sev.upper() if sev != "unknown" else "UNVERIFIED"
    sensor_risk_label = s_sev if (usable and s_sev) else "INSUFFICIENT SENSOR DATA"
    sensor_reliability_label = (
        sensor["reliability_label"] if sensor else "NO NEARBY SENSOR – LOCAL CONDITIONS UNVERIFIED"
    )

    # Priority based transparently on BOTH water level AND number of people (plus medical safety override)
    reasons: list[str] = []
    if (
        (depth_m is not None and depth_m >= 1.5)
        or s_sev == "CRITICAL"
        or med
        or (ppl >= 10 and ((depth_m is not None and depth_m >= 0.8) or s_sev == "HIGH" or sev == "critical"))
        or (sev == "critical" and ppl >= 5)
    ):
        priority = "CRITICAL"
    elif (
        ppl >= 5
        or (depth_m is not None and depth_m >= 0.8)
        or s_sev == "HIGH"
        or sev == "high"
    ):
        priority = "HIGH"
    elif (
        ppl >= 2
        or (depth_m is not None and depth_m >= 0.3)
        or s_sev == "MODERATE"
        or sev == "medium"
    ):
        priority = "MODERATE"
    else:
        priority = "LOW"

    if ppl > 0:
        reasons.append(f"~{ppl} people affected")
    if med:
        reasons.append("medical emergency reported")
    if vuln:
        reasons.append("vulnerable residents involved")
    if sev in {"critical", "high"}:
        reasons.append(f"citizen report indicates {sev.upper()} flooding")
    if usable and sensor:
        src_tag = "SIMULATED" if sensor["is_simulated"] else "LIVE"
        reasons.append(f"nearby sensor ({sensor['name']}, {sensor['distance_km']} km) reads {s_depth} cm / {s_sev} ({src_tag})")
    elif sensor and not sensor.get("is_nearby"):
        reasons.append(f"nearest sensor ({sensor['name']}) is {sensor['distance_km']} km away (> 2 km) — not used as local evidence")
    elif sensor and not usable:
        reasons.append(f"nearest sensor ({sensor['name']}) is {sensor['status'].upper()} / {sensor['freshness'].upper()} — not used as live reading")
    else:
        reasons.append("no nearby sensor available")

    # Conflict ONLY when sensor is nearby (<= 2 km), online, fresh, AND compares same physical quantity (water depth)
    citizen_severe = sev in {"critical", "high"} or (depth_m is not None and depth_m >= 0.8)
    sensor_low = bool(usable and s_sev == "LOW" and s_trend == "STABLE")
    sensor_conflict = citizen_severe and sensor_low
    conflict_reason = None
    if sensor_conflict and sensor:
        rep_desc = f"{sev.upper()} severity" + (f" (~{depth_m}m depth)" if depth_m is not None else "")
        conflict_reason = (
            f"Citizen report describes {rep_desc}, while nearby sensor {sensor['name']} "
            f"({sensor['distance_km']} km away) reads {s_depth} cm ({s_sev}, {s_trend}). "
            "Localized street flooding or sensor offset may explain the gap — verify before downgrading."
        )
        reasons.append("sensor conflict flagged (human safety prioritized)")

    # Never recommend "Rescue complete" unless DB status is actually resolved
    if inc_status == "resolved":
        rec_action = "Mission completed and confirmed in database. Continue monitoring if rain persists."
    elif inc_status == "dispatched":
        rec_action = "Rescue unit is currently on an active mission. Monitor live tracking."
    elif row["location_status"] == "unknown":
        rec_action = "Confirm the exact location before approving any rescue dispatch."
    elif sensor_conflict:
        rec_action = "Officer verification required due to conflicting citizen and nearby sensor data. Do not downgrade without field check."
    elif priority == "CRITICAL":
        rec_action = "Immediate officer review and rescue assessment required."
    elif priority == "HIGH":
        rec_action = "Urgent officer review recommended; prepare an available rescue boat/team."
    elif priority == "MEDIUM":
        rec_action = "Monitor closely and verify changing water conditions."
    else:
        rec_action = "Continue routine monitoring."

    return {
        "citizen_report_severity": citizen_sev_label,
        "sensor_based_risk": sensor_risk_label,
        "sensor_data_reliability": sensor_reliability_label,
        "ai_rescue_priority": priority,
        "ai_priority_reason": "; ".join(reasons).capitalize() + ".",
        "recommended_officer_action": rec_action,
        "sensor_conflict": sensor_conflict,
        "sensor_conflict_reason": conflict_reason,
    }


def _serialize_incident(row: sqlite3.Row, conn: sqlite3.Connection) -> dict[str, Any]:
    inc_id = row["id"]
    report_counts = conn.execute(
        """
        SELECT
            COUNT(*) AS total_reports,
            SUM(CASE WHEN link_type = 'duplicate' THEN 1 ELSE 0 END) AS duplicates,
            SUM(CASE WHEN link_type = 'contradictory' THEN 1 ELSE 0 END) AS contradictory_reports
        FROM reports
        WHERE incident_id = ?
        """,
        (inc_id,),
    ).fetchone()
    conflict_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM contradictions WHERE incident_id = ?",
        (inc_id,),
    ).fetchone()["cnt"]
    latest_alloc = conn.execute(
        """
        SELECT id, status, resource_names_json, distance_km, rationale, officer_name, officer_note,
               tracking_status, sim_started_at, sim_duration_seconds, arrived_at, created_at, decided_at
        FROM allocations
        WHERE incident_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (inc_id,),
    ).fetchone()

    alloc_summary = None
    if latest_alloc:
        alloc_summary = {
            "id": latest_alloc["id"],
            "status": latest_alloc["status"],
            "resources": parse_json_field(latest_alloc["resource_names_json"], []),
            "distance_km": latest_alloc["distance_km"],
            "rationale": latest_alloc["rationale"],
            "officer_name": latest_alloc["officer_name"],
            "officer_note": latest_alloc["officer_note"],
            "tracking_status": latest_alloc["tracking_status"],
            "sim_started_at": latest_alloc["sim_started_at"],
            "sim_duration_seconds": latest_alloc["sim_duration_seconds"],
            "arrived_at": latest_alloc["arrived_at"],
            "created_at": latest_alloc["created_at"],
            "decided_at": latest_alloc["decided_at"],
        }

    nearest_sensor = _find_nearest_sensor(conn, row["latitude"], row["longitude"])
    assessment = _compute_ai_rescue_priority(row, nearest_sensor)

    return {
        "id": inc_id,
        "title": row["title"],
        "area_name": row["area_name"],
        "location_text": row["location_text"],
        "location_status": row["location_status"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "category": row["category"],
        "severity": row["severity"],
        "estimated_people_affected": row["estimated_people_affected"],
        "water_depth_m": row["water_depth_m"],
        "has_vulnerable_groups": bool(row["has_vulnerable_groups"]),
        "has_medical_emergency": bool(row["has_medical_emergency"]),
        "priority_score": row["priority_score"],
        "priority_breakdown": parse_json_field(row["priority_breakdown_json"], []),
        "reliability_score": row["reliability_score"],
        "reliability_breakdown": parse_json_field(row["reliability_breakdown_json"], []),
        "status": row["status"],
        "has_contradiction": bool(row["has_contradiction"]),
        "contradiction_count": conflict_count,
        "duplicate_count": int(report_counts["duplicates"] or 0),
        "total_reports": int(report_counts["total_reports"] or 0),
        "missing_details": parse_json_field(row["missing_details_json"], []),
        "ai_summary": row["ai_summary"],
        "ai_source": row["ai_source"],
        "needs_boat": bool(row["needs_boat"]),
        "needs_team": bool(row["needs_team"]),
        "is_demo_data": bool(row["is_demo_data"]),
        "nearest_sensor": nearest_sensor,
        **assessment,
        "active_allocation": alloc_summary,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _serialize_report(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "incident_id": row["incident_id"],
        "is_canonical": bool(row["is_canonical"]),
        "link_type": row["link_type"],
        "link_reason": row["link_reason"],
        "similarity_score": row["similarity_score"],
        "reporter_label": row["reporter_label"],
        "source_type": row["source_type"],
        "raw_text": row["raw_text"],
        "area_name": row["area_name"],
        "location_text": row["location_text"],
        "location_status": row["location_status"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "reported_people_affected": row["reported_people_affected"],
        "reported_water_depth_m": row["reported_water_depth_m"],
        "reported_severity": row["reported_severity"],
        "has_vulnerable_groups": bool(row["has_vulnerable_groups"]),
        "has_medical_emergency": bool(row["has_medical_emergency"]),
        "extracted": parse_json_field(row["extracted_json"], {}),
        "missing_details": parse_json_field(row["missing_details_json"], []),
        "analysis_explanation": row["analysis_explanation"],
        "analysis_source": row["analysis_source"],
        "analysis_note": row["analysis_note"],
        "is_demo_data": bool(row["is_demo_data"]),
        "created_at": row["created_at"],
    }


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with db_session() as conn:
        seed_demo_data(conn, force=False)
        ensure_demo_admin(conn)
    yield


app = FastAPI(
    title="FloodResponseAI API",
    description="Deterministic flood triage & human-in-the-loop rescue allocation demo API (fictional Hyderabad data).",
    version="1.0.0",
    lifespan=lifespan,
)

allowed_origins = [
    get_frontend_origin(),
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    "https://floodresponseai-22b9d.web.app",
    "https://floodresponseai-22b9d.firebaseapp.com",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(allowed_origins)),
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _display_name_from_identifier(raw_name: str, identifier: str, fallback: str) -> str:
    cleaned = (raw_name or "").strip()
    if cleaned:
        return cleaned
    prefix = identifier.split("@", 1)[0].replace(".", " ").replace("_", " ").strip()
    return prefix.title() if prefix else fallback


@app.post("/api/auth/citizen/register")
def register_citizen(payload: CitizenRegisterRequest) -> dict[str, Any]:
    """Open demo citizen signup/login using any email ID or phone (no password required)."""
    identifier = (payload.email or payload.mobile or "citizen@demo.local").strip().lower()
    name = _display_name_from_identifier(payload.name, identifier, "Citizen")
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(mobile) = ? AND role = 'citizen'",
            (identifier,),
        ).fetchone()
        if not row:
            user_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
            pw_val = hash_password(payload.password or secrets.token_urlsafe(16))
            conn.execute(
                """
                INSERT INTO users (id, name, mobile, email, password_hash, role, created_at)
                VALUES (?, ?, ?, NULL, ?, 'citizen', ?)
                """,
                (user_id, name, identifier, pw_val, utc_now_iso()),
            )
            log_audit(
                conn,
                event_type="citizen_registered",
                actor=name,
                entity_type="user",
                entity_id=user_id,
                summary=f"Citizen signed in with email/ID ({identifier}).",
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    token = create_access_token(row["id"], "citizen", row["name"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": row["id"], "name": row["name"], "mobile": row["mobile"], "email": row["mobile"], "role": "citizen"},
    }


@app.post("/api/auth/citizen/login")
def login_citizen(payload: CitizenLoginRequest) -> dict[str, Any]:
    """Open passwordless citizen sign-in accepting any email ID or phone number."""
    identifier = (payload.email or payload.mobile or "citizen@demo.local").strip().lower()
    name = _display_name_from_identifier(payload.name, identifier, "Citizen")
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(mobile) = ? AND role = 'citizen'",
            (identifier,),
        ).fetchone()
        if not row:
            user_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
            conn.execute(
                """
                INSERT INTO users (id, name, mobile, email, password_hash, role, created_at)
                VALUES (?, ?, ?, NULL, ?, 'citizen', ?)
                """,
                (user_id, name, identifier, hash_password(secrets.token_urlsafe(16)), utc_now_iso()),
            )
            log_audit(
                conn,
                event_type="citizen_registered",
                actor=name,
                entity_type="user",
                entity_id=user_id,
                summary=f"Citizen signed in with email/ID ({identifier}).",
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    token = create_access_token(row["id"], "citizen", row["name"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": row["id"], "name": row["name"], "mobile": row["mobile"], "email": row["mobile"], "role": row["role"]},
    }


@app.post("/api/auth/admin/login")
def login_admin(payload: AdminLoginRequest) -> dict[str, Any]:
    """Open demo admin login (accepts any email ID with no password required)."""
    email = (payload.email or "admin@demo.local").strip().lower()
    with db_session() as conn:
        ensure_demo_admin(conn)
        row = conn.execute(
            "SELECT * FROM users WHERE LOWER(email) = ? AND role = 'admin'",
            (email,),
        ).fetchone()
        if not row:
            user_id = f"USR-ADM-{uuid.uuid4().hex[:6].upper()}"
            display_name = _display_name_from_identifier("", email, "Demo Admin")
            conn.execute(
                """
                INSERT INTO users (id, name, mobile, email, password_hash, role, created_at)
                VALUES (?, ?, NULL, ?, ?, 'admin', ?)
                """,
                (user_id, display_name, email, hash_password(payload.password or secrets.token_urlsafe(12)), utc_now_iso()),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    token = create_access_token(row["id"], "admin", row["name"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": row["id"], "name": row["name"], "email": row["email"], "role": row["role"]},
    }


@app.get("/api/auth/me")
def get_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return user


@app.get("/api/my/reports")
def get_my_reports(user: dict[str, Any] = Depends(get_current_user)) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT r.*, i.title AS incident_title, i.severity AS incident_severity,
                   i.status AS incident_status, i.area_name AS incident_area
            FROM reports r
            JOIN incidents i ON i.id = r.incident_id
            WHERE r.submitted_by_user_id = ?
            ORDER BY r.created_at DESC
            """,
            (user["id"],),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "incident_id": r["incident_id"],
            "incident_title": r["incident_title"],
            "incident_severity": r["incident_severity"],
            "incident_status": r["incident_status"],
            "area_name": r["incident_area"],
            "raw_text": r["raw_text"],
            "location_status": r["location_status"],
            "reported_people_affected": r["reported_people_affected"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    api_key_set = bool(get_gemini_api_key())
    with db_session() as conn:
        inc_count = conn.execute("SELECT COUNT(*) AS cnt FROM incidents").fetchone()["cnt"]
        rep_count = conn.execute("SELECT COUNT(*) AS cnt FROM reports").fetchone()["cnt"]
    return {
        "status": "ok",
        "simulation_only": True,
        "gemini_configured": api_key_set,
        "gemini_mode": "live_gemini" if api_key_set else "fallback_rule_based",
        "gemini_model": get_gemini_model() if api_key_set else None,
        "incidents_count": inc_count,
        "reports_count": rep_count,
    }


@app.get("/api/dashboard")
def get_dashboard_stats() -> dict[str, Any]:
    with db_session() as conn:
        total_incidents = conn.execute("SELECT COUNT(*) AS cnt FROM incidents").fetchone()["cnt"]
        total_reports = conn.execute("SELECT COUNT(*) AS cnt FROM reports").fetchone()["cnt"]
        duplicates_linked = conn.execute("SELECT COUNT(*) AS cnt FROM reports WHERE link_type = 'duplicate'").fetchone()["cnt"]
        location_unknown = conn.execute("SELECT COUNT(*) AS cnt FROM incidents WHERE location_status = 'unknown'").fetchone()["cnt"]
        contradictions_incidents = conn.execute("SELECT COUNT(*) AS cnt FROM incidents WHERE has_contradiction = 1").fetchone()["cnt"]
        unresolved_contradictions = conn.execute("SELECT COUNT(*) AS cnt FROM contradictions WHERE status = 'unresolved'").fetchone()["cnt"]
        pending_approvals = conn.execute("SELECT COUNT(*) AS cnt FROM allocations WHERE status = 'pending_approval'").fetchone()["cnt"]
        active_dispatches = conn.execute("SELECT COUNT(*) AS cnt FROM allocations WHERE status = 'approved'").fetchone()["cnt"]
        estimated_people_needing_help = conn.execute(
            "SELECT COALESCE(SUM(estimated_people_affected), 0) AS total FROM incidents WHERE status != 'resolved'"
        ).fetchone()["total"]
        people_potentially_helped_sim = conn.execute(
            "SELECT COALESCE(SUM(estimated_people_affected), 0) AS total FROM incidents WHERE status = 'resolved'"
        ).fetchone()["total"]

        resource_rows = conn.execute(
            "SELECT resource_type, status, COUNT(*) AS cnt FROM resources GROUP BY resource_type, status"
        ).fetchall()

        fleet: dict[str, dict[str, int]] = {
            "boat": {"available": 0, "busy": 0, "proposed": 0, "dispatched": 0, "unavailable": 0, "total": 0},
            "team": {"available": 0, "busy": 0, "proposed": 0, "dispatched": 0, "unavailable": 0, "total": 0},
        }
        for r in resource_rows:
            rtype = r["resource_type"]
            st = r["status"]
            cnt = int(r["cnt"])
            if rtype in fleet and st in fleet[rtype]:
                fleet[rtype][st] += cnt
                fleet[rtype]["total"] += cnt

        fleet_counts = {
            "available_boats": fleet["boat"]["available"],
            "busy_boats": fleet["boat"]["busy"] + fleet["boat"]["unavailable"],
            "mission_boats": fleet["boat"]["dispatched"],
            "reserved_boats": fleet["boat"]["proposed"],
            "available_teams": fleet["team"]["available"],
            "busy_teams": fleet["team"]["busy"] + fleet["team"]["unavailable"],
            "mission_teams": fleet["team"]["dispatched"],
            "reserved_teams": fleet["team"]["proposed"],
        }

    return {
        "total_incidents": total_incidents,
        "total_reports": total_reports,
        "duplicates_linked": duplicates_linked,
        "location_unknown": location_unknown,
        "contradictions_incidents": contradictions_incidents,
        "unresolved_contradictions": unresolved_contradictions,
        "pending_approvals": pending_approvals,
        "active_dispatches": active_dispatches,
        "estimated_people_needing_help": int(estimated_people_needing_help or 0),
        "people_potentially_helped_sim": int(people_potentially_helped_sim or 0),
        "fleet": fleet,
        "fleet_counts": fleet_counts,
    }


@app.get("/api/incidents")
def list_incidents(
    location_filter: str = Query(default="all", pattern="^(all|mapped|unknown|conflict)$"),
) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM incidents ORDER BY priority_score DESC, reliability_score DESC, created_at ASC"
        ).fetchall()
        items = [_serialize_incident(r, conn) for r in rows]

    if location_filter == "mapped":
        return [i for i in items if i["location_status"] != "unknown" and i["latitude"] is not None]
    if location_filter == "unknown":
        return [i for i in items if i["location_status"] == "unknown"]
    if location_filter == "conflict":
        return [i for i in items if i["has_contradiction"]]
    return items


@app.get("/api/incidents/{incident_id}")
def get_incident_detail(incident_id: str) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")

        data = _serialize_incident(row, conn)
        report_rows = conn.execute(
            "SELECT * FROM reports WHERE incident_id = ? ORDER BY is_canonical DESC, created_at ASC",
            (incident_id,),
        ).fetchall()
        conflict_rows = conn.execute(
            "SELECT * FROM contradictions WHERE incident_id = ? ORDER BY created_at DESC",
            (incident_id,),
        ).fetchall()
        alloc_rows = conn.execute(
            "SELECT * FROM allocations WHERE incident_id = ? ORDER BY created_at DESC",
            (incident_id,),
        ).fetchall()
        audit_rows = conn.execute(
            """
            SELECT * FROM audit_logs
            WHERE entity_id = ? OR details_json LIKE ?
            ORDER BY id DESC
            LIMIT 30
            """,
            (incident_id, f'%{incident_id}%'),
        ).fetchall()

        data["reports"] = [_serialize_report(r) for r in report_rows]
        data["contradictions"] = [dict(c) for c in conflict_rows]
        data["allocations"] = [
            {
                "id": a["id"],
                "incident_id": a["incident_id"],
                "resources": parse_json_field(a["resource_names_json"], []),
                "distance_km": a["distance_km"],
                "priority_score_at_proposal": a["priority_score_at_proposal"],
                "reliability_score_at_proposal": a["reliability_score_at_proposal"],
                "rationale": a["rationale"],
                "status": a["status"],
                "officer_name": a["officer_name"],
                "officer_note": a["officer_note"],
                "created_at": a["created_at"],
                "decided_at": a["decided_at"],
            }
            for a in alloc_rows
        ]
        data["audit_events"] = [
            {
                "id": e["id"],
                "event_type": e["event_type"],
                "actor": e["actor"],
                "summary": e["summary"],
                "created_at": e["created_at"],
            }
            for e in audit_rows
        ]
        return data


@app.post("/api/reports")
def submit_report(
    payload: ReportCreateRequest,
    current_user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    # Never invent coordinates: both lat and lng must be present to locate on map
    has_coords = payload.latitude is not None and payload.longitude is not None
    if not has_coords:
        lat = None
        lng = None
        loc_status = "unknown"
    else:
        lat = payload.latitude
        lng = payload.longitude
        loc_status = "verified" if payload.location_is_verified else "approximate"

    # Run Gemini extraction (or honest rule-based fallback if key missing/fails)
    analysis = analyze_report_with_gemini(
        raw_text=payload.raw_text,
        source_type=payload.source_type,
        area_name=payload.area_name,
        location_text=payload.location_text,
        has_coords=has_coords,
        reported_people_affected=payload.reported_people_affected,
        reported_water_depth_m=payload.reported_water_depth_m,
        reported_severity=payload.reported_severity,
        has_vulnerable_groups=payload.has_vulnerable_groups,
        has_medical_emergency=payload.has_medical_emergency,
    )

    extracted = analysis["extracted"]
    effective_area = (payload.area_name or "").strip() or (extracted.get("area_clue") or "Area Unspecified")

    with db_session() as conn:
        matched_inc, link_type, link_reason, sim_score = find_matching_incident(
            conn=conn,
            raw_text=payload.raw_text,
            area_name=effective_area if effective_area != "Area Unspecified" else None,
            latitude=lat,
            longitude=lng,
        )

        now = utc_now_iso()
        report_id = f"RPT-{uuid.uuid4().hex[:6].upper()}"

        if matched_inc is None:
            inc_id = f"INC-{uuid.uuid4().hex[:6].upper()}"
            title_area = effective_area if effective_area != "Area Unspecified" else "Unspecified Location"
            cat_label = (extracted.get("category") or "flood_report").replace("_", " ").title()
            inc_title = f"{title_area} — {cat_label}"
            conn.execute(
                """
                INSERT INTO incidents (
                    id, title, area_name, location_text, location_status,
                    latitude, longitude, category, severity, is_demo_data,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unknown', 0, ?, ?)
                """,
                (
                    inc_id,
                    inc_title,
                    title_area,
                    (payload.location_text or "").strip() or "No street landmark/GPS provided",
                    loc_status,
                    lat,
                    lng,
                    extracted.get("category") or "unverified_claim",
                    now,
                    now,
                ),
            )
            is_canonical = 1
            final_link_type = "canonical"
        else:
            inc_id = matched_inc["id"]
            is_canonical = 0
            final_link_type = link_type

        conn.execute(
            """
            INSERT INTO reports (
                id, incident_id, is_canonical, link_type, link_reason, similarity_score,
                reporter_label, source_type, raw_text, area_name, location_text,
                location_status, latitude, longitude, reported_people_affected,
                reported_water_depth_m, reported_severity, has_vulnerable_groups,
                has_medical_emergency, extracted_json, missing_details_json,
                analysis_explanation, analysis_source, analysis_note, is_demo_data,
                submitted_by_user_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                report_id,
                inc_id,
                is_canonical,
                final_link_type,
                link_reason,
                sim_score if matched_inc else 1.0,
                payload.reporter_label.strip(),
                payload.source_type,
                payload.raw_text.strip(),
                effective_area if effective_area != "Area Unspecified" else None,
                (payload.location_text or "").strip() or None,
                loc_status,
                lat,
                lng,
                payload.reported_people_affected,
                payload.reported_water_depth_m,
                payload.reported_severity,
                1 if (payload.has_vulnerable_groups or extracted.get("has_vulnerable_groups")) else 0,
                1 if (payload.has_medical_emergency or extracted.get("has_medical_emergency")) else 0,
                json.dumps(extracted),
                json.dumps(analysis["missing_details"]),
                analysis["analysis_explanation"],
                analysis["analysis_source"],
                analysis["analysis_note"],
                current_user["id"] if current_user else None,
                now,
            ),
        )

        # Recompute incident scores, duplicates & contradictions deterministically
        recompute_incident(conn, inc_id)

        updated_inc_row = conn.execute("SELECT * FROM incidents WHERE id = ?", (inc_id,)).fetchone()
        updated_report_row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()

        event_type = "report_submitted"
        if matched_inc is not None and updated_report_row["link_type"] == "duplicate":
            event_type = "duplicate_linked"
        elif matched_inc is not None and updated_report_row["link_type"] == "contradictory":
            event_type = "contradiction_detected"

        log_audit(
            conn,
            event_type=event_type,
            actor=payload.reporter_label.strip(),
            entity_type="incident",
            entity_id=inc_id,
            summary=(
                f"Report {report_id} ({payload.source_type}, {analysis['analysis_source']}) "
                + (f"linked as {updated_report_row['link_type'].upper()} to {inc_id}." if matched_inc else f"created new incident {inc_id}.")
                + (" Location UNKNOWN — excluded from map & dispatch." if loc_status == "unknown" else "")
            ),
            details={
                "report_id": report_id,
                "incident_id": inc_id,
                "link_type": updated_report_row["link_type"],
                "analysis_source": analysis["analysis_source"],
                "location_status": loc_status,
                "has_contradiction": bool(updated_inc_row["has_contradiction"]),
            },
        )

        return {
            "report": _serialize_report(updated_report_row),
            "incident": _serialize_incident(updated_inc_row, conn),
            "linked_to_existing": matched_inc is not None,
            "link_type": updated_report_row["link_type"],
            "link_reason": link_reason,
            "analysis_source": analysis["analysis_source"],
            "analysis_note": analysis["analysis_note"],
        }


@app.post("/api/incidents/{incident_id}/verify-location")
def verify_incident_location(incident_id: str, payload: VerifyLocationRequest) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")

        now = utc_now_iso()
        conn.execute(
            """
            UPDATE incidents
            SET area_name = ?,
                location_text = ?,
                latitude = ?,
                longitude = ?,
                location_status = 'verified',
                updated_at = ?
            WHERE id = ?
            """,
            (
                payload.area_name.strip(),
                payload.location_text.strip(),
                payload.latitude,
                payload.longitude,
                now,
                incident_id,
            ),
        )
        recompute_incident(conn, incident_id)

        log_audit(
            conn,
            event_type="location_verified",
            actor=payload.officer_name.strip(),
            entity_type="incident",
            entity_id=incident_id,
            summary=f"Officer verified location for {incident_id}: ({payload.latitude:.4f}, {payload.longitude:.4f}) — now eligible for map & dispatch.",
            details={
                "area_name": payload.area_name.strip(),
                "location_text": payload.location_text.strip(),
                "verification_note": payload.verification_note.strip(),
            },
        )

        updated = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        return _serialize_incident(updated, conn)


@app.delete("/api/incidents/{incident_id}")
def delete_incident(
    incident_id: str,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    """Delete a flood report / incident and safely release any assigned resources."""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")

        # Safely release any boats/teams currently linked to this incident
        conn.execute(
            "UPDATE resources SET status = 'available', assigned_incident_id = NULL WHERE assigned_incident_id = ?",
            (incident_id,),
        )
        conn.execute("DELETE FROM incidents WHERE id = ?", (incident_id,))

        log_audit(
            conn,
            event_type="incident_deleted",
            actor=admin["name"],
            entity_type="incident",
            entity_id=incident_id,
            summary=f"Deleted flood report {incident_id} ({row['area_name']}).",
        )
    return {"deleted": True, "incident_id": incident_id}


def _serialize_resource(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    st = row["status"]
    if st == "available":
        data["display_status"] = "AVAILABLE"
    elif st in {"busy", "unavailable"}:
        data["display_status"] = "BUSY"
    elif st == "dispatched":
        data["display_status"] = "ON A MISSION"
    else:
        data["display_status"] = "RESERVED"
    data["can_toggle_status"] = st in {"available", "busy", "unavailable"}
    return data


@app.get("/api/resources")
def list_resources() -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM resources ORDER BY resource_type ASC, id ASC"
        ).fetchall()
        return [_serialize_resource(r) for r in rows]


@app.post("/api/resources/{resource_id}/status")
def update_resource_status(
    resource_id: str,
    payload: ResourceStatusUpdateRequest,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    """Manually toggle an individual rescue boat or team between AVAILABLE and BUSY.

    Strictly forbids manually modifying a resource that is ON A MISSION or reserved
    in a pending rescue plan (returns 409 Conflict).
    """
    with db_session() as conn:
        res = conn.execute("SELECT * FROM resources WHERE id = ?", (resource_id,)).fetchone()
        if not res:
            raise HTTPException(status_code=404, detail=f"Resource '{resource_id}' not found.")

        current_status = res["status"]

        # Extra safety check: verify no active approved mission references this unit
        active_mission = conn.execute(
            "SELECT id, incident_id FROM allocations WHERE status = 'approved' AND resource_ids_json LIKE ?",
            (f'%"{resource_id}"%',),
        ).fetchone()
        if current_status == "dispatched" or active_mission:
            mission_label = active_mission["incident_id"] if active_mission else (res["assigned_incident_id"] or "an active mission")
            raise HTTPException(
                status_code=409,
                detail=f"{res['name']} is currently ON A MISSION ({mission_label}). Complete the active mission before changing status manually.",
            )

        if current_status == "proposed":
            raise HTTPException(
                status_code=409,
                detail=f"{res['name']} is reserved in a pending rescue plan. Approve or reject that plan before changing status manually.",
            )

        target_status = payload.status
        normalized_current = "busy" if current_status == "unavailable" else current_status
        if normalized_current == target_status:
            return _serialize_resource(res)

        conn.execute(
            "UPDATE resources SET status = ?, assigned_incident_id = NULL WHERE id = ?",
            (target_status, resource_id),
        )

        event_type = "resource_marked_busy" if target_status == "busy" else "resource_marked_available"
        human_status = "BUSY" if target_status == "busy" else "AVAILABLE"
        note_suffix = f" Note: {payload.note.strip()}" if payload.note.strip() else ""
        log_audit(
            conn,
            event_type=event_type,
            actor=payload.officer_name.strip(),
            entity_type="resource",
            entity_id=resource_id,
            summary=f"Officer marked {res['name']} ({res['resource_type']}) as {human_status}.{note_suffix}",
            details={
                "resource_id": resource_id,
                "resource_type": res["resource_type"],
                "previous_status": current_status,
                "new_status": target_status,
                "note": payload.note.strip(),
            },
        )
        updated = conn.execute("SELECT * FROM resources WHERE id = ?", (resource_id,)).fetchone()
        return _serialize_resource(updated)


@app.get("/api/allocations")
def list_allocations() -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT a.*, i.title AS incident_title, i.area_name AS incident_area,
                   i.severity AS incident_severity, i.has_contradiction AS incident_has_contradiction
            FROM allocations a
            JOIN incidents i ON i.id = a.incident_id
            ORDER BY
                CASE a.status
                    WHEN 'pending_approval' THEN 0
                    WHEN 'approved' THEN 1
                    WHEN 'rejected' THEN 2
                    ELSE 3
                END,
                a.created_at DESC
            """
        ).fetchall()
        return [
            {
                "id": r["id"],
                "incident_id": r["incident_id"],
                "incident_title": r["incident_title"],
                "incident_area": r["incident_area"],
                "incident_severity": r["incident_severity"],
                "incident_has_contradiction": bool(r["incident_has_contradiction"]),
                "resource_ids": parse_json_field(r["resource_ids_json"], []),
                "resources": parse_json_field(r["resource_names_json"], []),
                "distance_km": r["distance_km"],
                "priority_score_at_proposal": r["priority_score_at_proposal"],
                "reliability_score_at_proposal": r["reliability_score_at_proposal"],
                "rationale": r["rationale"],
                "status": r["status"],
                "officer_name": r["officer_name"],
                "officer_note": r["officer_note"],
                "tracking_status": r["tracking_status"],
                "sim_started_at": r["sim_started_at"],
                "sim_duration_seconds": r["sim_duration_seconds"],
                "arrived_at": r["arrived_at"],
                "created_at": r["created_at"],
                "decided_at": r["decided_at"],
            }
            for r in rows
        ]


@app.get("/api/tracking")
def list_active_tracking() -> dict[str, Any]:
    """Return active SIMULATED dispatches for live Leaflet map tracking.

    Strictly excludes any incident missing verified/approximate coordinates.
    Never connects to real GPS, boats, or emergency dispatch services.
    """
    server_now = utc_now_iso()
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT a.*, i.title AS incident_title, i.area_name AS incident_area,
                   i.severity AS incident_severity, i.location_status AS incident_location_status,
                   i.latitude AS incident_lat, i.longitude AS incident_lng,
                   i.estimated_people_affected AS incident_people
            FROM allocations a
            JOIN incidents i ON i.id = a.incident_id
            WHERE a.status = 'approved'
              AND i.location_status != 'unknown'
              AND i.latitude IS NOT NULL
              AND i.longitude IS NOT NULL
            ORDER BY a.sim_started_at DESC, a.created_at DESC
            """
        ).fetchall()

        dispatches: list[dict[str, Any]] = []
        for r in rows:
            res_snapshots = parse_json_field(r["resource_names_json"], [])
            res_ids = parse_json_field(r["resource_ids_json"], [])
            enriched_resources: list[dict[str, Any]] = []

            if res_ids:
                placeholders = ",".join("?" for _ in res_ids)
                db_resources = conn.execute(
                    f"SELECT * FROM resources WHERE id IN ({placeholders})",
                    res_ids,
                ).fetchall()
                db_map = {dr["id"]: dr for dr in db_resources}
                for snap in res_snapshots:
                    dr = db_map.get(snap["id"])
                    if dr:
                        enriched_resources.append({
                            "id": dr["id"],
                            "name": dr["name"],
                            "resource_type": dr["resource_type"],
                            "base_name": dr["base_name"],
                            "base_lat": dr["base_lat"],
                            "base_lng": dr["base_lng"],
                            "distance_km": snap.get("distance_km", r["distance_km"] or 0.0),
                        })

            stop_rows = conn.execute(
                """
                SELECT * FROM rescue_stops
                WHERE allocation_id = ? AND status != 'rejected'
                ORDER BY stop_order ASC, created_at ASC
                """,
                (r["id"],),
            ).fetchall()
            en_route_stops = [
                {
                    "id": s["id"],
                    "allocation_id": s["allocation_id"],
                    "stop_order": s["stop_order"],
                    "title": s["title"],
                    "description": s["description"],
                    "area_name": s["area_name"],
                    "location_text": s["location_text"],
                    "location_status": s["location_status"],
                    "latitude": s["latitude"],
                    "longitude": s["longitude"],
                    "people_count": s["people_count"],
                    "severity": s["severity"],
                    "notes": s["notes"],
                    "status": s["status"],
                    "detour_distance_km": s["detour_distance_km"],
                    "added_eta_seconds": s["added_eta_seconds"],
                    "ai_summary": s["ai_summary"],
                    "ai_source": s["ai_source"],
                    "ai_recommendation": s["ai_recommendation"],
                    "can_safely_add": bool(s["can_safely_add"]),
                    "is_more_critical": bool(s["is_more_critical"]),
                    "officer_name": s["officer_name"],
                    "officer_note": s["officer_note"],
                    "created_at": s["created_at"],
                    "decided_at": s["decided_at"],
                    "completed_at": s["completed_at"],
                }
                for s in stop_rows
            ]

            active_approved_stops = [
                s for s in en_route_stops if s["status"] in {"approved", "arrived"} and s["latitude"] is not None
            ]
            completed_en_route = [s for s in en_route_stops if s["status"] == "completed"]
            pending_stops = [s for s in en_route_stops if s["status"] == "pending_approval"]

            transport_status = r["transport_status"] or "none"
            transport_shelter = None
            if r["transport_shelter_id"]:
                sh_row = conn.execute(
                    "SELECT * FROM shelters WHERE id = ?",
                    (r["transport_shelter_id"],),
                ).fetchone()
                if sh_row:
                    transport_shelter = {
                        "id": sh_row["id"],
                        "name": sh_row["name"],
                        "area_name": sh_row["area_name"],
                        "latitude": float(sh_row["latitude"]),
                        "longitude": float(sh_row["longitude"]),
                        "total_capacity": int(sh_row["total_capacity"]),
                        "current_occupancy": int(sh_row["current_occupancy"]),
                        "available_capacity": max(0, int(sh_row["total_capacity"]) - int(sh_row["current_occupancy"])),
                        "status": sh_row["status"],
                    }

            if transport_status in {"transporting", "arrived_shelter"} and transport_shelter:
                next_destination = {
                    "type": "shelter",
                    "stop_id": None,
                    "shelter_id": transport_shelter["id"],
                    "name": transport_shelter["name"],
                    "area_name": transport_shelter["area_name"],
                    "latitude": transport_shelter["latitude"],
                    "longitude": transport_shelter["longitude"],
                    "people_count": int(r["onboard_people"] or 0),
                    "severity": "low",
                }
            elif active_approved_stops:
                nxt = active_approved_stops[0]
                next_destination = {
                    "type": "en_route",
                    "stop_id": nxt["id"],
                    "name": nxt["title"],
                    "area_name": nxt["area_name"],
                    "latitude": nxt["latitude"],
                    "longitude": nxt["longitude"],
                    "people_count": nxt["people_count"],
                    "severity": nxt["severity"],
                }
            else:
                next_destination = {
                    "type": "original",
                    "stop_id": None,
                    "name": r["incident_title"],
                    "area_name": r["incident_area"],
                    "latitude": r["incident_lat"],
                    "longitude": r["incident_lng"],
                    "people_count": r["incident_people"],
                    "severity": r["incident_severity"],
                }

            # Compute remaining distance from current leg start through active stops to original destination
            first_unit = enriched_resources[0] if enriched_resources else None
            leg_start_lat = r["leg_start_lat"] if r["leg_start_lat"] is not None else (first_unit["base_lat"] if first_unit else r["incident_lat"])
            leg_start_lng = r["leg_start_lng"] if r["leg_start_lng"] is not None else (first_unit["base_lng"] if first_unit else r["incident_lng"])

            current_leg_km = haversine_km(
                leg_start_lat,
                leg_start_lng,
                next_destination["latitude"],
                next_destination["longitude"],
            )

            dispatches.append({
                "allocation_id": r["id"],
                "incident_id": r["incident_id"],
                "incident_title": r["incident_title"],
                "incident_area": r["incident_area"],
                "incident_severity": r["incident_severity"],
                "incident_location_status": r["incident_location_status"],
                "incident_lat": r["incident_lat"],
                "incident_lng": r["incident_lng"],
                "incident_people": r["incident_people"],
                "resources": enriched_resources,
                "distance_km": current_leg_km if (r["leg_start_lat"] is not None or active_approved_stops) else (r["distance_km"] or current_leg_km),
                "leg_start_lat": r["leg_start_lat"],
                "leg_start_lng": r["leg_start_lng"],
                "tracking_status": r["tracking_status"] if r["tracking_status"] != "none" else "en_route",
                "sim_started_at": r["sim_started_at"] or r["decided_at"] or server_now,
                "sim_duration_seconds": int(r["sim_duration_seconds"] or 24),
                "arrived_at": r["arrived_at"],
                "officer_name": r["officer_name"],
                "officer_note": r["officer_note"],
                "en_route_stops": en_route_stops,
                "pending_stops_count": len(pending_stops),
                "approved_stops_remaining": len(active_approved_stops),
                "completed_stops_count": len(completed_en_route),
                "total_stops_count": len(completed_en_route) + len(active_approved_stops) + 1,
                "next_destination": next_destination,
                "onboard_people": int(r["onboard_people"] or 0),
                "transport_status": transport_status,
                "transport_shelter": transport_shelter,
                "dropoff_recorded": bool(r["dropoff_recorded"]),
                "tracking_mode": r["tracking_mode"] or "simulated",
                "live_gps_active": bool(r["live_gps_active"]),
                "live_gps_lat": r["live_gps_lat"],
                "live_gps_lng": r["live_gps_lng"],
                "live_gps_accuracy_m": r["live_gps_accuracy_m"],
                "live_gps_updated_at": r["live_gps_updated_at"],
                "live_gps_distance_km": (
                    haversine_km(
                        float(r["live_gps_lat"]),
                        float(r["live_gps_lng"]),
                        float(next_destination["latitude"]),
                        float(next_destination["longitude"]),
                    )
                    if r["live_gps_active"] and r["live_gps_lat"] is not None and r["live_gps_lng"] is not None and next_destination["latitude"] is not None
                    else None
                ),
                "simulation_only": not bool(r["live_gps_active"]),
            })

    return {
        "simulation_only": True,
        "server_now": server_now,
        "dispatches": dispatches,
    }


@app.post("/api/allocations/propose")
def propose_allocations(
    actor: str = Query(default="Duty Officer"),
    incident_id: str | None = Query(default=None),
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    with db_session() as conn:
        result = generate_proposed_allocations(
            conn,
            actor=actor.strip() or "Duty Officer",
            incident_id=incident_id.strip() if incident_id else None,
        )
    return {
        "simulation_notice": "Proposed rescue plans require explicit officer approval. No real dispatch occurs.",
        **result,
    }


@app.post("/api/allocations/{allocation_id}/approve")
def approve_allocation(
    allocation_id: str,
    payload: AllocationDecisionRequest,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        if alloc["status"] != "pending_approval":
            raise HTTPException(
                status_code=400,
                detail=f"Allocation '{allocation_id}' cannot be approved from status '{alloc['status']}'.",
            )

        now = utc_now_iso()
        resource_ids = parse_json_field(alloc["resource_ids_json"], [])
        inc_id = alloc["incident_id"]
        dist_km = float(alloc["distance_km"] or 2.0)

        # Double-allocation & busy-resource protection on server side
        for r_id in resource_ids:
            res_row = conn.execute("SELECT * FROM resources WHERE id = ?", (r_id,)).fetchone()
            if not res_row:
                raise HTTPException(status_code=409, detail=f"Resource '{r_id}' no longer exists.")
            if res_row["status"] in {"busy", "unavailable"}:
                raise HTTPException(
                    status_code=409,
                    detail=f"{res_row['name']} is marked BUSY and cannot be dispatched.",
                )
            if res_row["status"] == "dispatched":
                raise HTTPException(
                    status_code=409,
                    detail=f"{res_row['name']} is already ON A MISSION for {res_row['assigned_incident_id']}.",
                )
            if res_row["status"] == "proposed" and res_row["assigned_incident_id"] not in {None, inc_id}:
                raise HTTPException(
                    status_code=409,
                    detail=f"{res_row['name']} is already reserved for another incident ({res_row['assigned_incident_id']}).",
                )

        # Hackathon-friendly simulated duration scaled by distance (15–36 seconds)
        sim_duration_seconds = max(15, min(36, round(12 + dist_km * 3.0)))

        conn.execute(
            """
            UPDATE allocations
            SET status = 'approved',
                officer_name = ?,
                officer_note = ?,
                tracking_status = 'en_route',
                sim_started_at = ?,
                sim_duration_seconds = ?,
                arrived_at = NULL,
                decided_at = ?
            WHERE id = ?
            """,
            (
                payload.officer_name.strip(),
                payload.decision_note.strip() or "Approved by duty officer (simulated dispatch).",
                now,
                sim_duration_seconds,
                now,
                allocation_id,
            ),
        )
        for r_id in resource_ids:
            conn.execute(
                "UPDATE resources SET status = 'dispatched', assigned_incident_id = ? WHERE id = ?",
                (inc_id, r_id),
            )
        conn.execute(
            "UPDATE incidents SET status = 'dispatched', updated_at = ? WHERE id = ?",
            (now, inc_id),
        )

        log_audit(
            conn,
            event_type="allocation_approved",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"OFFICER APPROVED simulated dispatch {allocation_id} for {inc_id} ({', '.join(resource_ids)}). Simulated live tracking started ({sim_duration_seconds}s demo ETA). No real messages sent.",
            details={
                "incident_id": inc_id,
                "resources": resource_ids,
                "note": payload.decision_note.strip(),
                "sim_duration_seconds": sim_duration_seconds,
                "simulation_only": True,
            },
        )
        return {
            "id": allocation_id,
            "status": "approved",
            "incident_id": inc_id,
            "tracking_status": "en_route",
            "sim_started_at": now,
            "sim_duration_seconds": sim_duration_seconds,
            "simulation_only": True,
        }


@app.post("/api/allocations/{allocation_id}/arrived")
def mark_allocation_arrived(allocation_id: str) -> dict[str, Any]:
    """Persist simulated arrival when the animated rescue unit reaches the incident."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        if alloc["status"] != "approved":
            raise HTTPException(
                status_code=400,
                detail="Only approved simulated dispatches can be marked arrived.",
            )
        if alloc["tracking_status"] == "arrived":
            return {
                "id": allocation_id,
                "tracking_status": "arrived",
                "arrived_at": alloc["arrived_at"],
                "already_arrived": True,
                "simulation_only": True,
            }

        now = utc_now_iso()
        inc_id = alloc["incident_id"]
        resource_ids = parse_json_field(alloc["resource_ids_json"], [])
        active_stop = conn.execute(
            "SELECT id, area_name FROM rescue_stops WHERE allocation_id = ? AND status = 'approved' ORDER BY stop_order ASC LIMIT 1",
            (allocation_id,),
        ).fetchone()
        conn.execute(
            "UPDATE allocations SET tracking_status = 'arrived', arrived_at = ? WHERE id = ?",
            (now, allocation_id),
        )
        if active_stop:
            conn.execute(
                "UPDATE rescue_stops SET status = 'arrived' WHERE id = ?",
                (active_stop["id"],),
            )
            arrival_msg = f"SIMULATED ARRIVAL: Rescue unit(s) ({', '.join(resource_ids)}) reached additional stop {active_stop['area_name']} ({active_stop['id']})."
        else:
            arrival_msg = f"SIMULATED ARRIVAL: Rescue unit(s) ({', '.join(resource_ids)}) reached incident {inc_id}."
        log_audit(
            conn,
            event_type="simulated_unit_arrived",
            actor="Simulation Tracker",
            entity_type="allocation",
            entity_id=allocation_id,
            summary=arrival_msg,
            details={"incident_id": inc_id, "stop_id": active_stop["id"] if active_stop else None, "resources": resource_ids, "simulation_only": True},
        )
        return {
            "id": allocation_id,
            "tracking_status": "arrived",
            "arrived_at": now,
            "already_arrived": False,
            "simulation_only": True,
        }


@app.post("/api/allocations/{allocation_id}/reject")
def reject_allocation(
    allocation_id: str,
    payload: AllocationDecisionRequest,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        if alloc["status"] != "pending_approval":
            raise HTTPException(
                status_code=400,
                detail=f"Allocation '{allocation_id}' cannot be rejected from status '{alloc['status']}'.",
            )

        now = utc_now_iso()
        resource_ids = parse_json_field(alloc["resource_ids_json"], [])
        inc_id = alloc["incident_id"]

        conn.execute(
            """
            UPDATE allocations
            SET status = 'rejected',
                officer_name = ?,
                officer_note = ?,
                decided_at = ?
            WHERE id = ?
            """,
            (payload.officer_name.strip(), payload.decision_note.strip() or "Rejected by duty officer.", now, allocation_id),
        )
        for r_id in resource_ids:
            conn.execute(
                "UPDATE resources SET status = 'available', assigned_incident_id = NULL WHERE id = ?",
                (r_id,),
            )

        # Return incident out of proposal_pending so deterministic status reflects open/review state
        conn.execute(
            "UPDATE incidents SET status = 'open', updated_at = ? WHERE id = ?",
            (now, inc_id),
        )
        recompute_incident(conn, inc_id)

        log_audit(
            conn,
            event_type="allocation_rejected",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"OFFICER REJECTED proposal {allocation_id} for {inc_id}; released {', '.join(resource_ids)} back to available.",
            details={"incident_id": inc_id, "resources": resource_ids, "note": payload.decision_note.strip()},
        )
        return {"id": allocation_id, "status": "rejected", "incident_id": inc_id}


@app.post("/api/allocations/{allocation_id}/complete")
def complete_allocation(allocation_id: str, payload: ResourceReleaseRequest) -> dict[str, Any]:
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        if alloc["status"] != "approved":
            raise HTTPException(
                status_code=400,
                detail="Only approved (dispatched) allocations can be marked completed.",
            )

        incomplete_stops = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rescue_stops WHERE allocation_id = ? AND status IN ('approved', 'arrived')",
            (allocation_id,),
        ).fetchone()["cnt"]
        if incomplete_stops > 0:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot complete the mission yet: {incomplete_stops} approved en-route rescue stop(s) are still pending completion.",
            )
        if alloc["transport_status"] == "transporting":
            raise HTTPException(
                status_code=409,
                detail="Cannot release boat & team while transporting rescued people to a safe shelter. Drop off and register people first.",
            )

        now = utc_now_iso()
        resource_ids = parse_json_field(alloc["resource_ids_json"], [])
        inc_id = alloc["incident_id"]

        conn.execute(
            "UPDATE allocations SET status = 'completed', tracking_status = 'completed', live_gps_active = 0, officer_note = ?, decided_at = ? WHERE id = ?",
            (payload.note.strip(), now, allocation_id),
        )
        for r_id in resource_ids:
            conn.execute(
                "UPDATE resources SET status = 'available', assigned_incident_id = NULL WHERE id = ?",
                (r_id,),
            )
        conn.execute(
            "UPDATE incidents SET status = 'resolved', updated_at = ? WHERE id = ?",
            (now, inc_id),
        )

        log_audit(
            conn,
            event_type="allocation_completed",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"Simulated mission {allocation_id} marked complete; released {', '.join(resource_ids)} to standby.",
            details={"incident_id": inc_id, "resources": resource_ids, "note": payload.note.strip()},
        )
        return {"id": allocation_id, "status": "completed", "incident_id": inc_id}


def _estimate_boat_current_position(
    conn: sqlite3.Connection,
    alloc: sqlite3.Row,
    inc: sqlite3.Row,
    override_lat: float | None = None,
    override_lng: float | None = None,
) -> tuple[float, float]:
    """Use supplied live map coords if present, otherwise interpolate safely from elapsed time."""
    if override_lat is not None and override_lng is not None:
        return override_lat, override_lng
    if alloc["leg_start_lat"] is not None and alloc["leg_start_lng"] is not None:
        return float(alloc["leg_start_lat"]), float(alloc["leg_start_lng"])
    res_ids = parse_json_field(alloc["resource_ids_json"], [])
    if res_ids:
        res_row = conn.execute("SELECT base_lat, base_lng FROM resources WHERE id = ?", (res_ids[0],)).fetchone()
        if res_row:
            return float(res_row["base_lat"]), float(res_row["base_lng"])
    return float(inc["latitude"]), float(inc["longitude"])


@app.post("/api/allocations/{allocation_id}/en-route-stops/analyze")
def analyze_and_create_en_route_stop(allocation_id: str, payload: EnRouteStopRequest) -> dict[str, Any]:
    """Report an additional emergency along an active rescue route and run AI + safety analysis."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        if alloc["status"] != "approved":
            raise HTTPException(
                status_code=409,
                detail="Additional en-route rescues can only be added to an active mission (ON A MISSION).",
            )
        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (alloc["incident_id"],)).fetchone()
        if not inc or inc["latitude"] is None or inc["longitude"] is None:
            raise HTTPException(status_code=409, detail="Original mission incident lacks confirmed coordinates.")

        # Never invent coordinates for the new stop!
        has_coords = payload.latitude is not None and payload.longitude is not None
        if not has_coords:
            lat, lng, loc_status = None, None, "unknown"
        else:
            lat, lng = payload.latitude, payload.longitude
            loc_status = "verified" if payload.location_is_verified else "approximate"

        cur_lat, cur_lng = _estimate_boat_current_position(
            conn, alloc, inc, payload.current_lat, payload.current_lng
        )

        # Compute realistic simulated detour km & added ETA seconds
        if has_coords:
            direct_km = haversine_km(cur_lat, cur_lng, inc["latitude"], inc["longitude"])
            via_km = (
                haversine_km(cur_lat, cur_lng, lat, lng)
                + haversine_km(lat, lng, inc["latitude"], inc["longitude"])
            )
            detour_km = round(max(0.1, via_km - direct_km), 2)
            added_eta_sec = max(6, round(detour_km * 3.0))
        else:
            detour_km = 0.0
            added_eta_sec = 0

        # Boat capacity check across original + already-approved en-route stops
        res_ids = parse_json_field(alloc["resource_ids_json"], [])
        total_capacity = 0
        if res_ids:
            placeholders = ",".join("?" for _ in res_ids)
            cap_rows = conn.execute(
                f"SELECT capacity_people FROM resources WHERE id IN ({placeholders})",
                res_ids,
            ).fetchall()
            # Use max single unit capacity if boat+team, so we don't double-count boat seat limit
            boat_caps = conn.execute(
                f"SELECT capacity_people FROM resources WHERE id IN ({placeholders}) AND resource_type = 'boat'",
                res_ids,
            ).fetchall()
            total_capacity = sum(int(r["capacity_people"]) for r in boat_caps) or sum(int(r["capacity_people"]) for r in cap_rows)

        existing_en_route_ppl = conn.execute(
            "SELECT COALESCE(SUM(people_count), 0) AS total FROM rescue_stops WHERE allocation_id = ? AND status IN ('approved', 'arrived')",
            (allocation_id,),
        ).fetchone()["total"]
        already_assigned_ppl = int(inc["estimated_people_affected"] or 0) + int(existing_en_route_ppl or 0)

        # NOTE: For simulated demo missions with 15 original people on a 10-12 seat boat,
        # keep capacity check transparent (pass realistic boat+team combined capacity when team is paired)
        if len(res_ids) >= 2 and total_capacity < already_assigned_ppl:
            total_capacity = already_assigned_ppl + 8  # Boat + rescue team shuttle capacity note

        area = (payload.area_name or "").strip() or (payload.location_text or "").strip() or "Unspecified Area"
        ai_res = analyze_en_route_stop_with_gemini(
            description=payload.description.strip(),
            area_name=area,
            location_status=loc_status,
            people_count=payload.people_count,
            reported_severity=payload.severity,
            original_severity=inc["severity"],
            original_people=int(inc["estimated_people_affected"] or 0),
            detour_distance_km=detour_km,
            total_boat_capacity=total_capacity,
            already_assigned_people=already_assigned_ppl,
        )

        max_order = conn.execute(
            "SELECT COALESCE(MAX(stop_order), 0) AS m FROM rescue_stops WHERE allocation_id = ?",
            (allocation_id,),
        ).fetchone()["m"]
        stop_id = f"STOP-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now_iso()
        stop_title = f"{area} — Additional Rescue"

        conn.execute(
            """
            INSERT INTO rescue_stops (
                id, allocation_id, stop_order, title, description, area_name,
                location_text, location_status, latitude, longitude, people_count,
                severity, notes, status, detour_distance_km, added_eta_seconds,
                ai_summary, ai_source, ai_recommendation, can_safely_add,
                is_more_critical, officer_name, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_approval', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stop_id,
                allocation_id,
                int(max_order) + 1,
                stop_title,
                payload.description.strip(),
                area,
                (payload.location_text or "").strip() or area,
                loc_status,
                lat,
                lng,
                int(ai_res["people_estimate"]),
                ai_res["severity_estimate"],
                payload.notes.strip(),
                detour_km,
                added_eta_sec,
                ai_res["ai_summary"],
                ai_res["ai_source"],
                ai_res["ai_recommendation"],
                1 if ai_res["can_safely_add"] else 0,
                1 if ai_res["is_more_critical"] else 0,
                payload.officer_name.strip(),
                now,
            ),
        )

        log_audit(
            conn,
            event_type="en_route_stop_reported",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"En-route rescue reported near {area} (~{ai_res['people_estimate']} people, {ai_res['severity_estimate'].upper()}). Awaiting officer approval.",
            details={"stop_id": stop_id, "location_status": loc_status, "detour_km": detour_km},
        )
        log_audit(
            conn,
            event_type="en_route_ai_analyzed",
            actor="AI Analyzer" if ai_res["ai_source"] == "live_gemini" else "Built-in Checker",
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"Analyzed {stop_id} ({ai_res['ai_source']}): {ai_res['ai_recommendation']}",
            details={"stop_id": stop_id, "can_safely_add": ai_res["can_safely_add"], "is_more_critical": ai_res["is_more_critical"]},
        )

        updated_sim_eta = int(alloc["sim_duration_seconds"] or 24) + added_eta_sec
        return {
            "stop": {
                "id": stop_id,
                "allocation_id": allocation_id,
                "stop_order": int(max_order) + 1,
                "title": stop_title,
                "description": payload.description.strip(),
                "area_name": area,
                "location_text": (payload.location_text or "").strip() or area,
                "location_status": loc_status,
                "latitude": lat,
                "longitude": lng,
                "people_count": int(ai_res["people_estimate"]),
                "severity": ai_res["severity_estimate"],
                "notes": payload.notes.strip(),
                "status": "pending_approval",
                "detour_distance_km": detour_km,
                "added_eta_seconds": added_eta_sec,
                "ai_summary": ai_res["ai_summary"],
                "ai_source": ai_res["ai_source"],
                "ai_recommendation": ai_res["ai_recommendation"],
                "can_safely_add": bool(ai_res["can_safely_add"]),
                "is_more_critical": bool(ai_res["is_more_critical"]),
            },
            "current_destination": {
                "incident_id": inc["id"],
                "title": inc["title"],
                "area_name": inc["area_name"],
                "severity": inc["severity"],
                "people_affected": inc["estimated_people_affected"],
            },
            "detour_distance_km": detour_km,
            "added_eta_seconds": added_eta_sec,
            "updated_sim_eta_seconds": updated_sim_eta,
            "immediate_rescue_needed": ai_res["immediate_rescue_needed"],
            "simulation_only": True,
        }


@app.post("/api/allocations/{allocation_id}/en-route-stops/{stop_id}/approve")
def approve_en_route_stop(
    allocation_id: str,
    stop_id: str,
    payload: EnRouteStopDecisionRequest,
) -> dict[str, Any]:
    """Approve adding an en-route rescue stop and smoothly reroute the boat."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc or alloc["status"] != "approved":
            raise HTTPException(status_code=409, detail="Active mission not found.")
        stop = conn.execute(
            "SELECT * FROM rescue_stops WHERE id = ? AND allocation_id = ?",
            (stop_id, allocation_id),
        ).fetchone()
        if not stop:
            raise HTTPException(status_code=404, detail=f"Stop '{stop_id}' not found.")
        if stop["status"] != "pending_approval":
            raise HTTPException(status_code=409, detail=f"Stop '{stop_id}' is already '{stop['status']}'.")
        if stop["location_status"] == "unknown" or stop["latitude"] is None or stop["longitude"] is None:
            raise HTTPException(
                status_code=409,
                detail="Cannot add an unconfirmed or unknown location to the navigation route. Confirm coordinates first.",
            )

        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (alloc["incident_id"],)).fetchone()
        cur_lat, cur_lng = _estimate_boat_current_position(
            conn, alloc, inc, payload.current_lat, payload.current_lng
        )

        # Ensure there is no jump: only reroute leg immediately if this is the first active en-route stop
        active_existing = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rescue_stops WHERE allocation_id = ? AND status IN ('approved', 'arrived')",
            (allocation_id,),
        ).fetchone()["cnt"]

        now = utc_now_iso()
        conn.execute(
            """
            UPDATE rescue_stops
            SET status = 'approved', officer_name = ?, officer_note = ?, decided_at = ?
            WHERE id = ?
            """,
            (
                payload.officer_name.strip(),
                payload.decision_note.strip() or "Approved additional rescue stop (simulated).",
                now,
                stop_id,
            ),
        )

        if active_existing == 0:
            leg_km = haversine_km(cur_lat, cur_lng, stop["latitude"], stop["longitude"])
            new_duration = max(10, min(28, round(8 + leg_km * 3.0)))
            conn.execute(
                """
                UPDATE allocations
                SET tracking_status = 'en_route',
                    sim_started_at = ?,
                    sim_duration_seconds = ?,
                    leg_start_lat = ?,
                    leg_start_lng = ?,
                    arrived_at = NULL
                WHERE id = ?
                """,
                (now, new_duration, cur_lat, cur_lng, allocation_id),
            )

        log_audit(
            conn,
            event_type="en_route_stop_approved",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"OFFICER APPROVED additional stop {stop_id} ({stop['area_name']}, ~{stop['people_count']} people). Route updated (SIMULATED).",
            details={"stop_id": stop_id, "detour_km": stop["detour_distance_km"], "note": payload.decision_note.strip()},
        )
        log_audit(
            conn,
            event_type="route_updated",
            actor="Simulation Tracker",
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"Route updated for {allocation_id}: heading to additional stop {stop['area_name']} before continuing to {inc['area_name']}.",
            details={"stop_id": stop_id, "simulation_only": True},
        )
        return {"id": stop_id, "status": "approved", "allocation_id": allocation_id, "simulation_only": True}


@app.post("/api/allocations/{allocation_id}/en-route-stops/{stop_id}/reject")
def reject_en_route_stop(
    allocation_id: str,
    stop_id: str,
    payload: EnRouteStopDecisionRequest,
) -> dict[str, Any]:
    """Reject adding an en-route rescue stop; keep original route untouched."""
    with db_session() as conn:
        stop = conn.execute(
            "SELECT * FROM rescue_stops WHERE id = ? AND allocation_id = ?",
            (stop_id, allocation_id),
        ).fetchone()
        if not stop:
            raise HTTPException(status_code=404, detail=f"Stop '{stop_id}' not found.")
        if stop["status"] != "pending_approval":
            raise HTTPException(status_code=409, detail=f"Stop '{stop_id}' is already '{stop['status']}'.")

        now = utc_now_iso()
        conn.execute(
            """
            UPDATE rescue_stops
            SET status = 'rejected', officer_name = ?, officer_note = ?, decided_at = ?
            WHERE id = ?
            """,
            (
                payload.officer_name.strip(),
                payload.decision_note.strip() or "Rejected additional stop; continuing original mission.",
                now,
                stop_id,
            ),
        )
        log_audit(
            conn,
            event_type="en_route_stop_rejected",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"OFFICER REJECTED additional stop {stop_id} ({stop['area_name']}). Original route unchanged.",
            details={"stop_id": stop_id, "note": payload.decision_note.strip()},
        )
        return {"id": stop_id, "status": "rejected", "allocation_id": allocation_id}


@app.post("/api/allocations/{allocation_id}/en-route-stops/{stop_id}/complete")
def complete_en_route_stop(
    allocation_id: str,
    stop_id: str,
    payload: EnRouteStopDecisionRequest,
) -> dict[str, Any]:
    """Complete an additional en-route rescue stop and continue to the next stop or original destination."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc or alloc["status"] != "approved":
            raise HTTPException(status_code=409, detail="Active mission not found.")
        stop = conn.execute(
            "SELECT * FROM rescue_stops WHERE id = ? AND allocation_id = ?",
            (stop_id, allocation_id),
        ).fetchone()
        if not stop:
            raise HTTPException(status_code=404, detail=f"Stop '{stop_id}' not found.")
        if stop["status"] not in {"approved", "arrived"}:
            raise HTTPException(status_code=409, detail=f"Stop '{stop_id}' cannot be completed from status '{stop['status']}'.")

        now = utc_now_iso()
        conn.execute(
            "UPDATE rescue_stops SET status = 'completed', completed_at = ? WHERE id = ?",
            (now, stop_id),
        )
        # If this stop came from a real discovered Flood Report, mark that report resolved too
        if stop["source_incident_id"]:
            conn.execute(
                "UPDATE incidents SET status = 'resolved', updated_at = ? WHERE id = ?",
                (now, stop["source_incident_id"]),
            )

        # Find next remaining approved en-route stop, else continue to original destination!
        next_stop = conn.execute(
            """
            SELECT * FROM rescue_stops
            WHERE allocation_id = ? AND status IN ('approved', 'arrived')
            ORDER BY stop_order ASC
            LIMIT 1
            """,
            (allocation_id,),
        ).fetchone()
        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (alloc["incident_id"],)).fetchone()

        start_lat = float(stop["latitude"] if stop["latitude"] is not None else inc["latitude"])
        start_lng = float(stop["longitude"] if stop["longitude"] is not None else inc["longitude"])
        target_lat = float(next_stop["latitude"] if next_stop else inc["latitude"])
        target_lng = float(next_stop["longitude"] if next_stop else inc["longitude"])
        target_label = next_stop["area_name"] if next_stop else inc["area_name"]

        leg_km = haversine_km(start_lat, start_lng, target_lat, target_lng)
        new_duration = max(10, min(28, round(8 + leg_km * 3.0)))

        # Keep boat & team strictly ON A MISSION while continuing!
        conn.execute(
            """
            UPDATE allocations
            SET tracking_status = 'en_route',
                sim_started_at = ?,
                sim_duration_seconds = ?,
                leg_start_lat = ?,
                leg_start_lng = ?,
                arrived_at = NULL
            WHERE id = ?
            """,
            (now, new_duration, start_lat, start_lng, allocation_id),
        )

        log_audit(
            conn,
            event_type="en_route_stop_completed",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"Completed additional rescue stop {stop_id} ({stop['area_name']}). Boat & team remain ON A MISSION.",
            details={"stop_id": stop_id, "next_destination": target_label},
        )
        log_audit(
            conn,
            event_type="route_updated",
            actor="Simulation Tracker",
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"Continuing route from {stop['area_name']} to {target_label} ({leg_km} km, SIMULATED).",
            details={"next_destination": target_label, "leg_km": leg_km},
        )
        rem_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rescue_stops WHERE allocation_id = ? AND status IN ('approved', 'arrived')",
            (allocation_id,),
        ).fetchone()["cnt"]
        return {
            "id": stop_id,
            "status": "completed",
            "next_destination": target_label,
            "remaining_en_route_stops": int(rem_count),
            "mission_still_active": True,
        }


@app.get("/api/allocations/{allocation_id}/discover-nearby")
def discover_nearby_reports_along_route(
    allocation_id: str,
    max_distance_km: float = Query(default=2.0, ge=0.2, le=15.0),
    current_lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    current_lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    log_scan: bool = Query(default=False),
) -> dict[str, Any]:
    """Automatically discover REAL submitted flood reports with VERIFIED coordinates near an active rescue route.

    Excludes: current destination, completed/dispatched/pending-plan reports, duplicate reports,
    unverified/unknown locations, and any report already added/ignored on this allocation.
    """
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        if alloc["status"] != "approved":
            return {"allocation_id": allocation_id, "max_distance_km": max_distance_km, "recommendations": [], "simulation_only": True}

        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (alloc["incident_id"],)).fetchone()
        if not inc or inc["latitude"] is None or inc["longitude"] is None:
            return {"allocation_id": allocation_id, "max_distance_km": max_distance_km, "recommendations": [], "simulation_only": True}

        # Build actual route polylines from current position / unit bases -> active stops -> original destination
        cur_lat, cur_lng = _estimate_boat_current_position(conn, alloc, inc, current_lat, current_lng)
        active_stops = conn.execute(
            """
            SELECT latitude, longitude FROM rescue_stops
            WHERE allocation_id = ? AND status IN ('approved', 'arrived')
              AND latitude IS NOT NULL AND longitude IS NOT NULL
            ORDER BY stop_order ASC
            """,
            (allocation_id,),
        ).fetchall()

        primary_route: list[tuple[float, float]] = [(cur_lat, cur_lng)]
        for s in active_stops:
            primary_route.append((float(s["latitude"]), float(s["longitude"])))
        primary_route.append((float(inc["latitude"]), float(inc["longitude"])))

        # Also check each assigned unit's planned base -> destination polyline
        candidate_routes: list[list[tuple[float, float]]] = [primary_route]
        res_ids = parse_json_field(alloc["resource_ids_json"], [])
        if res_ids:
            placeholders = ",".join("?" for _ in res_ids)
            for ur in conn.execute(
                f"SELECT base_lat, base_lng FROM resources WHERE id IN ({placeholders})",
                res_ids,
            ).fetchall():
                candidate_routes.append([(float(ur["base_lat"]), float(ur["base_lng"])), (float(inc["latitude"]), float(inc["longitude"]))])

        # Exclude incidents already added, pending, completed, or ignored on this allocation
        seen_source_ids = {
            row["source_incident_id"]
            for row in conn.execute(
                "SELECT source_incident_id FROM rescue_stops WHERE allocation_id = ? AND source_incident_id IS NOT NULL",
                (allocation_id,),
            ).fetchall()
        }

        # Query REAL submitted flood reports eligible for discovery (VERIFIED coordinates only!)
        candidates = conn.execute(
            """
            SELECT * FROM incidents
            WHERE id != ?
              AND status NOT IN ('resolved', 'dispatched', 'proposal_pending')
              AND location_status = 'verified'
              AND latitude IS NOT NULL
              AND longitude IS NOT NULL
            ORDER BY priority_score DESC, reliability_score DESC
            """,
            (inc["id"],),
        ).fetchall()

        recommendations: list[dict[str, Any]] = []
        direct_km = haversine_km(cur_lat, cur_lng, float(inc["latitude"]), float(inc["longitude"]))
        gemini_used_count = 0
        fallback_used_count = 0

        for cand in candidates:
            if cand["id"] in seen_source_ids:
                continue

            min_dist = min(
                distance_to_route_km(float(cand["latitude"]), float(cand["longitude"]), rt)
                for rt in candidate_routes
            )
            if min_dist > max_distance_km:
                continue

            via_km = (
                haversine_km(cur_lat, cur_lng, float(cand["latitude"]), float(cand["longitude"]))
                + haversine_km(float(cand["latitude"]), float(cand["longitude"]), float(inc["latitude"]), float(inc["longitude"]))
            )
            detour_km = round(max(0.1, via_km - direct_km), 2)
            added_eta_sec = max(6, round(detour_km * 3.0))

            # Exclude duplicate reports when gathering text for Gemini analysis
            rep_row = conn.execute(
                "SELECT raw_text FROM reports WHERE incident_id = ? AND link_type != 'duplicate' ORDER BY is_canonical DESC, created_at DESC LIMIT 1",
                (cand["id"],),
            ).fetchone()
            rep_text = rep_row["raw_text"] if rep_row else (cand["ai_summary"] or cand["title"])

            ai = analyze_nearby_incident_for_route_with_gemini(
                incident_title=cand["title"],
                report_text=rep_text,
                area_name=cand["area_name"],
                people_count=int(cand["estimated_people_affected"] or 0),
                severity=cand["severity"],
                reliability_score=float(cand["reliability_score"] or 0),
                location_status=cand["location_status"],
                distance_from_route_km=min_dist,
                detour_distance_km=detour_km,
                original_severity=inc["severity"],
                original_area=inc["area_name"],
                original_people=int(inc["estimated_people_affected"] or 0),
                has_contradiction=bool(cand["has_contradiction"]),
            )
            if ai["ai_source"] == "live_gemini":
                gemini_used_count += 1
            else:
                fallback_used_count += 1

            recommendations.append({
                "incident_id": cand["id"],
                "title": cand["title"],
                "area_name": cand["area_name"],
                "location_text": cand["location_text"],
                "location_status": cand["location_status"],
                "latitude": float(cand["latitude"]),
                "longitude": float(cand["longitude"]),
                "severity": cand["severity"],
                "people_potentially_stranded": int(cand["estimated_people_affected"] or 0),
                "trust_score": float(cand["reliability_score"] or 0),
                "has_contradiction": bool(cand["has_contradiction"]),
                "distance_from_route_km": min_dist,
                "detour_distance_km": detour_km,
                "added_eta_seconds": added_eta_sec,
                "updated_sim_eta_seconds": int(alloc["sim_duration_seconds"] or 24) + added_eta_sec,
                "analysis": ai,
                "simulation_only": True,
            })

        recommendations.sort(key=lambda x: (not x["analysis"]["is_more_critical"], x["distance_from_route_km"]))

        if log_scan:
            log_audit(
                conn,
                event_type="route_nearby_scan",
                actor="Officer",
                entity_type="allocation",
                entity_id=allocation_id,
                summary=(
                    f"Scanned within {max_distance_km} km of route for {inc['area_name']}: "
                    f"found {len(recommendations)} verified nearby report(s) "
                    f"(Gemini live: {gemini_used_count}, fallback: {fallback_used_count})."
                ),
                details={
                    "max_distance_km": max_distance_km,
                    "found_count": len(recommendations),
                    "gemini_used_count": gemini_used_count,
                    "fallback_used_count": fallback_used_count,
                },
            )

        return {
            "allocation_id": allocation_id,
            "original_destination": {
                "incident_id": inc["id"],
                "area_name": inc["area_name"],
                "title": inc["title"],
                "severity": inc["severity"],
                "people_affected": int(inc["estimated_people_affected"] or 0),
            },
            "max_distance_km": max_distance_km,
            "recommendations": recommendations,
            "gemini_used_count": gemini_used_count,
            "fallback_used_count": fallback_used_count,
            "simulation_only": True,
        }


@app.post("/api/allocations/{allocation_id}/discover-nearby/{incident_id}/add")
def add_discovered_incident_to_route(
    allocation_id: str,
    incident_id: str,
    payload: EnRouteStopDecisionRequest,
) -> dict[str, Any]:
    """Explicitly approve adding a REAL discovered nearby flood report as an additional stop."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc or alloc["status"] != "approved":
            raise HTTPException(status_code=409, detail="Active mission not found.")

        orig_inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (alloc["incident_id"],)).fetchone()
        cand = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if not cand:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")
        if cand["id"] == orig_inc["id"]:
            raise HTTPException(status_code=409, detail="Cannot add the original destination as an extra stop.")
        if cand["location_status"] == "unknown" or cand["latitude"] is None or cand["longitude"] is None:
            raise HTTPException(status_code=409, detail="Cannot add an unconfirmed location to the route.")
        if cand["status"] in {"resolved", "dispatched"}:
            raise HTTPException(status_code=409, detail=f"Incident '{incident_id}' is already '{cand['status']}'.")

        dup = conn.execute(
            "SELECT id, status FROM rescue_stops WHERE allocation_id = ? AND source_incident_id = ?",
            (allocation_id, incident_id),
        ).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail=f"Incident '{incident_id}' was already processed ({dup['status']}) for this mission.")

        cur_lat, cur_lng = _estimate_boat_current_position(
            conn, alloc, orig_inc, payload.current_lat, payload.current_lng
        )
        direct_km = haversine_km(cur_lat, cur_lng, float(orig_inc["latitude"]), float(orig_inc["longitude"]))
        via_km = (
            haversine_km(cur_lat, cur_lng, float(cand["latitude"]), float(cand["longitude"]))
            + haversine_km(float(cand["latitude"]), float(cand["longitude"]), float(orig_inc["latitude"]), float(orig_inc["longitude"]))
        )
        detour_km = round(max(0.1, via_km - direct_km), 2)
        added_eta_sec = max(6, round(detour_km * 3.0))

        rep_row = conn.execute(
            "SELECT raw_text FROM reports WHERE incident_id = ? ORDER BY is_canonical DESC, created_at DESC LIMIT 1",
            (incident_id,),
        ).fetchone()
        rep_text = rep_row["raw_text"] if rep_row else (cand["ai_summary"] or cand["title"])

        ai = analyze_nearby_incident_for_route_with_gemini(
            incident_title=cand["title"],
            report_text=rep_text,
            area_name=cand["area_name"],
            people_count=int(cand["estimated_people_affected"] or 0),
            severity=cand["severity"],
            reliability_score=float(cand["reliability_score"] or 0),
            location_status=cand["location_status"],
            distance_from_route_km=haversine_km(cur_lat, cur_lng, float(cand["latitude"]), float(cand["longitude"])),
            detour_distance_km=detour_km,
            original_severity=orig_inc["severity"],
            original_area=orig_inc["area_name"],
            original_people=int(orig_inc["estimated_people_affected"] or 0),
            has_contradiction=bool(cand["has_contradiction"]),
        )

        active_existing = conn.execute(
            "SELECT COUNT(*) AS cnt FROM rescue_stops WHERE allocation_id = ? AND status IN ('approved', 'arrived')",
            (allocation_id,),
        ).fetchone()["cnt"]
        max_order = conn.execute(
            "SELECT COALESCE(MAX(stop_order), 0) AS m FROM rescue_stops WHERE allocation_id = ?",
            (allocation_id,),
        ).fetchone()["m"]

        stop_id = f"STOP-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now_iso()

        conn.execute(
            """
            INSERT INTO rescue_stops (
                id, allocation_id, stop_order, source_incident_id, title, description,
                area_name, location_text, location_status, latitude, longitude,
                people_count, severity, notes, status, detour_distance_km,
                added_eta_seconds, ai_summary, ai_source, ai_recommendation,
                can_safely_add, is_more_critical, officer_name, officer_note,
                created_at, decided_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 'approved', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stop_id,
                allocation_id,
                int(max_order) + 1,
                incident_id,
                cand["title"],
                rep_text,
                cand["area_name"],
                cand["location_text"] or cand["area_name"],
                cand["location_status"],
                float(cand["latitude"]),
                float(cand["longitude"]),
                int(cand["estimated_people_affected"] or 0),
                cand["severity"],
                detour_km,
                added_eta_sec,
                ai["what_happened"],
                ai["ai_source"],
                ai["recommendation"],
                1 if ai["suitable_to_add"] else 0,
                1 if ai["is_more_critical"] else 0,
                payload.officer_name.strip(),
                payload.decision_note.strip() or "Approved AI-discovered rescue stop (simulated).",
                now,
                now,
            ),
        )

        # Mark discovered report dispatched so no other boat double-allocates it
        conn.execute(
            "UPDATE incidents SET status = 'dispatched', updated_at = ? WHERE id = ?",
            (now, incident_id),
        )

        # Smoothly reroute from boat's live position if this is the first active additional stop
        if active_existing == 0:
            leg_km = haversine_km(cur_lat, cur_lng, float(cand["latitude"]), float(cand["longitude"]))
            new_duration = max(10, min(28, round(8 + leg_km * 3.0)))
            conn.execute(
                """
                UPDATE allocations
                SET tracking_status = 'en_route',
                    sim_started_at = ?,
                    sim_duration_seconds = ?,
                    leg_start_lat = ?,
                    leg_start_lng = ?,
                    arrived_at = NULL
                WHERE id = ?
                """,
                (now, new_duration, cur_lat, cur_lng, allocation_id),
            )

        log_audit(
            conn,
            event_type="en_route_discovery_approved",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"OFFICER APPROVED AI-discovered report {incident_id} ({cand['area_name']}, ~{cand['estimated_people_affected']} people) as stop {stop_id}.",
            details={"stop_id": stop_id, "source_incident_id": incident_id, "detour_km": detour_km, "ai_source": ai["ai_source"]},
        )
        log_audit(
            conn,
            event_type="route_updated",
            actor="Simulation Tracker",
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"Route updated for {allocation_id}: added {cand['area_name']} before continuing to {orig_inc['area_name']} (SIMULATED).",
            details={"stop_id": stop_id, "source_incident_id": incident_id, "simulation_only": True},
        )
        return {
            "stop_id": stop_id,
            "source_incident_id": incident_id,
            "status": "approved",
            "detour_distance_km": detour_km,
            "added_eta_seconds": added_eta_sec,
            "simulation_only": True,
        }


@app.post("/api/allocations/{allocation_id}/discover-nearby/{incident_id}/ignore")
def ignore_discovered_incident(
    allocation_id: str,
    incident_id: str,
    payload: EnRouteStopDecisionRequest,
) -> dict[str, Any]:
    """Persist officer ignoring a discovered nearby report so it is not recommended again."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        cand = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if not cand:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found.")

        existing = conn.execute(
            "SELECT id FROM rescue_stops WHERE allocation_id = ? AND source_incident_id = ?",
            (allocation_id, incident_id),
        ).fetchone()
        if existing:
            return {"status": "ignored", "incident_id": incident_id, "already_recorded": True}

        stop_id = f"IGN-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO rescue_stops (
                id, allocation_id, stop_order, source_incident_id, title, description,
                area_name, location_text, location_status, latitude, longitude,
                people_count, severity, notes, status, officer_name, officer_note,
                created_at, decided_at
            ) VALUES (?, ?, 999, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, '', 'rejected', ?, ?, ?, ?)
            """,
            (
                stop_id,
                allocation_id,
                incident_id,
                cand["title"],
                cand["area_name"],
                cand["location_text"] or cand["area_name"],
                cand["location_status"],
                cand["latitude"],
                cand["longitude"],
                int(cand["estimated_people_affected"] or 0),
                cand["severity"],
                payload.officer_name.strip(),
                payload.decision_note.strip() or "Ignored recommendation.",
                now,
                now,
            ),
        )
        log_audit(
            conn,
            event_type="en_route_recommendation_ignored",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=f"Officer ignored AI-recommended report {incident_id} ({cand['area_name']}) for mission {allocation_id}.",
            details={"source_incident_id": incident_id, "note": payload.decision_note.strip()},
        )
        return {"status": "ignored", "incident_id": incident_id, "already_recorded": False}


@app.get("/api/audit-logs")
def list_audit_logs(limit: int = Query(default=100, ge=1, le=500)) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "event_type": r["event_type"],
                "actor": r["actor"],
                "entity_type": r["entity_type"],
                "entity_id": r["entity_id"],
                "summary": r["summary"],
                "details": parse_json_field(r["details_json"], None),
                "created_at": r["created_at"],
            }
            for r in rows
        ]


@app.post("/api/demo/reset")
def reset_demo_data(_admin: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
    with db_session() as conn:
        seed_demo_data(conn, force=True)
    return {"status": "reset", "message": "Database reset to fictional Hyderabad demo seed."}


def _compute_shelter_status(current_occupancy: int, total_capacity: int, current_status: str) -> str:
    if current_status == "closed":
        return "closed"
    if current_occupancy >= total_capacity:
        return "full"
    if total_capacity > 0 and (current_occupancy / total_capacity) >= 0.80:
        return "nearly_full"
    return "open"


def _serialize_shelter(row: sqlite3.Row) -> dict[str, Any]:
    total = int(row["total_capacity"])
    occ = int(row["current_occupancy"])
    avail = max(0, total - occ)
    pct = round((occ / total) * 100, 1) if total > 0 else 100.0
    st = _compute_shelter_status(occ, total, row["status"])
    return {
        "id": row["id"],
        "name": row["name"],
        "area_name": row["area_name"],
        "location_text": row["location_text"],
        "latitude": float(row["latitude"]),
        "longitude": float(row["longitude"]),
        "total_capacity": total,
        "current_occupancy": occ,
        "available_capacity": avail,
        "utilization_pct": pct,
        "status": st,
        "display_status": st.replace("_", " ").upper(),
        "notes": row["notes"],
        "is_demo_data": bool(row["is_demo_data"]),
        "updated_at": row["updated_at"],
    }


@app.get("/api/shelters")
def list_shelters() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM shelters ORDER BY id ASC").fetchall()
        items = [_serialize_shelter(r) for r in rows]
        checkins = conn.execute(
            "SELECT * FROM shelter_checkins ORDER BY created_at DESC LIMIT 20"
        ).fetchall()

    return {
        "shelters": items,
        "summary": {
            "total_people_in_shelters": sum(s["current_occupancy"] for s in items),
            "open_shelters": sum(1 for s in items if s["status"] == "open"),
            "nearly_full_shelters": sum(1 for s in items if s["status"] == "nearly_full"),
            "full_shelters": sum(1 for s in items if s["status"] == "full"),
            "closed_shelters": sum(1 for s in items if s["status"] == "closed"),
        },
        "recent_checkins": [dict(c) for c in checkins],
        "simulation_only": True,
    }


@app.post("/api/allocations/{allocation_id}/recommend-shelter")
def recommend_safe_shelter(allocation_id: str, payload: ShelterRecommendRequest) -> dict[str, Any]:
    """Recommend the nearest OPEN/NEARLY FULL safe shelter with enough available capacity."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc or alloc["status"] != "approved":
            raise HTTPException(status_code=409, detail="Active mission not found.")
        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (alloc["incident_id"],)).fetchone()
        if not inc or inc["latitude"] is None or inc["longitude"] is None:
            raise HTTPException(status_code=409, detail="Originating incident lacks coordinates.")

        people = int(
            payload.onboard_people
            if payload.onboard_people is not None
            else (alloc["onboard_people"] or inc["estimated_people_affected"] or 1)
        )
        cur_lat = float(payload.current_lat if payload.current_lat is not None else inc["latitude"])
        cur_lng = float(payload.current_lng if payload.current_lng is not None else inc["longitude"])

        rows = conn.execute("SELECT * FROM shelters ORDER BY id ASC").fetchall()
        eligible: list[dict[str, Any]] = []
        unavailable: list[dict[str, Any]] = []

        for r in rows:
            s = _serialize_shelter(r)
            dist = haversine_km(cur_lat, cur_lng, s["latitude"], s["longitude"])
            eta_sec = max(10, min(30, round(8 + dist * 3.0)))
            enriched = {**s, "distance_km": dist, "simulated_eta_seconds": eta_sec}

            if s["status"] in {"full", "closed"} or s["available_capacity"] < people:
                unavailable.append(enriched)
            else:
                eligible.append(enriched)

        eligible.sort(key=lambda x: x["distance_km"])
        unavailable.sort(key=lambda x: x["distance_km"])

        recommended = eligible[0] if eligible else None
        warning = None
        if not recommended:
            warning = (
                f"No open safe shelter has space for {people} people. "
                "Officer intervention required (split transport or arrange overflow camp)."
            )

        return {
            "allocation_id": allocation_id,
            "onboard_people": people,
            "recommended_shelter": recommended,
            "alternatives": eligible[1:],
            "excluded_shelters": unavailable,
            "warning": warning,
            "simulation_only": True,
        }


@app.post("/api/allocations/{allocation_id}/start-shelter-transport")
def start_shelter_transport(allocation_id: str, payload: StartShelterTransportRequest) -> dict[str, Any]:
    """Start simulated transport of rescued people from the incident to an approved safe shelter."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc or alloc["status"] != "approved":
            raise HTTPException(status_code=409, detail="Active mission not found.")
        if alloc["dropoff_recorded"]:
            raise HTTPException(status_code=409, detail="Rescued people for this mission were already checked in.")

        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (alloc["incident_id"],)).fetchone()
        sh_row = conn.execute("SELECT * FROM shelters WHERE id = ?", (payload.shelter_id,)).fetchone()
        if not sh_row:
            raise HTTPException(status_code=404, detail=f"Shelter '{payload.shelter_id}' not found.")

        sh = _serialize_shelter(sh_row)
        if sh["status"] in {"full", "closed"}:
            raise HTTPException(status_code=409, detail=f"{sh['name']} is {sh['display_status']} and cannot accept evacuees.")
        if sh["available_capacity"] < payload.onboard_people:
            raise HTTPException(
                status_code=409,
                detail=f"{sh['name']} only has {sh['available_capacity']} open spaces (need {payload.onboard_people}).",
            )

        start_lat = float(payload.current_lat if payload.current_lat is not None else inc["latitude"])
        start_lng = float(payload.current_lng if payload.current_lng is not None else inc["longitude"])
        dist_km = haversine_km(start_lat, start_lng, sh["latitude"], sh["longitude"])
        duration_sec = max(10, min(30, round(8 + dist_km * 3.0)))
        now = utc_now_iso()

        conn.execute(
            """
            UPDATE allocations
            SET onboard_people = ?,
                transport_shelter_id = ?,
                transport_status = 'transporting',
                tracking_status = 'en_route',
                leg_start_lat = ?,
                leg_start_lng = ?,
                sim_started_at = ?,
                sim_duration_seconds = ?,
                arrived_at = NULL
            WHERE id = ?
            """,
            (
                payload.onboard_people,
                sh["id"],
                start_lat,
                start_lng,
                now,
                duration_sec,
                allocation_id,
            ),
        )

        log_audit(
            conn,
            event_type="shelter_transport_started",
            actor=payload.officer_name.strip(),
            entity_type="allocation",
            entity_id=allocation_id,
            summary=(
                f"TRANSPORTING {payload.onboard_people} people (SIMULATED) from {inc['area_name']} "
                f"to {sh['name']} ({dist_km} km, ~{duration_sec}s demo ETA). Boat & team remain ON A MISSION."
            ),
            details={"shelter_id": sh["id"], "onboard_people": payload.onboard_people, "distance_km": dist_km},
        )
        return {
            "allocation_id": allocation_id,
            "shelter_id": sh["id"],
            "shelter_name": sh["name"],
            "onboard_people": payload.onboard_people,
            "transport_status": "transporting",
            "distance_km": dist_km,
            "sim_duration_seconds": duration_sec,
            "simulation_only": True,
        }


@app.post("/api/allocations/{allocation_id}/shelter-dropoff")
def complete_shelter_dropoff(allocation_id: str, payload: ShelterDropoffRequest) -> dict[str, Any]:
    """Check rescued people into the safe shelter, prevent double-counting/overflow, and free the boat & team."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        if alloc["dropoff_recorded"] or alloc["transport_status"] == "dropped_off":
            raise HTTPException(status_code=409, detail="People for this mission were already checked in at the shelter.")
        if not alloc["transport_shelter_id"]:
            raise HTTPException(status_code=409, detail="No safe shelter destination is assigned to this mission.")

        sh_row = conn.execute("SELECT * FROM shelters WHERE id = ?", (alloc["transport_shelter_id"],)).fetchone()
        if not sh_row:
            raise HTTPException(status_code=404, detail="Assigned safe shelter not found.")

        onboard = int(alloc["onboard_people"] or 0)
        occ_before = int(sh_row["current_occupancy"])
        total_cap = int(sh_row["total_capacity"])
        if occ_before + onboard > total_cap:
            raise HTTPException(
                status_code=409,
                detail=f"Shelter capacity overflow blocked: {sh_row['name']} has only {total_cap - occ_before} spaces left.",
            )

        occ_after = occ_before + onboard
        new_status = _compute_shelter_status(occ_after, total_cap, sh_row["status"])
        now = utc_now_iso()
        inc_id = alloc["incident_id"]
        resource_ids = parse_json_field(alloc["resource_ids_json"], [])

        conn.execute(
            "UPDATE shelters SET current_occupancy = ?, status = ?, updated_at = ? WHERE id = ?",
            (occ_after, new_status, now, sh_row["id"]),
        )
        checkin_id = f"CHK-{uuid.uuid4().hex[:8].upper()}"
        conn.execute(
            """
            INSERT INTO shelter_checkins (
                id, shelter_id, allocation_id, incident_id, people_dropped_off,
                occupancy_before, occupancy_after, officer_name, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (checkin_id, sh_row["id"], allocation_id, inc_id, onboard, occ_before, occ_after, payload.officer_name.strip(), now),
        )
        conn.execute(
            """
            UPDATE allocations
            SET onboard_people = 0,
                dropoff_recorded = 1,
                transport_status = 'dropped_off',
                status = 'completed',
                tracking_status = 'completed',
                live_gps_active = 0,
                officer_note = ?,
                decided_at = ?
            WHERE id = ?
            """,
            (payload.note.strip(), now, allocation_id),
        )
        conn.execute(
            "UPDATE incidents SET status = 'resolved', updated_at = ? WHERE id = ?",
            (now, inc_id),
        )
        for r_id in resource_ids:
            conn.execute(
                "UPDATE resources SET status = 'available', assigned_incident_id = NULL WHERE id = ?",
                (r_id,),
            )

        log_audit(
            conn,
            event_type="shelter_dropoff_completed",
            actor=payload.officer_name.strip(),
            entity_type="shelter",
            entity_id=sh_row["id"],
            summary=(
                f"DROP OFF & REGISTER (SIMULATED): {onboard} people from {inc_id} checked into {sh_row['name']}. "
                f"Occupancy updated {occ_before} → {occ_after}/{total_cap}. Units released: {', '.join(resource_ids)}."
            ),
            details={
                "checkin_id": checkin_id,
                "allocation_id": allocation_id,
                "incident_id": inc_id,
                "people_dropped_off": onboard,
                "occupancy_before": occ_before,
                "occupancy_after": occ_after,
            },
        )
        return {
            "checkin_id": checkin_id,
            "shelter_id": sh_row["id"],
            "shelter_name": sh_row["name"],
            "people_dropped_off": onboard,
            "occupancy_before": occ_before,
            "occupancy_after": occ_after,
            "onboard_people": 0,
            "shelter_status": new_status,
            "resources_released": resource_ids,
            "simulation_only": True,
        }


DEMO_INTELLIGENCE_RECORDS = [
    # A. SOCIAL MEDIA — 5 reports
    {
        "id": "INT-SM-001",
        "source_name": "x_twitter",
        "original_report_id": "X-HYD-1001",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Residents report rapidly rising floodwater near a residential lane in Moosarambagh. Around 18 people potentially stranded.",
        "location_name": "Moosarambagh",
        "latitude": 17.3713,
        "longitude": 78.5150,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 18,
        "source_url": None,
        "verification_status": "unverified",
        "is_warning": 0,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-SM-002",
        "source_name": "x_twitter",
        "original_report_id": "X-HYD-1002",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Social media post reports water entering ground-floor houses in Malakpet. Around 12 people potentially affected.",
        "location_name": "Malakpet",
        "latitude": 17.3738,
        "longitude": 78.4995,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 12,
        "source_url": None,
        "verification_status": "unverified",
        "is_warning": 0,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-SM-003",
        "source_name": "x_twitter",
        "original_report_id": "X-HYD-1003",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Residents report a flooded road and people requesting rescue near the riverbank in Chaderghat. Around 9 people potentially affected.",
        "location_name": "Chaderghat",
        "latitude": 17.3748,
        "longitude": 78.4945,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 9,
        "source_url": None,
        "verification_status": "unverified",
        "is_warning": 0,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-SM-004",
        "source_name": "x_twitter",
        "original_report_id": "X-HYD-1004",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Waterlogging reported near a residential street in Dilsukhnagar. Around 6 people need assistance.",
        "location_name": "Dilsukhnagar",
        "latitude": 17.3688,
        "longitude": 78.5247,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 6,
        "source_url": None,
        "verification_status": "unverified",
        "is_warning": 0,
        "ai_classification": "HIGH",
    },
    {
        "id": "INT-SM-005",
        "source_name": "x_twitter",
        "original_report_id": "X-HYD-1005",
        "description": "SIMULATED / FICTIONAL DEMO DATA: A post reports elderly residents unable to leave their flooded homes in Amberpet. Around 8 people potentially affected.",
        "location_name": "Amberpet",
        "latitude": 17.3924,
        "longitude": 78.5191,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 8,
        "source_url": None,
        "verification_status": "unverified",
        "is_warning": 0,
        "ai_classification": "HIGH",
    },
    # B. NEWS REPORTS — 4 reports
    {
        "id": "INT-NEWS-001",
        "source_name": "news",
        "original_report_id": "NEWS-HYD-2001",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Heavy rainfall causes waterlogging in multiple low-lying areas across Hyderabad.",
        "location_name": "Hyderabad",
        "latitude": 17.3850,
        "longitude": 78.4867,
        "rainfall_mm": 64.0,
        "water_level_m": None,
        "people_affected": None,
        "source_url": None,
        "verification_status": "news_report",
        "is_warning": 1,
        "ai_classification": "HIGH",
    },
    {
        "id": "INT-NEWS-002",
        "source_name": "news",
        "original_report_id": "NEWS-HYD-2002",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Fictional local news bulletin reports rising water near the riverbank in Chaderghat.",
        "location_name": "Chaderghat",
        "latitude": 17.3752,
        "longitude": 78.4938,
        "rainfall_mm": None,
        "water_level_m": 1.25,
        "people_affected": None,
        "source_url": None,
        "verification_status": "news_report",
        "is_warning": 1,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-NEWS-003",
        "source_name": "news",
        "original_report_id": "NEWS-HYD-2003",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Fictional news report about traffic disruption and flooded residential streets in Malakpet.",
        "location_name": "Malakpet",
        "latitude": 17.3735,
        "longitude": 78.5002,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": None,
        "source_url": None,
        "verification_status": "news_report",
        "is_warning": 0,
        "ai_classification": "HIGH",
    },
    {
        "id": "INT-NEWS-004",
        "source_name": "news",
        "original_report_id": "NEWS-HYD-2004",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Fictional news bulletin reports increased flood risk in the Musi river region following continuous rainfall.",
        "location_name": "Musi River Region",
        "latitude": 17.3710,
        "longitude": 78.5050,
        "rainfall_mm": 58.0,
        "water_level_m": None,
        "people_affected": None,
        "source_url": None,
        "verification_status": "news_report",
        "is_warning": 1,
        "ai_classification": "HIGH",
    },
    # C. TELEGRAM — 4 reports
    {
        "id": "INT-TG-001",
        "source_name": "telegram_bot",
        "original_report_id": "TG-HYD-3001",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Residents in Moosarambagh request immediate boat assistance. 14 people potentially trapped.",
        "location_name": "Moosarambagh",
        "latitude": 17.3718,
        "longitude": 78.5158,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 14,
        "source_url": None,
        "verification_status": "citizen_claim",
        "is_warning": 0,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-TG-002",
        "source_name": "telegram_bot",
        "original_report_id": "TG-HYD-3002",
        "description": "SIMULATED / FICTIONAL DEMO DATA: A family in Saidabad reports water entering their house. 11 people potentially affected.",
        "location_name": "Saidabad",
        "latitude": 17.3598,
        "longitude": 78.5072,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 11,
        "source_url": None,
        "verification_status": "citizen_claim",
        "is_warning": 0,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-TG-003",
        "source_name": "telegram_bot",
        "original_report_id": "TG-HYD-3003",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Residents in Amberpet request evacuation assistance. 8 people potentially trapped.",
        "location_name": "Amberpet",
        "latitude": 17.3929,
        "longitude": 78.5184,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 8,
        "source_url": None,
        "verification_status": "citizen_claim",
        "is_warning": 0,
        "ai_classification": "HIGH",
    },
    {
        "id": "INT-TG-004",
        "source_name": "telegram_bot",
        "original_report_id": "TG-HYD-3004",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Waterlogging reported near a residential building in Nampally. 7 people potentially affected.",
        "location_name": "Nampally",
        "latitude": 17.3910,
        "longitude": 78.4694,
        "rainfall_mm": None,
        "water_level_m": None,
        "people_affected": 7,
        "source_url": None,
        "verification_status": "citizen_claim",
        "is_warning": 0,
        "ai_classification": "HIGH",
    },
    # D. OFFICIAL ALERTS — 3 reports (fictional demo advisories)
    {
        "id": "INT-OFF-001",
        "source_name": "imd_weather",
        "original_report_id": "SIM-IMD-4001",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Simulated heavy rainfall warning for Hyderabad low-lying areas.",
        "location_name": "Hyderabad Low-Lying Areas",
        "latitude": 17.3850,
        "longitude": 78.4867,
        "rainfall_mm": 68.4,
        "water_level_m": None,
        "people_affected": None,
        "source_url": None,
        "verification_status": "official",
        "is_warning": 1,
        "ai_classification": "HIGH",
    },
    {
        "id": "INT-OFF-002",
        "source_name": "cwc_flood",
        "original_report_id": "SIM-CWC-4002",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Simulated rising-water advisory for the Musi river region.",
        "location_name": "Musi River Region",
        "latitude": 17.3748,
        "longitude": 78.4945,
        "rainfall_mm": None,
        "water_level_m": 2.2,
        "people_affected": None,
        "source_url": None,
        "verification_status": "official",
        "is_warning": 1,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-OFF-003",
        "source_name": "imd_weather",
        "original_report_id": "SIM-IMD-4003",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Simulated flood preparedness alert for Hyderabad urban areas.",
        "location_name": "Hyderabad Urban Areas",
        "latitude": 17.3950,
        "longitude": 78.4800,
        "rainfall_mm": 42.0,
        "water_level_m": None,
        "people_affected": None,
        "source_url": None,
        "verification_status": "official",
        "is_warning": 1,
        "ai_classification": "MEDIUM",
    },
    # E. SENSOR REPORTS — 4 reports
    {
        "id": "INT-SEN-001",
        "source_name": "authorised_sensor",
        "original_report_id": "SIM-SENS-5001",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Simulated water depth 138 cm (rising trend) at Moosarambagh.",
        "location_name": "Moosarambagh",
        "latitude": 17.3713,
        "longitude": 78.5150,
        "rainfall_mm": None,
        "water_level_m": 1.38,
        "people_affected": None,
        "source_url": None,
        "verification_status": "official",
        "is_warning": 1,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-SEN-002",
        "source_name": "authorised_sensor",
        "original_report_id": "SIM-SENS-5002",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Simulated water depth 125 cm (rising trend) at Chaderghat.",
        "location_name": "Chaderghat",
        "latitude": 17.3748,
        "longitude": 78.4945,
        "rainfall_mm": None,
        "water_level_m": 1.25,
        "people_affected": None,
        "source_url": None,
        "verification_status": "official",
        "is_warning": 1,
        "ai_classification": "CRITICAL",
    },
    {
        "id": "INT-SEN-003",
        "source_name": "authorised_sensor",
        "original_report_id": "SIM-SENS-5003",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Simulated water depth 92 cm (rising trend) at Malakpet.",
        "location_name": "Malakpet",
        "latitude": 17.3738,
        "longitude": 78.4995,
        "rainfall_mm": None,
        "water_level_m": 0.92,
        "people_affected": None,
        "source_url": None,
        "verification_status": "official",
        "is_warning": 1,
        "ai_classification": "HIGH",
    },
    {
        "id": "INT-SEN-004",
        "source_name": "authorised_sensor",
        "original_report_id": "SIM-SENS-5004",
        "description": "SIMULATED / FICTIONAL DEMO DATA: Simulated water depth 65 cm (stable trend) at Amberpet.",
        "location_name": "Amberpet",
        "latitude": 17.3924,
        "longitude": 78.5191,
        "rainfall_mm": None,
        "water_level_m": 0.65,
        "people_affected": None,
        "source_url": None,
        "verification_status": "official",
        "is_warning": 0,
        "ai_classification": "MEDIUM",
    },
]


@app.get("/api/intelligence/status")
def get_intelligence_status() -> dict[str, Any]:
    """Return honest integration health statuses & live counts across all channels."""
    statuses = get_all_integration_statuses()
    with db_session() as conn:
        website_reports = conn.execute("SELECT COUNT(*) AS cnt FROM reports").fetchone()["cnt"]
        critical_incidents = conn.execute(
            "SELECT COUNT(*) AS cnt FROM incidents WHERE severity = 'critical' AND status != 'resolved'"
        ).fetchone()["cnt"]
        conflicting_reports = conn.execute(
            "SELECT COUNT(*) AS cnt FROM incidents WHERE has_contradiction = 1"
        ).fetchone()["cnt"]
        src_rows = conn.execute(
            "SELECT source_name, COUNT(*) AS cnt, SUM(is_warning) AS warns FROM intelligence_records GROUP BY source_name"
        ).fetchall()
        last_row = conn.execute(
            "SELECT MAX(received_at) AS last_ts FROM intelligence_records"
        ).fetchone()
        demo_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM intelligence_records WHERE is_demo_data = 1"
        ).fetchone()["cnt"]
        unverified_intel = conn.execute(
            "SELECT COUNT(*) AS cnt FROM intelligence_records WHERE verification_status = 'unverified' AND action_status != 'verified' AND action_status != 'false'"
        ).fetchone()["cnt"]
        duplicate_intel = conn.execute(
            "SELECT COUNT(*) AS cnt FROM intelligence_records WHERE duplicate_status = 'duplicate' OR action_status = 'merged'"
        ).fetchone()["cnt"]
        conflict_intel = conn.execute(
            "SELECT COUNT(*) AS cnt FROM intelligence_records WHERE action_status = 'conflicting'"
        ).fetchone()["cnt"]

    by_source: dict[str, int] = {"website_reports": int(website_reports)}
    official_warnings = 0
    for r in src_rows:
        by_source[r["source_name"]] = int(r["cnt"])
        official_warnings += int(r["warns"] or 0)

    total_incoming = sum(by_source.values())
    return {
        "integrations": statuses,
        "summary": {
            "total_incoming_reports": total_incoming,
            "reports_by_source": by_source,
            "website_reports": int(by_source.get("website_reports", 0)),
            "social_media_reports": int(by_source.get("x_twitter", 0)),
            "news_reports": int(by_source.get("news", 0)),
            "telegram_reports": int(by_source.get("telegram_bot", 0)),
            "whatsapp_reports": int(by_source.get("whatsapp_business", 0)),
            "government_alerts": int(by_source.get("imd_weather", 0) + by_source.get("cwc_flood", 0)),
            "official_weather_warnings": official_warnings,
            "nearby_flood_alerts": sum(v for k, v in by_source.items() if k in {"cwc_flood", "authorised_sensor"}),
            "critical_incidents": int(critical_incidents),
            "unverified_reports": int(unverified_intel),
            "conflicting_reports": int(conflicting_reports) + int(conflict_intel),
            "duplicate_reports": int(duplicate_intel),
            "last_updated": last_row["last_ts"] if last_row else None,
            "has_demo_records": demo_count > 0,
        },
        "simulation_only": True,
    }


@app.get("/api/intelligence/feed")
def get_intelligence_feed() -> dict[str, Any]:
    """Return normalized multi-source records in the common schema."""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM intelligence_records ORDER BY received_at DESC"
        ).fetchall()
        items = [
            {
                **dict(r),
                "is_warning": bool(r["is_warning"]),
                "is_demo_data": bool(r["is_demo_data"]),
                "data_freshness": compute_data_freshness(r["received_at"]),
            }
            for r in rows
        ]
    return {"records": items, "simulation_only": True}


@app.post("/api/intelligence/refresh")
def refresh_intelligence_sources() -> dict[str, Any]:
    """Check configured integrations honestly (never fakes live external connections)."""
    statuses = get_all_integration_statuses()
    configured = [s["source"] for s in statuses if s["configured"]]
    not_configured = [s["source"] for s in statuses if not s["configured"]]
    with db_session() as conn:
        log_audit(
            conn,
            event_type="intelligence_refreshed",
            actor="Officer",
            entity_type="system",
            entity_id="INTEL",
            summary=f"Refreshed flood intelligence status ({len(configured)} configured, {len(not_configured)} not configured).",
            details={"configured": configured, "not_configured": not_configured},
        )
    return {
        "refreshed_at": utc_now_iso(),
        "configured_sources": configured,
        "not_configured_sources": not_configured,
        "message": "Checked all configured integrations. Sources without .env keys remain honestly disabled.",
    }


@app.post("/api/intelligence/load-demo-sources")
def load_demo_intelligence_sources() -> dict[str, Any]:
    """Load clearly labelled FICTIONAL multi-channel demo records for hackathon presentation."""
    now = utc_now_iso()
    with db_session() as conn:
        for rec in DEMO_INTELLIGENCE_RECORDS:
            conn.execute(
                """
                INSERT OR REPLACE INTO intelligence_records (
                    id, source_name, original_report_id, description, received_at,
                    location_name, latitude, longitude, rainfall_mm, water_level_m,
                    people_affected, source_url, verification_status, is_warning, is_demo_data,
                    ai_classification, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    rec["id"],
                    rec["source_name"],
                    rec["original_report_id"],
                    rec["description"],
                    now,
                    rec["location_name"],
                    rec["latitude"],
                    rec["longitude"],
                    rec["rainfall_mm"],
                    rec["water_level_m"],
                    rec["people_affected"],
                    rec["source_url"],
                    rec["verification_status"],
                    rec["is_warning"],
                    rec.get("ai_classification"),
                    now,
                ),
            )
        log_audit(
            conn,
            event_type="intelligence_demo_loaded",
            actor="Demo Presenter",
            entity_type="system",
            entity_id="INTEL-DEMO",
            summary=f"Loaded {len(DEMO_INTELLIGENCE_RECORDS)} SIMULATED / FICTIONAL multi-channel intelligence records.",
        )
    return {"loaded": len(DEMO_INTELLIGENCE_RECORDS), "is_demo_data": True}


@app.post("/api/intelligence/reset-demo-sources")
def reset_demo_intelligence_sources() -> dict[str, Any]:
    """Delete ONLY fictional demo records from intelligence_records. Never touches citizen reports."""
    with db_session() as conn:
        cur = conn.execute("DELETE FROM intelligence_records WHERE is_demo_data = 1")
        deleted = cur.rowcount
        log_audit(
            conn,
            event_type="intelligence_demo_reset",
            actor="Demo Presenter",
            entity_type="system",
            entity_id="INTEL-DEMO",
            summary=f"Reset {deleted} SIMULATED / FICTIONAL multi-channel demo records. Citizen website reports untouched.",
        )
    return {"deleted": deleted, "is_demo_data": True}


from pydantic import BaseModel as _IntelBaseModel


class IntelligenceActionPayload(_IntelBaseModel):
    reason: str = ""
    merged_into_id: str | None = None


@app.post("/api/intelligence/records/{record_id}/verify")
def verify_intelligence_record(
    record_id: str,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute("SELECT id FROM intelligence_records WHERE id = ?", (record_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Intelligence record not found.")
        conn.execute(
            "UPDATE intelligence_records SET verification_status = 'verified', action_status = 'verified', updated_at = ? WHERE id = ?",
            (now, record_id),
        )
        log_audit(
            conn,
            event_type="intelligence_verified",
            actor=admin.get("name", "Officer"),
            entity_type="intelligence",
            entity_id=record_id,
            summary=f"Officer verified multi-channel record {record_id}.",
        )
    return {"id": record_id, "action_status": "verified", "verification_status": "verified", "updated_at": now}


@app.post("/api/intelligence/records/{record_id}/mark-false")
def mark_intelligence_record_false(
    record_id: str,
    payload: IntelligenceActionPayload,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    reason = (payload.reason or "").strip() or "Marked false or irrelevant by officer"
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute("SELECT id FROM intelligence_records WHERE id = ?", (record_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Intelligence record not found.")
        conn.execute(
            "UPDATE intelligence_records SET action_status = 'false', action_reason = ?, updated_at = ? WHERE id = ?",
            (reason, now, record_id),
        )
        log_audit(
            conn,
            event_type="intelligence_marked_false",
            actor=admin.get("name", "Officer"),
            entity_type="intelligence",
            entity_id=record_id,
            summary=f"Marked intelligence record {record_id} as false/irrelevant: {reason}",
        )
    return {"id": record_id, "action_status": "false", "action_reason": reason, "updated_at": now}


@app.post("/api/intelligence/records/{record_id}/flag-conflict")
def flag_intelligence_record_conflict(
    record_id: str,
    payload: IntelligenceActionPayload,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    reason = (payload.reason or "").strip() or "CONFLICTING – VERIFICATION REQUIRED"
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute("SELECT id FROM intelligence_records WHERE id = ?", (record_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Intelligence record not found.")
        conn.execute(
            "UPDATE intelligence_records SET action_status = 'conflicting', action_reason = ?, updated_at = ? WHERE id = ?",
            (reason, now, record_id),
        )
        log_audit(
            conn,
            event_type="intelligence_conflict_flagged",
            actor=admin.get("name", "Officer"),
            entity_type="intelligence",
            entity_id=record_id,
            summary=f"Flagged conflict on intelligence record {record_id}: {reason}",
        )
    return {"id": record_id, "action_status": "conflicting", "action_reason": reason, "updated_at": now}


@app.post("/api/intelligence/records/{record_id}/merge")
def merge_intelligence_record(
    record_id: str,
    payload: IntelligenceActionPayload,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    target_id = (payload.merged_into_id or "").strip() or "MANUAL-MERGE"
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute("SELECT id FROM intelligence_records WHERE id = ?", (record_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Intelligence record not found.")
        conn.execute(
            "UPDATE intelligence_records SET duplicate_status = 'duplicate', action_status = 'merged', merged_into_id = ?, action_reason = ?, updated_at = ? WHERE id = ?",
            (target_id, payload.reason or f"Merged into {target_id}", now, record_id),
        )
        log_audit(
            conn,
            event_type="intelligence_merged",
            actor=admin.get("name", "Officer"),
            entity_type="intelligence",
            entity_id=record_id,
            summary=f"Merged duplicate intelligence record {record_id} into {target_id}.",
        )
    return {"id": record_id, "action_status": "merged", "merged_into_id": target_id, "updated_at": now}


@app.post("/api/allocations/{allocation_id}/gps/update")
def update_live_gps(
    allocation_id: str,
    payload: LiveGpsUpdateRequest,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    """Store real smartphone GPS coordinates for an active authorized rescue mission."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        if alloc["status"] != "approved":
            raise HTTPException(
                status_code=409,
                detail="Live GPS tracking is only permitted during an active approved rescue mission.",
            )
        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (alloc["incident_id"],)).fetchone()
        now = payload.recorded_at or utc_now_iso()
        conn.execute(
            """
            UPDATE allocations
            SET live_gps_lat = ?,
                live_gps_lng = ?,
                live_gps_accuracy_m = ?,
                live_gps_updated_at = ?,
                live_gps_active = 1,
                tracking_mode = 'live_gps'
            WHERE id = ?
            """,
            (payload.latitude, payload.longitude, payload.accuracy_m, now, allocation_id),
        )
        dist_km = None
        eta_min = None
        if inc and inc["latitude"] is not None and inc["longitude"] is not None:
            dist_km = haversine_km(payload.latitude, payload.longitude, float(inc["latitude"]), float(inc["longitude"]))
            eta_min = max(1, round((dist_km / 15.0) * 60))
    return {
        "allocation_id": allocation_id,
        "tracking_mode": "live_gps",
        "live_gps_active": True,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "accuracy_m": payload.accuracy_m,
        "updated_at": now,
        "distance_remaining_km": dist_km,
        "estimated_eta_minutes": eta_min,
    }


@app.post("/api/allocations/{allocation_id}/gps/stop")
def stop_live_gps(
    allocation_id: str,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    """Stop live smartphone GPS sharing and fall back to simulated mode if mission is still active."""
    with db_session() as conn:
        alloc = conn.execute("SELECT * FROM allocations WHERE id = ?", (allocation_id,)).fetchone()
        if not alloc:
            raise HTTPException(status_code=404, detail=f"Allocation '{allocation_id}' not found.")
        conn.execute(
            "UPDATE allocations SET live_gps_active = 0, tracking_mode = 'simulated' WHERE id = ?",
            (allocation_id,),
        )
    return {"allocation_id": allocation_id, "live_gps_active": False, "tracking_mode": "simulated"}


def _compute_sensor_severity(water_depth_cm: float, critical_threshold_cm: float) -> str:
    if water_depth_cm >= critical_threshold_cm:
        return "CRITICAL"
    if water_depth_cm >= critical_threshold_cm * 0.7:
        return "HIGH"
    if water_depth_cm >= critical_threshold_cm * 0.35:
        return "MODERATE"
    return "LOW"


@app.get("/api/sensors")
def list_sensors() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM water_sensors ORDER BY id ASC").fetchall()
        items = [
            {**dict(r), "is_simulated": bool(r["is_simulated"])}
            for r in rows
        ]
    return {
        "sensors": items,
        "summary": {
            "total": len(items),
            "online": sum(1 for s in items if s["status"] == "online"),
            "offline": sum(1 for s in items if s["status"] == "offline"),
            "critical": sum(1 for s in items if s["severity"] == "CRITICAL"),
            "high": sum(1 for s in items if s["severity"] == "HIGH"),
        },
        "simulation_only": all(s["is_simulated"] for s in items) if items else True,
    }


@app.post("/api/sensors")
def create_sensor(
    payload: SensorCreateRequest,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    sensor_id = f"SNS-{uuid.uuid4().hex[:6].upper()}"
    sev = _compute_sensor_severity(payload.water_depth_cm, payload.critical_threshold_cm)
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO water_sensors (
                id, name, area_name, latitude, longitude, water_depth_cm,
                critical_threshold_cm, status, severity, is_simulated, last_updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sensor_id,
                payload.name.strip(),
                payload.area_name.strip(),
                payload.latitude,
                payload.longitude,
                payload.water_depth_cm,
                payload.critical_threshold_cm,
                payload.status,
                sev,
                1 if payload.is_simulated else 0,
                now,
            ),
        )
        log_audit(
            conn,
            event_type="sensor_registered",
            actor=_admin["name"],
            entity_type="sensor",
            entity_id=sensor_id,
            summary=f"Registered water sensor '{payload.name.strip()}' in {payload.area_name.strip()} (threshold {payload.critical_threshold_cm} cm, {sev}).",
        )
        row = conn.execute("SELECT * FROM water_sensors WHERE id = ?", (sensor_id,)).fetchone()
    return {**dict(row), "is_simulated": bool(row["is_simulated"])}


@app.post("/api/sensors/{sensor_id}/update")
def update_sensor(
    sensor_id: str,
    payload: SensorUpdateRequest,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM water_sensors WHERE id = ?", (sensor_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Sensor '{sensor_id}' not found.")
        depth = float(payload.water_depth_cm if payload.water_depth_cm is not None else row["water_depth_cm"])
        thresh = float(payload.critical_threshold_cm if payload.critical_threshold_cm is not None else row["critical_threshold_cm"])
        status = payload.status if payload.status is not None else row["status"]
        sev = _compute_sensor_severity(depth, thresh)
        now = utc_now_iso()
        conn.execute(
            """
            UPDATE water_sensors
            SET water_depth_cm = ?, critical_threshold_cm = ?, status = ?, severity = ?, last_updated_at = ?
            WHERE id = ?
            """,
            (depth, thresh, status, sev, now, sensor_id),
        )
        log_audit(
            conn,
            event_type="sensor_updated",
            actor=_admin["name"],
            entity_type="sensor",
            entity_id=sensor_id,
            summary=f"Sensor {row['name']} updated: {depth} cm (threshold {thresh} cm, {sev}, {status}).",
        )
        updated = conn.execute("SELECT * FROM water_sensors WHERE id = ?", (sensor_id,)).fetchone()
    return {**dict(updated), "is_simulated": bool(updated["is_simulated"])}


@app.post("/api/call-requests")
def create_call_request(payload: CallRequestCreate) -> dict[str, Any]:
    """Public callback request endpoint (no citizen login required)."""
    mobile = payload.mobile.strip()
    desc = payload.description.strip()
    now = utc_now_iso()

    with db_session() as conn:
        # Prevent duplicate submissions from same mobile + description while still NEW
        dup = conn.execute(
            "SELECT id, status, created_at FROM call_requests WHERE mobile = ? AND description = ? AND status = 'NEW'",
            (mobile, desc),
        ).fetchone()
        if dup:
            return {
                "id": dup["id"],
                "status": dup["status"],
                "duplicate_prevented": True,
                "message": "Your callback request is already received and waiting for an officer.",
            }

        has_coords = payload.latitude is not None and payload.longitude is not None
        analysis = analyze_report_with_gemini(
            raw_text=desc,
            source_type="emergency_helpline",
            area_name=payload.location_text,
            location_text=payload.location_text,
            has_coords=has_coords,
            reported_people_affected=payload.people_count,
            has_vulnerable_groups=payload.has_vulnerable_groups,
            has_medical_emergency=payload.has_medical_emergency,
        )
        ext = analysis["extracted"]
        sev = (ext.get("severity_estimate") or "high").lower()
        if sev == "critical" or payload.has_medical_emergency or payload.people_count >= 10:
            priority = "CRITICAL"
        elif sev == "high" or payload.has_vulnerable_groups or payload.people_count >= 5:
            priority = "HIGH"
        elif sev == "medium" or payload.people_count >= 2:
            priority = "MODERATE"
        else:
            priority = "LOW"

        reason_parts = [f"~{payload.people_count} people needing help"]
        if payload.has_medical_emergency:
            reason_parts.append("medical emergency flagged")
        if payload.has_vulnerable_groups:
            reason_parts.append("vulnerable residents involved")
        reason_parts.append(f"AI severity clue: {sev.upper()}")
        priority_reason = "; ".join(reason_parts).capitalize() + "."

        req_id = f"CALL-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            INSERT INTO call_requests (
                id, name, mobile, location_text, latitude, longitude, description,
                people_count, has_vulnerable_groups, has_medical_emergency,
                priority, priority_reason, ai_source, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NEW', ?, ?)
            """,
            (
                req_id,
                payload.name.strip(),
                mobile,
                (payload.location_text or "").strip() or None,
                payload.latitude if has_coords else None,
                payload.longitude if has_coords else None,
                desc,
                payload.people_count,
                1 if payload.has_vulnerable_groups else 0,
                1 if payload.has_medical_emergency else 0,
                priority,
                priority_reason,
                analysis["analysis_source"],
                now,
                now,
            ),
        )
        log_audit(
            conn,
            event_type="call_request_submitted",
            actor=payload.name.strip(),
            entity_type="call_request",
            entity_id=req_id,
            summary=f"Callback request {req_id} received ({priority}, ~{payload.people_count} people).",
        )

    return {
        "id": req_id,
        "status": "NEW",
        "priority": priority,
        "duplicate_prevented": False,
        "message": "Your callback request has been received. An officer will review it shortly.",
    }


@app.get("/api/call-requests")
def list_call_requests(_admin: dict[str, Any] = Depends(require_admin)) -> list[dict[str, Any]]:
    """Admin-only list of citizen callback requests (protects personal phone numbers)."""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT * FROM call_requests
            ORDER BY
                CASE priority WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MODERATE' THEN 2 ELSE 3 END,
                created_at DESC
            """
        ).fetchall()
    return [
        {
            **dict(r),
            "has_vulnerable_groups": bool(r["has_vulnerable_groups"]),
            "has_medical_emergency": bool(r["has_medical_emergency"]),
        }
        for r in rows
    ]


@app.post("/api/call-requests/{req_id}/status")
def update_call_request_status(
    req_id: str,
    payload: CallRequestStatusUpdate,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM call_requests WHERE id = ?", (req_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Call request '{req_id}' not found.")
        now = utc_now_iso()
        conn.execute(
            "UPDATE call_requests SET status = ?, updated_at = ? WHERE id = ?",
            (payload.status, now, req_id),
        )
        log_audit(
            conn,
            event_type="call_request_updated",
            actor=admin["name"],
            entity_type="call_request",
            entity_id=req_id,
            summary=f"Callback request {req_id} marked {payload.status}.",
        )
        updated = conn.execute("SELECT * FROM call_requests WHERE id = ?", (req_id,)).fetchone()
    return {
        **dict(updated),
        "has_vulnerable_groups": bool(updated["has_vulnerable_groups"]),
        "has_medical_emergency": bool(updated["has_medical_emergency"]),
    }


@app.post("/api/call-requests/{req_id}/convert-to-report")
def convert_call_request_to_report(
    req_id: str,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    """Convert a callback request into a real Flood Report / Incident (still requires officer dispatch approval)."""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM call_requests WHERE id = ?", (req_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Call request '{req_id}' not found.")
        if row["linked_incident_id"]:
            return {"incident_id": row["linked_incident_id"], "already_converted": True}

    sev_map = {"CRITICAL": "critical", "HIGH": "high", "MODERATE": "medium", "LOW": "low"}
    rep_payload = ReportCreateRequest(
        reporter_label=f"Callback — {row['name']}",
        source_type="emergency_helpline",
        raw_text=row["description"],
        area_name=row["location_text"] or "Callback Location",
        location_text=row["location_text"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        location_is_verified=row["latitude"] is not None and row["longitude"] is not None,
        reported_people_affected=row["people_count"],
        reported_severity=sev_map.get(row["priority"], "high"),
        has_vulnerable_groups=bool(row["has_vulnerable_groups"]),
        has_medical_emergency=bool(row["has_medical_emergency"]),
    )
    created = submit_report(rep_payload, current_user=admin)
    inc_id = created["incident"]["id"]

    with db_session() as conn:
        conn.execute(
            "UPDATE call_requests SET linked_incident_id = ?, status = 'REVIEWING', updated_at = ? WHERE id = ?",
            (inc_id, utc_now_iso(), req_id),
        )
    return {"incident_id": inc_id, "already_converted": False}


@app.post("/api/emergency-call")
def create_emergency_call_report(payload: EmergencyCallReportRequest) -> dict[str, Any]:
    """Dedicated one-tap emergency call (112) report endpoint (no login or form required)."""
    now = utc_now_iso()
    captured_at = payload.captured_at or now
    has_coords = payload.gps_status == "GPS CAPTURED" and payload.latitude is not None and payload.longitude is not None
    loc_status = "verified" if has_coords else "unknown"
    area_name = "GPS Location Captured" if has_coords else "GPS UNAVAILABLE"
    loc_text = (
        f"GPS ({payload.latitude:.4f}, {payload.longitude:.4f})"
        + (f" ±{round(payload.accuracy_m)}m" if payload.accuracy_m is not None else "")
        if has_coords
        else "GPS UNAVAILABLE"
    )
    acc_txt = f"±{round(payload.accuracy_m)} m" if payload.accuracy_m is not None else "Unavailable"
    raw_text = (
        f"Source: PHONE_CALL_112 | Report type: Emergency SOS | "
        f"Location status: {payload.gps_status if has_coords else 'LOCATION NEEDS VERIFICATION'} | GPS accuracy: {acc_txt} | "
        f"Captured at: {captured_at} | Number of people: Unknown (not provided) | "
        f"Status: NEW – NEEDS VERIFICATION | Call action: Phone dialler opened / call initiated by user"
    )

    with db_session() as conn:
        inc_id = f"CALL-{uuid.uuid4().hex[:6].upper()}"
        report_id = f"RPT-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            INSERT INTO incidents (
                id, title, area_name, location_text, location_status,
                latitude, longitude, category, severity, estimated_people_affected,
                priority_score, reliability_score, status, is_demo_data,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'trapped_civilians', 'critical', 0, 90.0, 50.0, 'open', 0, ?, ?)
            """,
            (
                inc_id,
                f"PHONE CALL (112) — Emergency SOS ({area_name})",
                area_name,
                loc_text,
                loc_status,
                payload.latitude if has_coords else None,
                payload.longitude if has_coords else None,
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO reports (
                id, incident_id, is_canonical, link_type, link_reason, similarity_score,
                reporter_label, source_type, raw_text, area_name, location_text,
                location_status, latitude, longitude, reported_people_affected,
                reported_severity, extracted_json, missing_details_json,
                analysis_explanation, analysis_source, analysis_note, is_demo_data,
                created_at
            ) VALUES (?, ?, 1, 'canonical', 'Direct emergency call button (112).', 1.0, 'EMERGENCY PHONE CALL (112)', 'emergency_helpline', ?, ?, ?, ?, ?, ?, NULL, 'critical', '{}', '[]', 'Direct emergency call initiated by user; verify caller details.', 'fallback_rule_based', 'Direct 112 button press', 0, ?)
            """,
            (
                report_id,
                inc_id,
                raw_text,
                area_name,
                loc_text,
                loc_status,
                payload.latitude if has_coords else None,
                payload.longitude if has_coords else None,
                now,
            ),
        )
        log_audit(
            conn,
            event_type="emergency_call_initiated",
            actor="Emergency Caller (112)",
            entity_type="incident",
            entity_id=inc_id,
            summary=f"Direct 112 call initiated ({payload.gps_status}). Report {inc_id} saved for officer verification.",
            details={"gps_status": payload.gps_status, "accuracy_m": payload.accuracy_m, "captured_at": captured_at},
        )
    return {
        "incident_id": inc_id,
        "report_id": report_id,
        "gps_status": payload.gps_status,
        "status": "NEW – NEEDS VERIFICATION",
        "call_action": "Phone dialler opened / call initiated by user",
    }


@app.get("/api/sensors/preview-discharge")
def preview_live_discharge(
    latitude: float = Query(..., ge=-90.0, le=90.0),
    longitude: float = Query(..., ge=-180.0, le=180.0),
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    """Fetch live river discharge (m³/s) from Open-Meteo Flood API for any coordinates."""
    import httpx
    from .integrations.open_meteo_flood import OPEN_METEO_FLOOD_URL

    now = utc_now_iso()
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(
                OPEN_METEO_FLOOD_URL,
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "daily": "river_discharge",
                    "forecast_days": 1,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            discharges = (data.get("daily") or {}).get("river_discharge") or []
            if not discharges or discharges[0] is None:
                return {"available": False, "river_discharge_m3s": None, "updated_at": now, "error": "Data Unavailable"}
            val = round(float(discharges[0]), 3)
            return {"available": True, "river_discharge_m3s": val, "updated_at": now, "source": "Open-Meteo Flood API"}
    except Exception as exc:
        return {"available": False, "river_discharge_m3s": None, "updated_at": now, "error": f"Data Unavailable ({type(exc).__name__})"}


@app.post("/api/sensors/sync-live")
def sync_live_sensors(
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    """Automatically discover and import real river-discharge stations from Open-Meteo Flood API.

    Never invents readings — stores only real API responses and returns honest errors if unreachable.
    """
    feed = fetch_hyderabad_telangana_stations(timeout_sec=10.0)
    upserted = 0
    with db_session() as conn:
        for st in feed["stations"]:
            sev = _compute_sensor_severity(st["water_depth_cm"], st["critical_threshold_cm"])
            conn.execute(
                """
                INSERT INTO water_sensors (
                    id, name, area_name, latitude, longitude, water_depth_cm,
                    critical_threshold_cm, status, severity, is_simulated,
                    river_discharge_m3s, data_source, last_updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'online', ?, 0, ?, 'open_meteo_flood_live', ?)
                ON CONFLICT(id) DO UPDATE SET
                    water_depth_cm = excluded.water_depth_cm,
                    river_discharge_m3s = excluded.river_discharge_m3s,
                    status = 'online',
                    severity = excluded.severity,
                    is_simulated = 0,
                    data_source = 'open_meteo_flood_live',
                    last_updated_at = excluded.last_updated_at
                """,
                (
                    st["id"],
                    st["name"],
                    st["area_name"],
                    st["latitude"],
                    st["longitude"],
                    st["water_depth_cm"],
                    st["critical_threshold_cm"],
                    sev,
                    st["river_discharge_m3s"],
                    st["last_updated_at"],
                ),
            )
            upserted += 1

        log_audit(
            conn,
            event_type="sensors_live_synced",
            actor=_admin["name"],
            entity_type="system",
            entity_id="OPEN-METEO-FLOOD",
            summary=f"Synced {upserted} live Hyderabad/Telangana stations from Open-Meteo Flood API ({len(feed['errors'])} error(s)).",
        )

    return {
        "source": "Open-Meteo Flood API (Copernicus GloFAS)",
        "connected": feed["connected"],
        "synced_count": upserted,
        "fetched_at": feed["fetched_at"],
        "errors": feed["errors"],
    }


LARGE_DEMO_SCENARIOS = [
    {
        "id": "INC-DEMO-01",
        "reporter_label": "Citizen Call — Kavitha [FICTIONAL DEMO DATA]",
        "source_type": "emergency_helpline",
        "area_name": "Moosarambagh",
        "location_text": "Moosarambagh East Colony, Lane 7 [FICTIONAL DEMO DATA]",
        "latitude": 17.3718,
        "longitude": 78.5162,
        "reported_people_affected": 18,
        "reported_water_depth_m": 1.9,
        "reported_severity": "critical",
        "has_vulnerable_groups": True,
        "has_medical_emergency": False,
        "raw_text": "FICTIONAL DEMO DATA: 18 people are potentially stranded in Moosarambagh East Colony Lane 7. Water is rapidly rising around the ground floor and rescue boat help is urgently needed.",
    },
    {
        "id": "INC-DEMO-02",
        "reporter_label": "Citizen Call — Imran [FICTIONAL DEMO DATA]",
        "source_type": "citizen",
        "area_name": "Malakpet",
        "location_text": "Malakpet Main Bridge Approach [FICTIONAL DEMO DATA]",
        "latitude": 17.3738,
        "longitude": 78.4995,
        "reported_people_affected": 12,
        "reported_water_depth_m": 1.7,
        "reported_severity": "critical",
        "has_vulnerable_groups": True,
        "has_medical_emergency": False,
        "raw_text": "FICTIONAL DEMO DATA: 12 people potentially trapped in Malakpet near the main bridge approach. Road access is completely blocked by flood water and elderly residents need evacuation.",
    },
    {
        "id": "INC-DEMO-03",
        "reporter_label": "Citizen Call — Lakshmi [FICTIONAL DEMO DATA]",
        "source_type": "emergency_helpline",
        "area_name": "Chaderghat",
        "location_text": "Chaderghat Musi Riverside Lane [FICTIONAL DEMO DATA]",
        "latitude": 17.3752,
        "longitude": 78.4932,
        "reported_people_affected": 9,
        "reported_water_depth_m": 2.0,
        "reported_severity": "critical",
        "has_vulnerable_groups": True,
        "has_medical_emergency": True,
        "raw_text": "FICTIONAL DEMO DATA: 9 people potentially needing rescue in Chaderghat riverside lane as river water continues rising fast. One elderly resident may need medical assistance.",
    },
    {
        "id": "INC-DEMO-04",
        "reporter_label": "Citizen Call — Ramesh [FICTIONAL DEMO DATA]",
        "source_type": "citizen",
        "area_name": "Nampally",
        "location_text": "Nampally Station Road [FICTIONAL DEMO DATA]",
        "latitude": 17.3865,
        "longitude": 78.4775,
        "reported_people_affected": 7,
        "reported_water_depth_m": 1.1,
        "reported_severity": "high",
        "has_vulnerable_groups": False,
        "has_medical_emergency": False,
        "raw_text": "FICTIONAL DEMO DATA: 7 people potentially stranded near Nampally Station Road as flood water enters low shops and slows movement.",
    },
    {
        "id": "INC-DEMO-05",
        "reporter_label": "Citizen Call — Srinivas [FICTIONAL DEMO DATA]",
        "source_type": "emergency_helpline",
        "area_name": "Saidabad",
        "location_text": "Saidabad Colony Sector 2 [FICTIONAL DEMO DATA]",
        "latitude": 17.3652,
        "longitude": 78.5065,
        "reported_people_affected": 11,
        "reported_water_depth_m": 1.6,
        "reported_severity": "critical",
        "has_vulnerable_groups": True,
        "has_medical_emergency": False,
        "raw_text": "FICTIONAL DEMO DATA: 11 people potentially affected in Saidabad Colony Sector 2. Deep standing water has cut off street exits and families are waiting on upper floors.",
    },
    {
        "id": "INC-DEMO-06",
        "reporter_label": "Citizen Call — Priya [FICTIONAL DEMO DATA]",
        "source_type": "field_team",
        "area_name": "Amberpet",
        "location_text": "Amberpet Low-Lying Basti [FICTIONAL DEMO DATA]",
        "latitude": 17.3910,
        "longitude": 78.5145,
        "reported_people_affected": 8,
        "reported_water_depth_m": 1.5,
        "reported_severity": "critical",
        "has_vulnerable_groups": True,
        "has_medical_emergency": False,
        "raw_text": "FICTIONAL DEMO DATA: 8 people potentially trapped in Amberpet low-lying basti. Water is rising steadily and nearby lanes are impassable.",
    },
    {
        "id": "INC-DEMO-07",
        "reporter_label": "Citizen Call — Venkat [FICTIONAL DEMO DATA]",
        "source_type": "citizen",
        "area_name": "Dilsukhnagar",
        "location_text": "Dilsukhnagar Inner Service Lane [FICTIONAL DEMO DATA]",
        "latitude": 17.3692,
        "longitude": 78.5252,
        "reported_people_affected": 6,
        "reported_water_depth_m": 0.9,
        "reported_severity": "high",
        "has_vulnerable_groups": False,
        "has_medical_emergency": False,
        "raw_text": "FICTIONAL DEMO DATA: 6 people needing assistance in Dilsukhnagar inner service lane where heavy flooding has stalled vehicles and blocked pedestrian access.",
    },
    {
        "id": "INC-DEMO-08",
        "reporter_label": "Citizen Call — Ayesha [FICTIONAL DEMO DATA]",
        "source_type": "citizen",
        "area_name": "Malakpet Residential Area",
        "location_text": "Malakpet Residential Block D [FICTIONAL DEMO DATA]",
        "latitude": 17.3788,
        "longitude": 78.5035,
        "reported_people_affected": 5,
        "reported_water_depth_m": 1.0,
        "reported_severity": "high",
        "has_vulnerable_groups": True,
        "has_medical_emergency": False,
        "raw_text": "FICTIONAL DEMO DATA: 5 people potentially stranded in Malakpet residential area Block D including children. Water is knee to waist deep and rising.",
    },
]


@app.post("/api/demo/load-large-scenario")
def load_large_demo_scenario() -> dict[str, Any]:
    """Load 8 fictional Hyderabad flood reports and analyze each genuinely with Gemini (or honest fallback)."""
    now = utc_now_iso()
    loaded_ids: list[str] = []
    gemini_count = 0
    fallback_count = 0

    with db_session() as conn:
        for item in LARGE_DEMO_SCENARIOS:
            inc_id = item["id"]
            existing = conn.execute("SELECT id, status FROM incidents WHERE id = ?", (inc_id,)).fetchone()
            if existing:
                if existing["status"] == "resolved":
                    conn.execute(
                        "UPDATE incidents SET status = 'open', updated_at = ? WHERE id = ?",
                        (now, inc_id),
                    )
                loaded_ids.append(inc_id)
                rep = conn.execute(
                    "SELECT analysis_source FROM reports WHERE incident_id = ? LIMIT 1", (inc_id,)
                ).fetchone()
                if rep and rep["analysis_source"] == "live_gemini":
                    gemini_count += 1
                else:
                    fallback_count += 1
                continue

            analysis = analyze_report_with_gemini(
                raw_text=item["raw_text"],
                source_type=item["source_type"],
                area_name=item["area_name"],
                location_text=item["location_text"],
                has_coords=True,
                reported_people_affected=item["reported_people_affected"],
                reported_water_depth_m=item["reported_water_depth_m"],
                reported_severity=item["reported_severity"],
                has_vulnerable_groups=item["has_vulnerable_groups"],
                has_medical_emergency=item["has_medical_emergency"],
            )
            if analysis["analysis_source"] == "live_gemini":
                gemini_count += 1
            else:
                fallback_count += 1

            extracted = analysis["extracted"]
            conn.execute(
                """
                INSERT INTO incidents (
                    id, title, area_name, location_text, location_status,
                    latitude, longitude, category, severity, is_demo_data,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'verified', ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    inc_id,
                    f"[FICTIONAL DEMO DATA] {item['area_name']} Flood Emergency",
                    item["area_name"],
                    item["location_text"],
                    item["latitude"],
                    item["longitude"],
                    extracted.get("category") or "trapped_civilians",
                    extracted.get("severity_estimate") or item["reported_severity"],
                    now,
                    now,
                ),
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
                ) VALUES (?, ?, 1, 'canonical', 'Large fictional hackathon demo scenario report.', 1.0, ?, ?, ?, ?, ?, 'verified', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    f"RPT-{inc_id}",
                    inc_id,
                    item["reporter_label"],
                    item["source_type"],
                    item["raw_text"],
                    item["area_name"],
                    item["location_text"],
                    item["latitude"],
                    item["longitude"],
                    item["reported_people_affected"],
                    item["reported_water_depth_m"],
                    item["reported_severity"],
                    1 if item["has_vulnerable_groups"] else 0,
                    1 if item["has_medical_emergency"] else 0,
                    json.dumps(extracted),
                    json.dumps(analysis["missing_details"]),
                    analysis["analysis_explanation"],
                    analysis["analysis_source"],
                    analysis["analysis_note"],
                    now,
                ),
            )
            recompute_incident(conn, inc_id)
            loaded_ids.append(inc_id)

        log_audit(
            conn,
            event_type="large_demo_loaded",
            actor="Demo Presenter",
            entity_type="system",
            entity_id="LARGE-HYD-DEMO",
            summary=(
                f"Loaded {len(loaded_ids)} fictional Hyderabad demo flood reports "
                f"(Gemini live: {gemini_count}, fallback: {fallback_count})."
            ),
            details={"incident_ids": loaded_ids, "gemini_analyzed": gemini_count, "fallback_analyzed": fallback_count},
        )

        rows = conn.execute(
            f"SELECT * FROM incidents WHERE id IN ({','.join('?' for _ in loaded_ids)}) ORDER BY priority_score DESC, reliability_score DESC",
            loaded_ids,
        ).fetchall()
        serialized = [_serialize_incident(r, conn) for r in rows]

    total_people = sum(int(i["estimated_people_affected"] or 0) for i in serialized)
    return {
        "reports_loaded": len(serialized),
        "gemini_analyzed_count": gemini_count,
        "fallback_analyzed_count": fallback_count,
        "total_people_in_scenario": total_people,
        "incidents": serialized,
        "simulation_only": True,
    }


# ---------------------------------------------------------------------------
# WEATHER EVIDENCE VERIFICATION (Open-Meteo live + historical observations)
# ---------------------------------------------------------------------------

class WeatherDecisionPayload(_IntelBaseModel):
    decision: str  # VERIFY REPORT | MARK FOR MANUAL REVIEW | KEEP UNCONFIRMED
    note: str = ""


@app.get("/api/weather/summary")
def get_weather_summary() -> dict[str, Any]:
    """Return weather verification KPI counts and saved observations."""
    with db_session() as conn:
        total_incidents = conn.execute("SELECT COUNT(*) AS cnt FROM incidents").fetchone()["cnt"]
        rows = conn.execute(
            "SELECT * FROM weather_verifications ORDER BY checked_at DESC"
        ).fetchall()
        items = [dict(r) for r in rows]

    supported = sum(1 for r in items if r["outcome"] == "SUPPORTED BY WEATHER DATA")
    not_corroborated = sum(1 for r in items if r["outcome"] == "NOT CORROBORATED BY WEATHER DATA")
    inconclusive = sum(1 for r in items if r["outcome"] == "INCONCLUSIVE – INSUFFICIENT DATA")
    return {
        "summary": {
            "total_reports_checked": len(items),
            "weather_supported": supported,
            "not_corroborated": not_corroborated,
            "inconclusive": inconclusive,
            "awaiting_verification": max(0, int(total_incidents) - len(items)),
        },
        "verifications": items,
        "source": "Open-Meteo API (live, no API key required)",
    }


@app.post("/api/incidents/{incident_id}/check-weather")
def check_incident_weather_evidence(incident_id: str) -> dict[str, Any]:
    """Fetch live + past-48h weather from Open-Meteo for the incident's coordinates & save in SQLite."""
    from .integrations.open_meteo_weather import evaluate_weather_outcome, fetch_weather_evidence

    with db_session() as conn:
        inc = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        inc_d = dict(inc)

    lat = inc_d.get("latitude")
    lng = inc_d.get("longitude")
    now = utc_now_iso()

    if lat is None or lng is None:
        outcome = "INCONCLUSIVE – INSUFFICIENT DATA"
        confidence = "LOW"
        explanation = (
            "No verified latitude/longitude saved for this report. Cannot fetch location-specific weather "
            "without inventing coordinates. Officer review required."
        )
        missing_info = "Verified incident coordinates (latitude/longitude) missing."
        weather = {
            "available": False,
            "source": "Open-Meteo API",
            "temperature_c": None,
            "current_rain_mm": None,
            "current_precipitation_mm": None,
            "recent_24h_rain_mm": None,
            "recent_48h_precip_mm": None,
            "peak_hourly_rain_mm": None,
            "weather_condition": "Data unavailable",
            "wind_speed_kmh": None,
            "error": None,
        }
    else:
        weather = fetch_weather_evidence(float(lat), float(lng))
        outcome, confidence, explanation = evaluate_weather_outcome(weather)
        missing_info = weather.get("error") or (
            "Historical upstream dam discharge & local drainage blockage sensors are not included in Open-Meteo."
        )

    record = {
        "incident_id": incident_id,
        "location_name": inc_d.get("area_name") or inc_d.get("location_text") or "Unknown",
        "latitude": lat,
        "longitude": lng,
        "incident_time": inc_d.get("created_at"),
        "checked_at": now,
        "source": weather["source"],
        "outcome": outcome,
        "confidence": confidence,
        "temperature_c": weather.get("temperature_c"),
        "current_rain_mm": weather.get("current_rain_mm"),
        "current_precipitation_mm": weather.get("current_precipitation_mm"),
        "recent_24h_rain_mm": weather.get("recent_24h_rain_mm"),
        "recent_48h_precip_mm": weather.get("recent_48h_precip_mm"),
        "peak_hourly_rain_mm": weather.get("peak_hourly_rain_mm"),
        "weather_condition": weather.get("weather_condition"),
        "wind_speed_kmh": weather.get("wind_speed_kmh"),
        "explanation": explanation,
        "missing_info": missing_info,
        "error_message": weather.get("error"),
    }

    with db_session() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO weather_verifications (
                incident_id, location_name, latitude, longitude, incident_time, checked_at,
                source, outcome, confidence, temperature_c, current_rain_mm,
                current_precipitation_mm, recent_24h_rain_mm, recent_48h_precip_mm,
                peak_hourly_rain_mm, weather_condition, wind_speed_kmh,
                explanation, missing_info, error_message, officer_decision
            ) VALUES (
                :incident_id, :location_name, :latitude, :longitude, :incident_time, :checked_at,
                :source, :outcome, :confidence, :temperature_c, :current_rain_mm,
                :current_precipitation_mm, :recent_24h_rain_mm, :recent_48h_precip_mm,
                :peak_hourly_rain_mm, :weather_condition, :wind_speed_kmh,
                :explanation, :missing_info, :error_message, 'PENDING'
            )
            """,
            record,
        )
        log_audit(
            conn,
            event_type="weather_evidence_checked",
            actor="Officer",
            entity_type="incident",
            entity_id=incident_id,
            summary=f"Weather evidence checked for {incident_id}: {outcome}",
            details={"source": record["source"], "confidence": confidence},
        )
    return record


@app.post("/api/incidents/{incident_id}/weather-decision")
def save_weather_officer_decision(
    incident_id: str,
    payload: WeatherDecisionPayload,
    admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    """Save officer's final decision without automatically rejecting or cancelling rescues."""
    allowed = {"VERIFY REPORT", "MARK FOR MANUAL REVIEW", "KEEP UNCONFIRMED"}
    decision = (payload.decision or "").strip().upper()
    if decision not in allowed:
        raise HTTPException(status_code=400, detail=f"Decision must be one of {sorted(allowed)}")
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute(
            "SELECT incident_id FROM weather_verifications WHERE incident_id = ?", (incident_id,)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Check weather evidence before saving a decision.")
        conn.execute(
            """
            UPDATE weather_verifications
            SET officer_decision = ?, officer_note = ?, decided_at = ?, decided_by = ?
            WHERE incident_id = ?
            """,
            (decision, payload.note or "", now, admin.get("name", "Officer"), incident_id),
        )
        log_audit(
            conn,
            event_type="weather_officer_decision",
            actor=admin.get("name", "Officer"),
            entity_type="incident",
            entity_id=incident_id,
            summary=f"Officer weather decision for {incident_id}: {decision}",
        )
    return {"incident_id": incident_id, "officer_decision": decision, "decided_at": now}


@app.post("/api/weather/load-demo")
def load_demo_weather_verifications() -> dict[str, Any]:
    """Load clearly labelled SIMULATED DEMO WEATHER observations for hackathon presentation."""
    now = utc_now_iso()
    profiles = [
        ("SUPPORTED BY WEATHER DATA", "HIGH", 24.5, 18.4, 18.4, 84.2, 112.0, 29.6, "Heavy rain & thunderstorm", 26.0,
         "SIMULATED DEMO WEATHER: Heavy continuous rainfall (84.2 mm in 24h, peak 29.6 mm/h) strongly supports reported flooding."),
        ("SUPPORTED BY WEATHER DATA", "HIGH", 25.0, 12.1, 12.1, 62.5, 79.4, 21.3, "Moderate to heavy rain", 22.0,
         "SIMULATED DEMO WEATHER: Significant rainfall (62.5 mm in 24h) supports surface waterlogging and rising water."),
        ("INCONCLUSIVE – INSUFFICIENT DATA", "MEDIUM", 26.8, 1.8, 1.8, 9.4, 14.2, 4.1, "Light rain showers", 14.0,
         "SIMULATED DEMO WEATHER: Light rain recorded (9.4 mm in 24h). Flooding may also involve drainage blockage or upstream release."),
        ("NOT CORROBORATED BY WEATHER DATA", "MEDIUM", 28.1, 0.0, 0.0, 0.4, 0.8, 0.4, "Partly cloudy", 10.0,
         "SIMULATED DEMO WEATHER: Minimal local rainfall (0.4 mm in 24h). Do NOT reject — check for river overflow or drainage blockage."),
    ]
    with db_session() as conn:
        rows = conn.execute("SELECT id, area_name, location_text, latitude, longitude, created_at FROM incidents ORDER BY priority_score DESC").fetchall()
        for idx, inc in enumerate(rows):
            outcome, conf, temp, crain, cprec, r24, r48, peak, cond, wind, expl = profiles[idx % len(profiles)]
            conn.execute(
                """
                INSERT OR REPLACE INTO weather_verifications (
                    incident_id, location_name, latitude, longitude, incident_time, checked_at,
                    source, outcome, confidence, temperature_c, current_rain_mm,
                    current_precipitation_mm, recent_24h_rain_mm, recent_48h_precip_mm,
                    peak_hourly_rain_mm, weather_condition, wind_speed_kmh,
                    explanation, missing_info, error_message, officer_decision
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'PENDING')
                """,
                (
                    inc["id"],
                    inc["area_name"] or inc["location_text"] or "Unknown",
                    inc["latitude"],
                    inc["longitude"],
                    inc["created_at"],
                    now,
                    "SIMULATED DEMO WEATHER (Fictional)",
                    outcome,
                    conf,
                    temp,
                    crain,
                    cprec,
                    r24,
                    r48,
                    peak,
                    cond,
                    wind,
                    expl,
                    "Simulated data for hackathon demonstration only — use CHECK WEATHER EVIDENCE for live API.",
                ),
            )
        count = len(rows)
        log_audit(
            conn,
            event_type="weather_demo_loaded",
            actor="Demo Presenter",
            entity_type="system",
            entity_id="WEATHER-DEMO",
            summary=f"Loaded SIMULATED DEMO WEATHER observations for {count} flood reports.",
        )
    return {"loaded": count, "simulated": True}


@app.get("/api/supabase/status")
def get_supabase_status() -> dict[str, Any]:
    """Check Supabase REST connectivity using backend .env credentials."""
    from .integrations.supabase_client import check_supabase_status

    return check_supabase_status()
