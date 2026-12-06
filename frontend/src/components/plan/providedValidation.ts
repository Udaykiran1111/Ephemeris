import { ProvidedTrajectoryV1 } from "../../api";

/**
 * Client-side mirror of the server's Provided Trajectory V1 contract
 * (backend/plan/models.py ProvidedTrajectory). The server remains the authority;
 * this only gives inline feedback before submitting.
 */
/** At most this many states per V1/OEM screen (server: backend/plan/screen_limits.py MAX_SCREEN_POINTS). */
export const MAX_SCREEN_POINTS = 2000;

export type ValidationResult = {
  ok: boolean;
  errors: string[];
  trajectory?: ProvidedTrajectoryV1;
  summary?: { points: number; durationS: number; maxGapS: number; epoch: string; maxAltKm: number; synthetic: boolean };
};

const R_EARTH = 6378.137;

function vec3(v: unknown): v is [number, number, number] {
  return Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === "number" && Number.isFinite(x));
}

export function validateProvidedText(text: string): ValidationResult {
  const errors: string[] = [];
  if (!text.trim()) return { ok: false, errors: ["Paste a Provided Trajectory V1 JSON document, or insert an example."] };
  let doc: any;
  try {
    doc = JSON.parse(text);
  } catch (e: any) {
    return { ok: false, errors: [`Not valid JSON: ${e.message}`] };
  }
  if (!doc || typeof doc !== "object" || Array.isArray(doc)) return { ok: false, errors: ["The document must be a JSON object."] };

  if (doc.reference_frame !== "TEME") errors.push("reference_frame must be \"TEME\" (V1 applies no frame conversion; ECI, GCRF, J2000 and ITRF are rejected).");
  const epoch = doc.reference_epoch_utc;
  if (typeof epoch !== "string" || Number.isNaN(Date.parse(epoch))) errors.push("reference_epoch_utc must be an ISO-8601 time.");
  else if (!/(Z|\+00:00)$/.test(epoch)) errors.push("reference_epoch_utc must be in UTC (end with \"Z\" or \"+00:00\").");
  if (doc.time_convention !== "seconds_since_reference_epoch") errors.push("time_convention must be \"seconds_since_reference_epoch\".");
  if (doc.position_units !== "km") errors.push("position_units must be \"km\".");
  if (doc.velocity_units !== "km/s") errors.push("velocity_units must be \"km/s\".");
  if (doc.synthetic !== undefined && typeof doc.synthetic !== "boolean") errors.push("synthetic, when given, must be true or false.");

  const pts = doc.points;
  let maxGap = 0;
  let maxAlt = 0;
  if (!Array.isArray(pts) || pts.length < 2) {
    errors.push("points must be an array of at least 2 states.");
  } else {
    // Same limit and wording as the server (backend/plan/screen_limits.py).
    if (pts.length > MAX_SCREEN_POINTS) {
      errors.push(`The trajectory has ${pts.length} points; a screen accepts at most ${MAX_SCREEN_POINTS}. ` +
        `Resample it to fewer states (for example one every 10–15 s) or split it into parts of at most ${MAX_SCREEN_POINTS} points.`);
    }
    let prev = -1;
    pts.forEach((p: any, i: number) => {
      if (errors.length > 12) return;
      if (!p || typeof p.t_sec !== "number" || !Number.isFinite(p.t_sec)) {
        errors.push(`points[${i}].t_sec must be a finite number.`);
        return;
      }
      if (i === 0 && p.t_sec !== 0) errors.push("points[0].t_sec must be 0 (the reference epoch).");
      if (p.t_sec <= prev) errors.push(`points[${i}].t_sec must be strictly increasing.`);
      if (i > 0 && p.t_sec - prev > 15) errors.push(`points[${i - 1}]→points[${i}] spans ${(p.t_sec - prev).toFixed(1)} s; V1 needs ≤ 15 s (no interpolation).`);
      if (i > 0) maxGap = Math.max(maxGap, p.t_sec - prev);
      prev = p.t_sec;
      if (!vec3(p.pos_eci_km)) errors.push(`points[${i}].pos_eci_km must be 3 finite numbers (km, TEME).`);
      else {
        const r = Math.hypot(...p.pos_eci_km);
        if (r < 6300 || r > 100000) errors.push(`points[${i}] position magnitude ${r.toFixed(1)} km is outside 6,300–100,000 km.`);
        maxAlt = Math.max(maxAlt, r - R_EARTH);
      }
      if (!vec3(p.vel_eci_kms)) errors.push(`points[${i}].vel_eci_kms must be 3 finite numbers (km/s, TEME).`);
      else if (Math.hypot(...p.vel_eci_kms) > 20) errors.push(`points[${i}] speed exceeds 20 km/s.`);
    });
  }

  if (errors.length) return { ok: false, errors };
  return {
    ok: true,
    errors: [],
    trajectory: doc as ProvidedTrajectoryV1,
    summary: { points: pts.length, durationS: pts[pts.length - 1].t_sec, maxGapS: maxGap, epoch, maxAltKm: maxAlt, synthetic: doc.synthetic === true },
  };
}

/**
 * Synthetic example: a circular arc (two-body, no perturbations) at the given
 * altitude and inclination, 15-s states, reference epoch = the current minute.
 * Clearly labelled as synthetic in the UI; not a real vehicle.
 */
export function exampleTrajectory(altKm: number, incDeg: number, durationS = 300, stepS = 15): string {
  const mu = 398600.4418;
  const r = R_EARTH + altKm;
  const v = Math.sqrt(mu / r);
  const n = v / r;
  const inc = (incDeg * Math.PI) / 180;
  const epoch = new Date(Math.floor(Date.now() / 60000) * 60000).toISOString().replace(".000Z", "Z");
  const points = [];
  for (let t = 0; t <= durationS; t += stepS) {
    const u = n * t;
    const round = (x: number) => Math.round(x * 1000) / 1000;
    const round6 = (x: number) => Math.round(x * 1e6) / 1e6;
    points.push({
      t_sec: t,
      pos_eci_km: [round(r * Math.cos(u)), round(r * Math.sin(u) * Math.cos(inc)), round(r * Math.sin(u) * Math.sin(inc))],
      vel_eci_kms: [round6(-v * Math.sin(u)), round6(v * Math.cos(u) * Math.cos(inc)), round6(v * Math.cos(u) * Math.sin(inc))],
    });
  }
  return JSON.stringify(
    {
      reference_frame: "TEME",
      reference_epoch_utc: epoch,
      time_convention: "seconds_since_reference_epoch",
      position_units: "km",
      velocity_units: "km/s",
      synthetic: true,
      points,
    },
    null,
    1,
  );
}
