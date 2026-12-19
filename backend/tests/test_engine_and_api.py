"""Automated tests for FloodResponseAI deterministic engine and FastAPI endpoints."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import init_db
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "test_floodresponse.db"
    monkeypatch.setenv("DATABASE_PATH", str(test_db))
    monkeypatch.setenv("GEMINI_API_KEY", "")  # Ensure tests run offline and verify fallback honestly
    init_db(test_db)
    with TestClient(app) as c:
        login = c.post(
            "/api/auth/admin/login",
            json={"email": "admin@floodresponse.local", "password": "AdminDemo@123"},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        c.post("/api/demo/reset")
        yield c


def test_health_hides_api_key_and_reports_fallback_honestly(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["simulation_only"] is True
    assert body["gemini_configured"] is False
    assert body["gemini_mode"] == "fallback_rule_based"
    assert "api_key" not in str(body).lower()


def test_seed_contains_duplicates_contradictions_and_unknown_locations(client: TestClient):
    stats = client.get("/api/dashboard").json()
    assert stats["total_incidents"] == 8
    assert stats["total_reports"] == 11
    assert stats["duplicates_linked"] >= 1
    assert stats["location_unknown"] == 2
    assert stats["contradictions_incidents"] >= 1
    assert stats["fleet"]["boat"]["total"] == 4
    assert stats["fleet"]["team"]["total"] == 5

    # Unknown-location incidents must have NULL lat/lng (never invented!)
    unknowns = client.get("/api/incidents?location_filter=unknown").json()
    assert len(unknowns) == 2
    for inc in unknowns:
        assert inc["latitude"] is None
        assert inc["longitude"] is None

    # Contradictory incident keeps BOTH reports visible and catches all conflict types
    detail = client.get("/api/incidents/INC-HYD-002").json()
    assert detail["has_contradiction"] is True
    assert len(detail["reports"]) == 2
    conflict_types = {c["conflict_type"] for c in detail["contradictions"]}
    assert "severity_mismatch" in conflict_types
    assert "water_depth_mismatch" in conflict_types
    assert "people_count_mismatch" in conflict_types
    assert "access_status_mismatch" in conflict_types

    # Sensor + helpline corroboration on INC-HYD-003 must NOT trigger a false conflict
    chaderghat = client.get("/api/incidents/INC-HYD-003").json()
    assert chaderghat["has_contradiction"] is False
    assert chaderghat["reliability_score"] >= 75


def test_submit_report_without_location_never_invents_coords(client: TestClient):
    payload = {
        "reporter_label": "Citizen Test Caller",
        "source_type": "citizen",
        "raw_text": "6 people stuck near a tea stall in some flooded lane, water knee deep 0.6m.",
        "area_name": "Uppal",
    }
    res = client.post("/api/reports", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert body["analysis_source"] == "fallback_rule_based"
    assert body["incident"]["location_status"] == "unknown"
    assert body["incident"]["latitude"] is None
    assert body["incident"]["longitude"] is None
    assert body["incident"]["status"] == "needs_location_verification"


def test_duplicate_report_is_linked_not_deleted(client: TestClient):
    before_detail = client.get("/api/incidents/INC-HYD-001").json()
    before_count = len(before_detail["reports"])

    res = client.post(
        "/api/reports",
        json={
            "reporter_label": "Second Neighbor Call",
            "source_type": "citizen",
            "raw_text": "14 residents trapped on first floor in Moosarambagh Lane 4 near the bridge, elderly citizens, water 1.8m deep, road blocked.",
            "area_name": "Moosarambagh",
            "latitude": 17.3714,
            "longitude": 78.5151,
            "location_is_verified": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["linked_to_existing"] is True
    assert body["incident"]["id"] == "INC-HYD-001"
    assert body["link_type"] == "duplicate"

    after_detail = client.get("/api/incidents/INC-HYD-001").json()
    assert len(after_detail["reports"]) == before_count + 1


def test_contradictory_report_triggers_flag_and_stays_visible(client: TestClient):
    res = client.post(
        "/api/reports",
        json={
            "reporter_label": "Passing Motorist",
            "source_type": "citizen",
            "raw_text": "Old Alwal lakeside road Block B is completely clear and dry, road open for traffic, 0.1m water.",
            "area_name": "Alwal",
            "latitude": 17.5031,
            "longitude": 78.5081,
            "reported_people_affected": 0,
            "reported_water_depth_m": 0.1,
            "reported_severity": "low",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["incident"]["id"] == "INC-HYD-006"
    assert body["incident"]["has_contradiction"] is True

    detail = client.get("/api/incidents/INC-HYD-006").json()
    assert len(detail["reports"]) == 2
    assert len(detail["contradictions"]) >= 1


def test_allocation_excludes_unknown_and_requires_officer_approval(client: TestClient):
    # Propose allocations
    prop = client.post("/api/allocations/propose?actor=Officer%20Priya").json()
    assert len(prop["proposals_created"]) >= 1

    # Ensure unknown-location incidents were strictly excluded
    skipped_ids = {s["incident_id"] for s in prop["skipped_incidents"]}
    assert "INC-HYD-005" in skipped_ids
    assert "INC-HYD-008" in skipped_ids

    # Check nothing is dispatched before approval
    allocs = client.get("/api/allocations").json()
    assert all(a["status"] == "pending_approval" for a in allocs)
    resources = client.get("/api/resources").json()
    assert all(r["status"] != "dispatched" for r in resources)

    # Approve first proposal
    first_id = allocs[0]["id"]
    appr = client.post(
        f"/api/allocations/{first_id}/approve",
        json={"officer_name": "Officer Priya", "decision_note": "Confirmed via radio."},
    )
    assert appr.status_code == 200
    assert appr.json()["status"] == "approved"

    # Reject second proposal and verify resources return to available
    if len(allocs) >= 2:
        second_id = allocs[1]["id"]
        second_res_ids = set(allocs[1]["resource_ids"])
        rej = client.post(
            f"/api/allocations/{second_id}/reject",
            json={"officer_name": "Officer Priya", "decision_note": "Hold for field confirmation."},
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "rejected"
        after_res = client.get("/api/resources").json()
        for r in after_res:
            if r["id"] in second_res_ids:
                assert r["status"] == "available"

    # Verify audit trail records actions
    logs = client.get("/api/audit-logs").json()
    event_types = {l["event_type"] for l in logs}
    assert "allocation_proposed" in event_types
    assert "allocation_approved" in event_types


def test_verify_location_makes_unknown_incident_eligible_for_map(client: TestClient):
    res = client.post(
        "/api/incidents/INC-HYD-005/verify-location",
        json={
            "officer_name": "Officer Rao",
            "area_name": "LB Nagar",
            "location_text": "Behind old water tank, Street 3, LB Nagar",
            "latitude": 17.3472,
            "longitude": 78.5504,
            "verification_note": "Caller called back and confirmed landmark.",
        },
    )
    assert res.status_code == 200
    updated = res.json()
    assert updated["location_status"] == "verified"
    assert updated["latitude"] == pytest.approx(17.3472)
    assert updated["status"] == "open"


def test_live_simulated_tracking_multiple_dispatches_and_arrival(client: TestClient):
    # No active tracking before officer approval
    initial = client.get("/api/tracking").json()
    assert initial["simulation_only"] is True
    assert initial["dispatches"] == []

    # Generate proposals
    client.post("/api/allocations/propose?actor=Officer%20Priya")
    allocs = client.get("/api/allocations").json()
    assert len(allocs) >= 2

    # Approve TWO simultaneous simulated dispatches
    first_id, second_id = allocs[0]["id"], allocs[1]["id"]
    first_res_ids = set(allocs[0]["resource_ids"])

    r1 = client.post(
        f"/api/allocations/{first_id}/approve",
        json={"officer_name": "Officer Priya", "decision_note": "Dispatch boat 1."},
    )
    r2 = client.post(
        f"/api/allocations/{second_id}/approve",
        json={"officer_name": "Officer Priya", "decision_note": "Dispatch boat 2."},
    )
    assert r1.status_code == 200 and r1.json()["tracking_status"] == "en_route"
    assert r2.status_code == 200 and r2.json()["tracking_status"] == "en_route"
    assert r1.json()["sim_duration_seconds"] >= 15

    tracking = client.get("/api/tracking").json()
    assert len(tracking["dispatches"]) == 2
    ids = {d["allocation_id"] for d in tracking["dispatches"]}
    assert ids == {first_id, second_id}
    for d in tracking["dispatches"]:
        assert d["simulation_only"] is True
        assert d["incident_lat"] is not None
        assert d["incident_lng"] is not None
        assert len(d["resources"]) >= 1
        assert d["resources"][0]["base_lat"] is not None

    # Mark first dispatch arrived twice (must be idempotent!)
    arr1 = client.post(f"/api/allocations/{first_id}/arrived").json()
    arr2 = client.post(f"/api/allocations/{first_id}/arrived").json()
    assert arr1["tracking_status"] == "arrived" and arr1["already_arrived"] is False
    assert arr2["tracking_status"] == "arrived" and arr2["already_arrived"] is True

    # Ensure second dispatch is still independently en_route
    tracking_mid = client.get("/api/tracking").json()["dispatches"]
    status_by_id = {d["allocation_id"]: d["tracking_status"] for d in tracking_mid}
    assert status_by_id[first_id] == "arrived"
    assert status_by_id[second_id] == "en_route"

    # Complete first dispatch -> releases boat & team back to available and clears it from /api/tracking
    comp = client.post(
        f"/api/allocations/{first_id}/complete",
        json={"officer_name": "Officer Priya"},
    )
    assert comp.status_code == 200
    assert comp.json()["status"] == "completed"

    after_tracking = client.get("/api/tracking").json()["dispatches"]
    assert len(after_tracking) == 1
    assert after_tracking[0]["allocation_id"] == second_id

    resources = client.get("/api/resources").json()
    for r in resources:
        if r["id"] in first_res_ids:
            assert r["status"] == "available"
            assert r["assigned_incident_id"] is None

    # Audit log must contain exactly ONE simulated_unit_arrived event for first_id
    logs = client.get("/api/audit-logs").json()
    arrived_logs = [
        l for l in logs if l["event_type"] == "simulated_unit_arrived" and l["entity_id"] == first_id
    ]
    assert len(arrived_logs) == 1


def test_full_demo_mode_single_incident_flow(client: TestClient):
    # Dashboard exposes estimated_people_needing_help
    before_stats = client.get("/api/dashboard").json()
    assert before_stats["estimated_people_needing_help"] > 0

    # Step 1-2: Fictional citizen submits Banjara Hills flood report
    sub = client.post(
        "/api/reports",
        json={
            "reporter_label": "Demo Citizen — Suresh [FICTIONAL]",
            "source_type": "emergency_helpline",
            "raw_text": (
                "FICTIONAL DEMO: A residential area is experiencing heavy flooding. "
                "Water is rising (about 1.6m), roads are blocked, and 15 people may be "
                "trapped on the first floor including elderly residents."
            ),
            "area_name": "Banjara Hills",
            "location_text": "Road 12 Low-Lying Residential Block [FICTIONAL DEMO]",
            "latitude": 17.4126,
            "longitude": 78.4480,
            "location_is_verified": True,
            "reported_people_affected": 15,
            "reported_water_depth_m": 1.6,
            "reported_severity": "critical",
            "has_vulnerable_groups": True,
        },
    ).json()
    assert sub["linked_to_existing"] is False
    demo_inc_id = sub["incident"]["id"]
    assert sub["incident"]["severity"] == "critical"
    assert sub["incident"]["estimated_people_affected"] == 15

    # Dashboard people counter increased by 15
    after_stats = client.get("/api/dashboard").json()
    assert after_stats["estimated_people_needing_help"] == before_stats["estimated_people_needing_help"] + 15

    # Step 6: Targeted Rescue Plan only creates a plan for THIS demo report
    prop = client.post(
        f"/api/allocations/propose?actor=Demo%20Officer&incident_id={demo_inc_id}"
    ).json()
    assert len(prop["proposals_created"]) == 1
    created = prop["proposals_created"][0]
    assert created["incident_id"] == demo_inc_id
    assert created["estimated_travel_time_sec"] >= 15
    alloc_id = created["allocation_id"]
    res_ids = {r["id"] for r in created["resources"]}

    # Step 7: Officer approves simulated dispatch
    appr = client.post(
        f"/api/allocations/{alloc_id}/approve",
        json={"officer_name": "Demo Officer", "decision_note": "Approved in Demo Mode."},
    ).json()
    assert appr["tracking_status"] == "en_route"

    # Step 8-9: Tracking shows unit en route, then arrival persists
    tr = client.get("/api/tracking").json()["dispatches"]
    assert len(tr) == 1 and tr[0]["allocation_id"] == alloc_id
    arr = client.post(f"/api/allocations/{alloc_id}/arrived").json()
    assert arr["tracking_status"] == "arrived"

    # Step 10: Complete rescue & free boat and team
    comp = client.post(
        f"/api/allocations/{alloc_id}/complete",
        json={"officer_name": "Demo Officer"},
    ).json()
    assert comp["status"] == "completed"
    assert client.get("/api/tracking").json()["dispatches"] == []
    for r in client.get("/api/resources").json():
        if r["id"] in res_ids:
            assert r["status"] == "available"


def test_rescue_fleet_availability_busy_and_mission_lifecycle(client: TestClient):
    # 1. Start: all 4 boats & 5 teams AVAILABLE
    res_list = {r["id"]: r for r in client.get("/api/resources").json()}
    assert res_list["BOAT-01"]["display_status"] == "AVAILABLE"
    assert res_list["TEAM-01"]["display_status"] == "AVAILABLE"
    counts = client.get("/api/dashboard").json()["fleet_counts"]
    assert counts["available_boats"] == 4
    assert counts["busy_boats"] == 0
    assert counts["mission_boats"] == 0
    assert counts["available_teams"] == 5
    assert counts["busy_teams"] == 0
    assert counts["mission_teams"] == 0

    # Manual BUSY toggle works independently for boats & teams
    b_busy = client.post(
        "/api/resources/BOAT-01/status",
        json={"status": "busy", "officer_name": "Officer Priya", "note": "Refueling."},
    )
    assert b_busy.status_code == 200
    assert b_busy.json()["display_status"] == "BUSY"
    assert b_busy.json()["status"] == "busy"

    counts = client.get("/api/dashboard").json()["fleet_counts"]
    assert counts["available_boats"] == 3
    assert counts["busy_boats"] == 1
    assert counts["available_teams"] == 5  # unaffected!

    # BUSY boat must NEVER be allocated to any incident
    prop_while_busy = client.post(
        "/api/allocations/propose?actor=Officer%20Priya"
    ).json()
    for p in prop_while_busy["proposals_created"]:
        assert all(r["id"] != "BOAT-01" for r in p["resources"])

    # Clean reset before full mission lock/release test
    client.post("/api/demo/reset")

    # Independent manual BUSY on TEAM-01, then back to AVAILABLE
    t_busy = client.post(
        "/api/resources/TEAM-01/status",
        json={"status": "busy", "officer_name": "Officer Priya"},
    )
    assert t_busy.status_code == 200 and t_busy.json()["display_status"] == "BUSY"
    t_avail = client.post(
        "/api/resources/TEAM-01/status",
        json={"status": "available", "officer_name": "Officer Priya"},
    )
    assert t_avail.status_code == 200 and t_avail.json()["display_status"] == "AVAILABLE"

    # 2. Propose & approve a rescue on INC-HYD-001
    prop = client.post(
        "/api/allocations/propose?actor=Officer%20Priya&incident_id=INC-HYD-001"
    ).json()
    alloc = prop["proposals_created"][0]
    alloc_id = alloc["allocation_id"]
    assigned_ids = {r["id"] for r in alloc["resources"]}

    # While reserved in pending plan, manual toggle must be rejected (409)
    any_assigned = next(iter(assigned_ids))
    blocked_reserved = client.post(
        f"/api/resources/{any_assigned}/status",
        json={"status": "busy", "officer_name": "Officer Priya"},
    )
    assert blocked_reserved.status_code == 409

    # 3. Officer approves -> both assigned boat & team change to ON A MISSION
    appr = client.post(
        f"/api/allocations/{alloc_id}/approve",
        json={"officer_name": "Officer Priya", "decision_note": "Approved."},
    )
    assert appr.status_code == 200

    mid_res = {r["id"]: r for r in client.get("/api/resources").json()}
    for rid in assigned_ids:
        assert mid_res[rid]["status"] == "dispatched"
        assert mid_res[rid]["display_status"] == "ON A MISSION"
        assert mid_res[rid]["can_toggle_status"] is False

    mid_counts = client.get("/api/dashboard").json()["fleet_counts"]
    assert mid_counts["mission_boats"] == 1
    assert mid_counts["mission_teams"] == 1

    # Manual override to AVAILABLE while ON A MISSION must be FORBIDDEN (409)
    for rid in assigned_ids:
        blocked = client.post(
            f"/api/resources/{rid}/status",
            json={"status": "available", "officer_name": "Officer Priya"},
        )
        assert blocked.status_code == 409

    # 4. Other incidents CANNOT use ON A MISSION resources
    other_prop = client.post(
        "/api/allocations/propose?actor=Officer%20Priya&incident_id=INC-HYD-003"
    ).json()
    other_assigned = {r["id"] for r in other_prop["proposals_created"][0]["resources"]}
    assert assigned_ids.isdisjoint(other_assigned)

    # 5-6. Complete rescue -> BOTH automatically return to AVAILABLE
    comp = client.post(
        f"/api/allocations/{alloc_id}/complete",
        json={"officer_name": "Officer Priya"},
    )
    assert comp.status_code == 200

    after_res = {r["id"]: r for r in client.get("/api/resources").json()}
    for rid in assigned_ids:
        assert after_res[rid]["status"] == "available"
        assert after_res[rid]["display_status"] == "AVAILABLE"
        assert after_res[rid]["can_toggle_status"] is True

    # 7. Can now be allocated to another incident
    # Mark all other boats busy so only the newly freed boat can serve INC-HYD-006
    freed_boat_id = next(rid for rid in assigned_ids if rid.startswith("BOAT-"))
    for b_id in ["BOAT-01", "BOAT-02", "BOAT-03", "BOAT-04"]:
        if b_id != freed_boat_id:
            st = client.post(
                f"/api/resources/{b_id}/status",
                json={"status": "busy", "officer_name": "Officer Priya"},
            )
            # Some boats may already be reserved for INC-HYD-003 — only require non-404
            assert st.status_code in {200, 409}

    re_prop = client.post(
        "/api/allocations/propose?actor=Officer%20Priya&incident_id=INC-HYD-006"
    ).json()
    re_boat_ids = {
        r["id"] for r in re_prop["proposals_created"][0]["resources"] if r["resource_type"] == "boat"
    }
    assert freed_boat_id in re_boat_ids

    # Audit history records manual status changes, dispatches, and completions
    events = {l["event_type"] for l in client.get("/api/audit-logs").json()}
    assert "resource_marked_busy" in events
    assert "resource_marked_available" in events
    assert "allocation_approved" in events
    assert "allocation_completed" in events


def test_en_route_rescue_multiple_stops_and_safety_guards(client: TestClient):
    # Launch a fictional mission (INC-HYD-006: HIGH severity, 6 people)
    prop = client.post(
        "/api/allocations/propose?actor=Officer%20Priya&incident_id=INC-HYD-006"
    ).json()
    alloc_id = prop["proposals_created"][0]["allocation_id"]
    assigned_ids = {r["id"] for r in prop["proposals_created"][0]["resources"]}
    client.post(
        f"/api/allocations/{alloc_id}/approve",
        json={"officer_name": "Officer Priya", "decision_note": "Start mission."},
    )

    # 1. Unknown-location stop must be blocked from approval (409)
    unk = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/analyze",
        json={
            "description": "Someone waving near a shop, exact location unknown.",
            "area_name": "Unknown Spot",
            "people_count": 2,
            "severity": "high",
            "officer_name": "Officer Priya",
        },
    ).json()
    assert unk["stop"]["location_status"] == "unknown"
    assert unk["stop"]["can_safely_add"] is False
    blk = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/{unk['stop']['id']}/approve",
        json={"officer_name": "Officer Priya"},
    )
    assert blk.status_code == 409

    # Rejecting the unknown stop leaves route unchanged
    rej = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/{unk['stop']['id']}/reject",
        json={"officer_name": "Officer Priya", "decision_note": "No verified coords."},
    )
    assert rej.status_code == 200

    # 2. Report Stop 1 MORE CRITICAL than original (CRITICAL vs HIGH)
    s1 = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/analyze",
        json={
            "description": "3 people stranded on rooftop with medical oxygen emergency.",
            "area_name": "Panjagutta",
            "latitude": 17.4240,
            "longitude": 78.4508,
            "location_is_verified": True,
            "people_count": 3,
            "severity": "critical",
            "officer_name": "Officer Priya",
        },
    ).json()
    assert s1["stop"]["is_more_critical"] is True
    assert s1["detour_distance_km"] > 0

    # Approve Stop 1
    ap1 = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/{s1['stop']['id']}/approve",
        json={"officer_name": "Officer Priya", "decision_note": "Added stop 1."},
    )
    assert ap1.status_code == 200

    # 3. Report & approve Stop 2 (multiple stops supported!)
    s2 = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/analyze",
        json={
            "description": "2 stranded commuters near bus stop.",
            "area_name": "Somajiguda",
            "latitude": 17.4212,
            "longitude": 78.4590,
            "location_is_verified": True,
            "people_count": 2,
            "severity": "high",
            "officer_name": "Officer Priya",
        },
    ).json()
    ap2 = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/{s2['stop']['id']}/approve",
        json={"officer_name": "Officer Priya", "decision_note": "Added stop 2."},
    )
    assert ap2.status_code == 200

    # Tracking shows next destination is Stop 1 and total_stops_count == 3
    tr = client.get("/api/tracking").json()["dispatches"][0]
    assert tr["next_destination"]["type"] == "en_route"
    assert tr["next_destination"]["stop_id"] == s1["stop"]["id"]
    assert tr["total_stops_count"] == 3

    # Cannot complete the entire mission while approved en-route stops remain!
    blocked_comp = client.post(
        f"/api/allocations/{alloc_id}/complete",
        json={"officer_name": "Officer Priya"},
    )
    assert blocked_comp.status_code == 409

    # Complete Stop 1 -> continues to Stop 2, boat & team STILL ON A MISSION
    c1 = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/{s1['stop']['id']}/complete",
        json={"officer_name": "Officer Priya"},
    ).json()
    assert c1["mission_still_active"] is True
    assert c1["remaining_en_route_stops"] == 1
    assert c1["next_destination"] == "Somajiguda"

    mid_res = {r["id"]: r for r in client.get("/api/resources").json()}
    for rid in assigned_ids:
        assert mid_res[rid]["display_status"] == "ON A MISSION"

    # Complete Stop 2 -> continues to original Alwal destination
    c2 = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/{s2['stop']['id']}/complete",
        json={"officer_name": "Officer Priya"},
    ).json()
    assert c2["mission_still_active"] is True
    assert c2["remaining_en_route_stops"] == 0
    assert c2["next_destination"] == "Alwal"

    # Now complete entire mission -> BOTH boat & team return to AVAILABLE!
    final_comp = client.post(
        f"/api/allocations/{alloc_id}/complete",
        json={"officer_name": "Officer Priya"},
    )
    assert final_comp.status_code == 200
    after_res = {r["id"]: r for r in client.get("/api/resources").json()}
    for rid in assigned_ids:
        assert after_res[rid]["display_status"] == "AVAILABLE"

    # Verify full audit trail
    events = {l["event_type"] for l in client.get("/api/audit-logs").json()}
    for expected in [
        "en_route_stop_reported",
        "en_route_ai_analyzed",
        "en_route_stop_approved",
        "en_route_stop_rejected",
        "en_route_stop_completed",
        "route_updated",
        "allocation_completed",
    ]:
        assert expected in events


def test_ai_route_discovery_real_db_and_multiple_stops(client: TestClient):
    # Submit a REAL citizen report near Nampally (3 potentially stranded people, HIGH)
    nampally = client.post(
        "/api/reports",
        json={
            "reporter_label": "Citizen Call — Ramesh [FICTIONAL]",
            "source_type": "citizen",
            "raw_text": "3 people are stranded near Nampally station road as water is rising and the road is blocked.",
            "area_name": "Nampally",
            "location_text": "Nampally Station Road [FICTIONAL]",
            "latitude": 17.3885,
            "longitude": 78.4810,
            "location_is_verified": True,
            "reported_people_affected": 3,
            "reported_water_depth_m": 1.0,
            "reported_severity": "high",
        },
    ).json()["incident"]
    namp_id = nampally["id"]

    # Submit a second nearby report near Koti (with verified coords) for IGNORE test
    koti_verified = client.post(
        "/api/reports",
        json={
            "reporter_label": "Citizen Call — Farhan [FICTIONAL]",
            "source_type": "citizen",
            "raw_text": "2 commuters waiting on flooded step near Koti medical college bus stop.",
            "area_name": "Koti",
            "location_text": "Koti Bus Stop [FICTIONAL]",
            "latitude": 17.3818,
            "longitude": 78.4840,
            "location_is_verified": True,
            "reported_people_affected": 2,
            "reported_water_depth_m": 0.7,
            "reported_severity": "medium",
        },
    ).json()["incident"]
    koti_id = koti_verified["id"]

    # Propose & approve Moosarambagh rescue (INC-HYD-001)
    prop = client.post(
        "/api/allocations/propose?actor=Officer%20Priya&incident_id=INC-HYD-001"
    ).json()["proposals_created"][0]
    alloc_id = prop["allocation_id"]
    assigned_ids = {r["id"] for r in prop["resources"]}
    client.post(
        f"/api/allocations/{alloc_id}/approve",
        json={"officer_name": "Officer Priya", "decision_note": "Dispatched to Moosarambagh."},
    )

    # Scan along route passing through Mehdipatnam -> Moosarambagh (0.8 km from Nampally!)
    disc = client.get(
        f"/api/allocations/{alloc_id}/discover-nearby?max_distance_km=2.0&current_lat=17.3950&current_lng=78.4312"
    ).json()
    found_ids = {r["incident_id"] for r in disc["recommendations"]}

    # Must discover REAL Nampally & Koti reports
    assert namp_id in found_ids
    assert koti_id in found_ids
    # Must EXCLUDE original incident (INC-HYD-001) & unknown-location incidents (INC-HYD-005, INC-HYD-008)
    assert "INC-HYD-001" not in found_ids
    assert "INC-HYD-005" not in found_ids
    assert "INC-HYD-008" not in found_ids

    namp_rec = next(r for r in disc["recommendations"] if r["incident_id"] == namp_id)
    assert namp_rec["distance_from_route_km"] <= 1.0
    assert namp_rec["analysis"]["are_people_trapped"] is True
    assert namp_rec["analysis"]["water_rising"] is True
    assert namp_rec["analysis"]["roads_blocked"] is True
    assert namp_rec["analysis"]["suitable_to_add"] is True

    # Approve adding Nampally as an additional stop
    add_res = client.post(
        f"/api/allocations/{alloc_id}/discover-nearby/{namp_id}/add",
        json={
            "officer_name": "Officer Priya",
            "decision_note": "Approve Nampally stop.",
            "current_lat": 17.3950,
            "current_lng": 78.4312,
        },
    )
    assert add_res.status_code == 200
    stop_id = add_res.json()["stop_id"]

    # Nampally incident is now dispatched (cannot be double-allocated)
    assert client.get(f"/api/incidents/{namp_id}").json()["status"] == "dispatched"

    # Ignore Koti recommendation
    ign = client.post(
        f"/api/allocations/{alloc_id}/discover-nearby/{koti_id}/ignore",
        json={"officer_name": "Officer Priya", "decision_note": "Skip low urgency."},
    )
    assert ign.status_code == 200

    # Re-scan must NOT return duplicates (neither added Nampally nor ignored Koti!)
    disc_after = client.get(
        f"/api/allocations/{alloc_id}/discover-nearby?max_distance_km=2.0&current_lat=17.3950&current_lng=78.4312"
    ).json()
    after_ids = {r["incident_id"] for r in disc_after["recommendations"]}
    assert namp_id not in after_ids
    assert koti_id not in after_ids

    # Complete Nampally stop -> Nampally incident becomes resolved, boat continues to Moosarambagh!
    comp_stop = client.post(
        f"/api/allocations/{alloc_id}/en-route-stops/{stop_id}/complete",
        json={"officer_name": "Officer Priya"},
    ).json()
    assert comp_stop["next_destination"] == "Moosarambagh"
    assert client.get(f"/api/incidents/{namp_id}").json()["status"] == "resolved"

    # Boat & team remain ON A MISSION until Moosarambagh is completed
    mid_res = {r["id"]: r for r in client.get("/api/resources").json()}
    for rid in assigned_ids:
        assert mid_res[rid]["display_status"] == "ON A MISSION"

    # Complete final Moosarambagh mission -> BOTH boat & team return to AVAILABLE!
    final_c = client.post(
        f"/api/allocations/{alloc_id}/complete",
        json={"officer_name": "Officer Priya"},
    )
    assert final_c.status_code == 200
    end_res = {r["id"]: r for r in client.get("/api/resources").json()}
    for rid in assigned_ids:
        assert end_res[rid]["display_status"] == "AVAILABLE"

    events = {l["event_type"] for l in client.get("/api/audit-logs").json()}
    assert "en_route_discovery_approved" in events
    assert "en_route_recommendation_ignored" in events
    assert "route_updated" in events
    assert "en_route_stop_completed" in events
    assert "allocation_completed" in events


def test_safe_shelter_recommendation_transport_and_dropoff(client: TestClient):
    # 1. Verify 4 seeded fictional Hyderabad safe shelters
    sh_data = client.get("/api/shelters").json()
    assert len(sh_data["shelters"]) == 4
    assert sh_data["summary"]["total_people_in_shelters"] == 32 + 45 + 18 + 10
    assert sh_data["summary"]["open_shelters"] == 4

    # 2. Dispatch Moosarambagh rescue (INC-HYD-001)
    prop = client.post(
        "/api/allocations/propose?actor=Officer%20Priya&incident_id=INC-HYD-001"
    ).json()["proposals_created"][0]
    alloc_id = prop["allocation_id"]
    assigned_ids = {r["id"] for r in prop["resources"]}
    client.post(
        f"/api/allocations/{alloc_id}/approve",
        json={"officer_name": "Officer Priya"},
    )

    # 3. Recommend nearest OPEN shelter with room for 15 people
    rec = client.post(
        f"/api/allocations/{alloc_id}/recommend-shelter",
        json={"onboard_people": 15},
    ).json()
    assert rec["recommended_shelter"] is not None
    sh_id = rec["recommended_shelter"]["id"]
    occ_before = rec["recommended_shelter"]["current_occupancy"]
    assert rec["recommended_shelter"]["available_capacity"] >= 15

    # 4. Start shelter transport -> TRANSPORTING PEOPLE, 15 onboard, units stay ON A MISSION
    tr_start = client.post(
        f"/api/allocations/{alloc_id}/start-shelter-transport",
        json={"shelter_id": sh_id, "onboard_people": 15, "officer_name": "Officer Priya"},
    )
    assert tr_start.status_code == 200
    assert tr_start.json()["transport_status"] == "transporting"
    assert tr_start.json()["onboard_people"] == 15

    # Premature release via /complete must be blocked (409)
    premature = client.post(
        f"/api/allocations/{alloc_id}/complete",
        json={"officer_name": "Officer Priya"},
    )
    assert premature.status_code == 409

    # Tracking shows next destination is the shelter with 15 onboard
    live = client.get("/api/tracking").json()["dispatches"][0]
    assert live["next_destination"]["type"] == "shelter"
    assert live["onboard_people"] == 15

    # 5. Drop off & register 15 people -> shelter headcount +15, onboard 0, units AVAILABLE
    drop = client.post(
        f"/api/allocations/{alloc_id}/shelter-dropoff",
        json={"officer_name": "Officer Priya"},
    )
    assert drop.status_code == 200
    assert drop.json()["people_dropped_off"] == 15
    assert drop.json()["occupancy_before"] == occ_before
    assert drop.json()["occupancy_after"] == occ_before + 15
    assert drop.json()["onboard_people"] == 0

    # Double drop-off prevented (409)
    dup_drop = client.post(
        f"/api/allocations/{alloc_id}/shelter-dropoff",
        json={"officer_name": "Officer Priya"},
    )
    assert dup_drop.status_code == 409

    # Boat & team released back to AVAILABLE
    res_map = {r["id"]: r for r in client.get("/api/resources").json()}
    for rid in assigned_ids:
        assert res_map[rid]["display_status"] == "AVAILABLE"

    # Dashboard total updated
    after_sh = client.get("/api/shelters").json()
    assert after_sh["summary"]["total_people_in_shelters"] == 32 + 45 + 18 + 10 + 15

    # Reset Demo restores original shelter counts
    client.post("/api/demo/reset")
    reset_sh = client.get("/api/shelters").json()
    assert reset_sh["summary"]["total_people_in_shelters"] == 32 + 45 + 18 + 10


def test_multi_source_intelligence_status_and_demo_feed(client: TestClient):
    # Status must report unconfigured channels honestly (never pretend connected)
    st = client.get("/api/intelligence/status").json()
    by_src = {i["source"]: i for i in st["integrations"]}
    assert by_src["website_reports"]["status"] == "connected"
    assert by_src["imd_weather"]["status"] in {"not_configured", "configured"}
    assert "IMD_API_KEY" in by_src["imd_weather"]["env_vars"]
    assert "TELEGRAM_BOT_TOKEN" in by_src["telegram_bot"]["env_vars"]
    assert "X_BEARER_TOKEN" in by_src["x_twitter"]["env_vars"]
    assert "NEWS_API_KEY" in by_src["news"]["env_vars"]

    # Load clearly labelled fictional multi-channel demo records
    ld = client.post("/api/intelligence/load-demo-sources").json()
    assert ld["loaded"] == 20
    assert ld["is_demo_data"] is True

    feed = client.get("/api/intelligence/feed").json()["records"]
    assert len(feed) == 20
    assert all(r["is_demo_data"] is True for r in feed)
    sources = {r["source_name"] for r in feed}
    assert {
        "imd_weather",
        "cwc_flood",
        "telegram_bot",
        "authorised_sensor",
        "x_twitter",
        "news",
    } == sources
    # Verify exact per-source counts
    assert sum(1 for r in feed if r["source_name"] == "x_twitter") == 5
    assert sum(1 for r in feed if r["source_name"] == "news") == 4
    assert sum(1 for r in feed if r["source_name"] == "telegram_bot") == 4
    assert sum(1 for r in feed if r["source_name"] in {"imd_weather", "cwc_flood"}) == 3
    assert sum(1 for r in feed if r["source_name"] == "authorised_sensor") == 4
    # Re-loading must not create duplicates
    client.post("/api/intelligence/load-demo-sources")
    assert len(client.get("/api/intelligence/feed").json()["records"]) == 20
    # Reset removes ONLY demo records
    rst = client.post("/api/intelligence/reset-demo-sources").json()
    assert rst["deleted"] == 20
    assert len(client.get("/api/intelligence/feed").json()["records"]) == 0

    # Refresh runs cleanly without crashing
    ref = client.post("/api/intelligence/refresh")
    assert ref.status_code == 200


def test_rbac_citizen_and_admin_permissions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "test_rbac.db"
    monkeypatch.setenv("DATABASE_PATH", str(test_db))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    init_db(test_db)

    with TestClient(app) as c:
        # 1. Anonymous Emergency SOS report MUST succeed without login
        sos = c.post(
            "/api/reports",
            json={
                "reporter_label": "Anonymous Caller",
                "source_type": "citizen",
                "raw_text": "Flood water rising near street corner, 2 people need help.",
                "area_name": "Kukatpally",
            },
        )
        assert sos.status_code == 200

        # 2. Unauthenticated access to admin endpoint -> 401
        unauth = c.post("/api/allocations/propose")
        assert unauth.status_code == 401

        # 3. Citizen registers & logs in
        reg = c.post(
            "/api/auth/citizen/register",
            json={"name": "Suresh Kumar", "mobile": "9876543210", "password": "SafePassword1"},
        )
        assert reg.status_code == 200
        assert reg.json()["user"]["role"] == "citizen"

        cit_login = c.post(
            "/api/auth/citizen/login",
            json={"name": "Suresh Kumar", "mobile": "9876543210"},
        )
        assert cit_login.status_code == 200
        cit_headers = {"Authorization": f"Bearer {cit_login.json()['access_token']}"}

        # Citizen can submit a report linked to their account and see it in /api/my/reports
        rep = c.post(
            "/api/reports",
            headers=cit_headers,
            json={
                "reporter_label": "Suresh Kumar",
                "source_type": "citizen",
                "raw_text": "Water entering ground floor near my home in Uppal, 4 people need rescue.",
                "area_name": "Uppal",
            },
        )
        assert rep.status_code == 200
        my_reps = c.get("/api/my/reports", headers=cit_headers).json()
        assert len(my_reps) == 1
        assert my_reps[0]["area_name"] == "Uppal"

        # 4. Citizen is BLOCKED from admin APIs -> 403 Forbidden
        assert c.post("/api/allocations/propose", headers=cit_headers).status_code == 403
        assert c.post("/api/resources/BOAT-01/status", headers=cit_headers, json={"status": "busy"}).status_code == 403
        assert c.post("/api/demo/reset", headers=cit_headers).status_code == 403

        # 5. Admin logs in and can access admin APIs
        adm_login = c.post(
            "/api/auth/admin/login",
            json={"email": "admin@floodresponse.local", "password": "AdminDemo@123"},
        )
        assert adm_login.status_code == 200
        assert adm_login.json()["user"]["role"] == "admin"
        adm_headers = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}
        assert c.get("/api/auth/me", headers=adm_headers).json()["role"] == "admin"
        assert c.post("/api/allocations/propose", headers=adm_headers).status_code == 200


def test_live_smartphone_gps_tracking_and_auth(client: TestClient):
    # Dispatch an active mission
    prop = client.post(
        "/api/allocations/propose?actor=Officer%20Priya&incident_id=INC-HYD-001"
    ).json()["proposals_created"][0]
    alloc_id = prop["allocation_id"]
    client.post(f"/api/allocations/{alloc_id}/approve", json={"officer_name": "Officer Priya"})

    # Send real GPS coordinate update from authorized admin
    gps_res = client.post(
        f"/api/allocations/{alloc_id}/gps/update",
        json={"latitude": 17.3812, "longitude": 78.4955, "accuracy_m": 12.5},
    )
    assert gps_res.status_code == 200
    body = gps_res.json()
    assert body["tracking_mode"] == "live_gps"
    assert body["live_gps_active"] is True
    assert body["distance_remaining_km"] is not None

    # /api/tracking reflects the exact real GPS coordinate
    tr = client.get("/api/tracking").json()["dispatches"][0]
    assert tr["live_gps_active"] is True
    assert tr["live_gps_lat"] == pytest.approx(17.3812)
    assert tr["live_gps_lng"] == pytest.approx(78.4955)
    assert tr["simulation_only"] is False

    # Stopping GPS reverts cleanly to simulated mode
    st = client.post(f"/api/allocations/{alloc_id}/gps/stop").json()
    assert st["live_gps_active"] is False
    assert st["tracking_mode"] == "simulated"

    # Completing mission ensures GPS is stopped
    client.post(f"/api/allocations/{alloc_id}/gps/update", json={"latitude": 17.3720, "longitude": 78.5140})
    client.post(f"/api/allocations/{alloc_id}/complete", json={"officer_name": "Officer Priya"})
    assert client.get("/api/tracking").json()["dispatches"] == []


def test_combined_report_and_sensor_priority_conflict_detection(client: TestClient):
    # Register a LOW/STABLE online sensor right next to Banjara Hills
    sn = client.post(
        "/api/sensors",
        json={
            "name": "Banjara Low Sensor",
            "area_name": "Banjara Hills",
            "latitude": 17.4126,
            "longitude": 78.4480,
            "water_depth_cm": 5.0,
            "critical_threshold_cm": 120.0,
            "status": "online",
            "is_simulated": True,
        },
    )
    assert sn.status_code == 200

    # Submit a CRITICAL citizen report at the same location
    rep = client.post(
        "/api/reports",
        json={
            "reporter_label": "Citizen Test",
            "source_type": "citizen",
            "raw_text": "10 people trapped in deep flood water in Banjara Hills, road blocked.",
            "area_name": "Banjara Hills",
            "latitude": 17.4126,
            "longitude": 78.4480,
            "location_is_verified": True,
            "reported_people_affected": 10,
            "reported_water_depth_m": 1.6,
            "reported_severity": "critical",
        },
    ).json()["incident"]

    detail = client.get(f"/api/incidents/{rep['id']}").json()
    # Human safety MUST keep priority CRITICAL despite LOW sensor reading!
    assert detail["ai_rescue_priority"] == "CRITICAL"
    assert detail["sensor_conflict"] is True
    assert detail["sensor_conflict_reason"] is not None
    assert detail["nearest_sensor"]["name"] == "Banjara Low Sensor"


def test_distant_sensor_not_treated_as_conflict_or_local_evidence(client: TestClient):
    # Submit a CRITICAL report in Gachibowli (~7.85+ km from seeded city sensors)
    rep = client.post(
        "/api/reports",
        json={
            "reporter_label": "Citizen Gachibowli",
            "source_type": "citizen",
            "raw_text": "8 people trapped in heavy flooding in Gachibowli.",
            "area_name": "Gachibowli",
            "latitude": 17.4401,
            "longitude": 78.3489,
            "location_is_verified": True,
            "reported_people_affected": 8,
            "reported_severity": "critical",
        },
    ).json()["incident"]

    detail = client.get(f"/api/incidents/{rep['id']}").json()
    assert detail["ai_rescue_priority"] == "CRITICAL"
    assert detail["sensor_conflict"] is False
    assert detail["sensor_based_risk"] == "INSUFFICIENT SENSOR DATA"
    assert detail["sensor_data_reliability"] == "NO NEARBY SENSOR – LOCAL CONDITIONS UNVERIFIED"
    assert detail["nearest_sensor"]["distance_km"] > 2.0
    assert "complete" not in detail["recommended_officer_action"].lower()


def test_open_email_login_any_length_and_no_password(tmp_path: Path, monkeypatch):
    test_db = tmp_path / "test_open_email.db"
    monkeypatch.setenv("DATABASE_PATH", str(test_db))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    init_db(test_db)

    with TestClient(app) as c:
        # Long Gmail (> 20 chars) previously failed with 422
        long_mail = "karthikeyagoli.hackathon.demo@gmail.com"
        r1 = c.post("/api/auth/citizen/login", json={"name": "", "mobile": long_mail})
        assert r1.status_code == 200
        u1 = r1.json()["user"]
        assert u1["role"] == "citizen"
        assert u1["mobile"] == long_mail

        # Mixed-case resolves to the same citizen account
        r2 = c.post("/api/auth/citizen/login", json={"email": long_mail.upper()})
        assert r2.status_code == 200
        assert r2.json()["user"]["id"] == u1["id"]

        # Short email (< 8 chars) also works
        r3 = c.post("/api/auth/citizen/login", json={"mobile": "a@b.co"})
        assert r3.status_code == 200
        assert r3.json()["user"]["mobile"] == "a@b.co"

        # Register without password works and re-register logs in cleanly instead of 409
        reg1 = c.post("/api/auth/citizen/register", json={"email": "newfriend@gmail.com"})
        assert reg1.status_code == 200
        reg2 = c.post("/api/auth/citizen/register", json={"email": "newfriend@gmail.com"})
        assert reg2.status_code == 200
        assert reg2.json()["user"]["id"] == reg1.json()["user"]["id"]

        # Arbitrary email with NO password logs into Admin and can hit admin endpoints
        adm = c.post("/api/auth/admin/login", json={"email": "any.judge.reviewer@gmail.com"})
        assert adm.status_code == 200
        assert adm.json()["user"]["role"] == "admin"
        headers = {"Authorization": f"Bearer {adm.json()['access_token']}"}
        assert c.post("/api/allocations/propose", headers=headers).status_code == 200
