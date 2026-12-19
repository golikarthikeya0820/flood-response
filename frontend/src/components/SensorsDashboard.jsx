import React, { useEffect, useState } from "react";
import { Plus, RefreshCw, Waves, X } from "lucide-react";
import { api } from "../api";

function sevPill(sev) {
  if (sev === "CRITICAL") return "pill-critical";
  if (sev === "HIGH") return "pill-high";
  if (sev === "MODERATE") return "pill-medium";
  return "pill-low";
}

export default function SensorsDashboard({
  sensorData,
  busy,
  lastSyncResult,
  onSyncLive,
  onCreateSensor,
  onUpdateSensor,
}) {
  const sensors = sensorData?.sensors || [];
  const summary = sensorData?.summary || { total: 0, online: 0, offline: 0, critical: 0, high: 0 };

  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState({
    name: "",
    area_name: "",
    latitude: "17.3850",
    longitude: "78.4867",
    water_depth_cm: "0",
  });
  const [livePreview, setLivePreview] = useState({ loading: false, available: false, value: null, updatedAt: null });

  const fetchPreview = async (lat, lng) => {
    setLivePreview((p) => ({ ...p, loading: true }));
    try {
      const res = await api.previewDischarge(lat, lng);
      setLivePreview({
        loading: false,
        available: Boolean(res.available),
        value: res.river_discharge_m3s,
        updatedAt: res.updated_at,
      });
    } catch {
      setLivePreview({ loading: false, available: false, value: null, updatedAt: new Date().toISOString() });
    }
  };

  useEffect(() => {
    if (showAdd && form.latitude && form.longitude) {
      fetchPreview(form.latitude, form.longitude);
    }
  }, [showAdd]);

  const handleAdd = async (e) => {
    e.preventDefault();
    await onCreateSensor({
      name: form.name.trim(),
      area_name: form.area_name.trim(),
      latitude: Number(form.latitude),
      longitude: Number(form.longitude),
      water_depth_cm: Number(form.water_depth_cm || 0),
      status: livePreview.available ? "online" : "offline",
      is_simulated: false,
    });
    setForm({ name: "", area_name: "", latitude: "17.3850", longitude: "78.4867", water_depth_cm: "0" });
    setShowAdd(false);
  };

  const round1 = (n) => Math.round(n * 10) / 10;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="section-head" style={{ marginBottom: 0 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 26, fontWeight: 800 }}>Sensor Monitoring</h1>
          <div className="helper" style={{ margin: "2px 0 0" }}>
            Auto-syncs Hyderabad & Telangana stations from Open-Meteo Flood API (no key needed). Demo rows are labelled <strong>SIMULATED</strong>.
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn btn-yellow btn-sm" disabled={busy} onClick={onSyncLive}>
            <RefreshCw size={14} /> Sync Live Stations
          </button>
          <button className="btn btn-sm" onClick={() => setShowAdd(true)}>
            <Plus size={14} /> Add Manually
          </button>
        </div>
      </div>

      {lastSyncResult && (
        <div
          className="card-grey"
          style={{
            fontSize: 13,
            background: lastSyncResult.connected ? "#f0fdf4" : "#fef2f2",
            borderColor: lastSyncResult.connected ? "#bbf7d0" : "#fecaca",
          }}
        >
          <strong>{lastSyncResult.source}:</strong>{" "}
          {lastSyncResult.connected
            ? `Synced ${lastSyncResult.synced_count} live stations at ${new Date(lastSyncResult.fetched_at).toLocaleTimeString()}.`
            : "Could not reach live feed."}
          {lastSyncResult.errors?.length > 0 && (
            <div className="helper" style={{ color: "#b91c1c", marginTop: 4 }}>
              Errors: {lastSyncResult.errors.slice(0, 2).join(" · ")}
            </div>
          )}
        </div>
      )}

      {/* Summary Tiles */}
      <div className="fleet-counts-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))" }}>
        <div className="fleet-count-tile">
          <div className="fleet-count-num">{summary.total}</div>
          <div className="fleet-count-lbl">Total sensors</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num c-green">{summary.online}</div>
          <div className="fleet-count-lbl">Online</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num c-orange">{summary.offline}</div>
          <div className="fleet-count-lbl">Offline</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num" style={{ color: "#b91c1c" }}>{summary.critical}</div>
          <div className="fleet-count-lbl">Critical alerts</div>
        </div>
      </div>

      {/* Sensors Cards — 3 clean details only */}
      <div className="list-stack">
        {sensors.map((s) => (
          <div key={s.id} className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, flexWrap: "wrap" }}>
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <Waves size={17} />
                  <strong style={{ fontSize: 16 }}>{s.name}</strong>
                  {s.is_simulated ? (
                    <span className="pill pill-yellow">SIMULATED</span>
                  ) : (
                    <span className="pill pill-available">LIVE FEED</span>
                  )}
                </div>
                <div className="helper" style={{ margin: "2px 0 0" }}>
                  {s.area_name} ({s.latitude.toFixed(4)}, {s.longitude.toFixed(4)}) · Updated {new Date(s.last_updated_at).toLocaleTimeString()}
                </div>
              </div>

              <span className={`pill ${s.status === "online" ? "pill-available" : "pill-busy"}`}>
                {s.status === "online" ? "Online" : "Offline"}
              </span>
            </div>

            <div className="info-pairs" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>
              <div className="pair-box">
                <div className="pair-label">Live River Discharge</div>
                <div className="pair-value">
                  {s.river_discharge_m3s != null ? `${s.river_discharge_m3s} m³/s` : "Data Unavailable"}
                </div>
              </div>

              <div className="pair-box">
                <div className="pair-label">Current Water Depth</div>
                <div className="pair-value">{s.water_depth_cm} cm</div>
              </div>

              <div className="pair-box" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                <div>
                  <div className="pair-label">Connection Status</div>
                  <div className="pair-value" style={{ fontSize: 14 }}>
                    {s.status === "online" ? "Online" : "Offline"}
                  </div>
                </div>
                <button
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => onUpdateSensor(s.id, { status: s.status === "online" ? "offline" : "online" })}
                >
                  {s.status === "online" ? "Set Offline" : "Set Online"}
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Add Sensor Modal */}
      {showAdd && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Add Sensor">
          <div className="modal" style={{ maxWidth: 480 }}>
            <div className="modal-header">
              <h2 style={{ margin: 0, fontSize: 19 }}>+ Add Water Sensor</h2>
              <button className="btn btn-sm" onClick={() => setShowAdd(false)} aria-label="Close">
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleAdd}>
              <div className="modal-body">
                <div className="field">
                  <label>Sensor name *</label>
                  <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g., Dilsukhnagar Canal Gauge" />
                </div>
                <div className="field">
                  <label>Area / Location *</label>
                  <input required value={form.area_name} onChange={(e) => setForm({ ...form, area_name: e.target.value })} placeholder="e.g., Dilsukhnagar" />
                </div>
                <div className="form-two">
                  <div className="field">
                    <label>Latitude</label>
                    <input required type="number" step="any" value={form.latitude} onChange={(e) => setForm({ ...form, latitude: e.target.value })} />
                  </div>
                  <div className="field">
                    <label>Longitude</label>
                    <input required type="number" step="any" value={form.longitude} onChange={(e) => setForm({ ...form, longitude: e.target.value })} />
                  </div>
                </div>
                <div className="form-two">
                  <div className="field">
                    <label>Live River Discharge (m³/s)</label>
                    <div className="card-grey" style={{ padding: "9px 12px", display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                      <div>
                        <strong style={{ fontSize: 15 }}>
                          {livePreview.loading
                            ? "Fetching..."
                            : livePreview.available && livePreview.value != null
                            ? `${livePreview.value} m³/s`
                            : "Data Unavailable"}
                        </strong>
                        <div className="helper" style={{ margin: "2px 0 0", fontSize: 11 }}>
                          {livePreview.updatedAt
                            ? `Updated ${new Date(livePreview.updatedAt).toLocaleTimeString()}`
                            : "Auto-fetched from Open-Meteo"}
                        </div>
                      </div>
                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={livePreview.loading}
                        onClick={() => fetchPreview(form.latitude, form.longitude)}
                        title="Refresh live discharge"
                      >
                        <RefreshCw size={13} />
                      </button>
                    </div>
                  </div>
                  <div className="field">
                    <label>Current Water Depth (cm)</label>
                    <input
                      type="number"
                      min={0}
                      step="0.1"
                      value={form.water_depth_cm}
                      onChange={(e) => setForm({ ...form, water_depth_cm: e.target.value })}
                      placeholder="e.g., 25"
                    />
                  </div>
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn" onClick={() => setShowAdd(false)}>Cancel</button>
                <button type="submit" className="btn btn-yellow" disabled={busy}>Register Sensor</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
