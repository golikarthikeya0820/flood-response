"""Structured report extraction using the official google-genai SDK.

If GEMINI_API_KEY is not configured or an API error occurs, this module falls back
transparently to a deterministic rule-based extractor and explicitly labels the result
as `fallback_rule_based` so the UI never pretends Gemini ran when it did not.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .config import get_gemini_api_key, get_gemini_model

KNOWN_HYDERABAD_AREAS = [
    "Moosarambagh",
    "Tolichowki",
    "Nadeem Colony",
    "Chaderghat",
    "Musi",
    "Kukatpally",
    "LB Nagar",
    "Alwal",
    "Begumpet",
    "Malakpet",
    "Amberpet",
    "Saroornagar",
    "Secunderabad",
    "Charminar",
    "Mehdipatnam",
    "Banjara Hills",
    "Jubilee Hills",
    "Gachibowli",
    "Madhapur",
    "Dilsukhnagar",
    "Uppal",
    "Ameerpet",
    "Somajiguda",
    "Miyapur",
    "Attapur",
    "Hussain Sagar",
    "Balkampet",
    "Himayatnagar",
]


def _clamp_severity(value: str | None) -> str:
    allowed = {"critical", "high", "medium", "low", "unknown"}
    v = (value or "").strip().lower()
    return v if v in allowed else "unknown"


def _extract_people_count(text: str) -> int | None:
    patterns = [
        r"\b(\d{1,4})\s+(?:people|persons|residents|civilians|citizens|families|stranded|trapped|adults|children|kids|elderly|workers)\b",
        r"\b(?:about|approx\.?|around|nearly|over|at least)\s+(\d{1,4})\b",
        r"\b(\d{1,4})\s+(?:stuck|marooned|missing)\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            count = int(match.group(1))
            if "families" in match.group(0).lower() or "family" in match.group(0).lower():
                return min(count * 4, 2000)
            return count
    return None


def _extract_water_depth_m(text: str) -> float | None:
    lower = text.lower()
    meter_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)\b", lower)
    if meter_match:
        return round(float(meter_match.group(1)), 2)

    feet_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|foot)\b", lower)
    if feet_match:
        return round(float(feet_match.group(1)) * 0.3048, 2)

    if any(k in lower for k in ["rooftop", "roof top", "second floor", "1st floor", "submerged house", "neck deep", "neck-deep"]):
        return 2.0
    if any(k in lower for k in ["chest deep", "chest-deep", "chest level"]):
        return 1.5
    if any(k in lower for k in ["waist deep", "waist-deep", "waist level"]):
        return 1.0
    if any(k in lower for k in ["knee deep", "knee-deep", "knee level"]):
        return 0.5
    if any(k in lower for k in ["ankle deep", "ankle-deep", "ankle level", "shallow"]):
        return 0.15
    if any(k in lower for k in ["dry", "receded", "water gone", "no flooding", "cleared"]):
        return 0.0
    return None


def _extract_access_status(text: str) -> str:
    lower = text.lower()
    blocked_terms = ["blocked", "impassable", "cut off", "submerged", "closed", "cannot pass", "no access", "washed out", "trapped"]
    clear_terms = ["road clear", "clear now", "open for traffic", "passable", "receded", "drained", "dry", "normal traffic", "no longer flooded"]
    has_blocked = any(re.search(rf"\b{re.escape(t)}\b", lower) for t in blocked_terms)
    has_clear = any(re.search(rf"\b{re.escape(t)}\b", lower) for t in clear_terms)
    if has_clear and not has_blocked:
        return "clear"
    if has_blocked and not has_clear:
        return "blocked"
    return "unknown"


def _extract_area_clue(text: str) -> str | None:
    lower = text.lower()
    for area in KNOWN_HYDERABAD_AREAS:
        if area.lower() in lower:
            return area
    return None


def _infer_category(text: str, has_medical: bool, people_count: int | None, water_depth: float | None) -> str:
    lower = text.lower()
    if has_medical:
        return "medical_emergency"
    if any(k in lower for k in ["trapped", "stranded", "rooftop", "marooned", "rescue"]):
        return "trapped_civilians"
    if any(k in lower for k in ["rising fast", "river", "overflow", "breach", "wall collapse", "electric", "transformer"]):
        return "rising_water"
    if any(k in lower for k in ["road", "underpass", "traffic", "stalled", "waterlogging", "flyover"]):
        return "road_flooding"
    if people_count and people_count > 0 and (water_depth or 0) >= 0.8:
        return "trapped_civilians"
    return "unverified_claim"


def fallback_extract_report(
    raw_text: str,
    area_name: str | None = None,
    location_text: str | None = None,
    has_coords: bool = False,
    reported_people_affected: int | None = None,
    reported_water_depth_m: float | None = None,
    reported_severity: str | None = None,
    has_vulnerable_groups: bool = False,
    has_medical_emergency: bool = False,
    reason_note: str = "GEMINI_API_KEY is not set in backend .env; used transparent rule-based fallback extractor.",
) -> dict[str, Any]:
    """Deterministic keyword/regex extractor used when Gemini is unavailable."""
    lower = raw_text.lower()

    extracted_people = reported_people_affected if reported_people_affected is not None else _extract_people_count(raw_text)
    extracted_depth = reported_water_depth_m if reported_water_depth_m is not None else _extract_water_depth_m(raw_text)
    vulnerable = has_vulnerable_groups or any(
        k in lower for k in ["elderly", "senior", "old age", "child", "children", "baby", "infant", "pregnant", "disabled", "wheelchair", "kids"]
    )
    medical = has_medical_emergency or any(
        k in lower for k in ["medical", "oxygen", "insulin", "diabetic", "heart", "injured", "bleeding", "ambulance", "dialysis", "unconscious", "sick"]
    )

    if reported_severity and _clamp_severity(reported_severity) != "unknown":
        severity = _clamp_severity(reported_severity)
    elif any(k in lower for k in ["critical", "life-threatening", "drowning", "rooftop", "swept away", "collapsed", "urgent rescue"]):
        severity = "critical"
    elif (extracted_depth is not None and extracted_depth >= 1.5) or (medical and (extracted_people or 0) > 0):
        severity = "critical"
    elif any(k in lower for k in ["trapped", "stranded", "chest", "waist", "rising fast", "evacuate", "serious", "severe"]):
        severity = "high"
    elif any(k in lower for k in ["ankle", "receded", "clear", "minor", "slow traffic", "puddle"]):
        severity = "low"
    elif any(k in lower for k in ["knee", "underpass", "stalled", "waterlogging", "flooded road"]):
        severity = "medium"
    else:
        severity = "unknown"

    area_clue = (area_name or "").strip() or _extract_area_clue(raw_text) or _extract_area_clue(location_text or "")
    access_status = _extract_access_status(raw_text)
    category = _infer_category(raw_text, medical, extracted_people, extracted_depth)

    missing_details: list[str] = []
    if not has_coords:
        missing_details.append("Verified GPS coordinates missing (location excluded from map & dispatch)")
    if not area_clue and not (location_text or "").strip():
        missing_details.append("Specific neighborhood or street landmark missing")
    if extracted_people is None:
        missing_details.append("Estimated count of people affected not stated")
    if extracted_depth is None:
        missing_details.append("Water depth or rising trend not specified")
    if severity == "unknown":
        missing_details.append("Clear severity indicators not found in report")
    if not any(k in lower for k in ["phone", "contact", "call", "unit", "building", "house", "floor", "apartment", "landmark", "near", "beside"]):
        missing_details.append("Exact building/floor or responder contact landmark missing")

    summary_parts = []
    if severity != "unknown":
        summary_parts.append(f"{severity.upper()} severity clue")
    if extracted_people is not None:
        summary_parts.append(f"~{extracted_people} people mentioned")
    if extracted_depth is not None:
        summary_parts.append(f"water depth ~{extracted_depth}m")
    if medical:
        summary_parts.append("medical urgency flagged")
    if vulnerable:
        summary_parts.append("vulnerable group mentioned")
    if not has_coords:
        summary_parts.append("NO verified coordinates (held for verification)")

    explanation = (
        "Rule-based extraction scanned the report text for people count, water depth terms, "
        "medical/vulnerable keywords, road access cues, and Hyderabad area names. "
        "Coordinates were NEVER guessed."
    )
    if missing_details:
        explanation += f" Identified {len(missing_details)} missing detail(s) requiring verification."

    return {
        "extracted": {
            "category": category,
            "severity_estimate": severity,
            "people_affected_estimate": extracted_people,
            "water_depth_m_estimate": extracted_depth,
            "has_vulnerable_groups": vulnerable,
            "has_medical_emergency": medical,
            "area_clue": area_clue,
            "access_status": access_status,
            "summary": " | ".join(summary_parts) if summary_parts else "Unstructured flood report submitted; details require officer verification.",
        },
        "missing_details": missing_details,
        "analysis_explanation": explanation,
        "analysis_source": "fallback_rule_based",
        "analysis_note": reason_note,
    }


def analyze_report_with_gemini(
    raw_text: str,
    source_type: str,
    area_name: str | None = None,
    location_text: str | None = None,
    has_coords: bool = False,
    reported_people_affected: int | None = None,
    reported_water_depth_m: float | None = None,
    reported_severity: str | None = None,
    has_vulnerable_groups: bool = False,
    has_medical_emergency: bool = False,
) -> dict[str, Any]:
    """Use official google-genai SDK when GEMINI_API_KEY is present; otherwise fallback cleanly."""
    api_key = get_gemini_api_key()
    model_name = get_gemini_model()

    if not api_key:
        return fallback_extract_report(
            raw_text=raw_text,
            area_name=area_name,
            location_text=location_text,
            has_coords=has_coords,
            reported_people_affected=reported_people_affected,
            reported_water_depth_m=reported_water_depth_m,
            reported_severity=reported_severity,
            has_vulnerable_groups=has_vulnerable_groups,
            has_medical_emergency=has_medical_emergency,
        )

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)

        system_instruction = (
            "You are a cautious emergency-operations report extraction assistant for a fictional hackathon "
            "simulation in Hyderabad. Extract ONLY facts stated or strongly implied in the report text. "
            "NEVER invent GPS coordinates, phone numbers, or claim unverified reports are true. "
            "Explicitly list missing details an officer must verify. "
            "Return valid JSON only matching the requested schema."
        )

        prompt = (
            f"Analyze this incoming flood report:\n"
            f"- Source type: {source_type}\n"
            f"- User-entered area name: {area_name or 'None provided'}\n"
            f"- User-entered location text: {location_text or 'None provided'}\n"
            f"- Verified GPS coordinates provided: {'Yes' if has_coords else 'No (DO NOT invent coordinates)'}\n"
            f"- User-entered people affected: {reported_people_affected if reported_people_affected is not None else 'Not provided'}\n"
            f"- User-entered water depth (m): {reported_water_depth_m if reported_water_depth_m is not None else 'Not provided'}\n"
            f"- User-entered severity: {reported_severity or 'Not provided'}\n"
            f"- Report text: {raw_text}\n\n"
            "Return JSON with exact keys:\n"
            "{\n"
            '  "category": "trapped_civilians|medical_emergency|rising_water|road_flooding|infrastructure_risk|unverified_claim",\n'
            '  "severity_estimate": "critical|high|medium|low|unknown",\n'
            '  "people_affected_estimate": integer or null,\n'
            '  "water_depth_m_estimate": number or null,\n'
            '  "has_vulnerable_groups": boolean,\n'
            '  "has_medical_emergency": boolean,\n'
            '  "area_clue": string or null,\n'
            '  "access_status": "blocked|clear|unknown",\n'
            '  "summary": "concise factual 1-sentence summary without claiming unverified facts are true",\n'
            '  "missing_details": ["list of concrete missing details"],\n'
            '  "explanation": "2-sentence explanation of what was extracted and what uncertainty remains"\n'
            "}"
        )

        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.1,
                response_mime_type="application/json",
            ),
        )

        parsed = json.loads(response.text or "{}")
        missing = parsed.get("missing_details") or []
        if not isinstance(missing, list):
            missing = [str(missing)]
        if not has_coords and not any("coord" in m.lower() or "gps" in m.lower() or "location" in m.lower() for m in missing):
            missing.insert(0, "Verified GPS coordinates missing (excluded from map & dispatch)")

        extracted = {
            "category": str(parsed.get("category") or "unverified_claim"),
            "severity_estimate": _clamp_severity(parsed.get("severity_estimate")),
            "people_affected_estimate": (
                reported_people_affected
                if reported_people_affected is not None
                else (int(parsed["people_affected_estimate"]) if parsed.get("people_affected_estimate") is not None else None)
            ),
            "water_depth_m_estimate": (
                reported_water_depth_m
                if reported_water_depth_m is not None
                else (float(parsed["water_depth_m_estimate"]) if parsed.get("water_depth_m_estimate") is not None else None)
            ),
            "has_vulnerable_groups": bool(has_vulnerable_groups or parsed.get("has_vulnerable_groups")),
            "has_medical_emergency": bool(has_medical_emergency or parsed.get("has_medical_emergency")),
            "area_clue": (area_name or "").strip() or parsed.get("area_clue"),
            "access_status": str(parsed.get("access_status") or _extract_access_status(raw_text)),
            "summary": str(parsed.get("summary") or "Gemini extracted structured fields from report text."),
        }

        return {
            "extracted": extracted,
            "missing_details": [str(item) for item in missing][:10],
            "analysis_explanation": str(parsed.get("explanation") or "Structured extraction performed by Google Gemini API."),
            "analysis_source": "live_gemini",
            "analysis_note": f"Analyzed live via official google-genai SDK ({model_name}).",
        }
    except Exception as exc:
        return fallback_extract_report(
            raw_text=raw_text,
            area_name=area_name,
            location_text=location_text,
            has_coords=has_coords,
            reported_people_affected=reported_people_affected,
            reported_water_depth_m=reported_water_depth_m,
            reported_severity=reported_severity,
            has_vulnerable_groups=has_vulnerable_groups,
            has_medical_emergency=has_medical_emergency,
            reason_note=f"Gemini API call failed ({type(exc).__name__}); transparently fell back to deterministic rule-based extractor.",
        )


def analyze_en_route_stop_with_gemini(
    description: str,
    area_name: str,
    location_status: str,
    people_count: int,
    reported_severity: str | None,
    original_severity: str,
    original_people: int,
    detour_distance_km: float,
    total_boat_capacity: int,
    already_assigned_people: int,
) -> dict[str, Any]:
    """Analyze whether an additional rescue stop can safely be added to an active journey.

    Uses the official google-genai SDK when GEMINI_API_KEY is configured, otherwise
    runs transparent deterministic rules and clearly labels the source as fallback.
    """
    sev_rank = {"unknown": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
    has_coords = location_status != "unknown"
    inferred_people = people_count if people_count > 0 else (_extract_people_count(description) or 0)
    lower = description.lower()

    if reported_severity and _clamp_severity(reported_severity) != "unknown":
        inferred_sev = _clamp_severity(reported_severity)
    elif any(k in lower for k in ["critical", "drowning", "rooftop", "medical", "oxygen", "unconscious"]):
        inferred_sev = "critical"
    elif any(k in lower for k in ["stranded", "trapped", "urgent", "rising", "elderly", "children", "baby"]):
        inferred_sev = "high"
    elif any(k in lower for k in ["knee", "minor", "slow", "waterlogging"]):
        inferred_sev = "medium"
    else:
        inferred_sev = "high" if inferred_people > 0 else "unknown"

    immediate_needed = inferred_sev in {"critical", "high"} or any(
        k in lower for k in ["trapped", "stranded", "urgent", "help", "rising", "medical"]
    )
    is_more_critical = sev_rank.get(inferred_sev, 0) > sev_rank.get(original_severity, 0)
    capacity_ok = total_boat_capacity <= 0 or (already_assigned_people + inferred_people <= total_boat_capacity)

    # Hard safety gates (deterministic regardless of AI opinion!)
    if not has_coords:
        can_safely_add = False
        fallback_rec = (
            "Do NOT add to the navigation route yet: location is not confirmed. "
            "Confirm the exact coordinates first."
        )
    elif not capacity_ok:
        can_safely_add = False
        fallback_rec = (
            f"Caution: Adding ~{inferred_people} people exceeds current boat capacity ({total_boat_capacity}). "
            "Keep the original mission and request another available unit instead."
        )
    elif detour_distance_km > 6.0:
        can_safely_add = False
        fallback_rec = (
            f"Large detour (+{detour_distance_km:.1f} km). Recommend sending another available boat "
            "instead of delaying the original mission."
        )
    elif is_more_critical:
        can_safely_add = True
        fallback_rec = (
            "ALERT: This stop is more critical than the original mission. Officer should reassess route priority "
            "before approving — do not abandon the original mission."
        )
    else:
        can_safely_add = True
        fallback_rec = (
            f"Safe to consider adding this stop (+{detour_distance_km:.1f} km simulated detour, "
            f"within capacity). Requires explicit officer approval."
        )

    fallback_summary = (
        f"{'Immediate rescue likely needed' if immediate_needed else 'Monitoring / check recommended'}: "
        f"~{inferred_people} people possibly needing help in {area_name or 'unspecified area'} ({inferred_sev.upper()}). "
        "Treat unverified claims carefully."
    )

    api_key = get_gemini_api_key()
    model_name = get_gemini_model()
    if not api_key:
        return {
            "immediate_rescue_needed": immediate_needed,
            "people_estimate": inferred_people,
            "severity_estimate": inferred_sev,
            "can_safely_add": can_safely_add,
            "is_more_critical": is_more_critical,
            "ai_summary": fallback_summary,
            "ai_recommendation": fallback_rec,
            "ai_source": "fallback_rule_based",
        }

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        prompt = (
            "You assist an officer deciding whether to add an en-route rescue stop to an active "
            "SIMULATED flood rescue boat mission in Hyderabad.\n"
            f"- Original mission: {original_people} people, severity {original_severity}\n"
            f"- Boat total capacity: {total_boat_capacity} people (already assigned: {already_assigned_people})\n"
            f"- New report text: {description}\n"
            f"- Area: {area_name or 'Unknown'}\n"
            f"- Location confirmed: {'Yes' if has_coords else 'No (DO NOT approve unconfirmed location)'}\n"
            f"- Reported people: {people_count}\n"
            f"- Reported severity: {reported_severity or 'Not specified'}\n"
            f"- Simulated detour: +{detour_distance_km:.2f} km\n\n"
            "Return JSON ONLY with exact keys:\n"
            '{"immediate_rescue_needed": boolean, "people_estimate": integer, '
            '"severity_estimate": "critical|high|medium|low|unknown", '
            '"can_safely_add": boolean, '
            '"summary": "1 concise sentence without claiming unverified facts are confirmed", '
            '"recommendation": "1-2 short plain sentences recommending approve/reject and why"}'
        )
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction="Be cautious, plain-spoken, and never invent coordinates or claim unverified reports are true.",
                temperature=0.1,
                response_mime_type="application/json",
            ),
        )
        parsed = json.loads(response.text or "{}")
        ai_sev = _clamp_severity(parsed.get("severity_estimate")) or inferred_sev
        # Enforce deterministic hard safety gates even if Gemini says true!
        safe_add = bool(parsed.get("can_safely_add", can_safely_add)) and has_coords and capacity_ok
        rec_text = str(parsed.get("recommendation") or fallback_rec)
        if not has_coords:
            rec_text = fallback_rec
        elif not capacity_ok:
            rec_text = fallback_rec

        return {
            "immediate_rescue_needed": bool(parsed.get("immediate_rescue_needed", immediate_needed)),
            "people_estimate": int(parsed.get("people_estimate") or inferred_people),
            "severity_estimate": ai_sev if ai_sev != "unknown" else inferred_sev,
            "can_safely_add": safe_add,
            "is_more_critical": sev_rank.get(ai_sev, 0) > sev_rank.get(original_severity, 0),
            "ai_summary": str(parsed.get("summary") or fallback_summary),
            "ai_recommendation": rec_text,
            "ai_source": "live_gemini",
        }
    except Exception:
        return {
            "immediate_rescue_needed": immediate_needed,
            "people_estimate": inferred_people,
            "severity_estimate": inferred_sev,
            "can_safely_add": can_safely_add,
            "is_more_critical": is_more_critical,
            "ai_summary": fallback_summary,
            "ai_recommendation": fallback_rec,
            "ai_source": "fallback_rule_based",
        }


def analyze_nearby_incident_for_route_with_gemini(
    incident_title: str,
    report_text: str,
    area_name: str,
    people_count: int,
    severity: str,
    reliability_score: float,
    location_status: str,
    distance_from_route_km: float,
    detour_distance_km: float,
    original_severity: str,
    original_area: str,
    original_people: int,
    has_contradiction: bool,
) -> dict[str, Any]:
    """Analyze a REAL submitted flood report discovered near an active rescue boat route.

    Strictly grounded in the submitted report text and stored fields. Never invents people,
    locations, or emergencies. Falls back honestly if GEMINI_API_KEY is missing or fails.
    """
    sev_rank = {"unknown": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
    lower = (report_text or "").lower()

    people_trapped = any(k in lower for k in ["trapped", "stranded", "marooned", "stuck", "rooftop", "rescue"])
    water_rising = any(k in lower for k in ["rising", "rapid", "overflow", "flooding fast", "increasing"])
    roads_blocked = _extract_access_status(report_text) == "blocked"
    is_verified = location_status == "verified"
    is_more_critical = sev_rank.get(severity, 0) > sev_rank.get(original_severity, 0)

    # Deterministic suitability check (safety-first)
    if location_status == "unknown":
        suitable = False
        rec_short = "Do not add — location not confirmed."
        rec = "Location is not confirmed. Do not add to the route until verified."
    elif has_contradiction:
        suitable = False
        rec_short = "Review conflicting reports first."
        rec = (
            f"Conflicting reports exist for {area_name}. Review the report details carefully "
            "before adding a detour to the active mission."
        )
    elif severity == "low" and not people_trapped and people_count <= 2:
        suitable = False
        rec_short = "Do not add — low urgency."
        rec = (
            f"Low-severity report near the route ({distance_from_route_km:.1f} km away). "
            "No urgent detour recommended — continue to the original destination."
        )
    elif detour_distance_km > 4.0:
        suitable = False
        rec_short = "Consider another available boat."
        rec = (
            f"Report is within route scan but adds a +{detour_distance_km:.1f} km detour. "
            "Consider assigning another available boat instead."
        )
    elif is_more_critical:
        suitable = True
        rec_short = "Reassess route priority — more critical."
        rec = (
            f"PRIORITY WARNING: {area_name} appears MORE CRITICAL than {original_area}. "
            "Consider reassessing the route — do not abandon the original mission."
        )
    else:
        ppl_phrase = f"{people_count} people potentially stranded" if people_count > 0 else "people possibly needing help"
        suitable = True
        rec_short = "Add this rescue stop."
        rec = (
            f"This report describes {ppl_phrase} near the current boat route ({distance_from_route_km:.1f} km away). "
            "Consider adding this location as another rescue stop."
        )

    unverified_note = "" if is_verified else " Location is approximate only — confirm carefully."
    if has_contradiction:
        unverified_note += " Conflicting reports flagged."

    fallback_out = {
        "what_happened": (report_text or incident_title).strip()[:220],
        "people_needing_help": people_count,
        "are_people_trapped": people_trapped,
        "water_rising": water_rising,
        "roads_blocked": roads_blocked,
        "severity": severity,
        "trust_score": reliability_score,
        "location_verified": is_verified,
        "suitable_to_add": suitable,
        "is_more_critical": is_more_critical,
        "recommendation_short": rec_short,
        "recommendation": (rec + unverified_note).strip(),
        "ai_source": "fallback_rule_based",
    }

    api_key = get_gemini_api_key()
    model_name = get_gemini_model()
    if not api_key:
        return fallback_out

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        prompt = (
            "You are analyzing a REAL submitted flood report found near an active SIMULATED boat route in Hyderabad.\n"
            "Do NOT invent people, locations, or facts not stated in the report.\n"
            f"- Original active mission: {original_area} (~{original_people} people, severity {original_severity})\n"
            f"- Nearby report title: {incident_title}\n"
            f"- Nearby report text: {report_text}\n"
            f"- Area: {area_name} (location_status: {location_status})\n"
            f"- Stored people affected: {people_count}, severity: {severity}, trust: {reliability_score}/100\n"
            f"- Conflicting reports flagged: {'Yes' if has_contradiction else 'No'}\n"
            f"- Distance from route: {distance_from_route_km:.2f} km, detour: +{detour_distance_km:.2f} km\n\n"
            "Return JSON ONLY with exact keys:\n"
            '{"what_happened": "1 short factual sentence", '
            '"are_people_trapped": boolean, "water_rising": boolean, "roads_blocked": boolean, '
            '"suitable_to_add": boolean, '
            '"recommendation": "1-2 simple plain-English sentences recommending whether the officer should consider adding this stop (mark unverified claims clearly)"}'
        )
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction="Be concise, plain-spoken, honest, and safety-first. Never invent facts or auto-dispatch.",
                temperature=0.1,
                response_mime_type="application/json",
            ),
        )
        parsed = json.loads(response.text or "{}")
        final_suitable = bool(parsed.get("suitable_to_add", suitable)) and location_status == "verified" and not has_contradiction
        short_label = (
            "Add this rescue stop."
            if final_suitable
            else ("Review conflicting reports first." if has_contradiction else "Do not add yet.")
        )
        if final_suitable and is_more_critical:
            short_label = "Reassess route priority — more critical."
        return {
            **fallback_out,
            "what_happened": str(parsed.get("what_happened") or fallback_out["what_happened"]),
            "are_people_trapped": bool(parsed.get("are_people_trapped", people_trapped)),
            "water_rising": bool(parsed.get("water_rising", water_rising)),
            "roads_blocked": bool(parsed.get("roads_blocked", roads_blocked)),
            # Never override hard safety blocks for unverified locations or contradictions
            "suitable_to_add": final_suitable,
            "recommendation_short": short_label,
            "recommendation": str(parsed.get("recommendation") or fallback_out["recommendation"]),
            "ai_source": "live_gemini",
        }
    except Exception:
        return fallback_out
