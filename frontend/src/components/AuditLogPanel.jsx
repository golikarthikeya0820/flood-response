import React from "react";
import { History } from "lucide-react";
import { getSimpleEventLabel } from "../utils/plainLanguage";

function formatTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export default function AuditLogPanel({ logs }) {
  return (
    <div className="panel">
      <div className="panel-header">
        <h2 className="panel-title">
          <History size={16} /> Activity Log ({logs.length})
        </h2>
        <span className="helper-text" style={{ margin: 0 }}>Every action is saved (newest first)</span>
      </div>
      <div className="scroll-x">
        <table className="audit-table">
          <thead>
            <tr>
              <th>Time</th>
              <th>What Happened</th>
              <th>Who</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {logs.length === 0 ? (
              <tr>
                <td colSpan={4} style={{ textAlign: "center", color: "var(--text-muted)", padding: 28 }}>
                  No activity recorded yet.
                </td>
              </tr>
            ) : (
              logs.map((entry) => (
                <tr key={entry.id}>
                  <td className="mono-id" style={{ whiteSpace: "nowrap" }}>{formatTime(entry.created_at)}</td>
                  <td>
                    <span
                      className={`badge ${
                        entry.event_type.includes("approved") || entry.event_type.includes("arrived")
                          ? "badge-low"
                          : entry.event_type.includes("rejected") || entry.event_type.includes("contradiction")
                          ? "badge-conflict"
                          : entry.event_type.includes("proposed")
                          ? "badge-pending"
                          : entry.event_type.includes("verified")
                          ? "badge-unknown"
                          : "badge-info"
                      }`}
                    >
                      {getSimpleEventLabel(entry.event_type)}
                    </span>
                  </td>
                  <td>{entry.actor}</td>
                  <td>{entry.summary}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
