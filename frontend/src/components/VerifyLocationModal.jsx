import React, { useState } from "react";
import { X } from "lucide-react";

const SAMPLE_VERIFICATIONS = {
  "INC-HYD-005": { lat: "17.3472", lng: "78.5504", text: "Behind old water tank, Street 3, LB Nagar" },
  "INC-HYD-008": { lat: "17.3728", lng: "78.4981", text: "Old Malakpet market east gate" },
};

export default function VerifyLocationModal({ incident, onClose, onVerify, busy }) {
  const sample = SAMPLE_VERIFICATIONS[incident.id];
  const [officerName, setOfficerName] = useState("Officer Rao (Demo)");
  const [areaName, setAreaName] = useState(incident.area_name || "");
  const [locationText, setLocationText] = useState(sample?.text || incident.location_text || "");
  const [latitude, setLatitude] = useState(String(incident.latitude ?? (sample?.lat || "17.3850")));
  const [longitude, setLongitude] = useState(String(incident.longitude ?? (sample?.lng || "78.4867")));
  const [note, setNote] = useState("Location confirmed via simulated callback.");
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await onVerify(incident.id, {
        officer_name: officerName.trim(),
        area_name: areaName.trim(),
        location_text: locationText.trim(),
        latitude: Number(latitude),
        longitude: Number(longitude),
        verification_note: note.trim(),
      });
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Confirm location">
      <div className="modal" style={{ maxWidth: 480 }}>
        <div className="modal-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 18 }}>Confirm location</h2>
            <div className="helper">Once confirmed, this report shows on the Live Map.</div>
          </div>
          <button className="btn btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="modal-body">
            {error && <div className="card-grey" style={{ color: "#b91c1c" }}>{error}</div>}
            <div className="field">
              <label>Officer name</label>
              <input required value={officerName} onChange={(e) => setOfficerName(e.target.value)} />
            </div>
            <div className="field">
              <label>Area</label>
              <input required value={areaName} onChange={(e) => setAreaName(e.target.value)} />
            </div>
            <div className="field">
              <label>Street or landmark</label>
              <input required value={locationText} onChange={(e) => setLocationText(e.target.value)} />
            </div>
            <div className="form-two">
              <div className="field">
                <label>Latitude</label>
                <input required type="number" step="any" value={latitude} onChange={(e) => setLatitude(e.target.value)} />
              </div>
              <div className="field">
                <label>Longitude</label>
                <input required type="number" step="any" value={longitude} onChange={(e) => setLongitude(e.target.value)} />
              </div>
            </div>
            <div className="field">
              <label>Note</label>
              <input required minLength={5} value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
          </div>

          <div className="modal-footer">
            <button type="button" className="btn" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-yellow" disabled={busy}>
              {busy ? "Saving..." : "Confirm Location"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
