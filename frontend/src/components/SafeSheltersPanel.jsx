import React from "react";
import { Home } from "lucide-react";

function shelterPill(status) {
  if (status === "open") return { label: "OPEN", cls: "pill-available" };
  if (status === "nearly_full") return { label: "NEARLY FULL", cls: "pill-busy" };
  return { label: status.toUpperCase(), cls: "pill-critical" };
}

export default function SafeSheltersPanel({ shelterData }) {
  const shelters = shelterData?.shelters || [];
  const summary = shelterData?.summary || {
    total_people_in_shelters: 0,
    open_shelters: 0,
    nearly_full_shelters: 0,
    full_shelters: 0,
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* 4 Summary Tiles */}
      <div className="fleet-counts-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))" }}>
        <div className="fleet-count-tile">
          <div className="fleet-count-num">{summary.total_people_in_shelters}</div>
          <div className="fleet-count-lbl">Total people in shelters</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num c-green">{summary.open_shelters}</div>
          <div className="fleet-count-lbl">Open shelters</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num c-orange">{summary.nearly_full_shelters}</div>
          <div className="fleet-count-lbl">Nearly full</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num" style={{ color: "#b91c1c" }}>{summary.full_shelters}</div>
          <div className="fleet-count-lbl">Full shelters</div>
        </div>
      </div>

      {/* Shelter Table */}
      <div>
        <h3 className="fleet-section-title">
          <Home size={16} /> SAFE SHELTERS ({shelters.length})
        </h3>
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          <div className="table-wrap">
            <table className="simple-table">
              <thead>
                <tr>
                  <th>Shelter name</th>
                  <th>People present</th>
                  <th>Total capacity</th>
                  <th>Available spaces</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {shelters.map((s) => {
                  const pill = shelterPill(s.status);
                  const pct = Math.min(100, Math.round((s.current_occupancy / Math.max(1, s.total_capacity)) * 100));
                  return (
                    <tr key={s.id}>
                      <td>
                        <div style={{ fontWeight: 700, color: "var(--black)" }}>
                          {s.name.replace(/\s*\[DEMO\]/i, "")}
                        </div>
                        <div className="helper" style={{ margin: "2px 0 4px" }}>{s.area_name} · Simulated</div>
                        <div style={{ width: "100%", maxWidth: 180, height: 6, borderRadius: 999, background: "#e5e7eb", overflow: "hidden" }}>
                          <div
                            style={{
                              width: `${pct}%`,
                              height: "100%",
                              background: s.status === "full" ? "#dc2626" : s.status === "nearly_full" ? "#ea580c" : "#16a34a",
                            }}
                          />
                        </div>
                      </td>
                      <td style={{ fontWeight: 700 }}>{s.current_occupancy}</td>
                      <td>{s.total_capacity}</td>
                      <td style={{ fontWeight: 700, color: s.available_capacity > 0 ? "#15803d" : "#b91c1c" }}>
                        {s.available_capacity}
                      </td>
                      <td>
                        <span className={`pill ${pill.cls}`}>{pill.label}</span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
