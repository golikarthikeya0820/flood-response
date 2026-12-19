import React from "react";
import { LogOut, PlusCircle, Phone, Ship, Home, MapPin } from "lucide-react";

export default function CitizenDashboard({
  user,
  myReports = [],
  activeDispatches = [],
  shelters = [],
  onReportFlood,
  onCallForHelp,
  onLogout,
}) {
  return (
    <div style={{ minHeight: "100vh", background: "#ffffff" }}>
      <div className="demo-strip">
        Citizen Portal · Fictional Hyderabad demo · All rescues are simulated
      </div>

      <header className="topbar">
        <div className="topbar-inner">
          <div>
            <div className="brand-name">FloodResponseAI</div>
            <div className="brand-tagline">Welcome, {user?.name || "Citizen"}</div>
          </div>
          <button className="btn btn-sm" onClick={onLogout}>
            <LogOut size={14} /> Logout
          </button>
        </div>
      </header>

      <main className="page-wrap" style={{ maxWidth: 820, display: "flex", flexDirection: "column", gap: 22 }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
          <button className="btn btn-lg btn-yellow" onClick={onReportFlood}>
            <PlusCircle size={20} /> REPORT FLOOD / SOS
          </button>
          <button className="btn btn-lg btn-black" onClick={onCallForHelp}>
            <Phone size={20} /> CALL FOR HELP
          </button>
        </div>

        {/* Active Rescue Boats */}
        <section>
          <h2 className="section-heading" style={{ marginBottom: 10 }}>
            <Ship size={18} style={{ verticalAlign: "-3px" }} /> Active Rescue Boats
          </h2>
          {activeDispatches.length === 0 ? (
            <div className="card-grey" style={{ fontSize: 14, color: "var(--text-secondary)" }}>
              No rescue boats are currently moving.
            </div>
          ) : (
            <div className="list-stack">
              {activeDispatches.map((d) => (
                <div key={d.allocation_id} className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <div>
                    <strong>{d.resources?.[0]?.name?.replace(/\s*\[DEMO\]/i, "") || "Rescue Boat"}</strong>
                    <div className="helper" style={{ margin: "2px 0 0" }}>
                      Heading to {d.next_destination?.area_name || d.incident_area} · Simulated
                    </div>
                  </div>
                  <span className="pill pill-yellow">
                    {d.transport_status === "transporting" ? "Transporting people" : "On the way"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Nearby Safe Shelters */}
        <section>
          <h2 className="section-heading" style={{ marginBottom: 10 }}>
            <Home size={18} style={{ verticalAlign: "-3px" }} /> Nearby Safe Shelters
          </h2>
          <div className="list-stack">
            {shelters.map((s) => (
              <div key={s.id} className="list-card" style={{ cursor: "default" }}>
                <div>
                  <div className="list-card-title">{s.name.replace(/\s*\[DEMO\]/i, "")}</div>
                  <div className="list-card-sub">
                    <MapPin size={12} style={{ verticalAlign: "-1px" }} /> {s.area_name} · {s.available_capacity} open spaces
                  </div>
                </div>
                <span className={`pill ${s.status === "open" ? "pill-available" : s.status === "nearly_full" ? "pill-busy" : "pill-critical"}`}>
                  {s.display_status}
                </span>
              </div>
            ))}
          </div>
        </section>

        {/* My Submitted Reports */}
        <section>
          <h2 className="section-heading" style={{ marginBottom: 10 }}>
            My Submitted Reports ({myReports.length})
          </h2>
          {myReports.length === 0 ? (
            <div className="card-grey" style={{ fontSize: 14, color: "var(--text-secondary)" }}>
              You haven’t submitted any flood reports yet.
            </div>
          ) : (
            <div className="list-stack">
              {myReports.map((r) => (
                <div key={r.id} className="card">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <strong>{r.area_name}</strong>
                    <span className={`pill pill-${r.incident_severity || "neutral"}`}>
                      {(r.incident_severity || "review").toUpperCase()}
                    </span>
                  </div>
                  <div style={{ fontSize: 14, marginTop: 6 }}>{r.raw_text}</div>
                  <div className="helper" style={{ marginTop: 6 }}>
                    Status: <strong>{r.incident_status}</strong> · People: ~{r.reported_people_affected ?? "Not stated"}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
