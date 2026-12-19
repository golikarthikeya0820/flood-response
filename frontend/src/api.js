// All API calls go through Vite's proxy (/api -> FastAPI http://127.0.0.1:8000).
// No Gemini API keys or secrets ever exist in frontend code.

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/+$/, "");
const TOKEN_KEY = "fr_access_token";

export function getStoredToken() {
  try {
    return window.localStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export function setStoredToken(token) {
  try {
    if (token) window.localStorage.setItem(TOKEN_KEY, token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore storage errors
  }
}

async function request(path, options = {}) {
  const token = getStoredToken();
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (Array.isArray(err.detail)) {
        message = err.detail.map((e) => e.msg || JSON.stringify(e)).join("; ");
      } else {
        message = err.detail || message;
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(message);
  }
  return res.json();
}

export const api = {
  health: () => request("/health"),
  citizenRegister: (payload) =>
    request("/auth/citizen/register", { method: "POST", body: JSON.stringify(payload) }),
  citizenLogin: (payload) =>
    request("/auth/citizen/login", { method: "POST", body: JSON.stringify(payload) }),
  adminLogin: (payload) =>
    request("/auth/admin/login", { method: "POST", body: JSON.stringify(payload) }),
  me: () => request("/auth/me"),
  myReports: () => request("/my/reports"),
  dashboard: () => request("/dashboard"),
  incidents: (filter = "all") => request(`/incidents?location_filter=${encodeURIComponent(filter)}`),
  incidentDetail: (id) => request(`/incidents/${encodeURIComponent(id)}`),
  deleteIncident: (id) =>
    request(`/incidents/${encodeURIComponent(id)}`, { method: "DELETE" }),
  submitReport: (payload) => request("/reports", { method: "POST", body: JSON.stringify(payload) }),
  verifyLocation: (id, payload) =>
    request(`/incidents/${encodeURIComponent(id)}/verify-location`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  resources: () => request("/resources"),
  updateResourceStatus: (id, payload) =>
    request(`/resources/${encodeURIComponent(id)}/status`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  allocations: () => request("/allocations"),
  tracking: () => request("/tracking"),
  proposeAllocations: (actor = "Duty Officer", incidentId = null) => {
    const params = new URLSearchParams({ actor });
    if (incidentId) params.set("incident_id", incidentId);
    return request(`/allocations/propose?${params.toString()}`, { method: "POST" });
  },
  approveAllocation: (id, payload) =>
    request(`/allocations/${encodeURIComponent(id)}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  markArrived: (id) =>
    request(`/allocations/${encodeURIComponent(id)}/arrived`, { method: "POST" }),
  analyzeEnRouteStop: (allocId, payload) =>
    request(`/allocations/${encodeURIComponent(allocId)}/en-route-stops/analyze`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  approveEnRouteStop: (allocId, stopId, payload) =>
    request(
      `/allocations/${encodeURIComponent(allocId)}/en-route-stops/${encodeURIComponent(stopId)}/approve`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  rejectEnRouteStop: (allocId, stopId, payload) =>
    request(
      `/allocations/${encodeURIComponent(allocId)}/en-route-stops/${encodeURIComponent(stopId)}/reject`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  completeEnRouteStop: (allocId, stopId, payload) =>
    request(
      `/allocations/${encodeURIComponent(allocId)}/en-route-stops/${encodeURIComponent(stopId)}/complete`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  discoverNearby: (allocId, maxDistanceKm = 2.0, currentPos = null, logScan = false) => {
    const params = new URLSearchParams({ max_distance_km: String(maxDistanceKm) });
    if (logScan) params.set("log_scan", "true");
    if (currentPos?.lat != null && currentPos?.lng != null) {
      params.set("current_lat", String(currentPos.lat));
      params.set("current_lng", String(currentPos.lng));
    }
    return request(`/allocations/${encodeURIComponent(allocId)}/discover-nearby?${params.toString()}`);
  },
  addDiscoveredStop: (allocId, incidentId, payload) =>
    request(
      `/allocations/${encodeURIComponent(allocId)}/discover-nearby/${encodeURIComponent(incidentId)}/add`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  ignoreDiscoveredStop: (allocId, incidentId, payload) =>
    request(
      `/allocations/${encodeURIComponent(allocId)}/discover-nearby/${encodeURIComponent(incidentId)}/ignore`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  rejectAllocation: (id, payload) =>
    request(`/allocations/${encodeURIComponent(id)}/reject`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  completeAllocation: (id, payload) =>
    request(`/allocations/${encodeURIComponent(id)}/complete`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  auditLogs: () => request("/audit-logs?limit=150"),
  intelligenceStatus: () => request("/intelligence/status"),
  intelligenceFeed: () => request("/intelligence/feed"),
  refreshIntelligence: () => request("/intelligence/refresh", { method: "POST" }),
  loadDemoIntelligence: () => request("/intelligence/load-demo-sources", { method: "POST" }),
  shelters: () => request("/shelters"),
  recommendShelter: (allocId, payload = {}) =>
    request(`/allocations/${encodeURIComponent(allocId)}/recommend-shelter`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  startShelterTransport: (allocId, payload) =>
    request(`/allocations/${encodeURIComponent(allocId)}/start-shelter-transport`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  shelterDropoff: (allocId, payload = {}) =>
    request(`/allocations/${encodeURIComponent(allocId)}/shelter-dropoff`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateLiveGps: (allocId, payload) =>
    request(`/allocations/${encodeURIComponent(allocId)}/gps/update`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  stopLiveGps: (allocId) =>
    request(`/allocations/${encodeURIComponent(allocId)}/gps/stop`, { method: "POST" }),
  sensors: () => request("/sensors"),
  createSensor: (payload) =>
    request("/sensors", { method: "POST", body: JSON.stringify(payload) }),
  updateSensor: (id, payload) =>
    request(`/sensors/${encodeURIComponent(id)}/update`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  syncLiveSensors: () => request("/sensors/sync-live", { method: "POST" }),
  previewDischarge: (lat, lng) =>
    request(`/sensors/preview-discharge?latitude=${encodeURIComponent(lat)}&longitude=${encodeURIComponent(lng)}`),
  createCallRequest: (payload) =>
    request("/call-requests", { method: "POST", body: JSON.stringify(payload) }),
  callRequests: () => request("/call-requests"),
  updateCallRequestStatus: (id, status) =>
    request(`/call-requests/${encodeURIComponent(id)}/status`, {
      method: "POST",
      body: JSON.stringify({ status }),
    }),
  convertCallRequest: (id) =>
    request(`/call-requests/${encodeURIComponent(id)}/convert-to-report`, { method: "POST" }),
  emergencyCall: (payload) =>
    request("/emergency-call", { method: "POST", body: JSON.stringify(payload) }),
  verifyIntelligenceRecord: (id) =>
    request(`/intelligence/records/${encodeURIComponent(id)}/verify`, { method: "POST" }),
  markIntelligenceFalse: (id, reason) =>
    request(`/intelligence/records/${encodeURIComponent(id)}/mark-false`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  flagIntelligenceConflict: (id, reason) =>
    request(`/intelligence/records/${encodeURIComponent(id)}/flag-conflict`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  mergeIntelligenceRecord: (id, mergedIntoId, reason = "") =>
    request(`/intelligence/records/${encodeURIComponent(id)}/merge`, {
      method: "POST",
      body: JSON.stringify({ merged_into_id: mergedIntoId, reason }),
    }),
  resetDemoIntelligence: () =>
    request("/intelligence/reset-demo-sources", { method: "POST" }),
  weatherSummary: () => request("/weather/summary"),
  checkIncidentWeather: (incId) =>
    request(`/incidents/${encodeURIComponent(incId)}/check-weather`, { method: "POST" }),
  weatherDecision: (incId, decision, note = "") =>
    request(`/incidents/${encodeURIComponent(incId)}/weather-decision`, {
      method: "POST",
      body: JSON.stringify({ decision, note }),
    }),
  loadDemoWeather: () => request("/weather/load-demo", { method: "POST" }),
  resetDemo: () => request("/demo/reset", { method: "POST" }),
  loadLargeDemo: () => request("/demo/load-large-scenario", { method: "POST" }),
};
