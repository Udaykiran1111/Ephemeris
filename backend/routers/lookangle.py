from datetime import datetime, timezone
from fastapi import APIRouter, Query
from pydantic import BaseModel

from backend.db import get_pool
from backend.propagation import propagate_record, _gmst_from_jd
from backend.lookangle import eci_to_topocentric
from backend.data_scope import SHARED, scoped

router = APIRouter(prefix="/lookangle", tags=["lookangle"])


class OverheadObjectOut(BaseModel):
    entity_id: int
    norad_id: int
    name: str
    object_type: str
    elevation_deg: float
    azimuth_deg: float
    range_km: float


@router.get("/overhead", response_model=list[OverheadObjectOut])
async def what_is_overhead(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    min_elevation_deg: float = Query(10.0, description="Only return objects above this elevation"),
    limit: int = Query(2000, le=20000, description="How many tracked objects to check"),
):
    """
    Given a ground location, returns which currently-tracked objects are
    above the horizon (elevation >= min_elevation_deg) right now.
    """
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await scoped(conn, SHARED).fetch(
            """
            SELECT DISTINCT ON (e.id)
                e.id AS entity_id, e.norad_id, e.name, e.object_type, t.line1, t.line2, t.element_format, t.omm
            FROM entities e
            JOIN __ELEMENTS__ t ON t.entity_id = e.id
            ORDER BY e.id, t.epoch DESC
            LIMIT $1
            """,
            limit,
        )

    now = datetime.now(timezone.utc)
    results = []
    for row in rows:
        prop = propagate_record(row, now)
        if prop is None:
            continue
        gmst = _gmst_from_jd(prop["jd"], prop["fr"])
        topo = eci_to_topocentric(prop["position_km"], lat, lon, 0.0, gmst)
        if topo["elevation_deg"] >= min_elevation_deg:
            results.append({
                "entity_id": row["entity_id"],
                "norad_id": row["norad_id"],
                "name": row["name"],
                "object_type": row["object_type"],
                "elevation_deg": topo["elevation_deg"],
                "azimuth_deg": topo["azimuth_deg"],
                "range_km": topo["range_km"],
            })

    results.sort(key=lambda r: r["elevation_deg"], reverse=True)
    return results
