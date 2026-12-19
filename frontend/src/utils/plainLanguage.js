// Shared plain-English translation layer so anyone understands FloodResponseAI in 10 seconds.

export const SEVERITY_INFO = {
  critical: {
    label: "CRITICAL",
    meaning: "Immediate attention",
    short: "Immediate help needed",
    color: "#ef4444",
    badgeClass: "badge-critical",
    order: 0,
  },
  high: {
    label: "HIGH",
    meaning: "Urgent rescue needed",
    short: "Urgent rescue",
    color: "#f97316",
    badgeClass: "badge-high",
    order: 1,
  },
  medium: {
    label: "MEDIUM",
    meaning: "Monitor and prepare",
    short: "Watch closely",
    color: "#eab308",
    badgeClass: "badge-medium",
    order: 2,
  },
  low: {
    label: "LOW",
    meaning: "Normal monitoring",
    short: "Normal check",
    color: "#10b981",
    badgeClass: "badge-low",
    order: 3,
  },
  unknown: {
    label: "NOT SURE YET",
    meaning: "Needs more details",
    short: "Needs review",
    color: "#a855f7",
    badgeClass: "badge-unknown",
    order: 4,
  },
};

export function getSeverityInfo(severity) {
  return SEVERITY_INFO[severity] || SEVERITY_INFO.unknown;
}

export function getTrustLevelInfo(score = 0) {
  if (score >= 70) {
    return { label: "High Trust", tone: "high", desc: "Backed by reliable or confirmed reports" };
  }
  if (score >= 45) {
    return { label: "Medium Trust", tone: "medium", desc: "Useful report, check key details before acting" };
  }
  return { label: "Low Trust — Check First", tone: "low", desc: "Unconfirmed or missing key details" };
}

export function getSimpleStatusLabel(status) {
  const map = {
    open: "Ready for Review",
    needs_location_verification: "Location Not Confirmed",
    needs_conflict_review: "Check Conflicting Info",
    proposal_pending: "Waiting for Officer Approval",
    dispatched: "Rescue Boat Sent (Sim)",
    resolved: "Rescue Completed",
  };
  return map[status] || status;
}

export function getLocationLabel(status) {
  if (status === "verified") return "Location Confirmed";
  if (status === "approximate") return "Approximate Area Only";
  return "Location Not Confirmed";
}

export function getRecommendedNextAction(incident) {
  if (!incident) return "Review report details.";
  if (incident.status === "resolved") return "Rescue complete. Keep watching the area if rain continues.";
  if (incident.status === "dispatched") return "Rescue boat is on the way (simulated). Watch live map tracking.";
  if (incident.status === "proposal_pending") return "Waiting for an officer to approve or reject the suggested rescue plan.";
  if (incident.location_status === "unknown") {
    return "Confirm the exact location first before sending any rescue boat.";
  }
  if (incident.has_contradiction) {
    return "Review the conflicting information between reports before approving a rescue plan.";
  }
  if (incident.needs_boat) {
    return "Prepare a rescue plan with an available rescue boat and team (needs officer approval).";
  }
  if (incident.needs_team) {
    return "Prepare a rescue plan with an available response team (needs officer approval).";
  }
  return "Monitor normally and share traffic updates. No rescue boat needed right now.";
}

export function getSimpleWaterRoadSummary(incident) {
  const parts = [];
  if (incident.water_depth_m !== null && incident.water_depth_m !== undefined) {
    if (incident.water_depth_m >= 1.5) parts.push(`Deep water (~${incident.water_depth_m} m, chest-deep or higher)`);
    else if (incident.water_depth_m >= 0.8) parts.push(`Waist-deep water (~${incident.water_depth_m} m)`);
    else if (incident.water_depth_m >= 0.4) parts.push(`Knee-deep water (~${incident.water_depth_m} m)`);
    else if (incident.water_depth_m > 0) parts.push(`Shallow water (~${incident.water_depth_m} m)`);
    else parts.push("Water mostly cleared / dry reported");
  } else {
    parts.push("Water depth not shared yet");
  }

  const text = `${incident.ai_summary || ""} ${incident.location_text || ""}`.toLowerCase();
  if (text.includes("blocked") || text.includes("impassable") || text.includes("submerged")) {
    parts.push("Roads appear blocked");
  } else if (text.includes("clear") || text.includes("passable") || text.includes("receded")) {
    parts.push("Some reports say road is clear");
  }
  return parts.join(" · ");
}

export function getSimpleSourceLabel(sourceType) {
  const map = {
    official_sensor: "Water-Level Sensor",
    field_team: "Field Rescue Team",
    emergency_helpline: "Emergency Helpline Call",
    citizen: "Citizen Report",
    social_media: "Social Media Post",
  };
  return map[sourceType] || sourceType;
}

export function getSimpleEventLabel(eventType) {
  const map = {
    demo_seeded: "Demo Data Loaded",
    report_submitted: "Flood Report Added",
    duplicate_linked: "Repeated Report Grouped",
    contradiction_detected: "Conflicting Info Flagged",
    location_verified: "Location Confirmed",
    allocation_proposed: "Rescue Plan Suggested",
    allocation_approved: "Officer Approved Boat (Sim)",
    allocation_rejected: "Officer Rejected Plan",
    simulated_unit_arrived: "Rescue Team Arrived (Sim)",
    allocation_completed: "Rescue Completed & Team Freed",
    resource_marked_busy: "Unit Marked Busy",
    resource_marked_available: "Unit Marked Available",
    en_route_stop_reported: "Additional Rescue Reported",
    en_route_ai_analyzed: "En-Route Stop Checked by AI",
    en_route_stop_approved: "Additional Stop Approved",
    en_route_stop_rejected: "Additional Stop Rejected",
    en_route_stop_completed: "Additional Stop Completed",
    en_route_discovery_approved: "AI-Found Stop Added",
    en_route_recommendation_ignored: "Nearby Report Ignored",
    route_nearby_scan: "Nearby Route Scan",
    route_updated: "Rescue Route Updated",
    shelter_transport_started: "Transporting to Safe Shelter",
    shelter_dropoff_completed: "People Checked In at Shelter",
  };
  return map[eventType] || eventType.replace(/_/g, " ");
}

export function formatFriendlyTravelTime(distanceKm, demoSeconds) {
  const simMins = Math.max(4, Math.round((Number(distanceKm || 1.5) * 4) + 2));
  const sec = demoSeconds || Math.max(15, Math.min(36, Math.round(12 + Number(distanceKm || 2) * 3)));
  return {
    simulatedLabel: `~${simMins} min (simulated)`,
    demoPlaybackLabel: `${sec}s animation`,
  };
}
