import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import {
  X,
  Camera,
  CheckCircle2,
  MapPin,
  Loader2,
  Minus,
  Plus,
  LifeBuoy,
  Home,
  Users,
  HeartPulse,
  Car,
} from "lucide-react";

const NEED_OPTIONS = [
  { key: "need_rescue", label: "Need Rescue", severity: "critical", text: "Need immediate flood rescue assistance.", Icon: LifeBuoy },
  { key: "water_home", label: "Water Entering Home", severity: "high", text: "Flood water is entering the home.", Icon: Home },
  { key: "people_trapped", label: "People Trapped", severity: "critical", text: "People are trapped by flood water and need rescue.", Icon: Users },
  { key: "food_medical", label: "Need Food / Medical Help", severity: "high", text: "Need urgent food, drinking water, or medical assistance.", Icon: HeartPulse },
  { key: "road_flooded", label: "Road Flooded", severity: "medium", text: "Road is flooded and difficult to pass.", Icon: Car },
];

const MANUAL_AREAS = [
  { label: "Moosarambagh", lat: 17.3713, lng: 78.5150 },
  { label: "Malakpet", lat: 17.3738, lng: 78.4995 },
  { label: "Chaderghat", lat: 17.3748, lng: 78.4945 },
  { label: "Nampally", lat: 17.3865, lng: 78.4775 },
  { label: "Banjara Hills", lat: 17.4126, lng: 78.4480 },
  { label: "Amberpet", lat: 17.3910, lng: 78.5145 },
  { label: "Saidabad", lat: 17.3652, lng: 78.5065 },
  { label: "Dilsukhnagar", lat: 17.3692, lng: 78.5252 },
];

function MiniLocationMap({ lat, lng }) {
  const ref = useRef(null);
  const mapRef = useRef(null);

  useEffect(() => {
    if (!ref.current || lat == null || lng == null) return;
    if (!mapRef.current) {
      mapRef.current = L.map(ref.current, {
        center: [lat, lng],
        zoom: 14,
        zoomControl: false,
        attributionControl: false,
      });
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18 }).addTo(mapRef.current);
      L.circleMarker([lat, lng], {
        radius: 8,
        color: "#111111",
        weight: 2.5,
        fillColor: "#f9c935",
        fillOpacity: 1,
      }).addTo(mapRef.current);
    } else {
      mapRef.current.setView([lat, lng], 14);
    }
    return () => {
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, [lat, lng]);

  return (
    <div
      ref={ref}
      style={{
        width: "100%",
        height: 130,
        borderRadius: 12,
        overflow: "hidden",
        border: "1px solid var(--border)",
        marginTop: 8,
      }}
    />
  );
}

export default function ReportFormModal({
  onClose,
  onSubmit,
  onViewReport,
  submitting,
}) {
  const [selectedNeed, setSelectedNeed] = useState(NEED_OPTIONS[0].key);
  const [people, setPeople] = useState(1);
  const [note, setNote] = useState("");
  const [photoPreview, setPhotoPreview] = useState(null);
  const [photoName, setPhotoName] = useState("");

  // GPS state
  const [gpsStatus, setGpsStatus] = useState("detecting"); // detecting | found | denied
  const [latitude, setLatitude] = useState(null);
  const [longitude, setLongitude] = useState(null);
  const [areaName, setAreaName] = useState("");
  const [locationVerified, setLocationVerified] = useState(false);

  const [phase, setPhase] = useState("form"); // form | sending | done
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  const detectGps = () => {
    if (!navigator.geolocation) {
      setGpsStatus("denied");
      return;
    }
    setGpsStatus("detecting");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLatitude(pos.coords.latitude);
        setLongitude(pos.coords.longitude);
        setLocationVerified(true);
        setAreaName((prev) => prev || "GPS Detected Location");
        setGpsStatus("found");
      },
      () => {
        setGpsStatus("denied");
      },
      { enableHighAccuracy: true, timeout: 7000 }
    );
  };

  useEffect(() => {
    detectGps();
  }, []);

  const handlePhotoChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setPhotoName(file.name);
    const reader = new FileReader();
    reader.onload = () => setPhotoPreview(reader.result);
    reader.readAsDataURL(file);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    const needObj = NEED_OPTIONS.find((n) => n.key === selectedNeed) || NEED_OPTIONS[0];
    const combinedText = note.trim()
      ? `${needObj.text} ${note.trim()}`
      : `${needObj.text} ${people} person(s) needing help.`;

    const payload = {
      reporter_label: "Citizen SOS",
      source_type: "citizen",
      raw_text: combinedText,
      area_name: areaName.trim() || null,
      location_text: areaName.trim() || (latitude != null ? "GPS Pin" : null),
      latitude,
      longitude,
      location_is_verified: latitude != null && longitude != null ? locationVerified : false,
      reported_people_affected: people,
      reported_severity: needObj.severity,
      has_medical_emergency: selectedNeed === "food_medical",
    };

    try {
      setPhase("sending");
      const res = await onSubmit(payload);
      setResult(res);
      setPhase("done");
    } catch (err) {
      setPhase("form");
      setError(err.message);
    }
  };

  if (phase === "sending") {
    return (
      <div className="modal-backdrop" role="dialog" aria-modal="true">
        <div className="modal" style={{ maxWidth: 400, textAlign: "center" }}>
          <div className="modal-body" style={{ padding: "36px 24px", alignItems: "center" }}>
            <Loader2 size={30} color="#111111" style={{ animation: "spin 1s linear infinite" }} />
            <h2 style={{ margin: "6px 0 0", fontSize: 19 }}>Sending emergency request...</h2>
            <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
          </div>
        </div>
      </div>
    );
  }

  if (phase === "done" && result) {
    const inc = result.incident;
    return (
      <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Request received">
        <div className="modal" style={{ maxWidth: 460 }}>
          <div className="modal-body" style={{ padding: "28px 22px", textAlign: "center", gap: 12 }}>
            <CheckCircle2 size={46} color="#15803d" style={{ margin: "0 auto" }} />
            <h2 style={{ margin: 0, fontSize: 21 }}>Your emergency request has been received.</h2>
            <div className="card-grey" style={{ textAlign: "left", fontSize: 14, display: "flex", flexDirection: "column", gap: 6 }}>
              <div><strong>Report ID:</strong> <span className="mono">{result.report?.id}</span></div>
              <div><strong>Status:</strong> Waiting for officer review</div>
              <div><strong>People needing help:</strong> {people}</div>
              <div><strong>Location:</strong> {areaName.trim() || inc.area_name || "Location not confirmed"}</div>
            </div>
            <div className="helper" style={{ margin: 0 }}>
              Rescue dispatch requires officer approval. (Simulated demo mode)
            </div>
            <button
              className="btn btn-lg btn-yellow"
              onClick={() => {
                onViewReport?.(inc.id);
                onClose();
              }}
            >
              Track Rescue Progress
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Emergency SOS">
      <div className="modal" style={{ maxWidth: 500 }}>
        <div className="modal-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 20 }}>Emergency SOS</h2>
            <div className="helper">Quick request · Takes just a few seconds · Simulated demo</div>
          </div>
          <button className="btn btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="modal-body" style={{ gap: 16 }}>
            {error && (
              <div className="card-grey" style={{ background: "#fef2f2", color: "#b91c1c", fontSize: 13 }}>
                {error}
              </div>
            )}

            {/* 1. What do you need? */}
            <div>
              <div style={{ fontWeight: 800, fontSize: 14, marginBottom: 8 }}>1. What do you need?</div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                {NEED_OPTIONS.map(({ key, label, Icon }) => {
                  const active = selectedNeed === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setSelectedNeed(key)}
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: 8,
                        padding: "11px 12px",
                        borderRadius: 12,
                        border: active ? "2px solid #111111" : "1px solid var(--border-strong)",
                        background: active ? "var(--yellow)" : "var(--surface)",
                        fontWeight: 700,
                        fontSize: 13,
                        textAlign: "left",
                      }}
                    >
                      <Icon size={17} style={{ flexShrink: 0 }} />
                      <span>{label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* 2. Your Location */}
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                <span style={{ fontWeight: 800, fontSize: 14 }}>2. Your Location</span>
                <button type="button" className="btn-link" style={{ fontSize: 12, padding: 0 }} onClick={detectGps}>
                  Retry GPS
                </button>
              </div>

              {gpsStatus === "detecting" && (
                <div className="card-grey" style={{ fontSize: 13, display: "flex", alignItems: "center", gap: 8 }}>
                  <Loader2 size={15} style={{ animation: "spin 1s linear infinite" }} /> Detecting your GPS location...
                </div>
              )}

              {gpsStatus === "found" && latitude != null && (
                <div className="card-grey" style={{ background: "#f0fdf4", borderColor: "#bbf7d0", fontSize: 13 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, color: "#15803d" }}>
                    <MapPin size={14} /> GPS location detected ({latitude.toFixed(4)}, {longitude.toFixed(4)})
                  </div>
                  <MiniLocationMap lat={latitude} lng={longitude} />
                </div>
              )}

              {gpsStatus === "denied" && (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  <div className="helper" style={{ margin: 0 }}>
                    GPS unavailable — choose a nearby area or type your location:
                  </div>
                  <select
                    defaultValue=""
                    onChange={(e) => {
                      const picked = MANUAL_AREAS[Number(e.target.value)];
                      if (!picked) return;
                      setAreaName(picked.label);
                      setLatitude(picked.lat);
                      setLongitude(picked.lng);
                      setLocationVerified(true);
                    }}
                  >
                    <option value="">Select area (Hyderabad demo)...</option>
                    {MANUAL_AREAS.map((a, i) => (
                      <option key={a.label} value={i}>{a.label}</option>
                    ))}
                  </select>
                  <input
                    value={areaName}
                    onChange={(e) => setAreaName(e.target.value)}
                    placeholder="Or type your street / landmark"
                  />
                  {latitude != null && longitude != null && <MiniLocationMap lat={latitude} lng={longitude} />}
                </div>
              )}
            </div>

            {/* 3. People Needing Help */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
              <span style={{ fontWeight: 800, fontSize: 14 }}>3. People Needing Help</span>
              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-label="Decrease people"
                  onClick={() => setPeople((p) => Math.max(1, p - 1))}
                  style={{ width: 40, height: 40, padding: 0 }}
                >
                  <Minus size={18} />
                </button>
                <strong style={{ fontSize: 22, minWidth: 28, textAlign: "center" }}>{people}</strong>
                <button
                  type="button"
                  className="btn btn-yellow btn-sm"
                  aria-label="Increase people"
                  onClick={() => setPeople((p) => Math.min(200, p + 1))}
                  style={{ width: 40, height: 40, padding: 0 }}
                >
                  <Plus size={18} />
                </button>
              </div>
            </div>

            {/* 4. Additional Details (Optional) */}
            <div className="field" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <label style={{ margin: 0 }}>4. Additional Details (Optional)</label>
              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Optional short note (e.g., elderly person inside)"
              />
              <label className="photo-preview" style={{ cursor: "pointer", fontWeight: 500, margin: 0 }}>
                {photoPreview ? (
                  <img src={photoPreview} alt="Preview" className="photo-thumb" />
                ) : (
                  <Camera size={20} color="#52525b" />
                )}
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 13, fontWeight: 600 }}>{photoName || "Optional photo"}</div>
                  <div className="helper" style={{ margin: 0 }}>Preview only — not uploaded in this demo</div>
                </div>
                <input type="file" accept="image/*" onChange={handlePhotoChange} style={{ display: "none" }} />
              </label>
            </div>

            <button type="submit" className="btn btn-lg btn-yellow" disabled={submitting}>
              SEND SOS / REQUEST HELP
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
