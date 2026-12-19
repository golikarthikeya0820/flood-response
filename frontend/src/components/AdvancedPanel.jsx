import React, { useEffect, useState } from "react";
import { ArrowLeft, Check, X, RotateCcw, Ship, Users, Play } from "lucide-react";
import { formatFriendlyTravelTime, getSimpleEventLabel } from "../utils/plainLanguage";
import SafeSheltersPanel from "./SafeSheltersPanel";
import LiveIntelligencePanel from "./LiveIntelligencePanel";

function statusMeta(resource) {
  const st = resource.status;
  if (st === "available") return { label: "AVAILABLE", cls: "pill-available" };
  if (st === "busy" || st === "unavailable") return { label: "BUSY", cls: "pill-busy" };
  if (st === "dispatched") return { label: "ON A MISSION", cls: "pill-mission" };
  return { label: "RESERVED (PLAN)", cls: "pill-yellow" };
}

export default function AdvancedPanel({
  health,
  stats,
  shelterData,
  intelStatus,
  intelFeed,
  allocations,
  resources,
  auditLogs,
  lastProposalResult,
  initialSection = "plans",
  busy,
  resetting,
  onBack,
  onProposeAll,
  onApprove,
  onReject,
  onComplete,
  onToggleResourceStatus,
  onRefreshIntel,
  onLoadDemoIntel,
  onResetDemo,
}) {
  const [section, setSection] = useState(initialSection); // plans | fleet | audit
  const [officerName, setOfficerName] = useState("Officer Priya (Demo)");
  const [notesById, setNotesById] = useState({});

  useEffect(() => {
    setSection(initialSection);
  }, [initialSection]);

  const pendingCount = allocations.filter((a) => a.status === "pending_approval").length;
  const boats = resources.filter((r) => r.resource_type === "boat");
  const teams = resources.filter((r) => r.resource_type === "team");

  // Compute live counts directly from resources (matches backend fleet_counts)
  const counts = stats?.fleet_counts || {
    available_boats: boats.filter((r) => r.status === "available").length,
    busy_boats: boats.filter((r) => r.status === "busy" || r.status === "unavailable").length,
    mission_boats: boats.filter((r) => r.status === "dispatched").length,
    available_teams: teams.filter((r) => r.status === "available").length,
    busy_teams: teams.filter((r) => r.status === "busy" || r.status === "unavailable").length,
    mission_teams: teams.filter((r) => r.status === "dispatched").length,
  };

  const renderFleetSection = (title, colLabel, items, Icon) => (
    <div>
      <h3 className="fleet-section-title">
        <Icon size={16} /> {title} ({items.length})
      </h3>
      <div className="card" style={{ padding: 0, overflow: "hidden" }}>
        <div className="fleet-table-row fleet-table-head">
          <div>{colLabel}</div>
          <div>Status</div>
          <div style={{ textAlign: "right" }}>Action</div>
        </div>
        {items.map((r) => {
          const meta = statusMeta(r);
          const isAvailable = r.status === "available";
          const isBusy = r.status === "busy" || r.status === "unavailable";
          const isMission = r.status === "dispatched";
          const isReserved = r.status === "proposed";

          return (
            <div key={r.id} className="fleet-table-row">
              <div>
                <div style={{ fontWeight: 700, fontSize: 15, color: "var(--black)" }}>
                  {r.name.replace(/\s*\[DEMO\]/i, "")}
                </div>
                <div className="helper" style={{ margin: "2px 0 0" }}>
                  {r.base_name} · Capacity {r.capacity_people} people
                  {r.assigned_incident_id && (isMission || isReserved) && (
                    <> · {r.assigned_incident_id}</>
                  )}
                </div>
              </div>

              <div>
                <span className={`pill ${meta.cls}`}>{meta.label}</span>
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end" }}>
                {isAvailable && (
                  <button
                    className="btn btn-sm"
                    disabled={busy || !officerName.trim()}
                    onClick={() => onToggleResourceStatus(r.id, "busy", officerName.trim())}
                  >
                    Mark as Busy
                  </button>
                )}
                {isBusy && (
                  <button
                    className="btn btn-yellow btn-sm"
                    disabled={busy || !officerName.trim()}
                    onClick={() => onToggleResourceStatus(r.id, "available", officerName.trim())}
                  >
                    Mark as Available
                  </button>
                )}
                {isMission && (
                  <span className="helper" style={{ margin: 0, fontWeight: 600, color: "#1d4ed8" }}>
                    Complete mission first
                  </span>
                )}
                {isReserved && (
                  <span className="helper" style={{ margin: 0, fontWeight: 600, color: "#a16207" }}>
                    In pending plan
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <button className="btn btn-sm" onClick={onBack}>
            <ArrowLeft size={15} /> Back
          </button>
          <h2 style={{ margin: 0, fontSize: 22, fontWeight: 800 }}>Advanced</h2>
        </div>

        <button className="btn btn-sm" onClick={onResetDemo} disabled={resetting}>
          <RotateCcw size={14} /> {resetting ? "Resetting..." : "Reset Demo Data"}
        </button>
      </div>

      <div className="helper" style={{ marginTop: -8 }}>
        AI engine: <strong>{health?.gemini_configured ? `Google Gemini Live (${health?.gemini_model})` : "Built-in fallback checker (no Gemini key set)"}</strong> · Fictional Hyderabad data · All rescues simulated
      </div>

      <div className="chip-row" style={{ marginBottom: 0 }}>
        <button className={`chip ${section === "intel" ? "active" : ""}`} onClick={() => setSection("intel")}>
          Live Flood Intelligence
        </button>
        <button className={`chip ${section === "shelters" ? "active" : ""}`} onClick={() => setSection("shelters")}>
          Safe Shelters ({shelterData?.shelters?.length || 0})
        </button>
        <button className={`chip ${section === "fleet" ? "active" : ""}`} onClick={() => setSection("fleet")}>
          Rescue Fleet ({resources.length})
        </button>
        <button className={`chip ${section === "plans" ? "active" : ""}`} onClick={() => setSection("plans")}>
          Rescue Plans & Approvals {pendingCount > 0 ? `(${pendingCount})` : ""}
        </button>
        <button className={`chip ${section === "audit" ? "active" : ""}`} onClick={() => setSection("audit")}>
          Activity History ({auditLogs.length})
        </button>
      </div>

      {section === "intel" && (
        <LiveIntelligencePanel
          statusData={intelStatus}
          feedRecords={intelFeed}
          busy={busy}
          onRefresh={onRefreshIntel}
          onLoadDemoSources={onLoadDemoIntel}
        />
      )}

      {section === "shelters" && <SafeSheltersPanel shelterData={shelterData} />}

      {section === "fleet" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          {/* 6 Live Counts */}
          <div className="fleet-counts-grid" aria-label="Live rescue fleet counts">
            <div className="fleet-count-tile">
              <div className="fleet-count-num c-green">{counts.available_boats}</div>
              <div className="fleet-count-lbl">Available Boats</div>
            </div>
            <div className="fleet-count-tile">
              <div className="fleet-count-num c-orange">{counts.busy_boats}</div>
              <div className="fleet-count-lbl">Busy Boats</div>
            </div>
            <div className="fleet-count-tile">
              <div className="fleet-count-num c-blue">{counts.mission_boats}</div>
              <div className="fleet-count-lbl">Boats on Mission</div>
            </div>
            <div className="fleet-count-tile">
              <div className="fleet-count-num c-green">{counts.available_teams}</div>
              <div className="fleet-count-lbl">Available Teams</div>
            </div>
            <div className="fleet-count-tile">
              <div className="fleet-count-num c-orange">{counts.busy_teams}</div>
              <div className="fleet-count-lbl">Busy Teams</div>
            </div>
            <div className="fleet-count-tile">
              <div className="fleet-count-num c-blue">{counts.mission_teams}</div>
              <div className="fleet-count-lbl">Teams on Mission</div>
            </div>
          </div>

          <div className="card-grey" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", fontSize: 13 }}>
            <span>
              Only <strong>AVAILABLE</strong> boats and teams can be assigned to new rescue plans. Units marked <strong>ON A MISSION</strong> cannot be manually changed until the mission is completed.
            </span>
            <input
              value={officerName}
              onChange={(e) => setOfficerName(e.target.value)}
              placeholder="Officer name"
              aria-label="Officer name for status changes"
              style={{
                background: "#ffffff",
                border: "1px solid var(--border-strong)",
                borderRadius: 10,
                padding: "7px 11px",
                width: 190,
                fontSize: 13.5,
              }}
            />
          </div>

          {renderFleetSection("RESCUE BOATS", "Boat name", boats, Ship)}
          {renderFleetSection("RESCUE TEAMS", "Team name", teams, Users)}
        </div>
      )}

      {section === "plans" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <div style={{ fontSize: 14, color: "var(--text-secondary)" }}>
              Every simulated dispatch requires explicit officer approval. Uses only <strong>AVAILABLE</strong> units.
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <input
                value={officerName}
                onChange={(e) => setOfficerName(e.target.value)}
                placeholder="Officer name"
                style={{
                  background: "var(--surface)",
                  border: "1px solid var(--border-strong)",
                  borderRadius: 10,
                  padding: "8px 12px",
                  width: 190,
                }}
              />
              <button className="btn btn-yellow btn-sm" disabled={busy} onClick={() => onProposeAll(officerName)}>
                <Play size={14} /> Suggest Rescue Plans
              </button>
            </div>
          </div>

          {lastProposalResult?.skipped_incidents?.length > 0 && (
            <div className="card-grey" style={{ fontSize: 13 }}>
              <strong>Reports skipped ({lastProposalResult.skipped_incidents.length})</strong>
              <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                {lastProposalResult.skipped_incidents.map((s) => (
                  <li key={s.incident_id}>
                    <strong>{s.title.replace(/^\[FICTIONAL\]\s*/i, "")}</strong> — {s.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {allocations.length === 0 ? (
            <div className="card-grey" style={{ textAlign: "center", color: "var(--text-muted)", padding: 28 }}>
              No rescue plans yet. Click “Suggest Rescue Plans” above.
            </div>
          ) : (
            <div className="list-stack">
              {allocations.map((a) => {
                const travel = formatFriendlyTravelTime(a.distance_km, a.sim_duration_seconds);
                return (
                  <div key={a.id} className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <strong>{a.incident_title.replace(/^\[FICTIONAL\]\s*/i, "")}</strong>
                      <span className={`pill ${a.status === "pending_approval" ? "pill-yellow" : a.status === "approved" ? "pill-mission" : "pill-neutral"}`}>
                        {a.status === "pending_approval" ? "Waiting for approval" : a.status === "approved" ? "On a mission (sim)" : a.status}
                      </span>
                    </div>

                    <div style={{ fontSize: 13.5, color: "var(--text-secondary)" }}>
                      {a.resources.map((r) => r.name.replace(/\s*\[DEMO\]/i, "")).join(" + ")} · {a.distance_km} km · {travel.simulatedLabel}
                    </div>

                    <div className="helper" style={{ margin: 0 }}>{a.rationale}</div>

                    {a.status === "pending_approval" && (
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                        <input
                          placeholder="Optional note..."
                          value={notesById[a.id] || ""}
                          onChange={(e) => setNotesById((p) => ({ ...p, [a.id]: e.target.value }))}
                          style={{
                            flex: 1,
                            minWidth: 160,
                            background: "var(--surface)",
                            border: "1px solid var(--border-strong)",
                            borderRadius: 10,
                            padding: "8px 11px",
                          }}
                        />
                        <button
                          className="btn btn-yellow btn-sm"
                          disabled={busy || !officerName.trim()}
                          onClick={() => onApprove(a.id, officerName.trim(), notesById[a.id] || "")}
                        >
                          <Check size={14} /> Approve (Sim)
                        </button>
                        <button
                          className="btn btn-red btn-sm"
                          disabled={busy || !officerName.trim()}
                          onClick={() => onReject(a.id, officerName.trim(), notesById[a.id] || "")}
                        >
                          <X size={14} /> Reject
                        </button>
                      </div>
                    )}

                    {a.status === "approved" && (
                      <div>
                        <button
                          className="btn btn-green btn-sm"
                          disabled={busy}
                          onClick={() => onComplete(a.id, officerName.trim() || "Officer")}
                        >
                          Complete Rescue & Free Team
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {section === "audit" && (
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          <div className="table-wrap">
            <table className="simple-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Event</th>
                  <th>Who</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {auditLogs.map((l) => (
                  <tr key={l.id}>
                    <td className="mono" style={{ whiteSpace: "nowrap" }}>
                      {new Date(l.created_at).toLocaleString()}
                    </td>
                    <td>
                      <span className="pill pill-neutral">{getSimpleEventLabel(l.event_type)}</span>
                    </td>
                    <td>{l.actor}</td>
                    <td>{l.summary}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
