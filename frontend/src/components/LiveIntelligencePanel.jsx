import React, { useMemo, useState } from "react";
import {
  RefreshCw,
  Radio,
  Database,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  GitMerge,
  ExternalLink,
  Globe,
  Newspaper,
  Send,
  ShieldAlert,
  Waves,
  MessageSquare,
} from "lucide-react";
import { api } from "../api";

const SOURCE_FILTERS = [
  { key: "ALL", label: "All Sources" },
  { key: "WEBSITE", label: "Website" },
  { key: "SOCIAL", label: "Social Media" },
  { key: "NEWS", label: "News" },
  { key: "TELEGRAM", label: "Telegram" },
  { key: "OFFICIAL", label: "Official Alerts" },
  { key: "SENSORS", label: "Sensors" },
];

const SEVERITY_FILTERS = ["ALL", "CRITICAL", "HIGH", "MEDIUM", "LOW"];

function sourceGroup(sourceName) {
  if (sourceName === "website_reports") return "WEBSITE";
  if (sourceName === "x_twitter" || sourceName === "whatsapp_business") return "SOCIAL";
  if (sourceName === "news") return "NEWS";
  if (sourceName === "telegram_bot") return "TELEGRAM";
  if (sourceName === "imd_weather" || sourceName === "cwc_flood") return "OFFICIAL";
  if (sourceName === "authorised_sensor") return "SENSORS";
  return "OTHER";
}

function sourceLabel(sourceName) {
  const map = {
    website_reports: "Website",
    x_twitter: "X / Social Media",
    whatsapp_business: "WhatsApp",
    news: "News Report",
    telegram_bot: "Telegram",
    imd_weather: "IMD Official Alert",
    cwc_flood: "CWC Flood Alert",
    authorised_sensor: "Water Sensor",
  };
  return map[sourceName] || sourceName.replace(/_/g, " ");
}

function SourceIcon({ sourceName, size = 14 }) {
  const grp = sourceGroup(sourceName);
  if (grp === "WEBSITE") return <Globe size={size} />;
  if (grp === "SOCIAL") return <MessageSquare size={size} />;
  if (grp === "NEWS") return <Newspaper size={size} />;
  if (grp === "TELEGRAM") return <Send size={size} />;
  if (grp === "OFFICIAL") return <ShieldAlert size={size} />;
  if (grp === "SENSORS") return <Waves size={size} />;
  return <Radio size={size} />;
}

function inferSeverity(rec) {
  const cls = (rec.ai_classification || "").toUpperCase();
  if (["CRITICAL", "HIGH", "MEDIUM", "LOW"].includes(cls)) return cls;
  if (rec.is_warning && (rec.water_level_m >= 1.5 || rec.rainfall_mm >= 60)) return "CRITICAL";
  if (rec.is_warning || (rec.people_affected && rec.people_affected >= 10)) return "HIGH";
  if (rec.people_affected && rec.people_affected > 0) return "MEDIUM";
  return "LOW";
}

function severityPillClass(sev) {
  if (sev === "CRITICAL") return "pill-critical";
  if (sev === "HIGH") return "pill-busy";
  if (sev === "MEDIUM") return "pill-yellow";
  return "pill-available";
}

function statusPill(st, hasDemo = false) {
  if (st === "connected") return { label: "CONNECTED", cls: "pill-available" };
  if (st === "connection_failed" || st === "error") return { label: "ERROR", cls: "pill-critical" };
  if (hasDemo) return { label: "DEMO ACTIVE", cls: "pill-available" };
  if (st === "configured") return { label: "CONFIGURED", cls: "pill-yellow" };
  return { label: "NOT CONNECTED", cls: "pill-neutral" };
}

function verPill(v) {
  if (v === "official") return { label: "Official", cls: "pill-mission" };
  if (v === "verified") return { label: "Verified", cls: "pill-available" };
  if (v === "news_report") return { label: "News Report", cls: "pill-yellow" };
  if (v === "citizen_claim") return { label: "Citizen claim", cls: "pill-busy" };
  return { label: "Unverified", cls: "pill-unknown" };
}

export default function LiveIntelligencePanel({
  statusData,
  feedRecords = [],
  busy,
  onRefresh,
  onLoadDemoSources,
}) {
  const [sourceFilter, setSourceFilter] = useState("ALL");
  const [severityFilter, setSeverityFilter] = useState("ALL");
  const [selectedRecordId, setSelectedRecordId] = useState(null);
  const [showConnDetails, setShowConnDetails] = useState(false);
  const [actingId, setActingId] = useState(null);
  const [feedback, setFeedback] = useState("");

  const summary = statusData?.summary || {
    total_incoming_reports: 0,
    website_reports: 0,
    social_media_reports: 0,
    news_reports: 0,
    telegram_reports: 0,
    whatsapp_reports: 0,
    government_alerts: 0,
    critical_incidents: 0,
    last_updated: null,
    reports_by_source: {},
  };
  const integrations = statusData?.integrations || [];

  const intgBySource = useMemo(() => {
    const m = {};
    integrations.forEach((i) => {
      m[i.source] = i;
    });
    return m;
  }, [integrations]);

  const enrichedRecords = useMemo(
    () =>
      feedRecords.map((rec) => ({
        ...rec,
        _group: sourceGroup(rec.source_name),
        _severity: inferSeverity(rec),
      })),
    [feedRecords]
  );

  const sourceCards = useMemo(() => {
    const critCount = (grp) =>
      enrichedRecords.filter((r) => r._group === grp && r._severity === "CRITICAL").length;
    const hasDemoForGroup = (grp) =>
      enrichedRecords.some((r) => r._group === grp && r.is_demo_data);
    const anyConnected = (keys) =>
      keys.some((k) => intgBySource[k]?.status === "connected")
        ? "connected"
        : keys.some((k) => intgBySource[k]?.status === "connection_failed" || intgBySource[k]?.status === "error")
        ? "connection_failed"
        : keys.some((k) => intgBySource[k]?.status === "configured")
        ? "configured"
        : "not_configured";

    return [
      {
        key: "WEBSITE",
        title: "Website Reports",
        count: summary.website_reports ?? 0,
        status: intgBySource.website_reports?.status || "connected",
        hasDemo: false,
        connType: "Live Local SQLite",
        message: intgBySource.website_reports?.message || "Active local citizen intake.",
        critical: summary.critical_incidents ?? 0,
        icon: <Globe size={16} />,
      },
      {
        key: "SOCIAL",
        title: "Social Media",
        count: (summary.social_media_reports ?? 0) + (summary.whatsapp_reports ?? 0),
        status: anyConnected(["x_twitter", "whatsapp_business"]),
        hasDemo: hasDemoForGroup("SOCIAL"),
        connType: hasDemoForGroup("SOCIAL") ? "Simulated Demo" : "External API (X / WhatsApp)",
        message: intgBySource.x_twitter?.message || "API credentials not configured.",
        critical: critCount("SOCIAL"),
        icon: <MessageSquare size={16} />,
      },
      {
        key: "NEWS",
        title: "News Reports",
        count: summary.news_reports ?? 0,
        status: intgBySource.news?.status || "not_configured",
        hasDemo: hasDemoForGroup("NEWS"),
        connType: hasDemoForGroup("NEWS") ? "Simulated Demo" : "External API (News / RSS)",
        message: intgBySource.news?.message || "API credentials not configured.",
        critical: critCount("NEWS"),
        icon: <Newspaper size={16} />,
      },
      {
        key: "TELEGRAM",
        title: "Telegram Reports",
        count: summary.telegram_reports ?? 0,
        status: intgBySource.telegram_bot?.status || "not_configured",
        hasDemo: hasDemoForGroup("TELEGRAM"),
        connType: hasDemoForGroup("TELEGRAM") ? "Simulated Demo" : "External Bot API",
        message: intgBySource.telegram_bot?.message || "Bot token not configured.",
        critical: critCount("TELEGRAM"),
        icon: <Send size={16} />,
      },
      {
        key: "OFFICIAL",
        title: "Official Alerts",
        count: summary.government_alerts ?? 0,
        status: anyConnected(["imd_weather", "cwc_flood"]),
        hasDemo: hasDemoForGroup("OFFICIAL"),
        connType: hasDemoForGroup("OFFICIAL") ? "Simulated Demo" : "External Govt Feed (IMD / CWC)",
        message: intgBySource.imd_weather?.message || "API credentials not configured.",
        critical: critCount("OFFICIAL"),
        icon: <ShieldAlert size={16} />,
      },
      {
        key: "SENSORS",
        title: "Sensor Reports",
        count: summary.reports_by_source?.authorised_sensor ?? 0,
        status: intgBySource.authorised_sensor?.status || "not_configured",
        hasDemo: hasDemoForGroup("SENSORS"),
        connType: hasDemoForGroup("SENSORS") ? "Simulated Demo" : "Authorised IoT / Sensor Feed",
        message: intgBySource.authorised_sensor?.message || "External sensor feed not configured.",
        critical: critCount("SENSORS"),
        icon: <Waves size={16} />,
      },
    ];
  }, [enrichedRecords, intgBySource, summary]);

  const filteredRecords = useMemo(
    () =>
      enrichedRecords.filter((rec) => {
        if (sourceFilter !== "ALL" && rec._group !== sourceFilter) return false;
        if (severityFilter !== "ALL" && rec._severity !== severityFilter) return false;
        return true;
      }),
    [enrichedRecords, sourceFilter, severityFilter]
  );

  const selectedRecord = useMemo(
    () => filteredRecords.find((r) => r.id === selectedRecordId) || filteredRecords[0] || null,
    [filteredRecords, selectedRecordId]
  );

  async function runAction(id, label, fn) {
    setActingId(id);
    setFeedback("");
    try {
      await fn();
      setFeedback(`${label} saved for ${id}.`);
      if (onRefresh) await onRefresh();
    } catch (err) {
      setFeedback(err?.message || `Could not perform action on ${id}.`);
    } finally {
      setActingId(null);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
        <div>
          <h2 className="fleet-section-title" style={{ margin: 0, fontSize: 18 }}>
            <Radio size={18} /> MULTI-SOURCE FLOOD INTELLIGENCE
          </h2>
          <div className="helper" style={{ margin: "2px 0 0" }}>
            Last updated: {summary.last_updated ? new Date(summary.last_updated).toLocaleString() : "Not synced yet"}
          </div>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button className="btn btn-sm" disabled={busy} onClick={onRefresh}>
            <RefreshCw size={14} /> Refresh
          </button>
          <button className="btn btn-yellow btn-sm" disabled={busy} onClick={onLoadDemoSources}>
            <Database size={14} /> LOAD MULTI-SOURCE DEMO DATA
          </button>
          <button
            className="btn btn-sm"
            disabled={busy || actingId === "RESET"}
            onClick={() =>
              runAction("RESET", "Reset demo data", () => api.resetDemoIntelligence())
            }
          >
            <XCircle size={14} /> RESET MULTI-SOURCE DEMO DATA
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShowConnDetails((v) => !v)}
          >
            {showConnDetails ? "Hide Connection Details" : "View Connection Details"}
          </button>
        </div>
      </div>

      {showConnDetails && (
        <div className="card" style={{ padding: 0, overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12.5 }}>
            <thead>
              <tr style={{ background: "var(--bg-muted)", borderBottom: "1px solid var(--border)", textAlign: "left" }}>
                <th style={{ padding: "8px 12px" }}>Source</th>
                <th style={{ padding: "8px 12px" }}>Connection Type</th>
                <th style={{ padding: "8px 12px" }}>Status</th>
                <th style={{ padding: "8px 12px" }}>Reports</th>
                <th style={{ padding: "8px 12px" }}>Last Synced</th>
                <th style={{ padding: "8px 12px" }}>Details / Error</th>
              </tr>
            </thead>
            <tbody>
              {sourceCards.map((c) => {
                const sp = statusPill(c.status, c.hasDemo);
                return (
                  <tr key={c.key} style={{ borderBottom: "1px solid var(--border)" }}>
                    <td style={{ padding: "8px 12px", fontWeight: 700 }}>{c.title}</td>
                    <td style={{ padding: "8px 12px" }}>{c.connType}</td>
                    <td style={{ padding: "8px 12px" }}>
                      <span className={`pill ${sp.cls}`} style={{ fontSize: 10 }}>{sp.label}</span>
                    </td>
                    <td style={{ padding: "8px 12px", fontWeight: 700 }}>{c.count}</td>
                    <td style={{ padding: "8px 12px", color: "var(--text-muted)" }}>
                      {summary.last_updated ? new Date(summary.last_updated).toLocaleTimeString() : "—"}
                    </td>
                    <td style={{ padding: "8px 12px", color: "var(--text-muted)" }}>{c.message}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {feedback && (
        <div className="card-grey" style={{ fontSize: 13, fontWeight: 600 }}>
          {feedback}
        </div>
      )}

      {/* 6 Source Cards */}
      <div className="fleet-counts-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))" }}>
        {sourceCards.map((c) => {
          const sp = statusPill(c.status, c.hasDemo);
          return (
            <button
              key={c.key}
              type="button"
              onClick={() => setSourceFilter(c.key)}
              className="card"
              style={{
                textAlign: "left",
                cursor: "pointer",
                padding: 14,
                border: sourceFilter === c.key ? "2px solid var(--black)" : "1px solid var(--border)",
                display: "flex",
                flexDirection: "column",
                gap: 6,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 13 }}>
                  {c.icon} {c.title}
                </span>
                <span className={`pill ${sp.cls}`} style={{ fontSize: 10 }}>
                  {sp.label}
                </span>
              </div>
              {c.hasDemo && c.status !== "connected" && (
                <div>
                  <span className="pill pill-yellow" style={{ fontSize: 9.5 }}>SIMULATED DATA</span>
                </div>
              )}
              <div style={{ fontSize: 24, fontWeight: 800, color: "var(--black)" }}>{c.count}</div>
              <div className="helper" style={{ margin: 0, fontSize: 11.5 }}>
                Critical: <strong>{c.critical}</strong> ·{" "}
                {summary.last_updated ? `LAST SYNCED: ${new Date(summary.last_updated).toLocaleTimeString()}` : "Not synced yet"}
              </div>
            </button>
          );
        })}
      </div>

      {/* Filters */}
      <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {SOURCE_FILTERS.map((f) => (
            <button
              key={f.key}
              type="button"
              className={`btn btn-sm ${sourceFilter === f.key ? "btn-yellow" : ""}`}
              onClick={() => setSourceFilter(f.key)}
            >
              {f.label}
            </button>
          ))}
        </div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {SEVERITY_FILTERS.map((sev) => (
            <button
              key={sev}
              type="button"
              className={`btn btn-sm ${severityFilter === sev ? "btn-black" : ""}`}
              onClick={() => setSeverityFilter(sev)}
            >
              {sev === "ALL" ? "All Severities" : sev}
            </button>
          ))}
        </div>
      </div>

      {/* Unified Incoming Reports Table */}
      <div className="card" style={{ padding: 0, overflowX: "auto" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ background: "var(--bg-muted)", borderBottom: "1px solid var(--border)", textAlign: "left" }}>
              <th style={{ padding: "10px 12px" }}>Source</th>
              <th style={{ padding: "10px 12px" }}>Report</th>
              <th style={{ padding: "10px 12px" }}>Location</th>
              <th style={{ padding: "10px 12px" }}>Severity</th>
              <th style={{ padding: "10px 12px" }}>Verification</th>
              <th style={{ padding: "10px 12px" }}>Time</th>
            </tr>
          </thead>
          <tbody>
            {filteredRecords.length === 0 ? (
              <tr>
                <td colSpan={6} style={{ padding: 16, color: "var(--text-muted)" }}>
                  No external reports match these filters. Tap <strong>Load Fictional Demo Sources</strong> to preview simulated reports from X, News, Telegram, WhatsApp, IMD, CWC, and Sensors.
                </td>
              </tr>
            ) : (
              filteredRecords.map((rec) => {
                const vp = verPill(rec.verification_status);
                const isSel = selectedRecord?.id === rec.id;
                return (
                  <tr
                    key={rec.id}
                    onClick={() => setSelectedRecordId(rec.id)}
                    style={{
                      borderBottom: "1px solid var(--border)",
                      cursor: "pointer",
                      background: isSel ? "#fffbeb" : "transparent",
                    }}
                  >
                    <td style={{ padding: "10px 12px", whiteSpace: "nowrap", fontWeight: 700 }}>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                        <SourceIcon sourceName={rec.source_name} />
                        {sourceLabel(rec.source_name)}
                      </span>
                    </td>
                    <td style={{ padding: "10px 12px", maxWidth: 320 }}>
                      <div style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                        {rec.description}
                      </div>
                      {rec.is_demo_data && (
                        <span className="pill pill-yellow" style={{ fontSize: 10, marginTop: 4 }}>
                          SIMULATED
                        </span>
                      )}
                    </td>
                    <td style={{ padding: "10px 12px", whiteSpace: "nowrap" }}>
                      {rec.location_name || "Location unconfirmed"}
                    </td>
                    <td style={{ padding: "10px 12px" }}>
                      <span className={`pill ${severityPillClass(rec._severity)}`}>{rec._severity}</span>
                    </td>
                    <td style={{ padding: "10px 12px" }}>
                      <span className={`pill ${vp.cls}`}>{vp.label}</span>
                    </td>
                    <td style={{ padding: "10px 12px", whiteSpace: "nowrap", color: "var(--text-muted)" }}>
                      {rec.received_at ? new Date(rec.received_at).toLocaleTimeString() : "—"}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* Selected Report Details */}
      {selectedRecord && (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <strong style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 15 }}>
              <SourceIcon sourceName={selectedRecord.source_name} size={16} />
              {sourceLabel(selectedRecord.source_name)} · {selectedRecord.original_report_id}
            </strong>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <span className={`pill ${severityPillClass(selectedRecord._severity)}`}>{selectedRecord._severity}</span>
              <span className={`pill ${verPill(selectedRecord.verification_status).cls}`}>
                {verPill(selectedRecord.verification_status).label}
              </span>
              {selectedRecord.is_demo_data && <span className="pill pill-yellow">SIMULATED DEMO DATA</span>}
            </div>
          </div>

          <div style={{ fontSize: 14, lineHeight: 1.5 }}>{selectedRecord.description}</div>

          <div className="helper" style={{ margin: 0 }}>
            <strong>Location:</strong> {selectedRecord.location_name || "Not confirmed"}
            {selectedRecord.latitude != null && selectedRecord.longitude != null
              ? ` (${selectedRecord.latitude.toFixed(4)}, ${selectedRecord.longitude.toFixed(4)})`
              : " (Coordinates unavailable)"}
            {selectedRecord.rainfall_mm != null && ` · Rainfall: ${selectedRecord.rainfall_mm} mm`}
            {selectedRecord.water_level_m != null && ` · Water level: ${selectedRecord.water_level_m} m`}
            {selectedRecord.people_affected != null && ` · People affected: ~${selectedRecord.people_affected}`}
            {selectedRecord.source_url && selectedRecord.source_url.startsWith("http") && (
              <>
                {" · "}
                <a href={selectedRecord.source_url} target="_blank" rel="noreferrer" style={{ fontWeight: 600 }}>
                  Original source <ExternalLink size={11} style={{ verticalAlign: "middle" }} />
                </a>
              </>
            )}
          </div>

          {selectedRecord.action_reason && (
            <div className="card-grey" style={{ fontSize: 13 }}>
              <strong>Officer note:</strong> {selectedRecord.action_reason}
            </div>
          )}

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={actingId === selectedRecord.id}
              onClick={() => runAction(selectedRecord.id, "Verified", () => api.verifyIntelligenceRecord(selectedRecord.id))}
            >
              <CheckCircle2 size={13} /> Verify
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={actingId === selectedRecord.id}
              onClick={() =>
                runAction(selectedRecord.id, "Flagged conflict", () =>
                  api.flagIntelligenceConflict(selectedRecord.id, "CONFLICTING – VERIFICATION REQUIRED")
                )
              }
            >
              <AlertTriangle size={13} /> Flag Conflict
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={actingId === selectedRecord.id}
              onClick={() =>
                runAction(selectedRecord.id, "Merged duplicate", () =>
                  api.mergeIntelligenceRecord(selectedRecord.id, "MANUAL-MERGE", "Merged duplicate source record")
                )
              }
            >
              <GitMerge size={13} /> Merge Duplicate
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={actingId === selectedRecord.id}
              onClick={() =>
                runAction(selectedRecord.id, "Marked false", () =>
                  api.markIntelligenceFalse(selectedRecord.id, "Marked irrelevant or false during review")
                )
              }
            >
              <XCircle size={13} /> Mark False
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
