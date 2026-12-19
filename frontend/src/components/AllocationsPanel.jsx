import React, { useState } from "react";
import { Check, X, Play, AlertTriangle, CheckCircle2, Ship, Users, Crosshair, Clock, ChevronDown, ChevronUp } from "lucide-react";
import LiveTrackingPanel from "./LiveTrackingPanel";
import { formatFriendlyTravelTime, getSeverityInfo, getTrustLevelInfo } from "../utils/plainLanguage";

export default function AllocationsPanel({
  allocations,
  activeDispatches = [],
  resources = [],
  nowMs,
  lastProposalResult,
  onPropose,
  onApprove,
  onReject,
  onComplete,
  onFocusDispatch,
  busy,
}) {
  const [officerName, setOfficerName] = useState("Officer Priya (Demo)");
  const [notesById, setNotesById] = useState({});
  const [expandedIds, setExpandedIds] = useState({});

  const pendingCount = allocations.filter((a) => a.status === "pending_approval").length;
  const boatsAvail = resources.filter((r) => r.resource_type === "boat" && r.status === "available").length;
  const boatsTotal = resources.filter((r) => r.resource_type === "boat").length;
  const teamsAvail = resources.filter((r) => r.resource_type === "team" && r.status === "available").length;
  const teamsTotal = resources.filter((r) => r.resource_type === "team").length;

  const toggleMore = (id) => setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Simple Top Bar */}
      <div className="panel">
        <div className="panel-body" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
          <div>
            <h2 style={{ margin: "0 0 4px", fontSize: 20, fontWeight: 800, color: "#fff" }}>
              Rescue Plans & Officer Approval
            </h2>
            <div style={{ fontSize: 13.5, color: "var(--text-secondary)" }}>
              Boats ready: <strong>{boatsAvail}/{boatsTotal}</strong> · Teams ready: <strong>{teamsAvail}/{teamsTotal}</strong> · <strong>Every rescue boat needs an officer to say yes.</strong>
            </div>
          </div>

          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <input
              type="text"
              value={officerName}
              onChange={(e) => setOfficerName(e.target.value)}
              placeholder="Officer Name"
              aria-label="Officer Name"
              style={{
                background: "var(--bg-canvas)",
                border: "1px solid var(--border-strong)",
                borderRadius: 9,
                padding: "9px 12px",
                width: 200,
              }}
            />
            <button className="btn btn-primary" onClick={() => onPropose(officerName)} disabled={busy}>
              <Play size={15} /> Create Suggested Rescue Plans
            </button>
          </div>
        </div>
      </div>

      {/* Live Tracking inside Rescue Plans too */}
      {activeDispatches.length > 0 && (
        <LiveTrackingPanel
          dispatches={activeDispatches}
          nowMs={nowMs}
          onFocusDispatch={onFocusDispatch}
          onComplete={onComplete}
          busy={busy}
        />
      )}

      {/* Skipped / Excluded Explanation */}
      {lastProposalResult?.skipped_incidents?.length > 0 && (
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">
              Reports Skipped ({lastProposalResult.skipped_incidents.length})
            </h3>
            <span className="helper-text" style={{ margin: 0 }}>Why no boat was suggested</span>
          </div>
          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {lastProposalResult.skipped_incidents.map((s) => (
              <div
                key={s.incident_id}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 10,
                  flexWrap: "wrap",
                  padding: "9px 12px",
                  background: "var(--bg-canvas)",
                  border: "1px solid var(--border)",
                  borderRadius: 9,
                  fontSize: 13,
                }}
              >
                <strong>{s.title.replace(/^\[FICTIONAL\]\s*/i, "")}</strong>
                <span style={{ color: s.reason.includes("EXCLUDED") ? "#e9d5ff" : "var(--text-secondary)" }}>
                  {s.reason.includes("EXCLUDED")
                    ? "Location Not Confirmed — check location before suggesting a boat."
                    : s.reason}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {allocations.length === 0 ? (
        <div className="panel">
          <div className="panel-body" style={{ textAlign: "center", color: "var(--text-muted)", padding: 36 }}>
            No rescue plans yet. Tap <strong>“Create Suggested Rescue Plans”</strong> to match available boats and teams to urgent flood reports.
          </div>
        </div>
      ) : (
        <>
          <div style={{ fontSize: 13.5, color: "var(--text-secondary)" }}>
            <strong>{pendingCount}</strong> waiting for officer approval · {allocations.length} total plan(s)
          </div>

          <div className="cards-grid">
            {allocations.map((a) => {
              const sev = getSeverityInfo(a.incident_severity);
              const trust = getTrustLevelInfo(a.reliability_score_at_proposal);
              const liveMatch = activeDispatches.find((d) => d.allocation_id === a.id);
              const isArrived = a.tracking_status === "arrived" || liveMatch?.tracking_status === "arrived";
              const boat = a.resources.find((r) => r.resource_type === "boat");
              const team = a.resources.find((r) => r.resource_type === "team");
              const travel = formatFriendlyTravelTime(a.distance_km, a.sim_duration_seconds);

              return (
                <div key={a.id} className={`plan-card ${a.status}`}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <span className={`badge ${sev.badgeClass}`}>{sev.label}</span>
                    <span
                      className={`badge ${
                        a.status === "pending_approval"
                          ? "badge-pending"
                          : a.status === "approved"
                          ? isArrived
                            ? "badge-low"
                            : "badge-info"
                          : a.status === "rejected"
                          ? "badge-critical"
                          : "badge-neutral"
                      }`}
                    >
                      {a.status === "pending_approval"
                        ? "Waiting for Officer Approval"
                        : a.status === "approved"
                        ? isArrived
                          ? "Rescue Team Arrived (Sim)"
                          : "Rescue Boat on the Way (Sim)"
                        : a.status === "rejected"
                        ? "Plan Rejected"
                        : "Rescue Completed"}
                    </span>
                  </div>

                  <div style={{ fontWeight: 800, fontSize: 16, color: "#fff" }}>
                    {a.incident_title.replace(/^\[FICTIONAL\]\s*/i, "")}
                  </div>

                  {/* Recommended Boat / Team / ETA */}
                  <div className="info-grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
                    <div className="info-tile">
                      <div className="info-tile-label"><Ship size={12} /> Recommended Boat</div>
                      <div className="info-tile-value" style={{ fontSize: 13.5 }}>
                        {boat ? boat.name.replace(/\s*\[DEMO\]/i, "") : "No boat needed"}
                      </div>
                    </div>
                    <div className="info-tile">
                      <div className="info-tile-label"><Users size={12} /> Rescue Team</div>
                      <div className="info-tile-value" style={{ fontSize: 13.5 }}>
                        {team ? team.name.replace(/\s*\[DEMO\]/i, "") : "None assigned"}
                      </div>
                    </div>
                  </div>

                  <div style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: 13, color: "var(--text-secondary)" }}>
                    <span><Clock size={13} style={{ verticalAlign: "-2px" }} /> Est. travel: <strong>{travel.simulatedLabel}</strong></span>
                    <span>Trust: <strong>{trust.label}</strong></span>
                    {a.incident_has_contradiction && (
                      <span className="badge badge-conflict">
                        <AlertTriangle size={10} /> Check Conflicting Info
                      </span>
                    )}
                  </div>

                  <div className="section-box" style={{ fontSize: 13 }}>
                    <strong>Why recommended:</strong> Closest available unit(s) ({a.distance_km} km away) matched to a {sev.label.toLowerCase()} flood report.
                  </div>

                  {a.status === "pending_approval" && (
                    <>
                      <input
                        type="text"
                        placeholder="Optional officer note..."
                        value={notesById[a.id] || ""}
                        onChange={(e) => setNotesById((prev) => ({ ...prev, [a.id]: e.target.value }))}
                        style={{
                          background: "var(--bg-canvas)",
                          border: "1px solid var(--border-strong)",
                          borderRadius: 8,
                          padding: "8px 10px",
                        }}
                      />
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                        <button
                          className="btn btn-success"
                          style={{ flex: 1 }}
                          disabled={busy || !officerName.trim()}
                          onClick={() => onApprove(a.id, officerName.trim(), notesById[a.id] || "")}
                        >
                          <Check size={15} /> Approve & Send Boat (Sim)
                        </button>
                        <button
                          className="btn btn-danger"
                          disabled={busy || !officerName.trim()}
                          onClick={() => onReject(a.id, officerName.trim(), notesById[a.id] || "")}
                        >
                          <X size={15} /> Reject
                        </button>
                      </div>
                    </>
                  )}

                  {a.status === "approved" && (
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      {liveMatch && (
                        <button className="btn btn-sm" onClick={() => onFocusDispatch?.(liveMatch)}>
                          <Crosshair size={14} /> Track on Map
                        </button>
                      )}
                      <button
                        className={`btn btn-sm ${isArrived ? "btn-success" : "btn-warning"}`}
                        style={{ flex: 1 }}
                        disabled={busy || !officerName.trim()}
                        onClick={() => onComplete(a.id, officerName.trim())}
                      >
                        <CheckCircle2 size={14} /> Complete Rescue & Free Team
                      </button>
                    </div>
                  )}

                  {(a.status === "rejected" || a.status === "completed") && (
                    <div className="helper-text">
                      Decision by <strong>{a.officer_name}</strong>: {a.officer_note || "—"}
                    </div>
                  )}

                  <button className="more-details-btn" style={{ padding: "7px 11px", fontSize: 12 }} onClick={() => toggleMore(a.id)}>
                    <span>More Details</span>
                    {expandedIds[a.id] ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                  </button>
                  {expandedIds[a.id] && (
                    <div className="section-box mono-id">
                      <div>Plan ID: {a.id} · Report ID: {a.incident_id}</div>
                      <div style={{ marginTop: 4 }}>{a.rationale}</div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
