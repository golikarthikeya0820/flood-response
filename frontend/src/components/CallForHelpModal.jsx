import React, { useState } from "react";
import { X, Phone } from "lucide-react";

export default function CallForHelpModal({ defaultName = "", defaultMobile = "", onClose }) {
  const [name, setName] = useState(defaultName);
  const [mobile, setMobile] = useState(defaultMobile);
  const [description, setDescription] = useState("");
  const [people, setPeople] = useState(1);
  const [calling, setCalling] = useState(false);

  const handleCall112 = async () => {
    if (calling) return;
    setCalling(true);

    let lat = null;
    let lng = null;
    let gpsStatus = "GPS unavailable";

    if (navigator.geolocation) {
      try {
        const pos = await new Promise((resolve, reject) =>
          navigator.geolocation.getCurrentPosition(resolve, reject, {
            enableHighAccuracy: true,
            timeout: 4000,
          })
        );
        lat = pos.coords.latitude;
        lng = pos.coords.longitude;
        gpsStatus = "GPS captured";
      } catch {
        // Never block the emergency call when GPS is denied or unavailable
        gpsStatus = "GPS unavailable";
      }
    }

    const callerName = name.trim() || "Emergency Caller";
    const callerMobile = mobile.trim() || "Not provided";
    const desc = description.trim() || "Emergency call initiated via FloodResponseAI.";

    try {
      await fetch("/api/reports", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          reporter_label: `PHONE CALL (112) — ${callerName} (${callerMobile})`,
          source_type: "emergency_helpline",
          raw_text: `CALL INITIATED | Source: PHONE CALL (112) | Caller: ${callerName} (${callerMobile}) | Location status: ${gpsStatus} | Details: ${desc}`,
          area_name: gpsStatus === "GPS captured" ? "GPS Detected Location" : "GPS unavailable",
          location_text:
            gpsStatus === "GPS captured" && lat != null && lng != null
              ? `GPS captured (${lat.toFixed(4)}, ${lng.toFixed(4)})`
              : "GPS unavailable",
          latitude: lat,
          longitude: lng,
          location_is_verified: gpsStatus === "GPS captured",
          reported_people_affected: Math.max(1, Number(people || 1)),
          reported_severity: "critical",
        }),
      });
    } catch {
      // Never block opening the phone dialer if saving fails
    } finally {
      setCalling(false);
    }

    window.location.href = "tel:112";
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Call for Help">
      <div className="modal" style={{ maxWidth: 440 }}>
        <div className="modal-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 20 }}>Call for Help</h2>
            <div className="helper">Calls open your phone dialer for 112 immediately</div>
          </div>
          <button className="btn btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body" style={{ gap: 12 }}>
          <button
            type="button"
            className="btn btn-lg btn-yellow"
            disabled={calling}
            onClick={handleCall112}
          >
            <Phone size={20} /> {calling ? "Opening 112..." : "CALL EMERGENCY SERVICES (112)"}
          </button>

          <div className="helper" style={{ margin: 0, textAlign: "center" }}>
            Optional details (not required to call):
          </div>

          <div className="form-two">
            <div className="field">
              <label>Name (optional)</label>
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" />
            </div>
            <div className="field">
              <label>Mobile (optional)</label>
              <input value={mobile} onChange={(e) => setMobile(e.target.value)} placeholder="Mobile number" />
            </div>
          </div>

          <div className="field">
            <label>People needing help (optional)</label>
            <input type="number" min={1} max={500} value={people} onChange={(e) => setPeople(e.target.value)} />
          </div>

          <div className="field">
            <label>Short description (optional)</label>
            <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What help do you need?" />
          </div>
        </div>
      </div>
    </div>
  );
}
