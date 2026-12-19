import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, Loader2, PlayCircle, Search, Ship, Waves } from "lucide-react";
import { api } from "../api";
import {
  buildSimulatedRoute,
  computeDispatchProgress,
  formatSimEta,
  sampleRoute,
} from "../utils/tracking";

const HYDERABAD_CENTER = [17.4065, 78.4772];

const SEVERITY_COLORS = {
  critical: "#dc2626",
  high: "#ea580c",
  medium: "#ca8a04",
  low: "#16a34a",
  unknown: "#7e22ce",
};

function shortName(name = "") {
  return name.replace(/\s*\[DEMO\]/i, "").replace("Rescue Boat ", "Boat ").replace("Swift Response ", "");
}

function createBoatHtml(label, keyId) {
  return `
    <div style="position:relative;width:34px;height:34px;">
      <div class="simple-boat-label">${label}</div>
      <div class="simple-boat-dot" id="dot-${keyId}">
        <div id="rot-${keyId}" style="display:flex;align-items:center;justify-content:center;will-change:transform;">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M4 12L20 6L16 12L20 18L4 12Z" transform="rotate(180 12 12)" fill="#111111"/>
          </svg>
        </div>
      </div>
    </div>
  `;
}

export default function IncidentMap({
  incidents,
  resources,
  shelters = [],
  sensors = [],
  activeDispatches = [],
  nowMs,
  selectedId,
  focusDispatch,
  busy,
  onSelectIncident,
  onShowUnknownFilter,
  onFocusHandled,
  onOpenAddEnRoute,
  onConfirmAddDiscovered,
  onIgnoreDiscovered,
  onViewReport,
  onCompleteStop,
  onOpenShelterModal,
  onShelterDropoff,
  onComplete,
  onStartDemo,
  onOpenAdvanced,
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const staticLayerRef = useRef(null);
  const routeLayerRef = useRef(null);
  const nearbyLayerRef = useRef(null);
  const animRef = useRef([]);
  const livePosMapRef = useRef({});
  const [activeCardIdx, setActiveCardIdx] = useState(0);
  const [scanRadiusKm, setScanRadiusKm] = useState(2);
  const [nearbyRecs, setNearbyRecs] = useState([]);
  const [nearbyLoading, setNearbyLoading] = useState(false);
  const [hasScanned, setHasScanned] = useState(false);
  const [scanMeta, setScanMeta] = useState({ gemini: 0, fallback: 0 });
  const [showSensors, setShowSensors] = useState(true);
  const [sheetMinimized, setSheetMinimized] = useState(false);
  const [sheetOffset, setSheetOffset] = useState({ x: 0, y: 0 });
  const dragRef = useRef({ active: false, startX: 0, startY: 0, origX: 0, origY: 0 });
  const [gpsActiveId, setGpsActiveId] = useState(null);
  const [gpsError, setGpsError] = useState("");
  const gpsWatchRef = useRef(null);
  const lastGpsSentRef = useRef(0);

  const mappedIncidents = incidents.filter(
    (inc) => inc.location_status !== "unknown" && inc.latitude !== null && inc.longitude !== null
  );
  const excludedCount = incidents.filter(
    (inc) => inc.location_status === "unknown" || inc.latitude === null || inc.longitude === null
  ).length;

  useEffect(() => {
    if (activeCardIdx >= activeDispatches.length) setActiveCardIdx(0);
  }, [activeDispatches.length, activeCardIdx]);

  // Init clean light OpenStreetMap
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: HYDERABAD_CENTER,
      zoom: 12,
      zoomControl: true,
    });
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);
    staticLayerRef.current = L.layerGroup().addTo(map);
    routeLayerRef.current = L.layerGroup().addTo(map);
    nearbyLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Draw clean incident pins & base markers
  useEffect(() => {
    const group = staticLayerRef.current;
    if (!group) return;
    group.clearLayers();

    const arrivedOriginalIds = new Set(
      activeDispatches
        .filter((d) => d.tracking_status === "arrived" && d.next_destination?.type !== "en_route")
        .map((d) => d.incident_id)
    );

    resources.forEach((res) => {
      const icon = L.divIcon({
        className: "simple-unit-wrapper",
        html: `<div style="width:16px;height:16px;border-radius:4px;background:#ffffff;border:2px solid #111111;color:#111111;font-size:9px;font-weight:800;display:flex;align-items:center;justify-content:center;">${res.resource_type === "boat" ? "B" : "T"}</div>`,
        iconSize: [16, 16],
        iconAnchor: [8, 8],
      });
      L.marker([res.base_lat, res.base_lng], { icon })
        .bindTooltip(`${shortName(res.name)} base`, { direction: "bottom" })
        .addTo(group);
    });

    mappedIncidents.forEach((inc) => {
      const isArrived = arrivedOriginalIds.has(inc.id);
      const color = isArrived ? "#16a34a" : SEVERITY_COLORS[inc.severity] || "#111111";
      const size = inc.id === selectedId || isArrived ? 22 : 16;
      const icon = L.divIcon({
        className: "simple-unit-wrapper",
        html: `<div style="width:${size}px;height:${size}px;border-radius:50%;background:${color};border:2.5px solid #ffffff;box-shadow:0 2px 6px rgba(0,0,0,0.28);"></div>`,
        iconSize: [size, size],
        iconAnchor: [size / 2, size / 2],
      });
      const marker = L.marker([inc.latitude, inc.longitude], { icon });
      marker.on("click", () => onSelectIncident?.(inc.id));
      marker.bindTooltip(`${inc.area_name} (${inc.severity})`, { direction: "top" });
      marker.addTo(group);
    });

    // Safe Shelter markers (green 'S')
    shelters.forEach((sh) => {
      const bg = sh.status === "full" ? "#dc2626" : sh.status === "nearly_full" ? "#ea580c" : "#15803d";
      const icon = L.divIcon({
        className: "simple-unit-wrapper",
        html: `<div style="width:24px;height:24px;border-radius:6px;background:${bg};border:2px solid #ffffff;color:#ffffff;font-size:12px;font-weight:900;display:flex;align-items:center;justify-content:center;box-shadow:0 2px 6px rgba(0,0,0,0.28);">S</div>`,
        iconSize: [24, 24],
        iconAnchor: [12, 12],
      });
      L.marker([sh.latitude, sh.longitude], { icon })
        .bindTooltip(`SHELTER: ${sh.name.replace(/\s*\[DEMO\]/i, "")} (${sh.current_occupancy}/${sh.total_capacity})`, { direction: "top" })
        .addTo(group);
    });

    // Water-level sensor markers with water-wave SVG icon
    if (showSensors) {
      sensors.forEach((sn) => {
        const isOffline = sn.status === "offline";
        const bg = isOffline
          ? "#6b7280"
          : sn.severity === "CRITICAL"
          ? "#dc2626"
          : sn.severity === "HIGH"
          ? "#ea580c"
          : sn.severity === "MODERATE"
          ? "#eab308"
          : "#16a34a";
        const fg = !isOffline && sn.severity === "MODERATE" ? "#111111" : "#ffffff";
        const icon = L.divIcon({
          className: "simple-unit-wrapper",
          html: `<div style="width:28px;height:28px;border-radius:50%;background:${bg};border:2.5px solid #ffffff;color:${fg};display:flex;align-items:center;justify-content:center;box-shadow:0 2px 7px rgba(0,0,0,0.3);">
            <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
              <path d="M2 12c1.5-2 3.5-2 5 0s3.5 2 5 0 3.5-2 5 0 3.5 2 5 0"/>
              <path d="M2 17c1.5-2 3.5-2 5 0s3.5 2 5 0 3.5-2 5 0 3.5 2 5 0"/>
            </svg>
          </div>`,
          iconSize: [28, 28],
          iconAnchor: [14, 14],
        });
        const dischargeTxt = sn.river_discharge_m3s != null ? `${sn.river_discharge_m3s} m³/s` : "Data Unavailable";
        const updatedTxt = sn.last_updated_at ? new Date(sn.last_updated_at).toLocaleTimeString() : "—";
        const badgeLabel = sn.is_simulated ? "SIMULATED" : "LIVE FEED";
        const badgeColor = sn.is_simulated ? "#f9c935" : "#bbf7d0";
        L.marker([sn.latitude, sn.longitude], { icon, zIndexOffset: 600 })
          .bindPopup(
            `<div style="min-width:190px;font-family:inherit;color:#111111;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;">
                <strong style="font-size:13px;">${sn.name}</strong>
                <span style="font-size:10px;font-weight:800;padding:2px 6px;border-radius:999px;background:${badgeColor};">${badgeLabel}</span>
              </div>
              <div style="font-size:12px;color:#52525b;margin-bottom:6px;">${sn.area_name}</div>
              <div style="font-size:12px;line-height:1.5;">
                <div><strong>Discharge:</strong> ${dischargeTxt}</div>
                <div><strong>Water depth:</strong> ${sn.water_depth_cm} cm</div>
                <div><strong>Status:</strong> ${isOffline ? "Offline" : "Online"} (${sn.severity})</div>
                <div><strong>Updated:</strong> ${updatedTxt}</div>
              </div>
            </div>`
          )
          .bindTooltip(`${sn.name} (${isOffline ? "OFFLINE" : sn.severity})`, { direction: "top" })
          .addTo(group);
      });
    }
  }, [mappedIncidents, resources, shelters, sensors, showSensors, selectedId, activeDispatches, onSelectIncident]);

  // Smooth 60fps boat movement along active leg + preview dashed line through future stops
  useEffect(() => {
    const tGroup = routeLayerRef.current;
    if (!tGroup) return;
    tGroup.clearLayers();
    animRef.current = [];
    if (!activeDispatches.length) return;

    const items = [];
    activeDispatches.forEach((dispatch, dIdx) => {
      const targetLat = dispatch.next_destination?.latitude ?? dispatch.incident_lat;
      const targetLng = dispatch.next_destination?.longitude ?? dispatch.incident_lng;
      if (targetLat == null || targetLng == null) return;

      // Draw all confirmed en-route stop markers
      const enRouteStops = (dispatch.en_route_stops || []).filter(
        (s) => s.latitude != null && s.longitude != null && s.status !== "pending_approval"
      );
      enRouteStops.forEach((stop, sIdx) => {
        const isDone = stop.status === "completed";
        const bg = isDone ? "#16a34a" : "#f9c935";
        const txtColor = isDone ? "#ffffff" : "#111111";
        const icon = L.divIcon({
          className: "simple-unit-wrapper",
          html: `<div style="width:24px;height:24px;border-radius:50%;background:${bg};border:2px solid #111111;color:${txtColor};font-size:11px;font-weight:800;display:flex;align-items:center;justify-content:center;box-shadow:0 2px 6px rgba(0,0,0,0.22);">${isDone ? "✓" : `+${sIdx + 1}`}</div>`,
          iconSize: [24, 24],
          iconAnchor: [12, 12],
        });
        L.marker([stop.latitude, stop.longitude], { icon, zIndexOffset: 700 })
          .bindTooltip(`En-route stop: ${stop.area_name} (~${stop.people_count} people)`, { direction: "top" })
          .addTo(tGroup);
      });

      // Draw subtle future-leg dashed preview from remaining stops -> original destination
      const upcomingStops = enRouteStops.filter((s) => s.status !== "completed");
      if (upcomingStops.length > 0 && dispatch.incident_lat != null && dispatch.incident_lng != null) {
        const futureCoords = [
          ...upcomingStops.map((s) => [s.latitude, s.longitude]),
          [dispatch.incident_lat, dispatch.incident_lng],
        ];
        L.polyline(futureCoords, {
          color: "#71717a",
          weight: 3,
          opacity: 0.75,
          dashArray: "4 8",
          interactive: false,
        }).addTo(tGroup);
      }

      // Animate assigned units along the current active leg
      (dispatch.resources || []).forEach((unit, uIdx) => {
        const startLat =
          uIdx === 0 && dispatch.leg_start_lat != null
            ? dispatch.leg_start_lat
            : dispatch.leg_start_lat != null
            ? dispatch.leg_start_lat
            : unit.base_lat;
        const startLng =
          uIdx === 0 && dispatch.leg_start_lng != null
            ? dispatch.leg_start_lng
            : dispatch.leg_start_lng != null
            ? dispatch.leg_start_lng
            : unit.base_lng;

        if (startLat == null || startLng == null) return;
        const curveSign = (dIdx + uIdx) % 2 === 0 ? 1 : -1;
        const route = buildSimulatedRoute(
          startLat,
          startLng,
          targetLat,
          targetLng,
          curveSign * (uIdx === 0 ? 1 : 1.3),
          52
        );
        const keyId = `${dispatch.allocation_id}-${unit.id}`.replace(/[^a-zA-Z0-9_-]/g, "");
        const initP = computeDispatchProgress(dispatch, Date.now());
        const s = sampleRoute(route, initP);

        const remainingLine = L.polyline(s.remaining, {
          color: "#111111",
          weight: 4,
          opacity: 0.78,
          dashArray: "6 8",
          interactive: false,
        }).addTo(tGroup);

        const traveledLine = L.polyline(s.traveled, {
          color: initP >= 1 ? "#16a34a" : "#eab308",
          weight: 5,
          opacity: 0.95,
          lineCap: "round",
          interactive: false,
        }).addTo(tGroup);

        const movingMarker = L.marker([s.lat, s.lng], {
          zIndexOffset: 900,
          icon: L.divIcon({
            className: "simple-unit-wrapper",
            html: createBoatHtml(shortName(unit.name), keyId),
            iconSize: [34, 34],
            iconAnchor: [17, 17],
          }),
        }).addTo(tGroup);

        items.push({ keyId, allocId: dispatch.allocation_id, isPrimary: uIdx === 0, dispatch, route, remainingLine, traveledLine, movingMarker });
      });
    });

    animRef.current = items;
    let rafId = null;
    const tick = () => {
      const t = Date.now();
      let moving = false;
      animRef.current.forEach((it) => {
        if (
          it.dispatch.live_gps_active &&
          it.dispatch.live_gps_lat != null &&
          it.dispatch.live_gps_lng != null
        ) {
          const gLat = Number(it.dispatch.live_gps_lat);
          const gLng = Number(it.dispatch.live_gps_lng);
          it.movingMarker.setLatLng([gLat, gLng]);
          if (it.isPrimary) livePosMapRef.current[it.allocId] = { lat: gLat, lng: gLng };
          return;
        }
        const p = computeDispatchProgress(it.dispatch, t);
        if (p < 1 && it.dispatch.tracking_status !== "arrived") moving = true;
        const s = sampleRoute(it.route, p);
        it.movingMarker.setLatLng([s.lat, s.lng]);
        it.traveledLine.setLatLngs(s.traveled);
        it.remainingLine.setLatLngs(s.remaining);

        if (it.isPrimary) {
          livePosMapRef.current[it.allocId] = { lat: s.lat, lng: s.lng };
        }

        const rotEl = document.getElementById(`rot-${it.keyId}`);
        if (rotEl) rotEl.style.transform = `rotate(${s.headingDeg.toFixed(1)}deg)`;
        const dotEl = document.getElementById(`dot-${it.keyId}`);
        if (dotEl) {
          if (p >= 1 || it.dispatch.tracking_status === "arrived") {
            dotEl.classList.add("arrived");
            it.traveledLine.setStyle({ color: "#16a34a" });
          } else {
            dotEl.classList.remove("arrived");
          }
        }
      });
      if (moving) rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);
    return () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
    };
  }, [activeDispatches]);

  // Zoom onto focused dispatch route including all stops
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focusDispatch) return;
    const coords = [];
    if (focusDispatch.incident_lat != null && focusDispatch.incident_lng != null) {
      coords.push([focusDispatch.incident_lat, focusDispatch.incident_lng]);
    }
    (focusDispatch.resources || []).forEach((u) => {
      if (u.base_lat != null && u.base_lng != null) coords.push([u.base_lat, u.base_lng]);
    });
    (focusDispatch.en_route_stops || []).forEach((s) => {
      if (s.latitude != null && s.longitude != null) coords.push([s.latitude, s.longitude]);
    });
    if (coords.length >= 2) {
      map.fitBounds(L.latLngBounds(coords), {
        paddingTopLeft: [50, 80],
        paddingBottomRight: [50, 265],
        maxZoom: 14,
      });
    } else if (coords.length === 1) {
      map.flyTo(coords[0], 13);
    }
    onFocusHandled?.();
  }, [focusDispatch, onFocusHandled]);

  const currentDispatch = activeDispatches[activeCardIdx] || null;

  // Manual + initial scan trigger backed by REAL SQLite + Gemini API
  const currentAllocId = currentDispatch?.allocation_id || null;
  const runNearbyScan = async (radius = scanRadiusKm, logScan = false) => {
    if (!currentAllocId) {
      setNearbyRecs([]);
      return;
    }
    setNearbyLoading(true);
    try {
      const livePos = livePosMapRef.current[currentAllocId] || null;
      const res = await api.discoverNearby(currentAllocId, radius, livePos, logScan);
      setNearbyRecs(res.recommendations || []);
      setScanMeta({
        gemini: Number(res.gemini_used_count || 0),
        fallback: Number(res.fallback_used_count || 0),
      });
      setHasScanned(true);
    } catch {
      setNearbyRecs([]);
    } finally {
      setNearbyLoading(false);
    }
  };

  // Clear stale results when switching active dispatch
  useEffect(() => {
    setNearbyRecs([]);
    setHasScanned(false);
  }, [currentAllocId]);

  const stopPhoneGps = async (allocId) => {
    if (gpsWatchRef.current !== null && navigator.geolocation) {
      navigator.geolocation.clearWatch(gpsWatchRef.current);
      gpsWatchRef.current = null;
    }
    setGpsActiveId(null);
    if (allocId) {
      try {
        await api.stopLiveGps(allocId);
      } catch {
        // ignore if already stopped
      }
    }
  };

  const startPhoneGps = (allocId) => {
    setGpsError("");
    if (!navigator.geolocation) {
      setGpsError("GPS is not supported on this browser/device.");
      return;
    }
    if (gpsWatchRef.current !== null) {
      navigator.geolocation.clearWatch(gpsWatchRef.current);
    }
    setGpsActiveId(allocId);
    gpsWatchRef.current = navigator.geolocation.watchPosition(
      (pos) => {
        const now = Date.now();
        if (now - lastGpsSentRef.current < 3000) return;
        lastGpsSentRef.current = now;
        api
          .updateLiveGps(allocId, {
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
            accuracy_m: pos.coords.accuracy,
            recorded_at: new Date(pos.timestamp).toISOString(),
          })
          .catch((err) => setGpsError(err.message));
      },
      (err) => {
        setGpsError(err.message || "GPS permission denied. Using simulated tracking.");
        setGpsActiveId(null);
      },
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 10000 }
    );
  };

  useEffect(() => {
    return () => {
      if (gpsWatchRef.current !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(gpsWatchRef.current);
      }
    };
  }, []);

  // Draw AI-discovered nearby report markers on the Leaflet map
  useEffect(() => {
    const nGroup = nearbyLayerRef.current;
    if (!nGroup) return;
    nGroup.clearLayers();
    nearbyRecs.forEach((rec) => {
      const color = rec.analysis?.is_more_critical ? "#dc2626" : "#f9c935";
      const icon = L.divIcon({
        className: "simple-unit-wrapper",
        html: `<div style="width:26px;height:26px;border-radius:50%;background:#ffffff;border:3px dashed ${color};color:#111111;font-size:13px;font-weight:900;display:flex;align-items:center;justify-content:center;box-shadow:0 2px 6px rgba(0,0,0,0.22);">!</div>`,
        iconSize: [26, 26],
        iconAnchor: [13, 13],
      });
      const marker = L.marker([rec.latitude, rec.longitude], { icon, zIndexOffset: 650 });
      marker.bindTooltip(
        `Near route (${rec.distance_from_route_km} km): ${rec.area_name} (~${rec.people_potentially_stranded} people)`,
        { direction: "top" }
      );
      marker.on("click", () => onViewReport?.(rec.incident_id));
      marker.addTo(nGroup);
    });
  }, [nearbyRecs, onViewReport]);

  const progress = currentDispatch ? computeDispatchProgress(currentDispatch, nowMs) : 0;
  const isArrived = currentDispatch
    ? currentDispatch.tracking_status === "arrived" || progress >= 1
    : false;
  const isHeadingToEnRoute = currentDispatch?.next_destination?.type === "en_route";
  const activeEnRouteStopId = currentDispatch?.next_destination?.stop_id || null;

  const remainingKm = currentDispatch
    ? (isArrived ? 0 : Math.max(0, Number(currentDispatch.distance_km || 0) * (1 - progress)))
    : 0;
  const remainingSec = currentDispatch
    ? (isArrived ? 0 : Math.max(0, Number(currentDispatch.sim_duration_seconds || 24) * (1 - progress)))
    : 0;
  const primaryBoat = currentDispatch?.resources?.find((r) => r.resource_type === "boat");
  const pairedTeam = currentDispatch?.resources?.find((r) => r.resource_type === "team");
  const enRouteStops = currentDispatch?.en_route_stops || [];
  const completedStopsCount = currentDispatch?.completed_stops_count || 0;
  const totalStopsCount = currentDispatch?.total_stops_count || 1;

  const isHeadingToShelter = currentDispatch?.transport_status === "transporting" || currentDispatch?.next_destination?.type === "shelter";
  const onboardCount = Number(currentDispatch?.onboard_people || 0);

  const getStatusLabel = () => {
    if (isHeadingToShelter) {
      return isArrived ? "ARRIVED AT SAFE SHELTER" : "TRANSPORTING PEOPLE";
    }
    if (isHeadingToEnRoute) {
      return isArrived ? "Arrived at Additional Rescue" : "Additional rescue in progress";
    }
    return isArrived ? "Rescue team arrived" : "Rescue boat on the way";
  };

  const handleSheetPointerDown = (e) => {
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: sheetOffset.x,
      origY: sheetOffset.y,
    };
    const onMove = (ev) => {
      if (!dragRef.current.active) return;
      const dx = ev.clientX - dragRef.current.startX;
      const dy = ev.clientY - dragRef.current.startY;
      setSheetOffset({
        x: Math.max(-280, Math.min(280, dragRef.current.origX + dx)),
        y: Math.max(-420, Math.min(20, dragRef.current.origY + dy)),
      });
    };
    const onUp = () => {
      dragRef.current.active = false;
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  return (
    <div className="rapido-map-shell">
      <div ref={containerRef} style={{ width: "100%", height: "100%" }} />

      {/* Sensor visibility toggle & status legend */}
      <div
        style={{
          position: "absolute",
          top: 12,
          right: 12,
          zIndex: 620,
          display: "flex",
          flexDirection: "column",
          alignItems: "flex-end",
          gap: 6,
        }}
      >
        <button
          className="btn btn-sm"
          style={{
            background: showSensors ? "var(--yellow)" : "#ffffff",
            borderColor: showSensors ? "#111111" : "var(--border)",
            boxShadow: "var(--shadow-card)",
          }}
          onClick={() => setShowSensors((v) => !v)}
        >
          <Waves size={14} /> {showSensors ? "Sensors: ON" : "Sensors: OFF"} ({sensors.length})
        </button>
        {showSensors && (
          <div
            style={{
              background: "rgba(255,255,255,0.95)",
              border: "1px solid var(--border)",
              borderRadius: 10,
              padding: "5px 9px",
              fontSize: 11,
              display: "flex",
              gap: 8,
              flexWrap: "wrap",
              boxShadow: "var(--shadow)",
            }}
          >
            <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}><span style={{ width: 8, height: 8, borderRadius: "50%", background: "#16a34a" }} />Low</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}><span style={{ width: 8, height: 8, borderRadius: "50%", background: "#eab308" }} />Mod</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}><span style={{ width: 8, height: 8, borderRadius: "50%", background: "#ea580c" }} />High</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}><span style={{ width: 8, height: 8, borderRadius: "50%", background: "#dc2626" }} />Crit</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}><span style={{ width: 8, height: 8, borderRadius: "50%", background: "#6b7280" }} />Off</span>
          </div>
        )}
      </div>

      {excludedCount > 0 && (
        <button className="map-top-pill" onClick={onShowUnknownFilter}>
          <span>{excludedCount} report{excludedCount > 1 ? "s" : ""} hidden — location not confirmed</span>
        </button>
      )}

      {/* Draggable, Minimizable Rapido-Style Bottom Card */}
      <div
        className="map-bottom-sheet"
        style={{
          maxHeight: sheetMinimized ? "auto" : "52vh",
          overflowY: sheetMinimized ? "visible" : "auto",
          transform: `translate(${sheetOffset.x}px, ${sheetOffset.y}px)`,
          padding: sheetMinimized ? "10px 14px" : undefined,
        }}
      >
        <div
          onPointerDown={handleSheetPointerDown}
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
            cursor: "grab",
            touchAction: "none",
            marginBottom: sheetMinimized ? 0 : 8,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, flex: 1 }}>
            <div className="sheet-handle" style={{ margin: 0, width: 32 }} />
            {sheetMinimized && (
              <span style={{ fontSize: 13, fontWeight: 700 }}>
                {currentDispatch ? `${getStatusLabel()} · ${currentDispatch.incident_area}` : "No active rescues"}
              </span>
            )}
          </div>
          <button
            type="button"
            className="btn-link"
            style={{ padding: "2px 6px", fontSize: 12 }}
            onPointerDown={(e) => e.stopPropagation()}
            onClick={() => setSheetMinimized((m) => !m)}
            aria-label={sheetMinimized ? "Expand panel" : "Minimize panel"}
          >
            {sheetMinimized ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </button>
        </div>

        {!sheetMinimized && (!currentDispatch ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ fontWeight: 800, fontSize: 17 }}>No active rescues right now</div>
            <div style={{ fontSize: 13.5, color: "var(--text-secondary)" }}>
              Start a guided demo rescue or approve a rescue plan to watch a boat move live on the map.
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button className="btn btn-yellow btn-sm" onClick={onStartDemo}>
                <PlayCircle size={15} /> Demo Rescue
              </button>
              <button className="btn btn-sm" onClick={onOpenAdvanced}>
                View Rescue Plans
              </button>
            </div>
          </div>
        ) : (
          <div>
            {activeDispatches.length > 1 && (
              <div className="chip-row" style={{ marginBottom: 10 }}>
                {activeDispatches.map((d, idx) => (
                  <button
                    key={d.allocation_id}
                    className={`chip ${idx === activeCardIdx ? "active" : ""}`}
                    onClick={() => setActiveCardIdx(idx)}
                  >
                    Rescue {idx + 1}: {d.incident_area}
                  </button>
                ))}
              </div>
            )}

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
              <div>
                <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 4, flexWrap: "wrap" }}>
                  <span className={`pill ${isArrived ? "pill-low" : "pill-yellow"}`}>
                    {getStatusLabel()}
                  </span>
                  {onboardCount > 0 && (
                    <span className="pill pill-mission">
                      {onboardCount} PEOPLE ONBOARD
                    </span>
                  )}
                  <span className="pill pill-neutral">
                    {completedStopsCount} / {totalStopsCount} stops done
                  </span>
                </div>
                <div style={{ fontWeight: 800, fontSize: 17, display: "flex", alignItems: "center", gap: 7 }}>
                  <Ship size={18} />
                  {shortName(primaryBoat?.name || pairedTeam?.name || "Rescue Boat")}
                </div>
                <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                  Next: <strong>{currentDispatch.next_destination?.area_name || currentDispatch.incident_area}</strong> · {remainingKm.toFixed(1)} km left
                </div>
                {isHeadingToEnRoute && (
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    Original destination: {currentDispatch.incident_area} (~{currentDispatch.incident_people} people)
                  </div>
                )}
              </div>

              <div style={{ textAlign: "right", flexShrink: 0 }}>
                <div className="eta-big">{isArrived ? "Here" : formatSimEta(remainingSec)}</div>
                <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                  {isArrived ? "Simulated" : "Est. arrival (sim)"}
                </div>
              </div>
            </div>

            <div className="rapido-progress-track">
              <div
                className={`rapido-progress-fill ${isArrived ? "arrived" : ""}`}
                style={{ width: `${Math.round(progress * 100)}%` }}
              />
            </div>

            {/* Additional Rescue Stops list */}
            {enRouteStops.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 10 }}>
                {enRouteStops.map((s) => (
                  <div
                    key={s.id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                      fontSize: 12.5,
                      background: "var(--surface)",
                      borderRadius: 10,
                      padding: "7px 10px",
                    }}
                  >
                    <span>
                      <strong>{s.area_name}</strong> (~{s.people_count} people)
                    </span>
                    <span className={`pill ${s.status === "completed" ? "pill-low" : s.status === "approved" || s.status === "arrived" ? "pill-yellow" : "pill-neutral"}`}>
                      {s.status === "completed" ? "Done" : s.status === "pending_approval" ? "Pending" : s.status === "arrived" ? "Arrived" : "On route"}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {/* Primary Automatic AI Route Discovery */}
            <div style={{ marginTop: 12, paddingTop: 10, borderTop: "1px solid var(--border)" }}>
              <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 8 }}>
                <button
                  className="btn btn-yellow btn-sm"
                  style={{ flex: 1 }}
                  disabled={busy || nearbyLoading}
                  onClick={() => runNearbyScan(scanRadiusKm, true)}
                >
                  {nearbyLoading ? (
                    <>
                      <Loader2 size={14} style={{ animation: "spin 1s linear infinite" }} /> Scanning with AI...
                    </>
                  ) : (
                    <>
                      <Search size={14} /> SCAN NEARBY FLOOD REPORTS
                    </>
                  )}
                </button>
                <select
                  aria-label="Route discovery radius"
                  value={scanRadiusKm}
                  onChange={(e) => {
                    const next = Number(e.target.value);
                    setScanRadiusKm(next);
                    if (hasScanned) runNearbyScan(next, false);
                  }}
                  style={{
                    fontSize: 12,
                    fontWeight: 600,
                    padding: "6px 8px",
                    borderRadius: 10,
                    border: "1px solid var(--border-strong)",
                    background: "var(--surface)",
                  }}
                >
                  <option value={1}>1 km</option>
                  <option value={2}>2 km</option>
                  <option value={3}>3 km</option>
                  <option value={5}>5 km</option>
                </select>
              </div>
              <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>

              {hasScanned && !nearbyLoading && nearbyRecs.length === 0 && (
                <div className="helper" style={{ margin: "0 0 8px" }}>
                  No verified flood reports found within {scanRadiusKm} km of this route.
                </div>
              )}

              {hasScanned && nearbyRecs.length > 0 && (
                <div style={{ marginBottom: 6 }}>
                  <div style={{ fontSize: 12, fontWeight: 800, letterSpacing: "0.03em", color: "var(--black)", marginBottom: 6 }}>
                    AI FOUND {nearbyRecs.length} NEARBY RESCUE REPORT{nearbyRecs.length > 1 ? "S" : ""}
                    <span className="helper" style={{ fontWeight: 500, marginLeft: 6 }}>
                      ({scanMeta.gemini > 0 ? "Gemini AI" : "Built-in checker"} · Simulated)
                    </span>
                  </div>

                  {nearbyRecs.map((rec, idx) => (
                    <div
                      key={rec.incident_id}
                      style={{
                        background: rec.analysis?.is_more_critical ? "#fef2f2" : "#fefce8",
                        border: `1px solid ${rec.analysis?.is_more_critical ? "#fecaca" : "#fde047"}`,
                        borderRadius: 12,
                        padding: "10px 12px",
                        marginBottom: 8,
                        fontSize: 12.5,
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                        <strong style={{ fontSize: 13.5 }}>
                          Report {idx + 1}: {rec.area_name}
                        </strong>
                        <span className={`pill pill-${rec.severity === "critical" ? "critical" : rec.severity === "high" ? "high" : rec.severity === "medium" ? "medium" : "low"}`}>
                          Severity: {rec.severity.toUpperCase()}
                        </span>
                      </div>

                      {rec.analysis?.is_more_critical && (
                        <div style={{ display: "flex", alignItems: "center", gap: 5, color: "#b91c1c", fontWeight: 700, marginTop: 4 }}>
                          <AlertTriangle size={13} /> More critical than original destination — reassess route
                        </div>
                      )}

                      <div style={{ color: "var(--black)", marginTop: 4 }}>
                        {rec.people_potentially_stranded} people potentially stranded · Distance from route: <strong>{rec.distance_from_route_km} km</strong>
                      </div>
                      <div style={{ color: "var(--text-secondary)", marginTop: 4 }}>
                        <strong>AI recommendation:</strong> {rec.analysis?.recommendation_short || (rec.analysis?.suitable_to_add ? "Add this rescue stop." : "Do not add yet.")}
                        <div style={{ fontSize: 12, marginTop: 2 }}>{rec.analysis?.recommendation}</div>
                      </div>
                      <div className="helper" style={{ margin: "4px 0 8px", fontSize: 11 }}>
                        {rec.analysis?.ai_source === "live_gemini" ? "Analyzed by Gemini AI" : "Built-in checker (fallback)"} · Trust {Math.round(rec.trust_score)}% · Verified location
                      </div>

                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        <button
                          className="btn btn-yellow btn-sm"
                          disabled={busy || rec.has_contradiction}
                          onClick={() => onConfirmAddDiscovered?.(currentDispatch, rec, livePosMapRef.current[currentDispatch.allocation_id] || null)}
                        >
                          APPROVE ADDITIONAL RESCUE
                        </button>
                        <button
                          className="btn btn-sm"
                          disabled={busy}
                          onClick={async () => {
                            await onIgnoreDiscovered?.(currentDispatch.allocation_id, rec.incident_id);
                            setNearbyRecs((prev) => prev.filter((item) => item.incident_id !== rec.incident_id));
                          }}
                        >
                          IGNORE
                        </button>
                        <button
                          className="btn-link"
                          style={{ fontSize: 12 }}
                          onClick={() => onViewReport?.(rec.incident_id)}
                        >
                          View report
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 8 }}>
              {gpsActiveId === currentDispatch.allocation_id || currentDispatch.live_gps_active ? (
                <button
                  className="btn btn-red btn-sm"
                  onClick={() => stopPhoneGps(currentDispatch.allocation_id)}
                >
                  STOP GPS TRACKING
                </button>
              ) : (
                <button
                  className="btn btn-sm"
                  onClick={() => startPhoneGps(currentDispatch.allocation_id)}
                >
                  START GPS TRACKING
                </button>
              )}
              <span className={`pill ${currentDispatch.live_gps_active || gpsActiveId === currentDispatch.allocation_id ? "pill-available" : "pill-neutral"}`}>
                {currentDispatch.live_gps_active
                  ? `GPS Live${currentDispatch.live_gps_accuracy_m ? ` (±${Math.round(currentDispatch.live_gps_accuracy_m)}m)` : ""}`
                  : gpsActiveId === currentDispatch.allocation_id
                  ? "Connecting GPS..."
                  : "Simulated mode"}
              </span>
            </div>
            {gpsError && (
              <div className="helper" style={{ color: "#b91c1c", marginTop: 4 }}>{gpsError}</div>
            )}

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", marginTop: 8 }}>
              <button
                className="btn-link"
                style={{ fontSize: 12, paddingLeft: 0 }}
                disabled={busy}
                onClick={() =>
                  onOpenAddEnRoute?.(
                    currentDispatch,
                    livePosMapRef.current[currentDispatch.allocation_id] || null
                  )
                }
              >
                Manually Add Rescue Report
              </button>

              {isHeadingToShelter ? (
                <button
                  className={`btn btn-sm ${isArrived ? "btn-yellow" : "btn-black"}`}
                  disabled={busy}
                  onClick={() =>
                    onShelterDropoff?.(
                      currentDispatch.allocation_id,
                      currentDispatch.officer_name || "Officer"
                    )
                  }
                >
                  <CheckCircle2 size={14} /> DROP OFF AND REGISTER PEOPLE
                </button>
              ) : isHeadingToEnRoute && activeEnRouteStopId ? (
                <button
                  className="btn btn-yellow btn-sm"
                  disabled={busy}
                  onClick={() =>
                    onCompleteStop?.(
                      currentDispatch.allocation_id,
                      activeEnRouteStopId,
                      currentDispatch.officer_name || "Officer"
                    )
                  }
                >
                  <CheckCircle2 size={14} /> Complete Stop & Continue
                </button>
              ) : (
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <button
                    className={`btn btn-sm ${isArrived ? "btn-yellow" : "btn-black"}`}
                    disabled={busy}
                    onClick={() => onOpenShelterModal?.(currentDispatch)}
                  >
                    <CheckCircle2 size={14} /> Transport to Safe Shelter
                  </button>
                  <button
                    className="btn btn-sm"
                    disabled={busy}
                    onClick={() =>
                      onComplete?.(
                        currentDispatch.allocation_id,
                        currentDispatch.officer_name || "Officer"
                      )
                    }
                  >
                    Complete
                  </button>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
