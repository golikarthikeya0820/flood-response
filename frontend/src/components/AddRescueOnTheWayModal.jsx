import React, { useState } from "react";
import { X, AlertTriangle, Check, MapPin, Loader2 } from "lucide-react";

const SAMPLE_STOP_PINS = [
  { label: "Leave pin blank (unconfirmed location)", area: "", lat: "", lng: "", verified: false },
  { label: "Panjagutta Circle (nearby sample pin)", area: "Panjagutta", lat: "17.4240", lng: "78.4508", verified: true },
  { label: "Somajiguda Main Road (nearby sample pin)", area: "Somajiguda", lat: "17.4212", lng: "78.4590", verified: true },
  { label: "Lakdikapul Bridge (nearby sample pin)", area: "Lakdikapul", lat: "17.4048", lng: "78.4638", verified: true },
  { label: "Amberpet Junction (nearby sample pin)", area: "Amberpet", lat: "17.3920", lng: "78.5105", verified: true },
];

export default function AddRescueOnTheWayModal({
  dispatch,
  currentBoatPosition,
  prefilledReview = null,
  busy,
  onClose,
  onAnalyze,
  onApprove,
  onReject,
}) {
  const [description, setDescription] = useState("");
  const [areaName, setAreaName] = useState("");
  const [locationText, setLocationText] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [verified, setVerified] = useState(true);
  const [peopleCount, setPeopleCount] = useState("3");
  const [severity, setSeverity] = useState("high");
  const [notes, setNotes] = useState("");
  const [officerName, setOfficerName] = useState("Officer Priya (Demo)");

  const [phase, setPhase] = useState(prefilledReview ? "review" : "form"); // form | checking | review
  const [reviewData, setReviewData] = useState(prefilledReview);
  const [decisionNote, setDecisionNote] = useState("");
  const [error, setError] = useState("");

  const applySample = (idx) => {
    const s = SAMPLE_STOP_PINS[idx];
    if (!s) return;
    setAreaName(s.area);
    setLocationText(s.area ? `${s.area} (sample pin)` : "");
    setLatitude(s.lat);
    setLongitude(s.lng);
    setVerified(s.verified);
  };

  const handleAnalyzeSubmit = async (e) => {
    e.preventDefault();
    setError("");
    const hasLat = latitude.trim() !== "";
    const hasLng = longitude.trim() !== "";
    if (hasLat !== hasLng) {
      setError("Enter both Latitude and Longitude, or leave both blank.");
      return;
    }
    try {
      setPhase("checking");
      const res = await onAnalyze(dispatch.allocation_id, {
        description: description.trim(),
        area_name: areaName.trim() || locationText.trim(),
        location_text: locationText.trim() || areaName.trim() || null,
        latitude: hasLat ? Number(latitude) : null,
        longitude: hasLng ? Number(longitude) : null,
        location_is_verified: hasLat && hasLng ? verified : false,
        people_count: Number(peopleCount || 0),
        severity,
        notes: notes.trim(),
        officer_name: officerName.trim() || "Duty Officer",
        current_lat: currentBoatPosition?.lat ?? null,
        current_lng: currentBoatPosition?.lng ?? null,
      });
      setReviewData(res);
      setPhase("review");
    } catch (err) {
      setPhase("form");
      setError(err.message);
    }
  };

  const handleApproveClick = async () => {
    setError("");
    try {
      await onApprove(dispatch.allocation_id, reviewData.stop.id, {
        officer_name: officerName.trim() || "Duty Officer",
        decision_note: decisionNote.trim(),
        current_lat: currentBoatPosition?.lat ?? null,
        current_lng: currentBoatPosition?.lng ?? null,
      });
      onClose();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleRejectClick = async () => {
    setError("");
    try {
      await onReject(dispatch.allocation_id, reviewData.stop.id, {
        officer_name: officerName.trim() || "Duty Officer",
        decision_note: decisionNote.trim(),
      });
      onClose();
    } catch (err) {
      setError(err.message);
    }
  };

  if (phase === "checking") {
    return (
      <div className="modal-backdrop" role="dialog" aria-modal="true">
        <div className="modal" style={{ maxWidth: 420, textAlign: "center" }}>
          <div className="modal-body" style={{ padding: "36px 24px", alignItems: "center" }}>
            <Loader2 size={28} color="#111111" style={{ animation: "spin 1s linear infinite" }} />
            <h3 style={{ margin: "6px 0 0" }}>Checking additional rescue...</h3>
            <p className="helper" style={{ margin: 0 }}>
              Calculating detour distance, safety, and priority (simulated).
            </p>
            <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
          </div>
        </div>
      </div>
    );
  }

  if (phase === "review" && reviewData) {
    const stop = reviewData.stop;
    const isUnknownLoc = stop.location_status === "unknown";

    return (
      <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Review Additional Stop">
        <div className="modal">
          <div className="modal-header">
            <div>
              <h2 style={{ margin: 0, fontSize: 19 }}>Review Additional Rescue Stop</h2>
              <div className="helper">
                {stop.ai_source === "live_gemini" ? "Google Gemini AI analysis" : "Built-in checker analysis"} · Simulated
              </div>
            </div>
            <button className="btn btn-sm" onClick={onClose} aria-label="Close">
              <X size={16} />
            </button>
          </div>

          <div className="modal-body">
            {error && <div className="card-grey" style={{ background: "#fef2f2", color: "#b91c1c" }}>{error}</div>}

            {stop.is_more_critical && (
              <div className="card-grey" style={{ background: "#fef2f2", borderColor: "#fecaca", display: "flex", gap: 10, fontSize: 13.5 }}>
                <AlertTriangle size={20} color="#b91c1c" style={{ flexShrink: 0 }} />
                <div>
                  <strong>Priority Alert:</strong> This emergency is more critical than the original mission. Please reassess carefully — the original mission will not be abandoned automatically.
                </div>
              </div>
            )}

            {isUnknownLoc && (
              <div className="card-grey" style={{ background: "#faf5ff", borderColor: "#e9d5ff", fontSize: 13.5 }}>
                <strong>Location not confirmed.</strong> You cannot add an unconfirmed location to the boat’s navigation route.
              </div>
            )}

            <div className="info-pairs">
              <div className="pair-box">
                <div className="pair-label">Current destination</div>
                <div className="pair-value" style={{ fontSize: 14 }}>
                  {reviewData.current_destination.area_name}
                </div>
                <div className="helper">~{reviewData.current_destination.people_affected} people ({reviewData.current_destination.severity})</div>
              </div>

              <div className="pair-box">
                <div className="pair-label">New rescue location</div>
                <div className="pair-value" style={{ fontSize: 14 }}>
                  <MapPin size={13} style={{ verticalAlign: "-2px" }} /> {stop.area_name}
                </div>
                <div className="helper">~{stop.people_count} people ({stop.severity})</div>
              </div>

              <div className="pair-box">
                <div className="pair-label">Additional distance (sim)</div>
                <div className="pair-value">
                  {isUnknownLoc ? "—" : `+${reviewData.detour_distance_km.toFixed(2)} km`}
                </div>
              </div>

              <div className="pair-box">
                <div className="pair-label">Added ETA (simulated)</div>
                <div className="pair-value">
                  {isUnknownLoc ? "—" : `+${reviewData.added_eta_seconds}s demo`}
                </div>
              </div>
            </div>

            <div className="card-grey" style={{ fontSize: 13.5 }}>
              <strong>AI Check:</strong> {stop.ai_summary}
              <div style={{ marginTop: 6, color: "var(--text-secondary)" }}>
                <strong>Recommendation:</strong> {stop.ai_recommendation}
              </div>
            </div>

            <div className="field">
              <label>Officer note (optional)</label>
              <input
                value={decisionNote}
                onChange={(e) => setDecisionNote(e.target.value)}
                placeholder="Reason for approving or rejecting..."
              />
            </div>
          </div>

          <div className="modal-footer">
            <button className="btn btn-red" disabled={busy} onClick={handleRejectClick}>
              <X size={15} /> Reject Stop
            </button>
            <button
              className="btn btn-yellow"
              disabled={busy || isUnknownLoc}
              onClick={handleApproveClick}
            >
              <Check size={15} /> Approve & Add Stop (Sim)
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Add Rescue on the Way">
      <div className="modal">
        <div className="modal-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 19 }}>Manually Add Rescue Report</h2>
            <div className="helper">
              Optional secondary entry · Boat heading to <strong>{dispatch.incident_area}</strong> · Simulated
            </div>
          </div>
          <button className="btn btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleAnalyzeSubmit}>
          <div className="modal-body">
            {error && <div className="card-grey" style={{ background: "#fef2f2", color: "#b91c1c" }}>{error}</div>}

            <div className="field">
              <label>Describe the new emergency *</label>
              <textarea
                required
                minLength={6}
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Example: 3 people stranded near the bus stop as water rises."
              />
            </div>

            <div className="field">
              <label>Pick a nearby sample pin (or enter coordinates below)</label>
              <select defaultValue="" onChange={(e) => applySample(Number(e.target.value))}>
                <option value="">Choose a sample Hyderabad location...</option>
                {SAMPLE_STOP_PINS.map((s, i) => (
                  <option key={s.label} value={i}>{s.label}</option>
                ))}
              </select>
            </div>

            <div className="form-two">
              <div className="field">
                <label>Area / Landmark</label>
                <input
                  value={areaName}
                  onChange={(e) => setAreaName(e.target.value)}
                  placeholder="e.g., Panjagutta"
                />
              </div>
              <div className="field">
                <label>People needing help</label>
                <input
                  type="number"
                  min={0}
                  value={peopleCount}
                  onChange={(e) => setPeopleCount(e.target.value)}
                />
              </div>
            </div>

            <div className="form-two">
              <div className="field">
                <label>Latitude</label>
                <input type="number" step="any" value={latitude} onChange={(e) => setLatitude(e.target.value)} placeholder="Blank = unconfirmed" />
              </div>
              <div className="field">
                <label>Longitude</label>
                <input type="number" step="any" value={longitude} onChange={(e) => setLongitude(e.target.value)} placeholder="Blank = unconfirmed" />
              </div>
            </div>

            <div className="form-two">
              <div className="field">
                <label>Emergency severity</label>
                <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
              </div>
              <div className="field">
                <label>Officer name</label>
                <input required value={officerName} onChange={(e) => setOfficerName(e.target.value)} />
              </div>
            </div>

            <div className="field">
              <label>Additional notes (optional)</label>
              <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Medical needs, elders, children..." />
            </div>

            <div className="helper" style={{ margin: 0 }}>
              If coordinates are left blank, the stop cannot be added to the route until location is confirmed.
            </div>
          </div>

          <div className="modal-footer">
            <button type="button" className="btn" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-yellow" disabled={busy}>
              Check & Analyze Stop
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
