import React from "react";
import { Ship, Users, MapPin } from "lucide-react";

const STATUS_WORDS = {
  available: "Ready to Help",
  proposed: "Reserved in Plan",
  dispatched: "On a Rescue (Sim)",
  unavailable: "Unavailable",
};

export default function ResourcesPanel({ resources }) {
  const boats = resources.filter((r) => r.resource_type === "boat");
  const teams = resources.filter((r) => r.resource_type === "team");

  const renderGroup = (title, items, Icon) => (
    <div style={{ marginBottom: 22 }}>
      <h3 style={{ display: "flex", alignItems: "center", gap: 8, margin: "0 0 12px", fontSize: 17, fontWeight: 800, color: "#fff" }}>
        <Icon size={18} color="#38bdf8" /> {title} ({items.length})
      </h3>
      <div className="cards-grid">
        {items.map((r) => (
          <div key={r.id} className={`resource-card ${r.status}`}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <strong style={{ fontSize: 15.5, color: "#fff" }}>{r.name.replace(/\s*\[DEMO\]/i, "")}</strong>
              <span
                className={`badge ${
                  r.status === "available"
                    ? "badge-low"
                    : r.status === "proposed"
                    ? "badge-pending"
                    : "badge-info"
                }`}
              >
                {STATUS_WORDS[r.status] || r.status}
              </span>
            </div>
            <div style={{ fontSize: 13, color: "var(--text-secondary)", marginTop: 6, display: "flex", alignItems: "center", gap: 6 }}>
              <MapPin size={13} /> Based at {r.base_name}
            </div>
            <div className="helper-text" style={{ marginTop: 6 }}>
              Can carry up to <strong>{r.capacity_people} people</strong> · Fictional demo unit
            </div>
          </div>
        ))}
      </div>
    </div>
  );

  return (
    <div>
      <div className="panel" style={{ marginBottom: 18 }}>
        <div className="panel-body" style={{ fontSize: 13.5, color: "var(--text-secondary)" }}>
          This fictional Hyderabad demo has a limited fleet of <strong>{boats.length} rescue boats</strong> and <strong>{teams.length} rescue teams</strong>, so the app helps officers prioritize the most urgent floods first.
        </div>
      </div>
      {renderGroup("Rescue Boats", boats, Ship)}
      {renderGroup("Rescue Teams", teams, Users)}
    </div>
  );
}
