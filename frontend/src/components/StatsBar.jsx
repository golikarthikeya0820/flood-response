import React from "react";

export default function StatsBar({ stats }) {
  if (!stats) return null;
  const boats = stats.fleet?.boat || { available: 0, total: 0 };
  const teams = stats.fleet?.team || { available: 0, total: 0 };

  return (
    <section className="stats-strip" aria-label="Operational summary metrics">
      <div className="stat-card">
        <div className="stat-label">Canonical Incidents</div>
        <div className="stat-value">
          {stats.total_incidents}
          <span className="stat-sub">{stats.total_reports} reports</span>
        </div>
      </div>

      <div className="stat-card">
        <div className="stat-label">Duplicates Linked</div>
        <div className="stat-value" style={{ color: "#7dd3fc" }}>
          {stats.duplicates_linked}
          <span className="stat-sub">preserved</span>
        </div>
      </div>

      <div className={`stat-card ${stats.location_unknown > 0 ? "alert-unknown" : ""}`}>
        <div className="stat-label">Location Unknown</div>
        <div className="stat-value" style={{ color: "#d8b4fe" }}>
          {stats.location_unknown}
          <span className="stat-sub">off map</span>
        </div>
      </div>

      <div className={`stat-card ${stats.contradictions_incidents > 0 ? "alert-conflict" : ""}`}>
        <div className="stat-label">Conflicts Flagged</div>
        <div className="stat-value" style={{ color: "#fda4af" }}>
          {stats.contradictions_incidents}
          <span className="stat-sub">{stats.unresolved_contradictions} pairs</span>
        </div>
      </div>

      <div className="stat-card">
        <div className="stat-label">Rescue Boats</div>
        <div className="stat-value" style={{ color: "#6ee7b7" }}>
          {boats.available}
          <span className="stat-sub">/ {boats.total} avail.</span>
        </div>
      </div>

      <div className="stat-card">
        <div className="stat-label">Rescue Teams</div>
        <div className="stat-value" style={{ color: "#6ee7b7" }}>
          {teams.available}
          <span className="stat-sub">/ {teams.total} avail.</span>
        </div>
      </div>

      <div className={`stat-card ${stats.pending_approvals > 0 ? "alert-pending" : ""}`}>
        <div className="stat-label">Pending Approvals</div>
        <div className="stat-value" style={{ color: "#fde68a" }}>
          {stats.pending_approvals}
          <span className="stat-sub">{stats.active_dispatches} dispatched</span>
        </div>
      </div>
    </section>
  );
}
