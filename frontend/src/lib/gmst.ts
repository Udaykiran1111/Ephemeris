/**
 * Greenwich Mean Sidereal Time, in radians, for a given UTC Date.
 *
 * Uses the same formula as backend/propagation.py's _gmst_from_jd, purely
 * so the two stay conceptually in sync (documentation / reference), even
 * though the frontend's own use of it is just for the Earth mesh's visual
 * spin -- satellite positions come from the backend's ECI coordinates,
 * which are already in the correct inertial frame and need no rotation
 * applied on the frontend at all.
 *
 * Rendering convention (important, read before touching MapView/Globe):
 *   - Earth mesh: rotation.y = gmstRadians(now), updated continuously.
 *     This is what makes the globe visibly spin at the real sidereal rate.
 *   - Satellite markers: plotted directly from the backend's eci_x/y/z_km,
 *     scaled to scene units, with NO rotation applied to the markers group.
 *     Because ECI is inertial (fixed relative to the stars, not the
 *     ground), this correctly makes the Earth appear to spin underneath
 *     stationary-looking satellites between position refreshes -- exactly
 *     matching how real ground tracks sweep across different longitudes
 *     on each orbit.
 */

function toJulianDate(date: Date): number {
  return date.getTime() / 86400000 + 2440587.5;
}

export function gmstRadians(date: Date): number {
  const jd = toJulianDate(date);
  const t = (jd - 2451545.0) / 36525.0;
  const gmstDeg =
    280.46061837 +
    360.98564736629 * (jd - 2451545.0) +
    0.000387933 * t * t -
    (t * t * t) / 38710000.0;

  const normalized = ((gmstDeg % 360) + 360) % 360;
  return (normalized * Math.PI) / 180;
}

/** Scales a raw ECI km coordinate down to Three.js scene units. */
export function eciToSceneUnits(km: number, kmPerSceneUnit: number): number {
  return km / kmPerSceneUnit;
}
