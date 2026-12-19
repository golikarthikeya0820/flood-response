"""SQLite database setup and parameterized query helpers."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

from .config import get_database_path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    area_name TEXT NOT NULL,
    location_text TEXT,
    location_status TEXT NOT NULL CHECK(location_status IN ('verified', 'approximate', 'unknown')),
    latitude REAL,
    longitude REAL,
    category TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('critical', 'high', 'medium', 'low', 'unknown')),
    estimated_people_affected INTEGER NOT NULL DEFAULT 0,
    water_depth_m REAL,
    has_vulnerable_groups INTEGER NOT NULL DEFAULT 0,
    has_medical_emergency INTEGER NOT NULL DEFAULT 0,
    priority_score REAL NOT NULL DEFAULT 0,
    priority_breakdown_json TEXT NOT NULL DEFAULT '[]',
    reliability_score REAL NOT NULL DEFAULT 0,
    reliability_breakdown_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'open',
    has_contradiction INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    missing_details_json TEXT NOT NULL DEFAULT '[]',
    ai_summary TEXT,
    ai_source TEXT NOT NULL DEFAULT 'fallback_rule_based',
    needs_boat INTEGER NOT NULL DEFAULT 0,
    needs_team INTEGER NOT NULL DEFAULT 1,
    is_demo_data INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL,
    is_canonical INTEGER NOT NULL DEFAULT 0,
    link_type TEXT NOT NULL CHECK(link_type IN ('canonical', 'duplicate', 'corroborating', 'contradictory')),
    link_reason TEXT NOT NULL DEFAULT '',
    similarity_score REAL,
    reporter_label TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK(source_type IN ('official_sensor', 'emergency_helpline', 'field_team', 'citizen', 'social_media')),
    raw_text TEXT NOT NULL,
    area_name TEXT,
    location_text TEXT,
    location_status TEXT NOT NULL CHECK(location_status IN ('verified', 'approximate', 'unknown')),
    latitude REAL,
    longitude REAL,
    reported_people_affected INTEGER,
    reported_water_depth_m REAL,
    reported_severity TEXT,
    has_vulnerable_groups INTEGER NOT NULL DEFAULT 0,
    has_medical_emergency INTEGER NOT NULL DEFAULT 0,
    extracted_json TEXT NOT NULL DEFAULT '{}',
    missing_details_json TEXT NOT NULL DEFAULT '[]',
    analysis_explanation TEXT NOT NULL DEFAULT '',
    analysis_source TEXT NOT NULL DEFAULT 'fallback_rule_based',
    analysis_note TEXT NOT NULL DEFAULT '',
    is_demo_data INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS contradictions (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL,
    report_a_id TEXT NOT NULL,
    report_b_id TEXT NOT NULL,
    conflict_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    report_a_value TEXT NOT NULL,
    report_b_value TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'unresolved' CHECK(status IN ('unresolved', 'acknowledged')),
    created_at TEXT NOT NULL,
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE,
    FOREIGN KEY (report_a_id) REFERENCES reports(id) ON DELETE CASCADE,
    FOREIGN KEY (report_b_id) REFERENCES reports(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS resources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    resource_type TEXT NOT NULL CHECK(resource_type IN ('boat', 'team')),
    base_name TEXT NOT NULL,
    base_lat REAL NOT NULL,
    base_lng REAL NOT NULL,
    capacity_people INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('available', 'busy', 'proposed', 'dispatched', 'unavailable')),
    assigned_incident_id TEXT,
    notes TEXT NOT NULL DEFAULT '',
    is_demo_data INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS allocations (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL,
    resource_ids_json TEXT NOT NULL,
    resource_names_json TEXT NOT NULL,
    distance_km REAL,
    priority_score_at_proposal REAL NOT NULL,
    reliability_score_at_proposal REAL NOT NULL,
    rationale TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending_approval', 'approved', 'rejected', 'completed')),
    officer_name TEXT,
    officer_note TEXT,
    tracking_status TEXT NOT NULL DEFAULT 'none' CHECK(tracking_status IN ('none', 'en_route', 'arrived', 'completed')),
    sim_started_at TEXT,
    sim_duration_seconds INTEGER NOT NULL DEFAULT 24,
    arrived_at TEXT,
    leg_start_lat REAL,
    leg_start_lng REAL,
    onboard_people INTEGER NOT NULL DEFAULT 0,
    transport_shelter_id TEXT,
    transport_status TEXT NOT NULL DEFAULT 'none',
    dropoff_recorded INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS shelters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    area_name TEXT NOT NULL,
    location_text TEXT,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    total_capacity INTEGER NOT NULL,
    current_occupancy INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'nearly_full', 'full', 'closed')),
    notes TEXT NOT NULL DEFAULT '',
    is_demo_data INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shelter_checkins (
    id TEXT PRIMARY KEY,
    shelter_id TEXT NOT NULL,
    allocation_id TEXT NOT NULL,
    incident_id TEXT NOT NULL,
    people_dropped_off INTEGER NOT NULL,
    occupancy_before INTEGER NOT NULL,
    occupancy_after INTEGER NOT NULL,
    officer_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (shelter_id) REFERENCES shelters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS intelligence_records (
    id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    original_report_id TEXT NOT NULL,
    description TEXT NOT NULL,
    received_at TEXT NOT NULL,
    location_name TEXT,
    latitude REAL,
    longitude REAL,
    rainfall_mm REAL,
    water_level_m REAL,
    people_affected INTEGER,
    source_url TEXT,
    verification_status TEXT NOT NULL DEFAULT 'unverified',
    is_warning INTEGER NOT NULL DEFAULT 0,
    is_demo_data INTEGER NOT NULL DEFAULT 0,
    duplicate_status TEXT NOT NULL DEFAULT 'unique',
    source_reliability TEXT NOT NULL DEFAULT 'unverified',
    ai_classification TEXT,
    action_status TEXT NOT NULL DEFAULT 'new',
    action_reason TEXT,
    merged_into_id TEXT,
    published_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    mobile TEXT UNIQUE,
    email TEXT UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('citizen', 'admin')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS weather_verifications (
    incident_id TEXT PRIMARY KEY,
    location_name TEXT,
    latitude REAL,
    longitude REAL,
    incident_time TEXT,
    checked_at TEXT NOT NULL,
    source TEXT NOT NULL,
    outcome TEXT NOT NULL,
    confidence TEXT NOT NULL,
    temperature_c REAL,
    current_rain_mm REAL,
    current_precipitation_mm REAL,
    recent_24h_rain_mm REAL,
    recent_48h_precip_mm REAL,
    peak_hourly_rain_mm REAL,
    weather_condition TEXT,
    wind_speed_kmh REAL,
    explanation TEXT NOT NULL,
    missing_info TEXT,
    error_message TEXT,
    officer_decision TEXT NOT NULL DEFAULT 'PENDING',
    officer_note TEXT,
    decided_at TEXT,
    decided_by TEXT,
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS water_sensors (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    area_name TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    water_depth_cm REAL NOT NULL DEFAULT 0,
    critical_threshold_cm REAL NOT NULL DEFAULT 120,
    status TEXT NOT NULL DEFAULT 'online' CHECK(status IN ('online', 'offline')),
    severity TEXT NOT NULL DEFAULT 'LOW' CHECK(severity IN ('LOW', 'MODERATE', 'HIGH', 'CRITICAL')),
    is_simulated INTEGER NOT NULL DEFAULT 1,
    river_discharge_m3s REAL,
    data_source TEXT NOT NULL DEFAULT 'simulated',
    last_updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS call_requests (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    mobile TEXT NOT NULL,
    location_text TEXT,
    latitude REAL,
    longitude REAL,
    description TEXT NOT NULL,
    people_count INTEGER NOT NULL DEFAULT 1,
    has_vulnerable_groups INTEGER NOT NULL DEFAULT 0,
    has_medical_emergency INTEGER NOT NULL DEFAULT 0,
    priority TEXT NOT NULL DEFAULT 'HIGH' CHECK(priority IN ('CRITICAL', 'HIGH', 'MODERATE', 'LOW')),
    priority_reason TEXT NOT NULL DEFAULT '',
    ai_source TEXT NOT NULL DEFAULT 'fallback_rule_based',
    status TEXT NOT NULL DEFAULT 'NEW' CHECK(status IN ('NEW', 'REVIEWING', 'CONTACTED', 'RESOLVED')),
    linked_incident_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rescue_stops (
    id TEXT PRIMARY KEY,
    allocation_id TEXT NOT NULL,
    stop_order INTEGER NOT NULL,
    source_incident_id TEXT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    area_name TEXT NOT NULL,
    location_text TEXT,
    location_status TEXT NOT NULL CHECK(location_status IN ('verified', 'approximate', 'unknown')),
    latitude REAL,
    longitude REAL,
    people_count INTEGER NOT NULL DEFAULT 0,
    severity TEXT NOT NULL CHECK(severity IN ('critical', 'high', 'medium', 'low', 'unknown')),
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('pending_approval', 'approved', 'rejected', 'arrived', 'completed')),
    detour_distance_km REAL NOT NULL DEFAULT 0,
    added_eta_seconds INTEGER NOT NULL DEFAULT 0,
    ai_summary TEXT NOT NULL DEFAULT '',
    ai_source TEXT NOT NULL DEFAULT 'fallback_rule_based',
    ai_recommendation TEXT NOT NULL DEFAULT '',
    can_safely_add INTEGER NOT NULL DEFAULT 1,
    is_more_critical INTEGER NOT NULL DEFAULT 0,
    officer_name TEXT,
    officer_note TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    completed_at TEXT,
    FOREIGN KEY (allocation_id) REFERENCES allocations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT,
    summary TEXT NOT NULL,
    details_json TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reports_incident ON reports(incident_id);
CREATE INDEX IF NOT EXISTS idx_contradictions_incident ON contradictions(incident_id);
CREATE INDEX IF NOT EXISTS idx_allocations_incident ON allocations(incident_id);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or get_database_path()
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Generator[sqlite3.Connection, None, None]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        # Safe idempotent migration for pre-existing SQLite databases
        existing_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(allocations)").fetchall()
        }
        migrations = [
            ("tracking_status", "TEXT NOT NULL DEFAULT 'none'"),
            ("sim_started_at", "TEXT"),
            ("sim_duration_seconds", "INTEGER NOT NULL DEFAULT 24"),
            ("arrived_at", "TEXT"),
            ("leg_start_lat", "REAL"),
            ("leg_start_lng", "REAL"),
            ("onboard_people", "INTEGER NOT NULL DEFAULT 0"),
            ("transport_shelter_id", "TEXT"),
            ("transport_status", "TEXT NOT NULL DEFAULT 'none'"),
            ("dropoff_recorded", "INTEGER NOT NULL DEFAULT 0"),
            ("live_gps_lat", "REAL"),
            ("live_gps_lng", "REAL"),
            ("live_gps_accuracy_m", "REAL"),
            ("live_gps_updated_at", "TEXT"),
            ("live_gps_active", "INTEGER NOT NULL DEFAULT 0"),
            ("tracking_mode", "TEXT NOT NULL DEFAULT 'simulated'"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE allocations ADD COLUMN {col_name} {col_def}")

        # Safe idempotent migration for rescue_stops.source_incident_id
        stop_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(rescue_stops)").fetchall()
        }
        if stop_cols and "source_incident_id" not in stop_cols:
            conn.execute("ALTER TABLE rescue_stops ADD COLUMN source_incident_id TEXT")

        # Safe idempotent migration for reports.submitted_by_user_id
        rep_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(reports)").fetchall()
        }
        if rep_cols and "submitted_by_user_id" not in rep_cols:
            conn.execute("ALTER TABLE reports ADD COLUMN submitted_by_user_id TEXT")

        # Safe idempotent migration for water_sensors live feed columns
        sn_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(water_sensors)").fetchall()
        }
        if sn_cols:
            if "river_discharge_m3s" not in sn_cols:
                conn.execute("ALTER TABLE water_sensors ADD COLUMN river_discharge_m3s REAL")
            if "data_source" not in sn_cols:
                conn.execute("ALTER TABLE water_sensors ADD COLUMN data_source TEXT NOT NULL DEFAULT 'simulated'")

        # Safe idempotent migration to allow 'busy' in resources.status CHECK constraint
        res_tbl = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resources'"
        ).fetchone()
        if res_tbl and "'busy'" not in (res_tbl["sql"] or ""):
            conn.executescript(
                """
                PRAGMA foreign_keys = OFF;
                CREATE TABLE resources_new (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    resource_type TEXT NOT NULL CHECK(resource_type IN ('boat', 'team')),
                    base_name TEXT NOT NULL,
                    base_lat REAL NOT NULL,
                    base_lng REAL NOT NULL,
                    capacity_people INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('available', 'busy', 'proposed', 'dispatched', 'unavailable')),
                    assigned_incident_id TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    is_demo_data INTEGER NOT NULL DEFAULT 1
                );
                INSERT INTO resources_new (
                    id, name, resource_type, base_name, base_lat, base_lng,
                    capacity_people, status, assigned_incident_id, notes, is_demo_data
                )
                SELECT
                    id, name, resource_type, base_name, base_lat, base_lng,
                    capacity_people, status, assigned_incident_id, notes, is_demo_data
                FROM resources;
                DROP TABLE resources;
                ALTER TABLE resources_new RENAME TO resources;
                PRAGMA foreign_keys = ON;
                """
            )
        # Idempotent migrations for multi-channel intelligence_records columns
        intel_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(intelligence_records)").fetchall()
        }
        intel_migrations = [
            ("duplicate_status", "TEXT NOT NULL DEFAULT 'unique'"),
            ("source_reliability", "TEXT NOT NULL DEFAULT 'unverified'"),
            ("ai_classification", "TEXT"),
            ("action_status", "TEXT NOT NULL DEFAULT 'new'"),
            ("action_reason", "TEXT"),
            ("merged_into_id", "TEXT"),
            ("published_at", "TEXT"),
            ("updated_at", "TEXT"),
        ]
        for col_name, col_def in intel_migrations:
            if col_name not in intel_cols:
                conn.execute(f"ALTER TABLE intelligence_records ADD COLUMN {col_name} {col_def}")


def log_audit(
    conn: sqlite3.Connection,
    event_type: str,
    actor: str,
    entity_type: str,
    entity_id: str | None,
    summary: str,
    details: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs (event_type, actor, entity_type, entity_id, summary, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_type,
            actor,
            entity_type,
            entity_id,
            summary,
            json.dumps(details) if details is not None else None,
            utc_now_iso(),
        ),
    )


def parse_json_field(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default
