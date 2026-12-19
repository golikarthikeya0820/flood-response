import React, { useEffect, useMemo, useState } from "react";
import { CloudRain, RefreshCw, CheckCircle2, AlertTriangle, HelpCircle } from "lucide-react";
import { api } from "../api";

function outcomePill(outcome) {
  if (outcome === "SUPPORTED BY WEATHER DATA") return { label: outcome, cls: "pill-available" };
  if (outcome === "NOT CORROBORATED BY WEATHER DATA") return { label: outcome, cls: "pill-busy" };
  return { label: outcome || "INCONCLUSIVE – INSUFFICIENT DATA", cls: "pill-neutral" };
}

export default function WeatherDashboard({ incidents = [] }) {
  const [data, setData] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(false);

  async function loadSummary() {
    setLoading(true);
    try {
      const res = await api.weatherSummary();
      setData(res);
    } catch (err) {
      setMessage(err?.message || "Failed to load weather verification summary.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadSummary();
  }, []);

  const verByInc = useMemo(() => {
    const m = {};
    (data?.verifications || []).forEach((v) => {
      m[v.incident_id] = v;
    });
    return m;
  }, [data]);

  const summary = data?.summary || {
    total_reports_checked: 0,
    weather_supported: 0,
    not_corroborated: 0,
    inconclusive: 0,
    awaiting_verification: incidents.length,
  };

  async function handleCheckWeather(incId) {
    setBusyId(incId);
    setMessage("");
    try {
      const res = await api.checkIncidentWeather(incId);
      setMessage(`Checked Open-Meteo weather for ${incId}: ${res.outcome}`);
      await loadSummary();
    } catch (err) {
      setMessage(err?.message || `Weather check failed for ${incId}.`);
    } finally {
      setBusyId(null);
    }
  }

  async function handleDecision(incId, decision) {
    setBusyId(incId);
    setMessage("");
    try {
      await api.weatherDecision(incId, decision);
      setMessage(`Saved officer decision for ${incId}: ${decision}`);
      await loadSummary();
    } catch (err) {
      setMessage(err?.message || `Failed to save decision for ${incId}.`);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="section-head">
        <div>
          <h1 style={{ margin: 0, fontSize: 26, fontWeight: 800, display: "flex", alignItems: "center", gap: 8 }}>
            <CloudRain size={24} /> Weather Intelligence
          </h1>
          <div className="helper" style={{ marginTop: 4 }}>
            Source: {data?.source || "Open-Meteo API (live, no API key required)"} · Weather verification never auto-rejects a citizen emergency report.
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-yellow btn-sm"
            disabled={loading || busyId === "DEMO"}
            onClick={async () => {
              setBusyId("DEMO");
              setMessage("");
              try {
                const res = await api.loadDemoWeather();
                setMessage(`Loaded SIMULATED DEMO WEATHER for ${res.loaded} flood reports.`);
                await loadSummary();
              } catch (err) {
                setMessage(err?.message || "Failed to load demo weather.");
              } finally {
                setBusyId(null);
              }
            }}
          >
            <CloudRain size={14} /> LOAD DEMO WEATHER
          </button>
          <button className="btn btn-sm" onClick={loadSummary} disabled={loading}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </div>

      {message && (
        <div className="card-grey" style={{ fontSize: 13.5, fontWeight: 600 }}>
          {message}
        </div>
      )}

      {/* KPI Tiles */}
      <div className="fleet-counts-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))" }}>
        <div className="fleet-count-tile">
          <div className="fleet-count-num">{summary.total_reports_checked}</div>
          <div className="fleet-count-lbl">Total Reports Checked</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num c-green">{summary.weather_supported}</div>
          <div className="fleet-count-lbl">Weather-Supported</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num c-orange">{summary.not_corroborated}</div>
          <div className="fleet-count-lbl">Not Corroborated</div>
        </div>
        <div className="fleet-count-tile">
          <div className="fleet-count-num">{summary.awaiting_verification}</div>
          <div className="fleet-count-lbl">Awaiting Verification</div>
        </div>
      </div>

      {/* Flood Reports with CHECK WEATHER EVIDENCE */}
      <div className="list-stack">
        {incidents.map((inc) => {
          const v = verByInc[inc.id];
          const isBusy = busyId === inc.id;
          const op = v ? outcomePill(v.outcome) : null;
          return (
            <div key={inc.id} className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                <div>
                  <strong style={{ fontSize: 15 }}>{inc.title || inc.area_name || inc.id}</strong>
                  <div className="helper" style={{ margin: "2px 0 0" }}>
                    {inc.area_name || inc.location_text || "Location not confirmed"}
                    {inc.latitude != null && inc.longitude != null
                      ? ` (${Number(inc.latitude).toFixed(4)}, ${Number(inc.longitude).toFixed(4)})`
                      : " · No verified coordinates"}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-yellow btn-sm"
                  disabled={isBusy}
                  onClick={() => handleCheckWeather(inc.id)}
                >
                  <CloudRain size={14} /> {isBusy ? "Checking..." : "CHECK WEATHER EVIDENCE"}
                </button>
              </div>

              {v && (
                <div className="card-grey" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                    <span className={`pill ${op.cls}`}>{op.label}</span>
                    <span className="pill pill-neutral">Confidence: {v.confidence}</span>
                    <span className="pill pill-mission">Decision: {v.officer_decision}</span>
                    <span className="helper" style={{ margin: 0 }}>
                      Checked: {new Date(v.checked_at).toLocaleString()}
                    </span>
                  </div>

                  <div style={{ fontSize: 13 }}>
                    <strong>Condition:</strong> {v.weather_condition || "Unavailable"}
                    {v.temperature_c != null && ` · Temp: ${v.temperature_c}°C`}
                    {v.current_rain_mm != null && ` · Current rain: ${v.current_rain_mm} mm`}
                    {v.recent_24h_rain_mm != null && ` · 24h rain: ${v.recent_24h_rain_mm} mm`}
                    {v.recent_48h_precip_mm != null && ` · 48h precip: ${v.recent_48h_precip_mm} mm`}
                    {v.peak_hourly_rain_mm != null && ` · Peak hourly: ${v.peak_hourly_rain_mm} mm`}
                  </div>

                  <div style={{ fontSize: 13, lineHeight: 1.45 }}>{v.explanation}</div>
                  {v.missing_info && (
                    <div className="helper" style={{ margin: 0 }}>
                      Missing / Limitation: {v.missing_info}
                    </div>
                  )}

                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 2 }}>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={isBusy}
                      onClick={() => handleDecision(inc.id, "VERIFY REPORT")}
                    >
                      <CheckCircle2 size={13} /> VERIFY REPORT
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={isBusy}
                      onClick={() => handleDecision(inc.id, "MARK FOR MANUAL REVIEW")}
                    >
                      <AlertTriangle size={13} /> MARK FOR MANUAL REVIEW
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={isBusy}
                      onClick={() => handleDecision(inc.id, "KEEP UNCONFIRMED")}
                    >
                      <HelpCircle size={13} /> KEEP UNCONFIRMED
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
