// Pure client-side helpers for SIMULATED Zomato-style rescue tracking.
// Never uses real GPS telemetry or external routing APIs.

/**
 * Generates a gentle curved quadratic Bézier polyline between base and incident
 * so multiple simultaneous boats/teams have clear, non-overlapping simulated paths.
 */
export function buildSimulatedRoute(baseLat, baseLng, incLat, incLng, curveSign = 1, steps = 48) {
  const dLat = incLat - baseLat;
  const dLng = incLng - baseLng;
  const dist = Math.hypot(dLat, dLng) || 0.0001;

  // Perpendicular normal vector for gentle visual arc (~14% of span, capped)
  const offset = Math.min(dist * 0.16, 0.014) * curveSign;
  const midLat = (baseLat + incLat) / 2 - (dLng / dist) * offset;
  const midLng = (baseLng + incLng) / 2 + (dLat / dist) * offset;

  const points = [];
  for (let i = 0; i <= steps; i += 1) {
    const t = i / steps;
    const inv = 1 - t;
    const lat = inv * inv * baseLat + 2 * inv * t * midLat + t * t * incLat;
    const lng = inv * inv * baseLng + 2 * inv * t * midLng + t * t * incLng;
    points.push([lat, lng]);
  }
  return points;
}

/**
 * Computes heading angle in degrees (0 = East/Right for SVG rotation offset handling).
 */
function bearingDegrees(lat1, lng1, lat2, lng2) {
  const dy = lat2 - lat1;
  const dx = (lng2 - lng1) * Math.cos(((lat1 + lat2) / 2) * (Math.PI / 180));
  const rad = Math.atan2(-dy, dx); // screen-space angle where up is negative
  return (rad * 180) / Math.PI;
}

/**
 * Smooth easing curve (gentle launch, steady cruise, soft arrival braking).
 */
export function easeInOutCubic(t) {
  const x = Math.max(0, Math.min(1, t));
  return x < 0.5 ? 2.4 * x * x * (1.2 - 0.2 * x) : 1 - Math.pow(-2 * x + 2, 2.2) / 2;
}

/**
 * Samples a polyline route at normalized progress [0..1], returning exact
 * interpolated position, heading degrees, and already-traveled sub-polyline.
 */
export function sampleRoute(route, rawProgress) {
  const p = Math.max(0, Math.min(1, rawProgress));
  if (!route || route.length < 2) {
    return { lat: 0, lng: 0, headingDeg: 0, traveled: route || [], remaining: [] };
  }

  if (p <= 0) {
    const [a, b] = route;
    return {
      lat: a[0],
      lng: a[1],
      headingDeg: bearingDegrees(a[0], a[1], b[0], b[1]),
      traveled: [a],
      remaining: route,
    };
  }

  if (p >= 1) {
    const prev = route[route.length - 2];
    const last = route[route.length - 1];
    return {
      lat: last[0],
      lng: last[1],
      headingDeg: bearingDegrees(prev[0], prev[1], last[0], last[1]),
      traveled: route,
      remaining: [last],
    };
  }

  const maxIdx = route.length - 1;
  const exactIdx = p * maxIdx;
  const idx = Math.floor(exactIdx);
  const localT = exactIdx - idx;

  const a = route[idx];
  const b = route[Math.min(idx + 1, maxIdx)];
  const lat = a[0] + (b[0] - a[0]) * localT;
  const lng = a[1] + (b[1] - a[1]) * localT;
  const headingDeg = bearingDegrees(a[0], a[1], b[0], b[1]);

  return {
    lat,
    lng,
    headingDeg,
    traveled: [...route.slice(0, idx + 1), [lat, lng]],
    remaining: [[lat, lng], ...route.slice(idx + 1)],
  };
}

/**
 * Calculates live normalized progress [0..1] from persisted server timestamps.
 */
export function computeDispatchProgress(dispatch, nowMs) {
  if (dispatch.tracking_status === "arrived" || dispatch.tracking_status === "completed") {
    return 1;
  }
  const startMs = Date.parse(dispatch.sim_started_at || "");
  const durationMs = Math.max(5, Number(dispatch.sim_duration_seconds || 24)) * 1000;
  if (Number.isNaN(startMs)) return 0;
  return Math.max(0, Math.min(1, (nowMs - startMs) / durationMs));
}

export function formatSimEta(secondsRemaining) {
  const sec = Math.max(0, Math.ceil(secondsRemaining));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function getDispatchStage(progress, trackingStatus) {
  if (trackingStatus === "arrived" || progress >= 1) {
    return { key: "arrived", label: "Rescue Team Arrived (Simulated)", step: 3 };
  }
  if (progress >= 0.78) {
    return { key: "approaching", label: "Approaching Incident (Simulated)", step: 2 };
  }
  if (progress >= 0.08) {
    return { key: "en_route", label: "En Route (Simulated)", step: 1 };
  }
  return { key: "dispatched", label: "Departing Base (Simulated)", step: 0 };
}
