import React from "react";
import {
  ArrowRight,
  CheckCircle2,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  X,
} from "lucide-react";

const DEMO_STEPS = [
  {
    num: 1,
    title: "Citizen Submits a Flood Report",
    desc: "Fictional scenario: “A residential area is experiencing heavy flooding. Water is rising, roads are blocked, and 15 people may be trapped.”",
    cta: "Submit Demo Report",
  },
  {
    num: 2,
    title: "AI Analyses the Report",
    desc: "The backend reads the text, pulls out people count, water & road conditions, missing details, and trust level.",
    cta: "Show in Flood Reports",
  },
  {
    num: 3,
    title: "Added to Flood Reports",
    desc: "The new fictional report is now saved in SQLite and visible inside the Flood Reports list.",
    cta: "Check Severity & People",
  },
  {
    num: 4,
    title: "Severity & People Identified",
    desc: "Emergency severity and the estimated 15 people possibly needing help are highlighted clearly without exaggerating unverified facts.",
    cta: "See Priority Rank",
  },
  {
    num: 5,
    title: "Placed in Priority List",
    desc: "Flood reports are automatically sorted so the most urgent life-safety emergencies appear at the top.",
    cta: "Suggest Rescue Plan",
  },
  {
    num: 6,
    title: "Recommended Boat & Rescue Team",
    desc: "The system picks the closest available rescue boat and team and waits for officer approval.",
    cta: "Approve as Demo Officer",
  },
  {
    num: 7,
    title: "Demo Officer Approves Dispatch (Sim)",
    desc: "A human officer explicitly approves the simulated plan. No real boats are contacted.",
    cta: "Watch Boat on Map",
  },
  {
    num: 8,
    title: "Rescue Boat on the Way (Simulated)",
    desc: "Watch the animated boat glide along the route from its base with live estimated arrival and distance left.",
    cta: "Wait / Jump to Arrival",
  },
  {
    num: 9,
    title: "Rescue Team Arrived (Simulated)",
    desc: "The simulated rescue unit has reached the flooded neighborhood and is marked Arrived in the activity log.",
    cta: "Complete Rescue & Free Team",
  },
  {
    num: 10,
    title: "Rescue Complete — Resources Freed!",
    desc: "The simulated rescue is finished. Both the boat and rescue team are back to Ready to Help for the next emergency.",
    cta: "Finish Demo",
  },
];

export default function DemoModeDock({
  step,
  autoPlay,
  busy,
  demoData,
  priorityRank,
  totalIncidents,
  isBoatArrived,
  onNext,
  onToggleAuto,
  onRestart,
  onClose,
}) {
  const meta = DEMO_STEPS[Math.max(0, Math.min(DEMO_STEPS.length - 1, step - 1))];

  const getDynamicDetail = () => {
    if (step === 2 && demoData?.analysisSource) {
      return `Analyzed by ${demoData.analysisSource === "live_gemini" ? "Google Gemini AI (live)" : "built-in backup checker (no key set)"} · ~${demoData.incident?.estimated_people_affected ?? 15} people estimated.`;
    }
    if (step === 4 && demoData?.incident) {
      return `Severity: ${demoData.incident.severity.toUpperCase()} · People possibly trapped: ~${demoData.incident.estimated_people_affected} · Trust: ${Math.round(demoData.incident.reliability_score)}%.`;
    }
    if (step === 5 && priorityRank) {
      return `Ranked #${priorityRank} out of ${totalIncidents} active flood reports based on urgency and trust level.`;
    }
    if (step === 6 && demoData?.proposal) {
      const names = (demoData.proposal.resources || [])
        .map((r) => r.name.replace(/\s*\[DEMO\]/i, ""))
        .join(" + ");
      return `Suggested: ${names} (${demoData.proposal.distance_km} km away · waiting for officer approval).`;
    }
    if (step === 8) {
      return isBoatArrived
        ? "The simulated boat has reached the location! Move to Step 9."
        : "Animation running live on the map above — wait a few seconds for arrival or tap Next Step.";
    }
    return meta.desc;
  };

  return (
    <div className="demo-dock" role="region" aria-label="Interactive Demo Mode">
      <div className="demo-dock-header">
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span className="badge badge-info">
            <Sparkles size={11} /> DEMO MODE · Step {step} of 10
          </span>
          <span className="badge badge-pending">FICTIONAL DEMO DATA · SIMULATED</span>
        </div>

        <button className="btn btn-sm" onClick={onClose} aria-label="Exit Demo Mode">
          <X size={14} /> Exit
        </button>
      </div>

      <div className="demo-step-rail" aria-hidden="true">
        {DEMO_STEPS.map((s) => (
          <div
            key={s.num}
            className={`demo-step-pill ${s.num < step ? "done" : s.num === step ? "active" : ""}`}
          />
        ))}
      </div>

      <div className="demo-dock-body">
        <div>
          <div style={{ fontSize: 16, fontWeight: 800, color: "#fff" }}>
            {step}. {meta.title}
          </div>
          <div style={{ fontSize: 13.5, color: "var(--text-secondary)", marginTop: 2 }}>
            {getDynamicDetail()}
          </div>
        </div>

        <div className="demo-dock-actions">
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn btn-sm" onClick={onToggleAuto} disabled={step >= 10}>
              {autoPlay ? <Pause size={14} /> : <Play size={14} />}
              {autoPlay ? "Pause Auto-Play" : "Play Full Demo"}
            </button>
            <button className="btn btn-sm" onClick={onRestart} disabled={busy}>
              <RotateCcw size={14} /> Restart
            </button>
          </div>

          {step < 10 ? (
            <button className="btn btn-primary" disabled={busy} onClick={onNext}>
              {busy ? "Working..." : (
                <>
                  {meta.cta} <ArrowRight size={15} />
                </>
              )}
            </button>
          ) : (
            <button className="btn btn-success" onClick={onClose}>
              <CheckCircle2 size={15} /> Done — Back to App
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
