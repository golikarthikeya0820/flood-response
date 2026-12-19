import React, { useState } from "react";
import { ChevronDown, ChevronUp, MapPin, Navigation, ShieldCheck, Ship, Trash2 } from "lucide-react";
import {
  getLocationLabel,
  getRecommendedNextAction,
  getSimpleSourceLabel,
  getSimpleStatusLabel,
  getTrustLevelInfo,
} from "../utils/plainLanguage";

function simplePill(sev) {
  const map = {
    critical: { label: "Critical", cls: "pill-critical" },
    high: { label: "High", cls: "pill-high" },
    medium: { label: "Medium", cls: "pill-medium" },
    low: { label: "Low", cls: "pill-low" },
    unknown: { label: "Needs review", cls: "pill-unknown" },
  };
  return map[sev] || map.unknown;
}

export default function IncidentDetail({
  detail,
  loading,
  busy,
  onOpenVerifyLocation,
  onPreparePlan,
  onOpenMapForReport,
  onDeleteReport,
}) {
  const [showMore, setShowMore] = useState(false);

  if (loading) {
    return (
      <div className="card" style={{ color: "var(--text-muted)" }}>
        Loading report...
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="card" style={{ color: "var(--text-muted)" }}>
        Select a flood report to see details.
      </div>
    );
  }

  const sit = simplePill(detail.severity);
  const trust = getTrustLevelInfo(detail.reliability_score);
  const canPlan =
    detail.location_status !== "unknown" &&
    !["proposal_pending", "dispatched", "resolved"].includes(detail.status) &&
    (detail.needs_boat || detail.needs_team);

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Clean top heading */}
      <div>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
          <span className={`pill ${sit.cls}`}>{sit.label}</span>
          {String(detail.reports?.[0]?.reporter_label || "").startsWith("PHONE CALL / 112") && (
            <span className="pill pill-yellow">PHONE CALL / 112</span>
          )}
          <span className="pill pill-neutral">{getSimpleStatusLabel(detail.status)}</span>
        </div>
        <h2 style={{ margin: 0, fontSize: 21, fontWeight: 800, color: "var(--black)" }}>
          {detail.title.replace(/^\[FICTIONAL\]\s*/i, "")}
        </h2>
        <div className="helper" style={{ marginTop: 6, fontSize: 14, color: "var(--text-secondary)" }}>
          {detail.reports?.[0]?.raw_text || detail.ai_summary}
        </div>
      </div>

      {/* Simple 4-item summary grid */}
      <div className="info-pairs">
        <div className="pair-box">
          <div className="pair-label">Situation</div>
          <div className="pair-value">{sit.label}</div>
        </div>

        <div className="pair-box">
          <div className="pair-label">People possibly needing help</div>
          <div className="pair-value">
            {detail.estimated_people_affected > 0 ? `~${detail.estimated_people_affected}` : "Not sure yet"}
          </div>
        </div>

        <div className="pair-box">
          <div className="pair-label">Location</div>
          <div className="pair-value" style={{ fontSize: 14 }}>
            <MapPin size={14} style={{ verticalAlign: "-2px" }} /> {detail.area_name}
          </div>
          <div className="helper" style={{ marginTop: 2 }}>{getLocationLabel(detail.location_status)}</div>
        </div>

        <div className="pair-box">
          <div className="pair-label">What action is recommended</div>
          <div className="pair-value" style={{ fontSize: 13.5, fontWeight: 600 }}>
            {getRecommendedNextAction(detail)}
          </div>
        </div>
      </div>

      {/* Automatic Nearby Sensor Readings & AI Rescue Priority */}
      <div className="card-grey" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <strong style={{ fontSize: 13.5 }}>AI RESCUE PRIORITY – REPORT + SENSOR INTELLIGENCE</strong>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <span className={`pill ${detail.ai_rescue_priority === "CRITICAL" ? "pill-critical" : detail.ai_rescue_priority === "HIGH" ? "pill-high" : detail.ai_rescue_priority === "MODERATE" ? "pill-medium" : "pill-low"}`}>
              {detail.ai_rescue_priority || sit.label}
            </span>
            {detail.nearest_sensor && (
              <span className={`pill ${detail.nearest_sensor.is_simulated ? "pill-yellow" : "pill-available"}`}>
                {detail.nearest_sensor.is_simulated ? "SIMULATED" : "LIVE FEED"}
              </span>
            )}
          </div>
        </div>

        {detail.nearest_sensor ? (
          <div className="info-pairs" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))" }}>
            <div className="pair-box" style={{ background: "#ffffff" }}>
              <div className="pair-label">Current Water Level</div>
              <div className="pair-value" style={{ fontSize: 14 }}>{detail.nearest_sensor.severity}</div>
            </div>
            <div className="pair-box" style={{ background: "#ffffff" }}>
              <div className="pair-label">Water Depth (cm)</div>
              <div className="pair-value" style={{ fontSize: 14 }}>{detail.nearest_sensor.water_depth_cm} cm</div>
            </div>
            <div className="pair-box" style={{ background: "#ffffff" }}>
              <div className="pair-label">River Discharge (m³/s)</div>
              <div className="pair-value" style={{ fontSize: 14 }}>
                {detail.nearest_sensor.river_discharge_m3s != null
                  ? `${detail.nearest_sensor.river_discharge_m3s} m³/s`
                  : "Data Unavailable"}
              </div>
            </div>
            <div className="pair-box" style={{ background: "#ffffff" }}>
              <div className="pair-label">Water-Level Trend</div>
              <div className="pair-value" style={{ fontSize: 14 }}>{detail.nearest_sensor.water_level_trend}</div>
            </div>
          </div>
        ) : (
          <div className="helper" style={{ margin: 0, fontWeight: 600 }}>
            Sensor Data Unavailable (no confirmed location or nearby online sensor).
          </div>
        )}

        {detail.sensor_conflict && (
          <div
            style={{
              background: "#fef2f2",
              border: "1px solid #fecaca",
              borderRadius: 10,
              padding: "10px 12px",
              fontSize: 13,
              color: "#7f1d1d",
            }}
          >
            <strong>SENSOR DATA CONFLICT – VERIFICATION REQUIRED</strong>
            <div style={{ marginTop: 4 }}>{detail.sensor_conflict_reason}</div>
          </div>
        )}

        <div className="helper" style={{ margin: 0, fontSize: 12.5 }}>
          {detail.nearest_sensor && (
            <div>
              <strong>Nearest Sensor:</strong> {detail.nearest_sensor.name} ({detail.nearest_sensor.distance_km} km, {detail.nearest_sensor.status.toUpperCase()}, {detail.nearest_sensor.freshness?.toUpperCase()}) ·{" "}
              <strong>Updated:</strong> {new Date(detail.nearest_sensor.last_updated_at).toLocaleTimeString()}
            </div>
          )}
          <div style={{ marginTop: 2 }}>
            <strong>Reason for Priority:</strong> {detail.ai_priority_reason || getRecommendedNextAction(detail)}
          </div>
        </div>
      </div>

      {/* Quiet warning only when really needed */}
      {detail.location_status === "unknown" && (
        <div className="card-grey" style={{ background: "#faf5ff", borderColor: "#e9d5ff", fontSize: 13.5 }}>
          <strong>Location not confirmed.</strong> This report is kept off the map until an officer confirms where it is.
        </div>
      )}

      {detail.has_contradiction && (
        <div className="card-grey" style={{ background: "#fef2f2", borderColor: "#fecaca", fontSize: 13.5 }}>
          <strong>Conflicting reports found.</strong> Open “View more details” below to compare both reports side by side.
        </div>
      )}

      {/* Primary Action Buttons */}
      <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        {canPlan && (
          <button className="btn btn-yellow" disabled={busy} onClick={() => onPreparePlan?.(detail.id)}>
            <Ship size={16} /> Suggest Rescue Plan
          </button>
        )}
        {detail.location_status !== "verified" && (
          <button className="btn btn-black" onClick={() => onOpenVerifyLocation?.(detail)}>
            <ShieldCheck size={16} /> Enter / Update Caller Location
          </button>
        )}
        {detail.location_status !== "unknown" && (
          <button className="btn" onClick={() => onOpenMapForReport?.(detail.id)}>
            <Navigation size={15} /> Track on Map
          </button>
        )}
        {onDeleteReport && (
          <button
            className="btn btn-red"
            disabled={busy}
            onClick={() => {
              if (window.confirm(`Delete report for "${detail.area_name}"?`)) {
                onDeleteReport(detail.id);
              }
            }}
          >
            <Trash2 size={15} /> Delete Report
          </button>
        )}
      </div>

      {/* Expandable "View more details" holding ALL advanced features cleanly */}
      <div>
        <button className="expand-btn" onClick={() => setShowMore((v) => !v)}>
          <span>View more details</span>
          {showMore ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>

        {showMore && (
          <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="card-grey" style={{ fontSize: 13 }}>
              <div><strong>Report trust level:</strong> {trust.label} ({Math.round(detail.reliability_score)}%)</div>
              <div style={{ marginTop: 4 }}><strong>Priority score:</strong> {detail.priority_score} / 100</div>
              <div style={{ marginTop: 4 }}><strong>Analysis source:</strong> {detail.ai_source === "live_gemini" ? "Google Gemini AI (live)" : "Built-in backup checker (no Gemini key set)"}</div>
              <div style={{ marginTop: 4 }}><strong>Repeated reports grouped:</strong> {detail.duplicate_count}</div>
              <div className="mono" style={{ marginTop: 6 }}>
                ID: {detail.id} ·{" "}
                {detail.latitude !== null && detail.longitude !== null
                  ? `${detail.latitude.toFixed(4)}, ${detail.longitude.toFixed(4)}`
                  : "No coordinates"}
              </div>
            </div>

            {detail.missing_details?.length > 0 && (
              <div className="card-grey" style={{ fontSize: 13 }}>
                <strong>Missing details to check</strong>
                <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                  {detail.missing_details.map((m, i) => <li key={i}>{m}</li>)}
                </ul>
              </div>
            )}

            {detail.contradictions?.length > 0 && (
              <div className="card-grey" style={{ background: "#fef2f2", borderColor: "#fecaca", fontSize: 13 }}>
                <strong>Conflicting reports</strong>
                {detail.contradictions.map((c) => (
                  <div key={c.id} style={{ marginTop: 6 }}>
                    <div>{c.summary}</div>
                    <div className="helper" style={{ marginTop: 2 }}>
                      {c.report_a_value} vs {c.report_b_value}
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="card-grey" style={{ fontSize: 13 }}>
              <strong>All grouped reports ({detail.reports?.length || 0})</strong>
              <div style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 8 }}>
                {(detail.reports || []).map((r) => (
                  <div key={r.id} style={{ background: "#fff", border: "1px solid var(--border)", borderRadius: 10, padding: "9px 11px" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                      <strong>{r.reporter_label}</strong>
                      <span className="pill pill-neutral">
                        {r.link_type === "duplicate" ? "Repeated" : r.link_type === "contradictory" ? "Conflicting" : r.link_type === "corroborating" ? "Matching" : "Main"}
                      </span>
                    </div>
                    <div className="helper" style={{ marginTop: 2 }}>{getSimpleSourceLabel(r.source_type)}</div>
                    <div style={{ marginTop: 4 }}>{r.raw_text}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="card-grey" style={{ fontSize: 12.5 }}>
              <strong>Trust breakdown</strong>
              {(detail.reliability_breakdown || []).map((b, i) => (
                <div key={i} style={{ display: "flex", justifyContent: "space-between", gap: 8, paddingTop: 4 }}>
                  <span>{b.factor}</span>
                  <span className="mono">{b.points > 0 ? `+${b.points}` : b.points}</span>
                </div>
              ))}
            </div>

            <div className="card-grey" style={{ fontSize: 12.5 }}>
              <strong>Priority breakdown</strong>
              {(detail.priority_breakdown || []).map((b, i) => (
                <div key={i} style={{ display: "flex", justifyContent: "space-between", gap: 8, paddingTop: 4 }}>
                  <span>{b.factor}</span>
                  <span className="mono">{b.points > 0 ? `+${b.points}` : b.points}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
