import React, { useState } from "react";
import { LifeBuoy, ShieldCheck, User, ArrowLeft, AlertTriangle, Phone } from "lucide-react";

export default function LoginScreen({
  busy,
  onCitizenLogin,
  onCitizenRegister,
  onAdminLogin,
  onEmergencySOS,
  onCallForHelp,
}) {
  const [mode, setMode] = useState("welcome"); // welcome | citizen | admin
  const [citizenTab, setCitizenTab] = useState("login"); // login | register
  const [name, setName] = useState("");
  const [mobile, setMobile] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  const resetForm = () => {
    setError("");
    setPassword("");
  };

  const submitCitizen = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await onCitizenLogin({ name: name.trim(), mobile: mobile.trim() });
    } catch (err) {
      setError(err.message);
    }
  };

  const submitAdmin = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await onAdminLogin({ email: email.trim(), password });
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div style={{ minHeight: "100vh", background: "#ffffff", display: "flex", flexDirection: "column" }}>
      <div className="demo-strip">
        Fictional Hyderabad demo · All rescues and movements are simulated
      </div>

      <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", padding: "24px 16px" }}>
        <div style={{ width: "100%", maxWidth: 440, display: "flex", flexDirection: "column", gap: 18 }}>
          {/* Brand Header */}
          <div style={{ textAlign: "center" }}>
            <div className="brand-mark" style={{ width: 52, height: 52, margin: "0 auto 12px", borderRadius: 14 }}>
              <LifeBuoy size={28} strokeWidth={2.4} />
            </div>
            <h1 style={{ margin: 0, fontSize: 28, fontWeight: 800, color: "#111111", letterSpacing: "-0.02em" }}>
              FloodResponseAI
            </h1>
            <p style={{ margin: "4px 0 0", color: "var(--text-secondary)", fontSize: 15 }}>
              Get help. Track rescue. Stay safe.
            </p>
          </div>

          {mode === "welcome" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <button
                className="list-card"
                onClick={() => { resetForm(); setMode("citizen"); }}
                style={{ padding: "18px 20px" }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                  <div style={{ width: 42, height: 42, borderRadius: 12, background: "var(--yellow)", display: "grid", placeItems: "center" }}>
                    <User size={21} color="#111111" />
                  </div>
                  <div>
                    <div style={{ fontWeight: 800, fontSize: 16 }}>Citizen Login</div>
                    <div className="list-card-sub">For people affected by floods</div>
                  </div>
                </div>
              </button>

              <button
                className="list-card"
                onClick={() => { resetForm(); setMode("admin"); }}
                style={{ padding: "18px 20px" }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                  <div style={{ width: 42, height: 42, borderRadius: 12, background: "#111111", display: "grid", placeItems: "center" }}>
                    <ShieldCheck size={21} color="#ffffff" />
                  </div>
                  <div>
                    <div style={{ fontWeight: 800, fontSize: 16 }}>Admin Login</div>
                    <div className="list-card-sub">For rescue officers managing emergencies</div>
                  </div>
                </div>
              </button>

              <div style={{ textAlign: "center", fontSize: 12.5, color: "var(--text-muted)", margin: "4px 0" }}>
                In immediate danger? You do not need to log in.
              </div>

              <button className="btn btn-lg btn-yellow" onClick={onEmergencySOS}>
                <AlertTriangle size={19} /> Emergency SOS / Report Flood
              </button>
              <button className="btn btn-lg" onClick={onCallForHelp}>
                <Phone size={19} /> CALL FOR HELP
              </button>
            </div>
          )}

          {mode === "citizen" && (
            <div className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <button className="btn-link" style={{ paddingLeft: 0, width: "fit-content" }} onClick={() => setMode("welcome")}>
                <ArrowLeft size={15} /> Back
              </button>

              <div>
                <h2 style={{ margin: 0, fontSize: 20 }}>Citizen Login</h2>
                <div className="helper">Enter your name and Gmail — no password needed.</div>
              </div>

              {error && (
                <div className="card-grey" style={{ background: "#fef2f2", color: "#b91c1c", fontSize: 13 }}>
                  {error}
                </div>
              )}

              <form onSubmit={submitCitizen} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <div className="field">
                  <label>Full Name</label>
                  <input required minLength={2} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g., Suresh Reddy" />
                </div>
                <div className="field">
                  <label>Gmail</label>
                  <input
                    type="email"
                    required
                    value={mobile}
                    onChange={(e) => setMobile(e.target.value)}
                    placeholder="e.g., suresh@gmail.com"
                  />
                </div>
                <button type="submit" className="btn btn-lg btn-yellow" disabled={busy}>
                  {busy ? "Please wait..." : "Continue as Citizen"}
                </button>
              </form>
            </div>
          )}

          {mode === "admin" && (
            <div className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <button className="btn-link" style={{ paddingLeft: 0, width: "fit-content" }} onClick={() => setMode("welcome")}>
                <ArrowLeft size={15} /> Back
              </button>

              <div>
                <h2 style={{ margin: 0, fontSize: 20 }}>Admin Officer Login</h2>
                <div className="helper">Authorized officers only. No public admin registration.</div>
              </div>

              {error && (
                <div className="card-grey" style={{ background: "#fef2f2", color: "#b91c1c", fontSize: 13 }}>
                  {error}
                </div>
              )}

              <form onSubmit={submitAdmin} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                <div className="field">
                  <label>Admin Email</label>
                  <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="admin@floodresponse.local" />
                </div>
                <div className="field">
                  <label>Password</label>
                  <input required type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Enter admin password" />
                </div>
                <button type="submit" className="btn btn-lg btn-black" disabled={busy}>
                  {busy ? "Signing in..." : "Login as Admin"}
                </button>
              </form>

              <div className="card-grey" style={{ fontSize: 12 }}>
                Demo officer account: <strong>admin@floodresponse.local</strong> / <strong>AdminDemo@123</strong>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
