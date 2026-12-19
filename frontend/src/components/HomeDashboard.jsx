import React from "react";
import { ChevronRight, MapPin, PlusCircle, PlayCircle, SlidersHorizontal } from "lucide-react";

function cleanTitle(title = "") {
  return title.replace(/^\[FICTIONAL\]\s*/i, "");
}

function severityPill(sev) {
  const map = {
    critical: { label: "Critical", cls: "pill-critical" },
    high: { label: "High", cls: "pill-high" },
    medium: { label: "Medium", cls: "pill-medium" },
    low: { label: "Low", cls: "pill-low" },
    unknown: { label: "Checking", cls: "pill-unknown" },
  };
  return map[sev] || map.unknown;
}

export default function HomeDashboard({
  stats,
  incidents,
  activeDispatches,
  busy = false,
  onReportFlood,
  onDemoRescue,
  onPlayFullDemo,
  onOpenReports,
  onOpenMap,
  onSelectReport,
  onOpenAdvanced,
}) {
  const boatsAvailable = stats?.fleet?.boat?.available ?? 0;
  const activeRescues = activeDispatches.length;
  const nearbyReports = incidents.filter((i) => i.status !== "resolved").slice(0, 5);

  return (
    <div>
      {/* Clean Mobile-App Hero */}
      <div className="home-header">
        <h1 className="home-title">FloodResponseAI</h1>
        <p className="home-tagline">Get help. Track rescue. Stay safe.</p>
      </div>

      {/* Just Three Simple Cards */}
      <section className="home-stats" aria-label="Quick summary">
        <button className="stat-tile" onClick={onOpenReports}>
          <div className="stat-num">{stats?.total_incidents ?? 0}</div>
          <div className="stat-lbl">Flood reports</div>
        </button>

        <button className="stat-tile" onClick={onOpenAdvanced}>
          <div className="stat-num">{boatsAvailable}</div>
          <div className="stat-lbl">Rescue boats available</div>
        </button>

        <button className="stat-tile" onClick={onOpenMap}>
          <div className="stat-num">{activeRescues}</div>
          <div className="stat-lbl">Active rescues</div>
        </button>
      </section>

      {/* Two Large Action Buttons */}
      <section className="home-actions">
        <button className="btn btn-lg btn-black" onClick={onReportFlood}>
          <PlusCircle size={20} /> REPORT FLOOD
        </button>
        <button
          className="btn btn-lg btn-yellow"
          disabled={busy}
          onClick={onPlayFullDemo || onDemoRescue}
        >
          <PlayCircle size={20} /> {busy ? "Starting Demo..." : "PLAY FULL FLOOD RESCUE DEMO"}
        </button>
      </section>

      {(stats?.people_potentially_helped_sim ?? 0) > 0 && (
        <div className="card-grey" style={{ marginBottom: 18, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", fontSize: 13.5 }}>
          <span>
            <strong>People potentially helped (fictional demo):</strong> {stats.people_potentially_helped_sim}
          </span>
          <span className="pill pill-neutral">Simulated only</span>
        </div>
      )}

      {/* Simple Nearby Flood Reports List */}
      <section>
        <div className="section-head">
          <h2 className="section-heading">Nearby Flood Reports</h2>
          <button className="btn-link" onClick={onOpenReports}>
            See all <ChevronRight size={15} />
          </button>
        </div>

        <div className="list-stack">
          {nearbyReports.map((inc) => {
            const pill = severityPill(inc.severity);
            return (
              <button key={inc.id} className="list-card" onClick={() => onSelectReport(inc.id)}>
                <div style={{ minWidth: 0 }}>
                  <div className="list-card-title">{cleanTitle(inc.title)}</div>
                  <div className="list-card-sub" style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                      <MapPin size={13} /> {inc.area_name}
                    </span>
                    {inc.location_status === "unknown" && (
                      <span>· Location not confirmed</span>
                    )}
                    {inc.estimated_people_affected > 0 && (
                      <span>· ~{inc.estimated_people_affected} people</span>
                    )}
                  </div>
                </div>

                <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                  <span className={`pill ${pill.cls}`}>{pill.label}</span>
                  <ChevronRight size={18} color="#71717a" />
                </div>
              </button>
            );
          })}
        </div>
      </section>

      {/* Quiet link to Advanced (all existing power features preserved!) */}
      <div className="footer-note">
        <span>Fictional demo data · Simulated rescues only</span>
        <button className="btn-link" onClick={onOpenAdvanced}>
          <SlidersHorizontal size={14} /> Advanced (Rescue Plans, Fleet & Activity)
        </button>
      </div>
    </div>
  );
}
