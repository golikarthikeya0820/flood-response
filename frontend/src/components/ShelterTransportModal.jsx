import React, { useEffect, useState } from "react";
import { X, MapPin, ShieldCheck, Loader2, AlertTriangle } from "lucide-react";

export default function ShelterTransportModal({
  dispatch,
  busy,
  onClose,
  onRecommend,
  onStartTransport,
}) {
  const defaultPeople = Math.max(1, Number(dispatch?.onboard_people || dispatch?.incident_people || 1));
  const [peopleRescued, setPeopleRescued] = useState(String(defaultPeople));
  const [officerName, setOfficerName] = useState(dispatch?.officer_name || "Officer Priya (Demo)");
  const [recData, setRecData] = useState(null);
  const [selectedShelterId, setSelectedShelterId] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const fetchRecs = async (count) => {
    setLoading(true);
    setError("");
    try {
      const res = await onRecommend(dispatch.allocation_id, { onboard_people: count });
      setRecData(res);
      setSelectedShelterId(res.recommended_shelter?.id || "");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRecs(defaultPeople);
  }, []);

  const allOptions = [
    ...(recData?.recommended_shelter ? [recData.recommended_shelter] : []),
    ...(recData?.alternatives || []),
  ];

  const handleConfirm = async () => {
    setError("");
    if (!selectedShelterId) {
      setError("Please select an open safe shelter.");
      return;
    }
    try {
      await onStartTransport(dispatch.allocation_id, {
        shelter_id: selectedShelterId,
        onboard_people: Math.max(1, Number(peopleRescued || 1)),
        officer_name: officerName.trim() || "Duty Officer",
      });
      onClose();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Transport to Safe Shelter">
      <div className="modal" style={{ maxWidth: 540 }}>
        <div className="modal-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 19 }}>Transport Rescued People to Safe Shelter</h2>
            <div className="helper">
              From {dispatch.incident_area} · Boat stays ON A MISSION until drop-off · Simulated
            </div>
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

          <div className="form-two">
            <div className="field">
              <label>How many people were rescued? (sim)</label>
              <div style={{ display: "flex", gap: 6 }}>
                <input
                  type="number"
                  min={1}
                  max={500}
                  value={peopleRescued}
                  onChange={(e) => setPeopleRescued(e.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={loading}
                  onClick={() => fetchRecs(Math.max(1, Number(peopleRescued || 1)))}
                >
                  Update
                </button>
              </div>
            </div>

            <div className="field">
              <label>Officer name</label>
              <input value={officerName} onChange={(e) => setOfficerName(e.target.value)} />
            </div>
          </div>

          <div className="card-grey" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontWeight: 700, fontSize: 14 }}>Currently onboard (simulated)</span>
            <span className="pill pill-yellow" style={{ fontSize: 13 }}>
              {Math.max(1, Number(peopleRescued || 1))} PEOPLE ONBOARD
            </span>
          </div>

          {loading && (
            <div className="helper" style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} /> Finding nearest open safe shelter...
            </div>
          )}

          {recData?.warning && (
            <div className="card-grey" style={{ background: "#fef2f2", borderColor: "#fecaca", display: "flex", gap: 8, fontSize: 13 }}>
              <AlertTriangle size={18} color="#b91c1c" style={{ flexShrink: 0 }} />
              <div>{recData.warning}</div>
            </div>
          )}

          {!loading && allOptions.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ fontSize: 12.5, fontWeight: 800, color: "var(--black)" }}>
                SELECT SAFE SHELTER DESTINATION
              </div>
              {allOptions.map((s, idx) => {
                const selected = selectedShelterId === s.id;
                return (
                  <button
                    key={s.id}
                    type="button"
                    className={`list-card ${selected ? "selected" : ""}`}
                    onClick={() => setSelectedShelterId(s.id)}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                        <strong>{s.name.replace(/\s*\[DEMO\]/i, "")}</strong>
                        {idx === 0 && <span className="pill pill-yellow">Recommended</span>}
                      </div>
                      <div className="list-card-sub">
                        <MapPin size={12} style={{ verticalAlign: "-1px" }} /> {s.area_name} · {s.distance_km} km · ~{s.simulated_eta_seconds}s sim ETA
                      </div>
                      <div className="helper" style={{ margin: "2px 0 0" }}>
                        {s.available_capacity} open spaces ({s.current_occupancy}/{s.total_capacity} occupied)
                      </div>
                    </div>
                    <span className={`pill ${s.status === "open" ? "pill-available" : "pill-busy"}`}>
                      {s.display_status}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="modal-footer">
          <button className="btn" onClick={onClose}>Cancel</button>
          <button
            className="btn btn-yellow"
            disabled={busy || loading || !selectedShelterId}
            onClick={handleConfirm}
          >
            <ShieldCheck size={15} /> Approve & Transport to Shelter (Sim)
          </button>
        </div>
      </div>
    </div>
  );
}
