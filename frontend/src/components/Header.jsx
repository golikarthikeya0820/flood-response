import React from "react";
import { Home, CloudRain, Waves, FileText, Map, PlayCircle, LifeBuoy, LogOut } from "lucide-react";

const NAV_ITEMS = [
  { key: "home", label: "Home", Icon: Home },
  { key: "weather", label: "Weather", Icon: CloudRain },
  { key: "sensors", label: "Sensors", Icon: Waves },
  { key: "reports", label: "Reports", Icon: FileText },
  { key: "map", label: "Live Map", Icon: Map },
  { key: "demo", label: "Demo", Icon: PlayCircle },
];

export default function Header({ activeTab, onNavigate, activeRescuesCount = 0, onLogout }) {
  return (
    <>
      <div className="demo-strip">
        Fictional Hyderabad demo · All rescues and movements are simulated · Officer approval required
      </div>
      <header className="topbar">
        <div className="topbar-inner">
          <button className="brand-btn" onClick={() => onNavigate("home")}>
            <div className="brand-mark" aria-hidden="true">
              <LifeBuoy size={20} strokeWidth={2.4} />
            </div>
            <div>
              <div className="brand-name">FloodResponseAI</div>
              <div className="brand-tagline">Get help. Track rescue. Stay safe.</div>
            </div>
          </button>

          <nav className="desktop-nav" aria-label="Main navigation">
            {NAV_ITEMS.map(({ key, label, Icon }) => (
              <button
                key={key}
                className={`nav-item ${activeTab === key ? "active" : ""}`}
                onClick={() => onNavigate(key)}
              >
                <Icon size={16} />
                <span>{label}</span>
                {key === "map" && activeRescuesCount > 0 && <span className="nav-dot" title="Active rescue" />}
              </button>
            ))}
            {onLogout && (
              <button className="btn btn-sm" onClick={onLogout} style={{ marginLeft: 8 }}>
                <LogOut size={14} /> Logout
              </button>
            )}
          </nav>
        </div>
      </header>

      {/* Mobile bottom tab bar */}
      <nav className="mobile-nav" aria-label="Mobile navigation">
        {NAV_ITEMS.map(({ key, label, Icon }) => (
          <button
            key={key}
            className={`mobile-nav-btn ${activeTab === key ? "active" : ""}`}
            onClick={() => onNavigate(key)}
          >
            <Icon size={19} />
            <span>{label}</span>
          </button>
        ))}
      </nav>
    </>
  );
}
