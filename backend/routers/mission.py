"""
Ephemeris Plan Pillar — Mission Utility API Router (backend/routers/mission.py)

Utility endpoints unrelated to the batch simulation engine:
  GET /mission/launch-sites  — the real 100+-site catalog (backend/plan/launch_sites.py)
  GET /mission/weather       — informational only, never a simulation input
  GET /mission/vehicles      — supported vehicle profiles with sourced specs

REMOVED in this version: /mission/simulations, /mission/simulations/{id},
/simulations/{id}/results, /simulations/{id}/top, /simulations/{id}/rejected.
Those endpoints were built on the old batch engine (create_batch/get_batch/
execute_batch in backend.plan.batch_runner), which the V4 Machine-based batch
engine replaces entirely — see backend/routers/plan.py for the successor
endpoints (POST /plan/machines/{id}/run, GET /plan/machines/{id}/run-status/{job_id}).
Removing them here is deliberate, not an oversight: keeping both engines
alive indefinitely means maintaining two competing implementations, and the
frontend has already been rebuilt against the new /plan/* Machine flow only.

If anything outside the Plan pillar still calls the removed endpoints
directly, grep for "/mission/simulations" before deploying this file.
"""
from fastapi import APIRouter

from backend.plan.launch_sites import list_launch_sites, get_launch_site
from backend.plan.weather import fetch_site_weather
from backend.plan.trajectory import REFERENCE_VEHICLES

router = APIRouter(prefix="/mission", tags=["mission"])


@router.get("/launch-sites")
async def get_launch_sites():
    """Returns 100+ verified real public launch sites."""
    return list_launch_sites()


@router.get("/weather")
async def get_launch_site_weather(site_id: str = "cape_canaveral_slc40", lat: float | None = None, lon: float | None = None):
    """
    Fetches current weather at launch site coordinates using Open-Meteo API.
    INFORMATIONAL CONTEXT ONLY — STRICTLY NOT A SIMULATION INPUT TO PHYSICS.
    """
    if lat is None or lon is None:
        site = get_launch_site(site_id)
        lat = site.lat
        lon = site.lon
    return await fetch_site_weather(site_id, lat, lon)


@router.get("/vehicles")
async def get_vehicle_profiles():
    """
    Returns all supported vehicle profiles with sourced specifications,
    including whether each is Tier 1 (Validated) or falls back to Tier 3
    (Approximate) guidance — see backend/plan/trajectory.py's REFERENCE_VEHICLES
    and the three-tier trajectory-source model described in MASTER_SWAP_GUIDE.md.
    """
    vehicles = []
    for key, spec in REFERENCE_VEHICLES.items():
        s1 = spec["stages"][0]
        mdot = getattr(s1, "mdot", (s1.m_wet_kg - s1.m_dry_kg) / max(s1.burn_time_s, 1.0))
        isp_s = round(s1.thrust_n / (mdot * 9.80665), 1) if mdot > 0 else 300.0
        vehicles.append({
            "id": key,
            "name": spec.get("name", key),
            "source": spec.get("source", "Published specification"),
            "stage_count": len(spec["stages"]),
            "first_stage_thrust_kN": round(s1.thrust_n / 1000.0, 1),
            "isp_s": isp_s,
            "cd_area_m2": spec["cd_area_m2"],
            "trajectory_confidence": "validated" if spec.get("validated", False) else "approximate",
        })
    return vehicles
