import React, { useState } from "react";
import { X, AlertTriangle, ArrowRight, Check, MapPin } from "lucide-react";

export default function ConfirmRouteStopModal({
  dispatch,
  recommendation,
  busy,
  onClose,
  onConfirm,
}) {
  const [officerName, setOfficerName] = useState("Officer Priya (Demo)");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  if (!dispatch || !recommendation) return null;

  const isMoreCritical = Boolean(recommendation.analysis?.is_more_critical);
  const existingStops = (dispatch.en_route_stops || [])
    .filter((s) => s.status === "approved" || s.status === "arrived")
    .map((s) => s.area_name);

  const handleConfirm = async () => {
    setError("");
    try {
      await onConfirm(dispatch.allocation_id, recommendation.incident_id, {
        officer_name: officerName.trim() || "Duty Officer",
        decision_note: note.trim() || "Officer approved AI-discovered nearby rescue stop.",
      });
      onClose();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Confirm adding rescue stop">
      <div className="modal" style={{ maxWidth: 520 }}>
        <div className="modal-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 19 }}>Confirm Adding Rescue Stop</h2>
            <div className="helper">Explicit officer approval required · Simulated route update</div>
          </div>
          <button className="btn btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          {error && (
            <div className="card-grey" style={{ background: "#fef2f2", color: "#b91c1c", fontSize: 13 }}>
              {error}
            </div>
          )}

          {isMoreCritical && (
            <div className="card-grey" style={{ background: "#fef2f2", borderColor: "#fecaca", display: "flex", gap: 9, fontSize: 13.5 }}>
              <AlertTriangle size={19} color="#b91c1c" style={{ flexShrink: 0 }} />
              <div>
                <strong>Priority Warning:</strong> {recommendation.area_name} appears more critical than {dispatch.incident_area}. Adding it keeps your original mission active — nothing is abandoned automatically.
              </div>
            </div>
          )}

          <div className="card-grey" style={{ fontSize: 13.5 }}>
            <div style={{ fontWeight: 700, marginBottom: 6 }}>Revised Route (Simulated)</div>
            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <span className="pill pill-neutral">Current Boat</span>
              {existingStops.map((st) => (
                <React.Fragment key={st}>
                  <ArrowRight size={13} color="#71717a" />
                  <span className="pill pill-neutral">{st}</span>
                </React.Fragment>
              ))}
              <ArrowRight size={13} color="#71717a" />
              <span className="pill pill-yellow">
                <MapPin size={11} /> {recommendation.area_name}
              </span>
              <ArrowRight size={13} color="#71717a" />
              <span className="pill pill-neutral">{dispatch.incident_area}</span>
            </div>
          </div>

          <div className="info-pairs">
            <div className="pair-box">
              <div className="pair-label">Additional distance (sim)</div>
              <div className="pair-value">+{recommendation.detour_distance_km.toFixed(2)} km</div>
            </div>
            <div className="pair-box">
              <div className="pair-label">Updated simulated ETA</div>
              <div className="pair-value">{recommendation.updated_sim_eta_seconds}s demo</div>
              <div className="helper" style={{ margin: 0 }}>+{recommendation.added_eta_seconds}s added</div>
            </div>
            <div className="pair-box">
              <div className="pair-label">People potentially stranded</div>
              <div className="pair-value">~{recommendation.people_potentially_stranded} people</div>
            </div>
            <div className="pair-box">
              <div className="pair-label">Distance from route</div>
              <div className="pair-value">{recommendation.distance_from_route_km.toFixed(2)} km</div>
            </div>
          </div>

          <div className="card-grey" style={{ fontSize: 13 }}>
            <strong>{recommendation.analysis?.ai_source === "live_gemini" ? "Gemini AI:" : "AI Check:"}</strong>{" "}
            {recommendation.analysis?.recommendation}
          </div>

          <div className="form-two">
            <div className="field">
              <label>Officer name</label>
              <input value={officerName} onChange={(e) => setOfficerName(e.target.value)} />
            </div>
            <div className="field">
              <label>Note (optional)</label>
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Approval reason..." />
            </div>
          </div>
        </div>

        <div className="modal-footer">
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-yellow" disabled={busy || !officerName.trim()} onClick={handleConfirm}>
            <Check size={15} /> Confirm & Add to Rescue Route
          </button>
        </div>
      </div>
    </div>
  );
}
