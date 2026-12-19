import React from "react";
import {
  CheckCircle2,
  Clock,
  Crosshair,
  Navigation,
  Radio,
  Ship,
  Users,
} from "lucide-react";
import { computeDispatchProgress, formatSimEta } from "../utils/tracking";

const STEPS = ["Approved", "On the Way", "Almost There", "Arrived"];

export default function LiveTrackingPanel({
  dispatches = [],
  nowMs,
  onFocusDispatch,
  onComplete,
  busy,
}) {
  if (!dispatches.length) {
    return (
      <div className="panel">
        <div className="panel-header">
          <h2 className="panel-title">
            <Navigation size={15} /> Live Rescue Tracking
          </h2>
          <span className="badge badge-neutral">Simulated</span>
        </div>
        <div className="panel-body" style={{ color: "var(--text-muted)", fontSize: 13.5 }}>
          No rescue boats are moving right now. Approve a rescue plan (or run <strong>Demo Mode</strong>) to watch a simulated boat travel live on the map.
        </div>
      </div>
    );
  }

  return (
    <section className="panel tracking-panel" aria-label="Live rescue tracking">
      <div className="panel-header tracking-panel-header">
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <h2 className="panel-title">
            <Radio size={15} className="live-radio-icon" /> Live Rescue Tracking
          </h2>
          <span className="badge badge-pending">SIMULATED</span>
        </div>
        <span className="helper-text" style={{ margin: 0 }}>
          {dispatches.length} active
        </span>
      </div>

      <div className="tracking-cards">
        {dispatches.map((d) => {
          const progress = computeDispatchProgress(d, nowMs);
          const isArrived = d.tracking_status === "arrived" || progress >= 1;
          const stepIdx = isArrived ? 3 : progress >= 0.78 ? 2 : progress >= 0.08 ? 1 : 0;
          const totalKm = Number(d.distance_km || 0);
          const remainingKm = isArrived ? 0 : Math.max(0, totalKm * (1 - progress));
          const remainingSec = isArrived
            ? 0
            : Math.max(0, Number(d.sim_duration_seconds || 24) * (1 - progress));
          const pct = Math.round(progress * 100);

          const primaryBoat = d.resources?.find((r) => r.resource_type === "boat");
          const pairedTeam = d.resources?.find((r) => r.resource_type === "team");
          const unitTitle = (primaryBoat?.name || pairedTeam?.name || "Rescue Unit").replace(/\s*\[DEMO\]/i, "");

          return (
            <div key={d.allocation_id} className={`track-card ${isArrived ? "arrived" : "en-route"}`}>
              <div className="track-card-top">
                <div style={{ minWidth: 0 }}>
                  <span className={`badge ${isArrived ? "badge-low arrival-badge-pop" : "badge-info"}`}>
                    {isArrived ? (
                      <>
                        <CheckCircle2 size={11} /> Rescue Team Arrived
                      </>
                    ) : (
                      <>
                        <Navigation size={11} /> Rescue Boat on the Way
                      </>
                    )}
                  </span>
                  <div className="track-unit-name">
                    {primaryBoat ? <Ship size={15} color={isArrived ? "#6ee7b7" : "#38bdf8"} /> : <Users size={15} color="#6ee7b7" />}
                    <span>{unitTitle}</span>
                  </div>
                  {primaryBoat && pairedTeam && (
                    <div className="track-paired">
                      + {pairedTeam.name.replace(/\s*\[DEMO\]/i, "")}
                    </div>
                  )}
                  <div className="track-inc-title">
                    To: {d.incident_area} · {d.incident_title.replace(/^\[FICTIONAL\]\s*/i, "")}
                  </div>
                </div>

                <div className="track-eta-box">
                  <div className="track-eta-label">
                    <Clock size={10} /> {isArrived ? "STATUS" : "EST. ARRIVAL"}
                  </div>
                  <div className={`track-eta-val ${isArrived ? "arrived-text" : ""}`}>
                    {isArrived ? "ARRIVED" : formatSimEta(remainingSec)}
                  </div>
                </div>
              </div>

              <div>
                <div className="track-progress-rail">
                  <div
                    className={`track-progress-fill ${isArrived ? "arrived" : ""}`}
                    style={{ width: `${pct}%` }}
                  />
                  <div
                    className={`track-progress-pip ${isArrived ? "arrived" : ""}`}
                    style={{ left: `calc(${pct}% - 11px)` }}
                  >
                    {isArrived ? "✓" : "▲"}
                  </div>
                </div>
                <div className="track-steps">
                  {STEPS.map((label, idx) => (
                    <div
                      key={label}
                      className={`track-step ${stepIdx >= idx ? "done" : ""} ${stepIdx === idx && !isArrived ? "current" : ""}`}
                    >
                      <span className="track-step-dot" />
                      <span>{label}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="track-metrics">
                <div>
                  <span className="track-metric-label">Distance Left</span>
                  <span className="track-metric-value">{remainingKm.toFixed(2)} km</span>
                </div>
                <div>
                  <span className="track-metric-label">Progress</span>
                  <span className="track-metric-value">{pct}%</span>
                </div>
                <div>
                  <span className="track-metric-label">Mode</span>
                  <span className="track-metric-value" style={{ fontSize: 12, color: "#fef08a" }}>
                    SIMULATED
                  </span>
                </div>
              </div>

              {isArrived && (
                <div className="arrival-banner">
                  <CheckCircle2 size={17} />
                  <div>
                    <strong>Rescue Team Arrived!</strong>
                    <div style={{ fontSize: 12 }}>
                      Simulated arrival at {d.incident_area}. Tap Complete Rescue to free the boat and team.
                    </div>
                  </div>
                </div>
              )}

              <div className="track-actions">
                <button className="btn btn-sm" onClick={() => onFocusDispatch?.(d)}>
                  <Crosshair size={13} /> Focus Map
                </button>
                <button
                  className={`btn btn-sm ${isArrived ? "btn-success" : "btn-warning"}`}
                  style={{ flex: 1 }}
                  disabled={busy}
                  onClick={() => onComplete?.(d.allocation_id, d.officer_name || "Demo Officer")}
                >
                  <CheckCircle2 size={14} /> Complete Rescue
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
