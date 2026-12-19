import React from "react";
import { ArrowRight, CheckCircle2, RotateCcw, Ship, Users } from "lucide-react";

const STEPS = [
  { num: 1, title: "Citizen submits flood report", button: "Submit Fictional Report" },
  { num: 2, title: "AI analyses the report", button: "Next" },
  { num: 3, title: "Emergency severity is displayed", button: "Recommend Boat & Team" },
  { num: 4, title: "Rescue boat and team are recommended", button: "Approve Dispatch (Sim)" },
  { num: 5, title: "Officer approves dispatch", button: "Watch Boat on Map" },
  { num: 6, title: "Boat moves on the map", button: "Mark Arrived" },
  { num: 7, title: "Rescue team arrives", button: "Complete Rescue" },
  { num: 8, title: "Rescue is completed", button: "Done" },
];

export default function DemoRescueScreen({
  step,
  demoData,
  busy,
  onNext,
  onRestart,
  onGoHome,
  onLaunchEnRouteDemo,
}) {
  const current = STEPS[Math.max(0, Math.min(STEPS.length - 1, step - 1))];
  const inc = demoData?.incident;
  const prop = demoData?.proposal;

  return (
    <div className="demo-card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <span className="pill pill-yellow">DEMO RESCUE · Step {step} of 8</span>
        <span className="pill pill-neutral">Simulated demo data</span>
      </div>

      <div className="demo-progress-row" aria-hidden="true">
        {STEPS.map((s) => (
          <div
            key={s.num}
            className={`demo-seg ${s.num < step ? "done" : s.num === step ? "active" : ""}`}
          />
        ))}
      </div>

      <h2 style={{ margin: "0 0 10px", fontSize: 24, fontWeight: 800, color: "var(--black)" }}>
        {step}. {current.title}
      </h2>

      {/* Step Content */}
      {step === 1 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="card-grey" style={{ fontSize: 15 }}>
            <strong>Fictional scenario:</strong>
            <p style={{ margin: "6px 0 0", color: "var(--text-secondary)" }}>
              “A residential area in Banjara Hills is experiencing heavy flooding. Water is rising, roads are blocked, and 15 people may be trapped.”
            </p>
          </div>
          {onLaunchEnRouteDemo && (
            <div className="card-grey" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", background: "#fefce8", borderColor: "#fde047" }}>
              <div style={{ fontSize: 13.5 }}>
                <strong>PLAY FULL FLOOD RESCUE DEMO (8 Fictional Reports)</strong>
                <div className="helper" style={{ margin: "2px 0 0", color: "#713f12" }}>
                  Loads 8 fictional Hyderabad reports (Moosarambagh, Malakpet, Chaderghat, Nampally, Saidabad, Amberpet, Dilsukhnagar, Malakpet Residential), analyzes them live with Gemini AI, dispatches a boat, and discovers nearby stops along the route.
                </div>
              </div>
              <button className="btn btn-yellow btn-sm" disabled={busy} onClick={onLaunchEnRouteDemo}>
                PLAY FULL FLOOD RESCUE DEMO
              </button>
            </div>
          )}
        </div>
      )}

      {step === 2 && inc && (
        <div className="card-grey" style={{ display: "flex", flexDirection: "column", gap: 8, fontSize: 14.5 }}>
          <div><strong>Report received and checked.</strong></div>
          <div style={{ color: "var(--text-secondary)" }}>
            Checker used: <strong>{demoData.analysisSource === "live_gemini" ? "Google Gemini AI" : "Built-in rule checker (no Gemini key set)"}</strong>
          </div>
          <div style={{ color: "var(--text-secondary)" }}>
            Location: <strong>{inc.area_name}</strong> · People possibly needing help: <strong>~{inc.estimated_people_affected}</strong>
          </div>
        </div>
      )}

      {step === 3 && inc && (
        <div className="info-pairs">
          <div className="pair-box">
            <div className="pair-label">Situation</div>
            <div className="pair-value">
              <span className="pill pill-critical" style={{ fontSize: 14, padding: "5px 12px" }}>
                {inc.severity.charAt(0).toUpperCase() + inc.severity.slice(1)}
              </span>
            </div>
          </div>
          <div className="pair-box">
            <div className="pair-label">People possibly needing help</div>
            <div className="pair-value">~{inc.estimated_people_affected} people</div>
          </div>
          <div className="pair-box">
            <div className="pair-label">Location</div>
            <div className="pair-value">{inc.area_name}</div>
          </div>
          <div className="pair-box">
            <div className="pair-label">Recommended action</div>
            <div className="pair-value" style={{ fontSize: 13.5, fontWeight: 600 }}>
              Send nearest rescue boat & team (needs officer approval).
            </div>
          </div>
        </div>
      )}

      {step === 4 && prop && (
        <div className="card-grey" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {(prop.resources || []).map((r) => (
            <div key={r.id} style={{ display: "flex", alignItems: "center", gap: 10 }}>
              {r.resource_type === "boat" ? <Ship size={18} /> : <Users size={18} />}
              <div>
                <strong>{r.name.replace(/\s*\[DEMO\]/i, "")}</strong>
                <div className="helper" style={{ margin: 0 }}>{r.distance_km} km away</div>
              </div>
            </div>
          ))}
          <div className="helper" style={{ marginTop: 4 }}>
            Waiting for officer approval before moving the boat.
          </div>
        </div>
      )}

      {step === 5 && (
        <div className="card-grey" style={{ fontSize: 15, display: "flex", alignItems: "center", gap: 10 }}>
          <CheckCircle2 size={22} color="#15803d" />
          <div>
            <strong>Officer approved the simulated dispatch.</strong>
            <div className="helper" style={{ margin: 0 }}>
              No real boat or emergency alert was triggered.
            </div>
          </div>
        </div>
      )}

      {step === 7 && (
        <div className="card-grey" style={{ fontSize: 15, background: "#f0fdf4", borderColor: "#bbf7d0", display: "flex", alignItems: "center", gap: 10 }}>
          <CheckCircle2 size={24} color="#15803d" />
          <div>
            <strong>Rescue team arrived!</strong>
            <div className="helper" style={{ margin: 0, color: "#166534" }}>
              Simulated arrival logged in Activity History.
            </div>
          </div>
        </div>
      )}

      {step === 8 && (
        <div className="card-grey" style={{ fontSize: 15, display: "flex", alignItems: "center", gap: 10 }}>
          <CheckCircle2 size={24} color="#15803d" />
          <div>
            <strong>Rescue completed!</strong>
            <div className="helper" style={{ margin: 0 }}>
              The rescue boat and team are now back in the available fleet.
            </div>
          </div>
        </div>
      )}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, marginTop: 22, flexWrap: "wrap" }}>
        <button className="btn btn-sm" disabled={busy} onClick={onRestart}>
          <RotateCcw size={14} /> Restart
        </button>

        {step < 8 ? (
          <button className="btn btn-yellow" disabled={busy} onClick={onNext}>
            {busy ? "Please wait..." : (
              <>
                {current.button} <ArrowRight size={16} />
              </>
            )}
          </button>
        ) : (
          <button className="btn btn-black" onClick={onGoHome}>
            Back to Home
          </button>
        )}
      </div>
    </div>
  );
}
