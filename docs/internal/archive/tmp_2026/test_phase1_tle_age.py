import sys
sys.path.insert(0, ".")
import asyncpg
import asyncio
from datetime import datetime, timezone, timedelta
from sgp4.api import Satrec

from backend.db import init_pool, close_pool

def get_sat_epoch_dt(sat: Satrec) -> datetime:
    year = 2000 + sat.epochyr if sat.epochyr < 57 else 1900 + sat.epochyr
    start_of_year = datetime(year, 1, 1, tzinfo=timezone.utc)
    return start_of_year + timedelta(days=sat.epochdays - 1.0)

def compute_tle_scaled_screening_radius(age_days: float, base_radius_km: float = 25.0) -> tuple[float, float]:
    if age_days <= 3.0:
        factor = 1.0
    elif age_days <= 7.0:
        factor = 1.0 + 0.15 * (age_days - 3.0)
    elif age_days <= 14.0:
        factor = 1.6 + 0.25 * (age_days - 7.0)
    else:
        factor = min(10.0, 3.35 + 0.50 * (age_days - 14.0))
    return base_radius_km * factor, factor

async def run_audit():
    pool = await init_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT DISTINCT ON (e.id) e.id as entity_id, e.norad_id, e.name, th.line1, th.line2, th.epoch
            FROM entities e
            JOIN tle_history th ON th.entity_id = e.id
            WHERE th.line1 IS NOT NULL AND th.line2 IS NOT NULL
            ORDER BY e.id, th.epoch DESC
            LIMIT 500
        """)
        
        eval_time = datetime(2026, 8, 15, 6, 44, 49, tzinfo=timezone.utc)
        
        objects = []
        for r in rows:
            sat = Satrec.twoline2rv(r["line1"], r["line2"])
            tle_dt = get_sat_epoch_dt(sat)
            age_days = (eval_time - tle_dt).total_seconds() / 86400.0
            r_screen, factor = compute_tle_scaled_screening_radius(age_days)
            objects.append({
                "norad_id": r["norad_id"],
                "name": r["name"],
                "tle_epoch": tle_dt.isoformat(),
                "age_days": round(age_days, 2),
                "factor": round(factor, 3),
                "screening_radius_km": round(r_screen, 2)
            })
            
        objects.sort(key=lambda o: o["age_days"])
        fresh = objects[0]
        stale = [o for o in objects if o["age_days"] > 7]
        stale_obj = stale[0] if stale else objects[-1]
        
        print("=== PHASE 1 TLE-AGE SCALED SCREENING RADIUS VERIFICATION ===")
        print(f"Evaluation Reference Time: {eval_time.isoformat()}")
        print(f"Base Radius: 25.0 km\n")
        print("1. FRESH TLE OBJECT:")
        print(f"   NORAD ID: {fresh['norad_id']} ({fresh['name']})")
        print(f"   TLE Epoch: {fresh['tle_epoch']} (Age: {fresh['age_days']} days)")
        print(f"   Scaling Factor: {fresh['factor']}x")
        print(f"   Screening Radius: {fresh['screening_radius_km']} km\n")
        
        print("2. STALE TLE OBJECT:")
        print(f"   NORAD ID: {stale_obj['norad_id']} ({stale_obj['name']})")
        print(f"   TLE Epoch: {stale_obj['tle_epoch']} (Age: {stale_obj['age_days']} days)")
        print(f"   Scaling Factor: {stale_obj['factor']}x")
        print(f"   Screening Radius: {stale_obj['screening_radius_km']} km\n")
        
    await close_pool()

if __name__ == "__main__":
    asyncio.run(run_audit())
