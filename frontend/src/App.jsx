import React, { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Phone, PlusCircle, SlidersHorizontal } from "lucide-react";
import { api, getStoredToken, setStoredToken } from "./api";
import { computeDispatchProgress } from "./utils/tracking";
import Header from "./components/Header";
import LoginScreen from "./components/LoginScreen";
import CitizenDashboard from "./components/CitizenDashboard";
import HomeDashboard from "./components/HomeDashboard";
import SensorsDashboard from "./components/SensorsDashboard";
import IncidentList from "./components/IncidentList";
import IncidentDetail from "./components/IncidentDetail";
import IncidentMap from "./components/IncidentMap";
import LiveIntelligencePanel from "./components/LiveIntelligencePanel";
import WeatherDashboard from "./components/WeatherDashboard";
import DemoRescueScreen from "./components/DemoRescueScreen";
import AdvancedPanel from "./components/AdvancedPanel";
import ReportFormModal from "./components/ReportFormModal";
import VerifyLocationModal from "./components/VerifyLocationModal";
import AddRescueOnTheWayModal from "./components/AddRescueOnTheWayModal";
import ConfirmRouteStopModal from "./components/ConfirmRouteStopModal";
import ShelterTransportModal from "./components/ShelterTransportModal";

const DEMO_PAYLOAD = {
  reporter_label: "Demo Citizen [FICTIONAL]",
  source_type: "emergency_helpline",
  raw_text:
    "FICTIONAL DEMO: A residential area is experiencing heavy flooding. Water is rising (1.6m), roads are blocked, and 15 people may be trapped.",
  area_name: "Banjara Hills",
  location_text: "Road 12 Residential Block [FICTIONAL DEMO]",
  latitude: 17.4126,
  longitude: 78.4480,
  location_is_verified: true,
  reported_people_affected: 15,
  reported_water_depth_m: 1.6,
  reported_severity: "critical",
  has_vulnerable_groups: true,
};

export default function App() {
  const [currentUser, setCurrentUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [myReports, setMyReports] = useState([]);
  const [activeTab, setActiveTab] = useState("home"); // home | reports | map | demo | advanced
  const [advancedSection, setAdvancedSection] = useState("fleet"); // fleet | plans | audit
  const [health, setHealth] = useState(null);
  const [stats, setStats] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [resources, setResources] = useState([]);
  const [shelterData, setShelterData] = useState(null);
  const [sensorData, setSensorData] = useState(null);
  const [lastSensorSync, setLastSensorSync] = useState(null);
  const [intelStatus, setIntelStatus] = useState(null);
  const [intelFeed, setIntelFeed] = useState([]);
  const [callRequests, setCallRequests] = useState([]);
  const [reportsSubTab, setReportsSubTab] = useState("reports"); // reports | calls
  const [allocations, setAllocations] = useState([]);
  const [activeDispatches, setActiveDispatches] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);

  const [filter, setFilter] = useState("all");
  const [selectedId, setSelectedId] = useState(null);
  const [focusDispatch, setFocusDispatch] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [nowMs, setNowMs] = useState(() => Date.now());
  const notifiedArrivedRef = useRef(new Set());

  const [showReportModal, setShowReportModal] = useState(false);
  const directCallBusyRef = useRef(false);
  const [verifyTarget, setVerifyTarget] = useState(null);
  const [enRouteTarget, setEnRouteTarget] = useState(null);
  const [confirmDiscovered, setConfirmDiscovered] = useState(null);
  const [shelterTarget, setShelterTarget] = useState(null);
  const [lastProposalResult, setLastProposalResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [backendError, setBackendError] = useState("");
  const [toast, setToast] = useState(null);

  // 8-Step Guided Demo Rescue state
  const [demoStep, setDemoStep] = useState(1);
  const [demoActive, setDemoActive] = useState(false);
  const [demoData, setDemoData] = useState({
    incidentId: null,
    incident: null,
    analysisSource: null,
    proposal: null,
    allocationId: null,
  });

  const notify = useCallback((message, isError = false) => {
    setToast({ message, isError });
    window.clearTimeout(window.__frToastTimer);
    window.__frToastTimer = window.setTimeout(() => setToast(null), 4200);
  }, []);

  const refreshAll = useCallback(async (keepSelected = true) => {
    try {
      const [h, s, allIncs, resList, shData, snData, intelSt, intelFd, allocList, trackingRes, logs] = await Promise.all([
        api.health(),
        api.dashboard(),
        api.incidents("all"),
        api.resources(),
        api.shelters(),
        api.sensors(),
        api.intelligenceStatus(),
        api.intelligenceFeed(),
        api.allocations(),
        api.tracking(),
        api.auditLogs(),
      ]);
      setBackendError("");
      setHealth(h);
      setStats(s);
      setIncidents(allIncs);
      setResources(resList);
      setShelterData(shData);
      setSensorData(snData);
      setIntelStatus(intelSt);
      setIntelFeed(intelFd.records || []);
      setAllocations(allocList);
      api.callRequests().then(setCallRequests).catch(() => {});
      setActiveDispatches(trackingRes.dispatches || []);
      setAuditLogs(logs);
      setSelectedId((prev) => {
        if (keepSelected && prev && allIncs.some((i) => i.id === prev)) return prev;
        return allIncs[0]?.id || null;
      });
      return { incidents: allIncs, dispatches: trackingRes.dispatches || [] };
    } catch (err) {
      setBackendError("Cannot reach the backend server. Please make sure FastAPI is running on port 8000.");
      return { incidents: [], dispatches: [] };
    }
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthChecked(true);
      return;
    }
    api
      .me()
      .then((u) => setCurrentUser(u))
      .catch(() => {
        setStoredToken("");
        setCurrentUser(null);
      })
      .finally(() => setAuthChecked(true));
  }, []);

  useEffect(() => {
    if (currentUser) {
      refreshAll(false);
      if (currentUser.role === "citizen") {
        api.myReports().then(setMyReports).catch(() => {});
      }
    }
  }, [currentUser, refreshAll]);

  // Auto-refresh Admin dashboard every 5 seconds so new Citizen reports appear immediately
  useEffect(() => {
    if (!currentUser) return;
    const poll = window.setInterval(() => {
      refreshAll(true);
      if (currentUser.role === "citizen") {
        api.myReports().then(setMyReports).catch(() => {});
      }
    }, 5000);
    return () => window.clearInterval(poll);
  }, [currentUser, refreshAll]);

  const handleCitizenLogin = async (payload) => {
    setBusy(true);
    try {
      const res = await api.citizenLogin(payload);
      setStoredToken(res.access_token);
      setCurrentUser(res.user);
      notify(`Welcome back, ${res.user.name}!`);
    } finally {
      setBusy(false);
    }
  };

  const handleCitizenRegister = async (payload) => {
    setBusy(true);
    try {
      const res = await api.citizenRegister(payload);
      setStoredToken(res.access_token);
      setCurrentUser(res.user);
      notify("Citizen account created!");
    } finally {
      setBusy(false);
    }
  };

  const handleAdminLogin = async (payload) => {
    setBusy(true);
    try {
      const res = await api.adminLogin(payload);
      setStoredToken(res.access_token);
      setCurrentUser(res.user);
      setActiveTab("home");
      notify("Logged in as Admin Officer.");
    } finally {
      setBusy(false);
    }
  };

  const handleDirectEmergencyCall = useCallback(() => {
    if (directCallBusyRef.current) return;
    directCallBusyRef.current = true;

    // Trigger the OS/browser tel:112 handler on every device (mobile dialer or Mac FaceTime/Continuity)
    window.location.href = "tel:112";
    notify("Calling 112 via device dialer & saving emergency report...");

    // Capture GPS & save report in real time in the background
    const captured_at = new Date().toISOString();
    const saveReport = (lat, lng, accuracy_m, gps_status) => {
      api
        .emergencyCall({ latitude: lat, longitude: lng, accuracy_m, gps_status, captured_at })
        .catch(() => {})
        .finally(() => {
          window.setTimeout(() => {
            directCallBusyRef.current = false;
          }, 3000);
        });
    };

    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (pos) => saveReport(pos.coords.latitude, pos.coords.longitude, pos.coords.accuracy, "GPS CAPTURED"),
        () => saveReport(null, null, null, "GPS UNAVAILABLE"),
        { enableHighAccuracy: true, timeout: 4000 }
      );
    } else {
      saveReport(null, null, null, "GPS UNAVAILABLE");
    }
  }, [notify]);

  const handleLogout = () => {
    setStoredToken("");
    setCurrentUser(null);
    setMyReports([]);
    setActiveTab("home");
    notify("Logged out.");
  };

  // Smooth clock while any simulated rescue boat is moving
  const hasEnRoute = activeDispatches.some((d) => d.tracking_status !== "arrived");
  useEffect(() => {
    if (!hasEnRoute) return;
    const t = window.setInterval(() => setNowMs(Date.now()), 200);
    return () => window.clearInterval(t);
  }, [hasEnRoute]);

  // Persist simulated arrival idempotently
  useEffect(() => {
    if (!activeDispatches.length) return;
    activeDispatches.forEach((d) => {
      if (
        computeDispatchProgress(d, nowMs) >= 1 &&
        d.tracking_status !== "arrived" &&
        !notifiedArrivedRef.current.has(d.allocation_id)
      ) {
        notifiedArrivedRef.current.add(d.allocation_id);
        api
          .markArrived(d.allocation_id)
          .then(async (res) => {
            if (!res.already_arrived) notify(`Rescue team arrived (simulated) at ${d.incident_area}.`);
            if (demoActive && demoStep === 6 && d.allocation_id === demoData.allocationId) {
              setDemoStep(7);
            }
            await refreshAll(true);
          })
          .catch(() => notifiedArrivedRef.current.delete(d.allocation_id));
      }
    });
  }, [activeDispatches, nowMs, refreshAll, notify, demoActive, demoStep, demoData.allocationId]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    api
      .incidentDetail(selectedId)
      .then((d) => {
        if (!cancelled) setDetail(d);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId, incidents]);

  const filteredIncidents = incidents.filter((inc) => {
    if (filter === "urgent") return inc.severity === "critical" || inc.severity === "high";
    if (filter === "unknown") return inc.location_status === "unknown";
    if (filter === "conflict") return inc.has_contradiction;
    return true;
  });

  const handleSubmitReport = async (payload) => {
    setBusy(true);
    try {
      const result = await api.submitReport(payload);
      if (currentUser) {
        await refreshAll(true);
        if (currentUser.role === "citizen") {
          api.myReports().then(setMyReports).catch(() => {});
        }
      }
      setSelectedId(result.incident.id);
      return result;
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyLocation = async (id, payload) => {
    setBusy(true);
    try {
      await api.verifyLocation(id, payload);
      setVerifyTarget(null);
      await refreshAll(true);
      setSelectedId(id);
      setFilter("all");
      notify("Location confirmed. Report is now visible on Live Map.");
    } finally {
      setBusy(false);
    }
  };

  const handlePropose = async (actor = "Officer Priya (Demo)", incidentId = null) => {
    setBusy(true);
    try {
      const result = await api.proposeAllocations(actor, incidentId);
      setLastProposalResult(result);
      await refreshAll(true);
      if (result.proposals_created.length > 0) {
        notify("Rescue plan suggested. Waiting for officer approval.");
        setAdvancedSection("plans");
        setActiveTab("advanced");
      } else {
        notify("No rescue plan could be created yet.", true);
      }
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async (id, officer_name, decision_note) => {
    setBusy(true);
    try {
      await api.approveAllocation(id, { officer_name, decision_note });
      setNowMs(Date.now());
      const ref = await refreshAll(true);
      const target = ref.dispatches.find((d) => d.allocation_id === id);
      if (target) {
        setActiveTab("map");
        setFocusDispatch({ ...target, _ts: Date.now() });
      }
      notify("Rescue boat is on the way (simulated).");
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async (id, officer_name, decision_note) => {
    setBusy(true);
    try {
      await api.rejectAllocation(id, { officer_name, decision_note });
      await refreshAll(true);
      notify("Rescue plan rejected.");
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleComplete = async (id, officer_name) => {
    setBusy(true);
    try {
      await api.completeAllocation(id, { officer_name });
      notifiedArrivedRef.current.delete(id);
      await refreshAll(true);
      if (demoActive && id === demoData.allocationId) {
        setDemoStep(8);
        setActiveTab("demo");
      }
      notify("Rescue completed. Boat and team are available again.");
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleAnalyzeEnRouteStop = async (allocId, payload) => {
    setBusy(true);
    try {
      const res = await api.analyzeEnRouteStop(allocId, payload);
      await refreshAll(true);
      return res;
    } finally {
      setBusy(false);
    }
  };

  const handleApproveEnRouteStop = async (allocId, stopId, payload) => {
    setBusy(true);
    try {
      await api.approveEnRouteStop(allocId, stopId, payload);
      notifiedArrivedRef.current.delete(allocId);
      setNowMs(Date.now());
      const ref = await refreshAll(true);
      const updated = ref.dispatches.find((d) => d.allocation_id === allocId);
      if (updated) setFocusDispatch({ ...updated, _ts: Date.now() });
      notify("Additional stop approved! Boat route updated (simulated).");
    } finally {
      setBusy(false);
    }
  };

  const handleRejectEnRouteStop = async (allocId, stopId, payload) => {
    setBusy(true);
    try {
      await api.rejectEnRouteStop(allocId, stopId, payload);
      await refreshAll(true);
      notify("Additional stop rejected. Original route unchanged.");
    } finally {
      setBusy(false);
    }
  };

  const handleCompleteEnRouteStop = async (allocId, stopId, officer_name) => {
    setBusy(true);
    try {
      const res = await api.completeEnRouteStop(allocId, stopId, { officer_name });
      notifiedArrivedRef.current.delete(allocId);
      setNowMs(Date.now());
      const ref = await refreshAll(true);
      const updated = ref.dispatches.find((d) => d.allocation_id === allocId);
      if (updated) setFocusDispatch({ ...updated, _ts: Date.now() });
      notify(`Additional stop completed! Continuing to ${res.next_destination} (simulated).`);
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmAddDiscovered = async (allocId, incidentId, payload) => {
    setBusy(true);
    try {
      await api.addDiscoveredStop(allocId, incidentId, {
        ...payload,
        current_lat: confirmDiscovered?.currentPos?.lat ?? null,
        current_lng: confirmDiscovered?.currentPos?.lng ?? null,
      });
      notifiedArrivedRef.current.delete(allocId);
      setNowMs(Date.now());
      const ref = await refreshAll(true);
      const updated = ref.dispatches.find((d) => d.allocation_id === allocId);
      if (updated) setFocusDispatch({ ...updated, _ts: Date.now() });
      notify("Additional rescue stop approved! Route updated (simulated).");
    } finally {
      setBusy(false);
    }
  };

  const handleIgnoreDiscovered = async (allocId, incidentId) => {
    setBusy(true);
    try {
      await api.ignoreDiscoveredStop(allocId, incidentId, {
        officer_name: "Officer Priya (Demo)",
        decision_note: "Ignored nearby recommendation.",
      });
      await refreshAll(true);
      notify("Nearby report ignored for this mission.");
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleStartShelterTransport = async (allocId, payload) => {
    setBusy(true);
    try {
      const res = await api.startShelterTransport(allocId, payload);
      notifiedArrivedRef.current.delete(allocId);
      setNowMs(Date.now());
      const ref = await refreshAll(true);
      const updated = ref.dispatches.find((d) => d.allocation_id === allocId);
      if (updated) setFocusDispatch({ ...updated, _ts: Date.now() });
      notify(`Transporting ${res.onboard_people} people (simulated) to ${res.shelter_name}.`);
    } finally {
      setBusy(false);
    }
  };

  const handleShelterDropoff = async (allocId, officer_name) => {
    setBusy(true);
    try {
      const res = await api.shelterDropoff(allocId, { officer_name });
      notifiedArrivedRef.current.delete(allocId);
      await refreshAll(true);
      notify(
        `${res.people_dropped_off} people checked into ${res.shelter_name} (${res.occupancy_before} → ${res.occupancy_after}). Boat & team are AVAILABLE again.`
      );
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchEnRouteDemo = async () => {
    setBusy(true);
    try {
      notify("Loading 8 fictional Hyderabad flood reports & analyzing with Gemini AI...");
      const loaded = await api.loadLargeDemo();
      await refreshAll(true);

      // Dispatch Moosarambagh (INC-DEMO-01, 18 people, CRITICAL) if open, otherwise
      // fall back to the next open INC-DEMO-* report so re-running the demo always launches the map!
      const loadedList = loaded.incidents || [];
      const openDemo =
        loadedList.find((i) => i.id === "INC-DEMO-01" && i.status === "open") ||
        loadedList.find((i) => i.status === "open");
      const targetId = openDemo?.id || null;
      if (targetId) {
        const prop = await api.proposeAllocations("Demo Officer", targetId);
        const created = prop.proposals_created?.[0];
        if (created) {
          await api.approveAllocation(created.allocation_id, {
            officer_name: "Demo Officer",
            decision_note: "Full Flood Rescue Demo dispatch (simulated).",
          });
          setNowMs(Date.now());
          const ref = await refreshAll(true);
          const liveDispatch = ref.dispatches.find((d) => d.allocation_id === created.allocation_id);
          setActiveTab("map");
          if (liveDispatch) {
            setFocusDispatch({ ...liveDispatch, _ts: Date.now() });
          }
          const srcLabel =
            loaded.gemini_analyzed_count > 0
              ? `Gemini analyzed ${loaded.gemini_analyzed_count} report(s)`
              : `Built-in checker analyzed ${loaded.reports_loaded} report(s)`;
          notify(`${srcLabel}! Boat dispatched — tap SCAN NEARBY FLOOD REPORTS to discover stops.`);
          return;
        }
      }
      const ref = await refreshAll(true);
      if (ref.dispatches.length > 0) {
        setActiveTab("map");
        setFocusDispatch({ ...ref.dispatches[0], _ts: Date.now() });
        notify("Showing your active simulated rescue boat on the Live Map.");
        return;
      }
      setActiveTab("reports");
      notify(`Loaded ${loaded.reports_loaded} fictional demo reports (reset demo data in Advanced to free boats).`);
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleToggleResourceStatus = async (resourceId, targetStatus, officerName) => {
    setBusy(true);
    try {
      const updated = await api.updateResourceStatus(resourceId, {
        status: targetStatus,
        officer_name: officerName,
      });
      await refreshAll(true);
      const label = targetStatus === "busy" ? "BUSY" : "AVAILABLE";
      notify(`${updated.name.replace(/\s*\[DEMO\]/i, "")} marked ${label}.`);
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleResetDemo = async () => {
    setResetting(true);
    try {
      await api.resetDemo();
      notifiedArrivedRef.current.clear();
      setLastProposalResult(null);
      setDemoActive(false);
      setDemoStep(1);
      setDemoData({ incidentId: null, incident: null, analysisSource: null, proposal: null, allocationId: null });
      await refreshAll(false);
      notify("Demo data reset.");
    } catch (err) {
      notify(err.message, true);
    } finally {
      setResetting(false);
    }
  };

  const startDemo = () => {
    setDemoData({ incidentId: null, incident: null, analysisSource: null, proposal: null, allocationId: null });
    setDemoStep(1);
    setDemoActive(true);
    setActiveTab("demo");
  };

  const handleNavigate = (tab) => {
    setActiveTab(tab);
    if (tab === "demo" && !demoActive) {
      setDemoStep(1);
      setDemoActive(true);
    }
  };

  const advanceDemo = async () => {
    if (busy) return;
    try {
      if (demoStep === 1) {
        setBusy(true);
        const res = await api.submitReport({
          ...DEMO_PAYLOAD,
          reporter_label: `Demo Citizen #${Math.floor(100 + Math.random() * 899)} [FICTIONAL]`,
        });
        await refreshAll(true);
        setDemoData({
          incidentId: res.incident.id,
          incident: res.incident,
          analysisSource: res.analysis_source,
          proposal: null,
          allocationId: null,
        });
        setDemoStep(2);
      } else if (demoStep === 2) {
        setDemoStep(3);
      } else if (demoStep === 3) {
        setBusy(true);
        const prop = await api.proposeAllocations("Demo Officer", demoData.incidentId);
        const created = prop.proposals_created?.[0] || null;
        if (!created) {
          const skipReason = prop.skipped_incidents?.[0]?.reason;
          notify(
            skipReason
              ? `Could not prepare demo boat plan (${skipReason}) — click Reset Demo in Advanced or restart.`
              : "No boat available right now — reset demo data in Advanced.",
            true
          );
          return;
        }
        await refreshAll(true);
        setDemoData((p) => ({ ...p, proposal: created, allocationId: created.allocation_id }));
        setDemoStep(4);
      } else if (demoStep === 4) {
        setBusy(true);
        await api.approveAllocation(demoData.allocationId, {
          officer_name: "Demo Officer",
          decision_note: "Approved in guided demo (simulated).",
        });
        setNowMs(Date.now());
        await refreshAll(true);
        setDemoStep(5);
      } else if (demoStep === 5) {
        const ref = await refreshAll(true);
        const target = ref.dispatches.find((d) => d.allocation_id === demoData.allocationId);
        setActiveTab("map");
        if (target) setFocusDispatch({ ...target, _ts: Date.now() });
        setDemoStep(6);
      } else if (demoStep === 6) {
        if (demoData.allocationId) {
          setBusy(true);
          await api.markArrived(demoData.allocationId);
          notifiedArrivedRef.current.add(demoData.allocationId);
          await refreshAll(true);
        }
        setDemoStep(7);
      } else if (demoStep === 7) {
        if (demoData.allocationId) {
          setBusy(true);
          await api.completeAllocation(demoData.allocationId, {
            officer_name: "Demo Officer",
            note: "Demo rescue completed.",
          });
          notifiedArrivedRef.current.delete(demoData.allocationId);
          await refreshAll(true);
        }
        setDemoStep(8);
        setActiveTab("demo");
      }
    } catch (err) {
      notify(err.message, true);
    } finally {
      setBusy(false);
    }
  };

  const navHighlight = activeTab === "advanced" ? "home" : activeTab;

  if (!authChecked) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", background: "#fff", color: "#52525b" }}>
        Loading FloodResponseAI...
      </div>
    );
  }

  if (!currentUser) {
    return (
      <>
        <LoginScreen
          busy={busy}
          onCitizenLogin={handleCitizenLogin}
          onCitizenRegister={handleCitizenRegister}
          onAdminLogin={handleAdminLogin}
          onEmergencySOS={() => setShowReportModal(true)}
          onCallForHelp={handleDirectEmergencyCall}
        />
        {showReportModal && (
          <ReportFormModal
            onClose={() => setShowReportModal(false)}
            onSubmit={handleSubmitReport}
            onPreparePlan={() => {}}
            onViewReport={() => setShowReportModal(false)}
            submitting={busy}
          />
        )}
        {toast && <div className={`toast ${toast.isError ? "error" : ""}`}>{toast.message}</div>}
      </>
    );
  }

  if (currentUser.role === "citizen") {
    return (
      <>
        <CitizenDashboard
          user={currentUser}
          myReports={myReports}
          activeDispatches={activeDispatches}
          shelters={shelterData?.shelters || []}
          onReportFlood={() => setShowReportModal(true)}
          onCallForHelp={handleDirectEmergencyCall}
          onLogout={handleLogout}
        />
        {showReportModal && (
          <ReportFormModal
            onClose={() => setShowReportModal(false)}
            onSubmit={handleSubmitReport}
            onPreparePlan={() => {}}
            onViewReport={() => setShowReportModal(false)}
            submitting={busy}
          />
        )}
        {toast && <div className={`toast ${toast.isError ? "error" : ""}`}>{toast.message}</div>}
      </>
    );
  }

  return (
    <div className="app-shell">
      <Header
        activeTab={navHighlight}
        onNavigate={handleNavigate}
        activeRescuesCount={activeDispatches.length}
        onLogout={handleLogout}
      />

      {backendError && (
        <div style={{ background: "#fef2f2", borderBottom: "1px solid #fecaca", color: "#b91c1c", padding: "10px 16px", textAlign: "center", fontSize: 13 }}>
          {backendError}
        </div>
      )}

      {/* Compact guided bar when Demo Rescue is showing the moving boat on Live Map */}
      {demoActive && activeTab === "map" && (demoStep === 6 || demoStep === 7) && (
        <div className="demo-map-bar">
          <div style={{ fontSize: 13 }}>
            {demoStep === 6 ? (
              <><strong>Demo · Step 6 of 8:</strong> Boat moving on map (simulated)</>
            ) : (
              <><strong>Demo · Step 7 of 8:</strong> Rescue team arrived (simulated)</>
            )}
          </div>
          <button className="btn btn-yellow btn-sm" disabled={busy} onClick={advanceDemo}>
            {demoStep === 6 ? "Next" : "Complete Rescue"} <ArrowRight size={14} />
          </button>
        </div>
      )}

      <main className={`page-wrap ${activeTab === "map" ? "map-mode" : ""}`}>
        {activeTab === "home" && (
          <HomeDashboard
            stats={stats}
            incidents={incidents}
            activeDispatches={activeDispatches}
            busy={busy}
            onReportFlood={() => setShowReportModal(true)}
            onDemoRescue={startDemo}
            onPlayFullDemo={handleLaunchEnRouteDemo}
            onOpenReports={() => setActiveTab("reports")}
            onOpenMap={() => setActiveTab("map")}
            onSelectReport={(id) => {
              setSelectedId(id);
              setActiveTab("reports");
            }}
            onOpenAdvanced={() => {
              setAdvancedSection("shelters");
              setActiveTab("advanced");
            }}
          />
        )}

        {activeTab === "sensors" && (
          <SensorsDashboard
            sensorData={sensorData}
            busy={busy}
            lastSyncResult={lastSensorSync}
            onSyncLive={async () => {
              setBusy(true);
              try {
                const res = await api.syncLiveSensors();
                setLastSensorSync(res);
                await refreshAll(true);
                notify(
                  res.connected
                    ? `Synced ${res.synced_count} live stations from Open-Meteo Flood API.`
                    : "Live sensor sync failed — check connection."
                );
              } catch (err) {
                notify(err.message, true);
              } finally {
                setBusy(false);
              }
            }}
            onCreateSensor={async (payload) => {
              setBusy(true);
              try {
                await api.createSensor(payload);
                await refreshAll(true);
                notify("Sensor registered.");
              } finally {
                setBusy(false);
              }
            }}
            onUpdateSensor={async (id, payload) => {
              setBusy(true);
              try {
                await api.updateSensor(id, payload);
                await refreshAll(true);
                notify("Sensor updated.");
              } finally {
                setBusy(false);
              }
            }}
          />
        )}

        {activeTab === "weather" && (
          <WeatherDashboard incidents={incidents} />
        )}

        {activeTab === "reports" && (
          <div>
            <div className="section-head" style={{ marginBottom: 16 }}>
              <h1 style={{ margin: 0, fontSize: 26, fontWeight: 800 }}>Flood Reports</h1>
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn btn-sm" onClick={() => refreshAll(true)}>
                  Refresh
                </button>
                <button className="btn btn-sm" onClick={() => setActiveTab("advanced")}>
                  <SlidersHorizontal size={14} /> Advanced
                </button>
                <button className="btn btn-black btn-sm" onClick={() => setShowReportModal(true)}>
                  <PlusCircle size={15} /> Report Flood
                </button>
              </div>
            </div>

            <div className="reports-split">
              <IncidentList
                incidents={filteredIncidents}
                selectedId={selectedId}
                filter={filter}
                onFilterChange={setFilter}
                onSelect={setSelectedId}
              />
              <IncidentDetail
                detail={detail}
                loading={detailLoading}
                busy={busy}
                onOpenVerifyLocation={(inc) => setVerifyTarget(inc)}
                onPreparePlan={(incId) => handlePropose("Officer Priya (Demo)", incId)}
                onOpenMapForReport={(incId) => {
                  setSelectedId(incId);
                  setActiveTab("map");
                }}
                onDeleteReport={async (incId) => {
                  setBusy(true);
                  try {
                    await api.deleteIncident(incId);
                    setSelectedId(null);
                    await refreshAll(false);
                    notify("Report deleted.");
                  } catch (err) {
                    notify(err.message, true);
                  } finally {
                    setBusy(false);
                  }
                }}
              />
            </div>

            <div style={{ marginTop: 24 }}>
              <LiveIntelligencePanel
                statusData={intelStatus}
                feedRecords={intelFeed}
                busy={busy}
                onRefresh={async () => {
                  setBusy(true);
                  try {
                    await api.refreshIntelligence();
                    await refreshAll(false);
                    notify("Multi-source intelligence refreshed.");
                  } catch (err) {
                    notify(err.message, true);
                  } finally {
                    setBusy(false);
                  }
                }}
                onLoadDemoSources={async () => {
                  setBusy(true);
                  try {
                    await api.loadDemoIntelligence();
                    await refreshAll(false);
                    notify("Loaded fictional multi-source demo records (SIMULATED).");
                  } catch (err) {
                    notify(err.message, true);
                  } finally {
                    setBusy(false);
                  }
                }}
              />
            </div>
          </div>
        )}

        {activeTab === "map" && (
          <IncidentMap
            incidents={incidents}
            resources={resources}
            shelters={shelterData?.shelters || []}
            sensors={sensorData?.sensors || []}
            activeDispatches={activeDispatches}
            nowMs={nowMs}
            selectedId={selectedId}
            focusDispatch={focusDispatch}
            busy={busy}
            onSelectIncident={setSelectedId}
            onShowUnknownFilter={() => {
              setFilter("unknown");
              setActiveTab("reports");
            }}
            onFocusHandled={() => setFocusDispatch(null)}
            onOpenAddEnRoute={(dispatch, currentBoatPosition) =>
              setEnRouteTarget({ dispatch, currentBoatPosition })
            }
            onConfirmAddDiscovered={(dispatch, rec, currentPos) =>
              setConfirmDiscovered({ dispatch, rec, currentPos })
            }
            onIgnoreDiscovered={handleIgnoreDiscovered}
            onViewReport={(incId) => {
              setSelectedId(incId);
              setActiveTab("reports");
            }}
            onCompleteStop={handleCompleteEnRouteStop}
            onOpenShelterModal={(dispatch) => setShelterTarget(dispatch)}
            onShelterDropoff={handleShelterDropoff}
            onComplete={handleComplete}
            onStartDemo={startDemo}
            onOpenAdvanced={() => {
              setAdvancedSection("plans");
              setActiveTab("advanced");
            }}
          />
        )}

        {activeTab === "demo" && (
          <DemoRescueScreen
            step={demoStep}
            demoData={demoData}
            busy={busy}
            onNext={advanceDemo}
            onRestart={startDemo}
            onGoHome={() => {
              setDemoActive(false);
              setActiveTab("home");
            }}
            onLaunchEnRouteDemo={handleLaunchEnRouteDemo}
          />
        )}

        {activeTab === "advanced" && (
          <AdvancedPanel
            health={health}
            stats={stats}
            shelterData={shelterData}
            intelStatus={intelStatus}
            intelFeed={intelFeed}
            allocations={allocations}
            resources={resources}
            auditLogs={auditLogs}
            lastProposalResult={lastProposalResult}
            initialSection={advancedSection}
            busy={busy}
            resetting={resetting}
            onBack={() => setActiveTab("home")}
            onProposeAll={(actor) => handlePropose(actor, null)}
            onApprove={handleApprove}
            onReject={handleReject}
            onComplete={handleComplete}
            onToggleResourceStatus={handleToggleResourceStatus}
            onRefreshIntel={async () => {
              setBusy(true);
              try {
                await api.refreshIntelligence();
                await refreshAll(true);
                notify("Intelligence sources checked honestly.");
              } finally {
                setBusy(false);
              }
            }}
            onLoadDemoIntel={async () => {
              setBusy(true);
              try {
                await api.loadDemoIntelligence();
                await refreshAll(true);
                notify("Loaded fictional multi-channel demo records.");
              } finally {
                setBusy(false);
              }
            }}
            onResetDemo={handleResetDemo}
          />
        )}
      </main>

      {showReportModal && (
        <ReportFormModal
          onClose={() => setShowReportModal(false)}
          onSubmit={handleSubmitReport}
          onPreparePlan={(incId) => handlePropose("Officer Priya (Demo)", incId)}
          onViewReport={(incId) => {
            setSelectedId(incId);
            setActiveTab("reports");
          }}
          submitting={busy}
        />
      )}

      {verifyTarget && (
        <VerifyLocationModal
          incident={verifyTarget}
          onClose={() => setVerifyTarget(null)}
          onVerify={handleVerifyLocation}
          busy={busy}
        />
      )}

      {enRouteTarget && (
        <AddRescueOnTheWayModal
          dispatch={enRouteTarget.dispatch}
          currentBoatPosition={enRouteTarget.currentBoatPosition}
          prefilledReview={enRouteTarget.prefilledReview || null}
          busy={busy}
          onClose={() => setEnRouteTarget(null)}
          onAnalyze={handleAnalyzeEnRouteStop}
          onApprove={handleApproveEnRouteStop}
          onReject={handleRejectEnRouteStop}
        />
      )}

      {confirmDiscovered && (
        <ConfirmRouteStopModal
          dispatch={confirmDiscovered.dispatch}
          recommendation={confirmDiscovered.rec}
          busy={busy}
          onClose={() => setConfirmDiscovered(null)}
          onConfirm={handleConfirmAddDiscovered}
        />
      )}

      {shelterTarget && (
        <ShelterTransportModal
          dispatch={shelterTarget}
          busy={busy}
          onClose={() => setShelterTarget(null)}
          onRecommend={(allocId, payload) => api.recommendShelter(allocId, payload)}
          onStartTransport={handleStartShelterTransport}
        />
      )}

      {toast && <div className={`toast ${toast.isError ? "error" : ""}`}>{toast.message}</div>}
    </div>
  );
}
