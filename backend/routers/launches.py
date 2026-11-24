import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel

from backend.db import get_pool

QUERY_TIMEOUT_S = 3.0
_LAST_GOOD: dict[int, dict] = {}          # limit -> {"data": [...], "fetched_at": iso}

router = APIRouter(prefix="/launches", tags=["launches"])


class LaunchOut(BaseModel):
    id: int
    launch_library_id: str
    name: str
    provider: str | None
    vehicle: str | None
    net: datetime | None
    status: str | None
    pad_location: str | None
    entity_id: int | None


async def _query_upcoming(limit: int) -> list[dict]:
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, launch_library_id, name, provider, vehicle, net, status, pad_location, entity_id
            FROM launches
            WHERE net > now()
            ORDER BY net ASC
            LIMIT $1
            """,
            limit,
        )
    return [dict(r) for r in rows]


@router.get("/upcoming", response_model=list[LaunchOut])
async def upcoming_launches(response: Response, limit: int = Query(10, le=50)):
    """
    Public, no-auth endpoint -- this is what the marketing front's launch
    ticker calls directly. Returns ONLY real launches from the Launch Library
    sync (ingestion/launch_main.py). Fabricated seed rows were removed;
    an empty table now returns an empty list rather than fake launches.

    Step 11: the query has a 3 s timeout; on timeout/error the last good list is returned
    (X-Ephemeris-Fallback: stale-cache) or an empty list (X-Ephemeris-Fallback: unavailable).
    """
    try:
        data = await asyncio.wait_for(_query_upcoming(limit), timeout=QUERY_TIMEOUT_S)
        _LAST_GOOD[limit] = {"data": data, "fetched_at": datetime.now(timezone.utc).isoformat()}
        return data
    except Exception as exc:
        print(f"[launches] upcoming query failed: {type(exc).__name__}")
        last = _LAST_GOOD.get(limit)
        if last:
            response.headers["X-Ephemeris-Fallback"] = "stale-cache"
            response.headers["X-Ephemeris-Fetched-At"] = last["fetched_at"]
            return last["data"]
        response.headers["X-Ephemeris-Fallback"] = "unavailable"
        return []


ISS_LIVE_STREAM_INFO = {
    "name": "ISS HD Earth Viewing Experiment",
    "source": "NASA",
    # NASA's public ISS Earth-viewing livestream, embeddable via YouTube.
    # This is external Earth-facing camera footage, not an interior/crew feed.
    "embed_url": "https://www.youtube.com/embed/live_stream?channel=UCOnAMFrJJ7TQD1tQ8VdZ6aA&autoplay=1&mute=1",
    "note": "External Earth-facing camera footage. No public interior/crew feed exists.",
}


@router.get("/iss-live-feed")
async def iss_live_feed():
    return ISS_LIVE_STREAM_INFO
