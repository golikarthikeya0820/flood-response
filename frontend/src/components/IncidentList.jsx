import React from "react";
import { MapPin, ChevronRight } from "lucide-react";

function cleanTitle(title = "") {
  return title.replace(/^\[FICTIONAL\]\s*/i, "");
}

function severityPill(sev) {
  const map = {
    critical: { label: "Critical", cls: "pill-critical" },
    high: { label: "High", cls: "pill-high" },
    medium: { label: "Medium", cls: "pill-medium" },
    low: { label: "Low", cls: "pill-low" },
    unknown: { label: "Needs review", cls: "pill-unknown" },
  };
  return map[sev] || map.unknown;
}

export default function IncidentList({
  incidents,
  selectedId,
  filter,
  onFilterChange,
  onSelect,
}) {
  return (
    <div>
      <div className="chip-row">
        {[
          { key: "all", label: "All" },
          { key: "urgent", label: "Critical / High" },
          { key: "unknown", label: "Unconfirmed" },
          { key: "conflict", label: "Conflicting" },
        ].map((f) => (
          <button
            key={f.key}
            className={`chip ${filter === f.key ? "active" : ""}`}
            onClick={() => onFilterChange(f.key)}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="list-stack">
        {incidents.length === 0 ? (
          <div className="card-grey" style={{ textAlign: "center", color: "var(--text-muted)" }}>
            No flood reports match this filter.
          </div>
        ) : (
          incidents.map((inc) => {
            const pill = severityPill(inc.severity);
            return (
              <button
                key={inc.id}
                className={`list-card ${selectedId === inc.id ? "selected" : ""}`}
                onClick={() => onSelect(inc.id)}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4, flexWrap: "wrap" }}>
                    <span className={`pill ${pill.cls}`}>{pill.label}</span>
                    {String(inc.title || "").toLowerCase().includes("phone call") && (
                      <span className="pill pill-yellow">PHONE CALL</span>
                    )}
                    {inc.location_status === "unknown" && (
                      <span className="pill pill-unknown">Unconfirmed</span>
                    )}
                    {inc.has_contradiction && (
                      <span className="pill pill-critical">Conflicting</span>
                    )}
                  </div>
                  <div className="list-card-title">{cleanTitle(inc.title)}</div>
                  <div className="list-card-sub">
                    <MapPin size={12} style={{ verticalAlign: "-1px" }} /> {inc.area_name}
                    {inc.estimated_people_affected > 0 && ` · ~${inc.estimated_people_affected} people`}
                  </div>
                </div>
                <ChevronRight size={18} color="#71717a" style={{ flexShrink: 0 }} />
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
