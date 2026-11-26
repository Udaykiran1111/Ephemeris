from datetime import datetime, timezone, timedelta
import asyncio
import concurrent.futures
import json
import math
import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response
from backend.data_scope import SHARED, response_headers, scope_from_request, scoped
from backend.db import get_pool
from backend.schemas import EntityOut, LivePositionOut, TleHistoryPointOut
from backend.propagation import propagate_position, propagate_record, propagate_positions_vectorized, eci_to_geodetic, _gmst_from_jd, EARTH_RADIUS_KM_VAL, MU_EARTH, elements_from_tle, elements_from_record
from backend.elements import international_designator, rev_at_epoch as elements_rev_at_epoch
from backend.audit import log_action
from backend.rag import get_client, incident_for_entity
from backend.time_scrub import ScrubCache, ScrubTimeError, resolve_scrub_time

router = APIRouter(prefix="/entities", tags=["entities"])


# Formerly an unauthenticated GET /entities/debug/db-check that fetched CelesTrak
# live on every request. Unrouted: no request may trigger an external feed fetch.
async def debug_db_check_unrouted():
    pool = get_pool()
    async with pool.acquire() as conn:
        iss_rows = await scoped(conn, SHARED).fetch(
            """
            SELECT t.epoch, t.line1, t.line2 FROM __ELEMENTS__ t
            JOIN entities e ON e.id = t.entity_id
            WHERE e.norad_id = 25544
            ORDER BY t.epoch DESC
            """
        )
        iss_info = []
        for r in iss_rows:
            iss_info.append({
                "epoch": str(r["epoch"]),
                "line1": r["line1"],
                "line2": r["line2"]
            })
            
        # Also, let's fetch CelesTrak stations stream and check ISS TLE
        import httpx
        from ingestion.celestrak_client import CelesTrakClient
        client = CelesTrakClient()
        async with httpx.AsyncClient() as hc:
            recs = await client.fetch_group(hc, "stations")
        iss_rec = next((r for r in recs if r["norad_id"] == 25544), None)
        
        cmp_str = ""
        if iss_rec:
            from backend.propagation import elements_from_tle
            from ingestion.normalize import _julian_to_datetime
            elements = elements_from_tle(iss_rec["line1"], iss_rec["line2"])
            py_epoch = _julian_to_datetime(elements["epoch"])
            
            # Check if this matches any in iss_info
            matched = any(str(py_epoch) == str(r["epoch"]) for r in iss_rows)
            cmp_str = f"Fetched ISS Epoch: {repr(py_epoch)} | Matches DB Epoch: {matched}"
            
        return {
            "iss_db_history": iss_info,
            "iss_fetched": iss_rec,
            "comparison": cmp_str
        }


@router.get("", response_model=list[EntityOut])
async def list_entities(
    object_type: str | None = Query(None, pattern="^(payload|rocket_body|debris|unknown)$"),
    filter: str = Query("active", pattern="^(active|in_orbit|all)$"),
    limit: int = Query(500, le=5000),
    actor: str = Query("anonymous"),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        if filter == "active":
            rows = await conn.fetch(
                """
                SELECT id, norad_id, name, object_type, country, launch_date, first_seen, last_seen,
                       ops_status_code, satcat_object_type, decay_date
                FROM entities
                WHERE object_type = 'payload'
                  AND ops_status_code IN ('+', 'P', 'B', 'X')
                  AND decay_date IS NULL
                  AND ($1::text IS NULL OR object_type = $1)
                ORDER BY last_seen DESC
                LIMIT $2
                """,
                object_type, limit,
            )
        elif filter == "in_orbit":
            rows = await conn.fetch(
                """
                SELECT id, norad_id, name, object_type, country, launch_date, first_seen, last_seen,
                       ops_status_code, satcat_object_type, decay_date
                FROM entities
                WHERE decay_date IS NULL
                  AND ($1::text IS NULL OR object_type = $1)
                ORDER BY last_seen DESC
                LIMIT $2
                """,
                object_type, limit,
            )
        else:
            rows = await conn.fetch(
                """
                SELECT id, norad_id, name, object_type, country, launch_date, first_seen, last_seen,
                       ops_status_code, satcat_object_type, decay_date
                FROM entities
                WHERE ($1::text IS NULL OR object_type = $1)
                ORDER BY last_seen DESC
                LIMIT $2
                """,
                object_type, limit,
            )
    await log_action(actor, "view", "entity", None, {"filter": filter, "object_type": object_type})
    return [dict(r) for r in rows]


@router.get("/stats/summary")
async def entity_stats_summary(
    filter: str = Query("active", pattern="^(active|in_orbit|all)$"),
    actor: str = Query("anonymous")
):
    """Catalogue counts for one tier, derived from backend.catalog_stats (single source).

    Fields ``with_current_elements`` / ``without_current_elements``: objects in the
    requested tier whose newest usable element set is / is not at most 3 days old.

    API compatibility: ``with_tle`` / ``without_tle`` are DEPRECATED aliases with the
    same values (kept for existing clients; see ``deprecated_fields``). Their meaning
    changed in Step 6 (previously: any TLE in 30 days, active tier only).
    """
    from backend.catalog_stats import get_catalog_counts
    pool = get_pool()
    async with pool.acquire() as conn:
        counts = await get_catalog_counts(conn)
        # Alerts: the default analyst view (Critical/High, unsuppressed, no catalog gaps).
        alert_count_24h = await conn.fetchval(
            """
            SELECT count(*) FROM alerts
            WHERE created_at > now() - interval '24 hours'
              AND suppressed_reason IS NULL AND rule <> 'catalog_gap'
              AND severity IN ('critical', 'high')
            """
        )
        open_case_count = await conn.fetchval(
            "SELECT count(*) FROM cases WHERE status IN ('open', 'under_review', 'escalated')"
        )

    tiers = counts["tiers"]
    tier = tiers[filter]
    return {
        "total_entities": tiers["all"]["total"],
        "in_orbit_entities": tiers["in_orbit"]["total"],
        "active_entities": tiers["active"]["total"],
        "by_type": {k: v for k, v in tier["by_type"].items() if v},
        "alerts_last_24h": alert_count_24h or 0,
        "open_cases": open_case_count or 0,
        "filter_applied": filter,
        "with_current_elements": tier["with_current_elements"],
        "without_current_elements": tier["total"] - tier["with_current_elements"],
        "with_stale_elements": tier["with_stale_elements"],
        "without_elements": tier["without_elements"],
        "current_element_max_age_days": counts["current_element_max_age_days"],
        "as_of": counts["as_of"],
        "counts_version": counts["version"],
        # DEPRECATED aliases (same values) -- remove once no client reads them.
        "with_tle": tier["with_current_elements"],
        "without_tle": tier["total"] - tier["with_current_elements"],
        "deprecated_fields": {
            "with_tle": "use with_current_elements",
            "without_tle": "use without_current_elements",
        },
    }


@router.get("/stats/system_logs")
async def entity_stats_system_logs(actor: str = Query("anonymous")):
    """Retrieves factual recent database events from audit logs, alerts, cases, and TLE operations."""
    pool = get_pool()
    async with pool.acquire() as conn:
        audits = await conn.fetch(
            "SELECT occurred_at, actor, action FROM audit_log ORDER BY occurred_at DESC LIMIT 5"
        )
        alerts = await conn.fetch(
            "SELECT a.created_at, a.rule, e.name FROM alerts a JOIN entities e ON e.id = a.entity_id ORDER BY a.created_at DESC LIMIT 5"
        )
        cases = await conn.fetch(
            "SELECT created_at, title, created_by FROM cases ORDER BY created_at DESC LIMIT 5"
        )
        
        all_logs = []
        for r in audits:
            all_logs.append({
                "time": r["occurred_at"],
                "channel": "AUDIT",
                "message": f"User '{r['actor']}' executed '{r['action']}' action"
            })
        for r in alerts:
            all_logs.append({
                "time": r["created_at"],
                "channel": "ALERT",
                "message": f"Rule [{r['rule']}] triggered for target '{r['name']}'"
            })
        for r in cases:
            all_logs.append({
                "time": r["created_at"],
                "channel": "CASE",
                "message": f"Conjunction case '{r['title']}' opened by analyst '{r['created_by']}'"
            })
            
        # Real ingestion status from the ingestion_runs ledger. (Previously this line
        # used "now - 5 minutes" as its timestamp whenever the epoch was a datetime,
        # so ingestion always looked fresh.)
        from pipeline.status import get_ingestion_status
        st = await get_ingestion_status(conn)
        if st.get("last_success_at"):
            all_logs.append({
                "time": st["last_success_at"],
                "channel": "INGEST",
                "message": f"Ingestion {st['state']}: last recorded successful ingestion",
            })
        else:
            all_logs.append({
                "time": st["checked_at"],
                "channel": "INGEST",
                "message": f"Ingestion {st['state']}: no successful ingestion recorded",
            })

        all_logs.sort(key=lambda x: x["time"], reverse=True)
        
        formatted = []
        for item in all_logs[:8]:
            time_str = item["time"].strftime("%H:%M:%S UTC")
            formatted.append(f"{time_str} - {item['channel']}: {item['message']}")
            
        return formatted


_POSITIONS_CACHE: dict[tuple, dict] = {}
_POSITIONS_CACHE_TTL_SEC: float = 120.0
# Time-scrubber results (Step 8c): keyed by query + 60-s time bucket, bounded LRU.
_SCRUB_CACHE = ScrubCache()


# Single-flight (Step 11): identical concurrent requests share ONE computation. Keyed by the query
# and the time bucket ("live" for now). Followers await the leader's result; nothing is cached here
# beyond the life of the in-flight computation (the TTL caches above still apply).
_INFLIGHT: dict[tuple, asyncio.Future] = {}


def _consume_exception(fut: asyncio.Future) -> None:
    if not fut.cancelled():
        fut.exception()          # mark retrieved: no "exception was never retrieved" warning without followers


@router.get("/positions/bulk", response_model=list[LivePositionOut])
async def get_bulk_positions(
    object_type: str | None = Query(None, pattern="^(payload|rocket_body|debris|unknown)$"),
    filter: str = Query("active", pattern="^(active|in_orbit|all)$"),
    limit: int = Query(2000, le=20000, description="Cap on how many objects to propagate at once"),
    q: str | None = Query(None, description="Optional search query"),
    at: datetime | None = Query(
        None,
        description="Propagate to this UTC time instead of now (time scrubber). Must be within ±48 h of now; "
                    "snapped to a 60-s bucket. Positions are propagated from each object's latest element set; "
                    "accuracy falls with distance from that epoch.",
    ),
    actor: str = Query("anonymous"),
    request: Request = None,
):
    """Positions for up to `limit` objects (live, or at a scrubbed `at`). Identical concurrent requests
    share one computation (response header `X-Shared-Computation: joined` on followers).
    Data scope (Step 16) comes from the authenticated user only; every cache key includes it."""
    scope = scope_from_request(request)
    q_clean = q.strip() if q else None
    try:
        scrub_at = resolve_scrub_time(at, datetime.now(timezone.utc))
    except ScrubTimeError as exc:
        raise HTTPException(422, str(exc))
    key = (scope, filter, object_type, limit, q_clean, scrub_at.isoformat() if scrub_at else "live")

    leader = _INFLIGHT.get(key)
    if leader is not None:
        body, headers = await asyncio.shield(leader)
        asyncio.create_task(log_action(actor, "view", "bulk_positions", None,
                                       {"filter": object_type, "q": q, "cached": True, "shared": True}))
        return Response(content=body, media_type="application/json",
                        headers={**headers, **response_headers(scope), "X-Shared-Computation": "joined"})

    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    fut.add_done_callback(_consume_exception)
    _INFLIGHT[key] = fut
    try:
        resp = await _bulk_positions_impl(object_type=object_type, filter=filter, limit=limit, q=q, at=at, actor=actor,
                                          scope=scope)
        fut.set_result((resp.body, {k: v for k, v in resp.headers.items() if k.lower().startswith("x-")}))
        resp.headers.update(response_headers(scope))
        return resp
    except BaseException as exc:
        if not fut.done():
            fut.set_exception(exc if isinstance(exc, Exception) else RuntimeError("positions computation cancelled"))
        raise
    finally:
        _INFLIGHT.pop(key, None)


_COMPACT_TYPES = {"payload": "p", "rocket_body": "r", "debris": "d"}
_COMPACT_CACHE: dict[tuple, tuple[bytes, bytes]] = {}       # (filter, limit) -> (source body, compact body)


def compact_positions(body: bytes) -> bytes:
    """Bulk positions JSON -> compact JSON for display-only clients (landing hero): ECI/TEME km rounded
    to 1 km as a flat [x, y, z, ...] list plus one type letter per object (p/r/d/u)."""
    rows = json.loads(body)
    xyz: list[int] = []
    for r in rows:
        xyz += [round(r["eci_x_km"]), round(r["eci_y_km"]), round(r["eci_z_km"])]
    out = {
        "computed_at": rows[0]["computed_at"] if rows else None,
        "count": len(rows),
        "units": "km, ECI (TEME), rounded to 1 km; display only",
        "xyz": xyz,
        "types": "".join(_COMPACT_TYPES.get(r.get("object_type"), "u") for r in rows),
    }
    return json.dumps(out, separators=(",", ":")).encode("utf-8")


@router.get("/positions/compact")
async def get_compact_positions(
    filter: str = Query("active", pattern="^(active|in_orbit)$"),
    limit: int = Query(20000, ge=1, le=20000),
):
    """Display-only positions for the landing hero (Step 12): same cached computation as
    /positions/bulk (warmed, shared), returned as rounded coordinates + type letters (~6x smaller)."""
    # Public landing page: always the shared scope (never an Authorization header).
    resp = await get_bulk_positions(object_type=None, filter=filter, limit=limit, q=None, at=None, actor="anonymous",
                                    request=None)
    key = (filter, limit)
    hit = _COMPACT_CACHE.get(key)
    if hit is None or hit[0] is not resp.body:            # recompute only when the source body changed
        hit = (resp.body, compact_positions(resp.body))
        _COMPACT_CACHE[key] = hit
    return Response(content=hit[1], media_type="application/json")


# (filter, limit) pairs requested first: the Global tab's two views, and the landing-page hero
# (active 20 000 on wide screens = the Global key; active 5 000 on narrow screens).
WARM_KEYS = (("active", 20000), ("in_orbit", 20000), ("active", 5000))
WARM_FILTERS = tuple(dict.fromkeys(f for f, _ in WARM_KEYS))


async def warm_positions_cache() -> None:
    """Fill the live positions cache at API startup (read-only; never touches alerts)."""
    import time as _time
    for f, limit in WARM_KEYS:
        t0 = _time.perf_counter()
        try:
            await get_bulk_positions(object_type=None, filter=f, limit=limit, q=None, at=None,
                                     actor="system:cache-warm", request=None)      # shared scope only
            print(f"[POSITIONS_CACHE] warmed '{f}' (limit {limit}) in {int((_time.perf_counter() - t0) * 1000)} ms")
        except Exception as exc:          # warming must never break startup
            print(f"[POSITIONS_CACHE] warm-up for '{f}' failed: {type(exc).__name__}: {exc}")


async def _bulk_positions_impl(
    object_type: str | None = Query(None, pattern="^(payload|rocket_body|debris|unknown)$"),
    filter: str = Query("active", pattern="^(active|in_orbit|all)$"),
    limit: int = Query(2000, le=20000, description="Cap on how many objects to propagate at once"),
    q: str | None = Query(None, description="Optional search query"),
    at: datetime | None = Query(
        None,
        description="Propagate to this UTC time instead of now (time scrubber). Must be within ±48 h of now; "
                    "snapped to a 60-s bucket. Positions are propagated from each object's latest element set; "
                    "accuracy falls with distance from that epoch.",
    ),
    actor: str = Query("anonymous"),
    scope: str = SHARED,
):
    """
    Computes positions for up to `limit` objects: live (now) by default, or at a
    scrubbed time (`at`, ±48 h, 60-s buckets). Live results are cached 2 minutes;
    scrubbed results are cached per time bucket.
    """
    import time

    t0 = time.perf_counter()
    pool = get_pool()
    q_clean = q.strip() if q else None

    try:
        scrub_at = resolve_scrub_time(at, datetime.now(timezone.utc))
    except ScrubTimeError as exc:
        raise HTTPException(422, str(exc))

    cache_key = (scope, filter, object_type, limit, q_clean)
    now_ts = time.time()
    if scrub_at is not None:
        scrub_key = (*cache_key, scrub_at.isoformat())
        hit = _SCRUB_CACHE.get(scrub_key, now_ts)
        if hit is not None:
            return Response(content=hit[0], media_type="application/json",
                            headers={"X-Propagated-At": scrub_at.isoformat(), "X-Scrub-Cache": "hit"})
    if scrub_at is None and cache_key in _POSITIONS_CACHE:
        entry = _POSITIONS_CACHE[cache_key]
        age = now_ts - entry["timestamp"]
        if age < _POSITIONS_CACHE_TTL_SEC:
            t_hit = time.perf_counter()
            print(f"[POSITIONS_CACHE HIT TIMING] age={age:.1f}s  count={entry['count']}  lookup_time={(t_hit-t0)*1000:.2f}ms")
            asyncio.create_task(log_action(actor, "view", "bulk_positions", None, {"filter": object_type, "count": entry["count"], "q": q, "cached": True}))
            return Response(content=entry["json_bytes"], media_type="application/json")

    is_iss = False
    q_starts = None
    if q_clean:
        is_iss = q_clean.upper() == "ISS"
        q_starts = f"{q_clean}%"

    async with pool.acquire() as raw_conn:
        conn = scoped(raw_conn, scope)
        if filter == "active":
            active_cond = "AND (e.object_type = 'payload' AND e.ops_status_code IN ('+', 'P', 'B', 'X') AND e.decay_date IS NULL)"
        elif filter == "in_orbit":
            active_cond = "AND (e.decay_date IS NULL)"
        else:
            active_cond = ""
        if q_clean:
            rows = await conn.fetch(
                f"""
                WITH latest_tles AS (
                    SELECT DISTINCT ON (e.id)
                        e.id AS entity_id, e.norad_id, e.name, e.object_type,
                        t.line1, t.line2, t.element_format, t.omm, e.metadata,
                        CASE
                            WHEN LOWER(e.norad_id::text) = LOWER($3) THEN 1
                            WHEN LOWER(CASE WHEN jsonb_typeof(e.metadata->'satcat') = 'object' THEN e.metadata->'satcat'->>'COSPAR_ID' ELSE NULL END) = LOWER($3)
                              OR LOWER(CASE WHEN jsonb_typeof(e.metadata->'satcat_data') = 'object' THEN e.metadata->'satcat_data'->>'COSPAR_ID' ELSE NULL END) = LOWER($3) THEN 1
                            WHEN LOWER(CASE WHEN jsonb_typeof(e.metadata->'satcat') = 'object' THEN e.metadata->'satcat'->>'intl_designator' ELSE NULL END) = LOWER($3)
                              OR LOWER(CASE WHEN jsonb_typeof(e.metadata->'satcat_data') = 'object' THEN e.metadata->'satcat_data'->>'intl_designator' ELSE NULL END) = LOWER($3) THEN 1
                            WHEN $5 = TRUE AND e.norad_id = 25544 THEN 2
                            WHEN LOWER(e.name) = LOWER($3) THEN 3
                            WHEN LOWER(e.name) LIKE LOWER($4) THEN 4
                            WHEN LOWER(e.name) LIKE LOWER($3 || ' %') OR LOWER(e.name) LIKE LOWER('% ' || $3 || ' %') OR LOWER(e.name) LIKE LOWER('% ' || $3) THEN 5
                            WHEN LOWER(e.name) LIKE LOWER('%' || $3 || '%') THEN 6
                            ELSE 10
                        END as rank
                    FROM entities e
                    JOIN __ELEMENTS__ t ON t.entity_id = e.id
                    WHERE ($1::text IS NULL OR e.object_type = $1)
                      {active_cond}
                      AND (
                        LOWER(e.norad_id::text) = LOWER($3)
                        OR LOWER(CASE WHEN jsonb_typeof(e.metadata->'satcat') = 'object' THEN e.metadata->'satcat'->>'COSPAR_ID' ELSE NULL END) = LOWER($3)
                        OR LOWER(CASE WHEN jsonb_typeof(e.metadata->'satcat_data') = 'object' THEN e.metadata->'satcat_data'->>'COSPAR_ID' ELSE NULL END) = LOWER($3)
                        OR LOWER(CASE WHEN jsonb_typeof(e.metadata->'satcat') = 'object' THEN e.metadata->'satcat'->>'intl_designator' ELSE NULL END) = LOWER($3)
                        OR LOWER(CASE WHEN jsonb_typeof(e.metadata->'satcat_data') = 'object' THEN e.metadata->'satcat_data'->>'intl_designator' ELSE NULL END) = LOWER($3)
                        OR LOWER(e.name) LIKE LOWER('%' || $3 || '%')
                      )
                    ORDER BY e.id, t.epoch DESC
                )
                SELECT entity_id, norad_id, name, object_type, line1, line2, element_format, omm, metadata, rank
                FROM latest_tles
                ORDER BY rank ASC, name ASC
                LIMIT $2
                """,
                object_type, limit, q_clean, q_starts, is_iss
            )
        else:
            rows = await conn.fetch(
                f"""
                SELECT DISTINCT ON (e.id)
                    e.id AS entity_id, e.norad_id, e.name, e.object_type,
                    t.line1, t.line2, t.element_format, t.omm, e.metadata
                FROM entities e
                JOIN __ELEMENTS__ t ON t.entity_id = e.id
                WHERE ($1::text IS NULL OR e.object_type = $1)
                  {active_cond}
                ORDER BY e.id, t.epoch DESC
                LIMIT $2
                """,
                object_type, limit
            )

    t1 = time.perf_counter()
    print(f"[BULK_POSITIONS TIMING] DB fetch: {(t1-t0)*1000:.0f}ms  rows={len(rows)}")

    now = scrub_at or datetime.now(timezone.utc)

    tle_records = [dict(r) for r in rows]
    if q_clean:
        for r in tle_records:
            description = None
            if r["norad_id"] == 25544:
                description = "International Space Station"
            elif any(tok in r["name"] for tok in ("ISS", "ZARYA", "NAUKA", "UNITY")):
                description = "ISS Module / Component"
            else:
                ref = r["metadata"]
                if isinstance(ref, str):
                    try:
                        ref = json.loads(ref)
                    except Exception:
                        ref = {}
                if not isinstance(ref, dict):
                    ref = {}
                satcat = ref.get("satcat_data") if "satcat_data" in ref else ref.get("satcat")
                if not isinstance(satcat, dict):
                    satcat = {}
                owner = satcat.get("OWNER") or ""
                launch = satcat.get("LAUNCH_DATE") or ""
                if owner or launch:
                    description = f"{owner} payload ({launch})" if launch else f"{owner} payload"
            r["description"] = description

    loop = asyncio.get_event_loop()
    results = await loop.run_in_executor(None, propagate_positions_vectorized, tle_records, now)

    t2 = time.perf_counter()
    print(f"[POSITIONS_CACHE] MISS for key {cache_key} (computed {len(results)} items in {int((t2-t0)*1000)}ms)")

    def _dt_serializer(o):
        if isinstance(o, datetime):
            return o.isoformat()
        raise TypeError(f"Type {type(o)} not serializable")

    json_bytes = json.dumps(results, default=_dt_serializer).encode("utf-8")
    if scrub_at is not None:
        _SCRUB_CACHE.put(scrub_key, json_bytes, len(results), now_ts)
        await log_action(actor, "view", "bulk_positions", None,
                         {"filter": object_type, "count": len(results), "q": q, "cached": False, "at": scrub_at.isoformat()})
        return Response(content=json_bytes, media_type="application/json",
                        headers={"X-Propagated-At": scrub_at.isoformat(), "X-Scrub-Cache": "miss"})
    _POSITIONS_CACHE[cache_key] = {
        "timestamp": now_ts,
        "json_bytes": json_bytes,
        "count": len(results),
    }

    await log_action(actor, "view", "bulk_positions", None, {"filter": object_type, "count": len(results), "q": q, "cached": False})
    return Response(content=json_bytes, media_type="application/json")



@router.get("/{entity_id}", response_model=EntityOut)
async def get_entity(entity_id: int, actor: str = Query("anonymous")):
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, norad_id, name, object_type, country, launch_date, first_seen, last_seen FROM entities WHERE id = $1",
            entity_id,
        )
    if not row:
        raise HTTPException(404, "Entity not found")
    await log_action(actor, "view", "entity", entity_id, {})
    return dict(row)


@router.get("/{entity_id}/position", response_model=LivePositionOut)
async def get_live_position(entity_id: int, response: Response, actor: str = Query("anonymous"),
                            request: Request = None):
    scope = scope_from_request(request)
    response.headers.update(response_headers(scope))
    pool = get_pool()
    async with pool.acquire() as raw_conn:
        conn = scoped(raw_conn, scope)
        entity = await conn.fetchrow(
            "SELECT id, norad_id, name, object_type FROM entities WHERE id = $1", entity_id
        )
        if not entity:
            raise HTTPException(404, "Entity not found")

        tle = await conn.fetchrow(
            """
            SELECT line1, line2, element_format, omm FROM __ELEMENTS__
            WHERE entity_id = $1
            ORDER BY epoch DESC
            LIMIT 1
            """,
            entity_id,
        )
    if not tle:
        raise HTTPException(404, "No TLE data available for this entity yet")

    result = propagate_record(tle)
    if result is None:
        raise HTTPException(500, "SGP4 propagation failed for this TLE (likely a decayed/invalid orbit)")

    geo = eci_to_geodetic(result["position_km"], result["jd"], result["fr"])

    return {
        "entity_id": entity["id"],
        "norad_id": entity["norad_id"],
        "name": entity["name"],
        "object_type": entity["object_type"],
        "latitude": geo["latitude"],
        "longitude": geo["longitude"],
        "altitude_km": geo["altitude_km"],
        "eci_x_km": result["position_km"][0],
        "eci_y_km": result["position_km"][1],
        "eci_z_km": result["position_km"][2],
        "computed_at": datetime.now(timezone.utc),
    }


@router.get("/{entity_id}/history", response_model=list[TleHistoryPointOut])
async def get_tle_history(
    entity_id: int,
    days: int = Query(30, ge=1, le=365, description="Window in days. If the object has no element set in the window, "
                                                   "the latest 50 element sets are returned instead; clients must label "
                                                   "the chart from the returned epochs, not from this parameter."),
    actor: str = Query("anonymous"),
    request: Request = None,
    response: Response = None,
):
    scope = scope_from_request(request)
    if response is not None:
        response.headers.update(response_headers(scope))
    pool = get_pool()
    async with pool.acquire() as raw_conn:
        conn = scoped(raw_conn, scope)
        rows = await conn.fetch(
            """
            SELECT epoch, inclination_deg, eccentricity, apogee_km, perigee_km, mean_motion_rev_per_day, element_format
            FROM __ELEMENTS__
            WHERE entity_id = $1
              AND epoch > now() - ($2 * interval '1 day')
            ORDER BY epoch ASC
            """,
            entity_id, days,
        )
        if not rows:
            rows = await conn.fetch(
                """
                SELECT epoch, inclination_deg, eccentricity, apogee_km, perigee_km, mean_motion_rev_per_day, element_format
                FROM __ELEMENTS__
                WHERE entity_id = $1
                ORDER BY epoch DESC
                LIMIT 50
                """,
                entity_id
            )
            rows = list(reversed(rows))
            
    if not rows:
        raise HTTPException(404, "No TLE history in database")
    await log_action(actor, "view", "entity_history", entity_id, {"days": days})
    return [dict(r) for r in rows]


def parse_cospar_id(line1: str) -> str:
    raw = line1[9:17].strip()
    if not raw:
        return "N/A"
    year_parts = raw[:2]
    try:
        year_num = int(year_parts)
        prefix = "20" if year_num < 57 else "19"
        return f"{prefix}{year_num}-{raw[2:]}"
    except ValueError:
        return raw


async def get_or_fetch_satcat_metadata(norad_id: int, conn) -> dict:
    entity = await conn.fetchrow(
        "SELECT name, country, launch_date, metadata FROM entities WHERE norad_id = $1",
        norad_id
    )
    if not entity:
        return {}

    metadata = entity["metadata"]
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except:
            metadata = {}

    if metadata.get("satcat_fetched"):
        return metadata.get("satcat_data", {})

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    url = f"https://celestrak.org/satcat/records.php?CATNR={norad_id}"
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code == 200:
                records = resp.json()
                if records and len(records) > 0:
                    satcat_data = records[0]
                    launch_date_str = satcat_data.get("LAUNCH_DATE")
                    launch_date = None
                    if launch_date_str:
                        try:
                            launch_date = datetime.strptime(launch_date_str, "%Y-%m-%d").date()
                        except:
                            pass

                    owner = satcat_data.get("OWNER")

                    # Update metadata
                    metadata["satcat_fetched"] = True
                    metadata["satcat_data"] = satcat_data

                    # update object_type in DB if celestrak has it
                    satcat_type = satcat_data.get("OBJECT_TYPE")
                    mapped_type = "payload"
                    if satcat_type == "DEB":
                        mapped_type = "debris"
                    elif satcat_type == "R/B":
                        mapped_type = "rocket_body"
                    elif satcat_type == "UNK":
                        mapped_type = "unknown"

                    # Fix classification bug: if name indicates debris or rocket_body, keep that classification
                    # to prevent SATCAT from incorrectly downgrading it to payload.
                    if name_val := entity.get("name"):
                        upper = name_val.upper()
                        if "DEB" in upper or "DEBRIS" in upper:
                            mapped_type = "debris"
                        elif "R/B" in upper or "ROCKET BODY" in upper:
                            mapped_type = "rocket_body"

                    await conn.execute(
                        """
                        UPDATE entities
                        SET country = $1, launch_date = $2, object_type = $3, metadata = $4
                        WHERE norad_id = $5
                        """,
                        owner, launch_date, mapped_type, json.dumps(metadata), norad_id
                    )
                    return satcat_data
    except Exception as e:
        print(f"Error fetching SATCAT for {norad_id}: {e}")

    return metadata.get("satcat_data", {})


@router.get("/{entity_id}/orbit_details")
async def get_orbit_details(entity_id: int, actor: str = "anonymous", request: Request = None,
                            response: Response = None):
    scope = scope_from_request(request)
    if response is not None:
        response.headers.update(response_headers(scope))
    pool = get_pool()
    async with pool.acquire() as raw_conn:
        conn = scoped(raw_conn, scope)
        entity = await conn.fetchrow(
            "SELECT id, norad_id, name, object_type, country, launch_date FROM entities WHERE id = $1",
            entity_id
        )
        if not entity:
            raise HTTPException(404, "Entity not found")

        tle_rec = await conn.fetchrow(
            "SELECT line1, line2, element_format, omm, epoch, apogee_km, perigee_km FROM __ELEMENTS__ WHERE entity_id = $1 ORDER BY epoch DESC LIMIT 1",
            entity_id
        )
        if not tle_rec:
            raise HTTPException(404, "No TLE data available for this entity")

        history = await conn.fetch(
            "SELECT epoch, inclination_deg, eccentricity, apogee_km, perigee_km, mean_motion_rev_per_day, bstar FROM __ELEMENTS__ WHERE entity_id = $1 ORDER BY epoch ASC",
            entity_id
        )

        open_alert_count = await conn.fetchval(
            "SELECT count(*) FROM alerts WHERE entity_id = $1 AND status = 'open'",
            entity_id
        )

    # 1. Parsing and deriving Keplerian parameters
    elements = elements_from_record(tle_rec)

    mean_motion = elements["mean_motion_rev_per_day"]
    inclination = elements["inclination_deg"]
    eccentricity = elements["eccentricity"]
    raan = elements["raan_deg"]
    apogee_km = elements["apogee_km"]
    perigee_km = elements["perigee_km"]
    bstar = elements["bstar"]

    semi_major_axis_km = (apogee_km + perigee_km + 2.0 * EARTH_RADIUS_KM_VAL) / 2.0
    period_min = 1440.0 / mean_motion if mean_motion > 0 else 0

    rev_at_epoch = elements_rev_at_epoch(tle_rec) or 0

    cospar_id = international_designator(tle_rec) or "N/A"

    avg_alt = (apogee_km + perigee_km) / 2.0
    if eccentricity > 0.25 and apogee_km > 10000:
        orbit_class = "HEO"
    elif perigee_km > 35000 and apogee_km < 37000 and inclination < 15:
        orbit_class = "GEO"
    elif avg_alt < 2000:
        orbit_class = "LEO"
    else:
        orbit_class = "MEO"

    is_sso = (96.0 <= inclination <= 102.0) and (200.0 <= avg_alt <= 1800.0)

    # 2. SATCAT Data
    # The entity/TLE query connection above has already been released. SATCAT
    # persistence needs an acquired connection, not the pool object itself.
    async with pool.acquire() as metadata_conn:
        satcat = await get_or_fetch_satcat_metadata(entity["norad_id"], metadata_conn)
    rcs_val = satcat.get("RCS")
    rcs_size = "UNKNOWN"
    if rcs_val is not None:
        try:
            rcs_float = float(rcs_val)
            if rcs_float < 0.1:
                rcs_size = "SMALL"
            elif rcs_float <= 1.0:
                rcs_size = "MEDIUM"
            else:
                rcs_size = "LARGE"
        except:
            pass

    # 3. Dynamic SGP4 propagation
    now_dt = datetime.now(timezone.utc)
    prop = propagate_record(tle_rec, now_dt)
    dynamic = {}
    eci_pos = [0.0, 0.0, 0.0]
    vel_vec = [0.0, 0.0, 0.0]

    if prop:
        geo = eci_to_geodetic(prop["position_km"], prop["jd"], prop["fr"])
        eci_pos = prop["position_km"]
        vel_vec = prop["velocity_km_s"]
        vel_mag = math.sqrt(sum(v**2 for v in vel_vec))

        x, y, z = eci_pos
        gmst = _gmst_from_jd(prop["jd"], prop["fr"])
        ecef_x = x * math.cos(gmst) + y * math.sin(gmst)
        ecef_y = -x * math.sin(gmst) + y * math.cos(gmst)
        ecef_z = z
        ecef_pos = [ecef_x, ecef_y, ecef_z]

        dynamic = {
            "latitude": geo["latitude"],
            "longitude": geo["longitude"],
            "altitude_km": geo["altitude_km"],
            "velocity_km_s": vel_mag,
            "velocity_vector": vel_vec,
            "eci_position": eci_pos,
            "ecef_position": ecef_pos
        }

    # past/future 1-orbit ground track
    ground_track = []
    if period_min > 0:
        track_step = period_min / 60.0
        for i in range(-30, 31):
            t_offset = now_dt + timedelta(minutes=i * track_step)
            p = propagate_record(tle_rec, t_offset)
            if p:
                g = eci_to_geodetic(p["position_km"], p["jd"], p["fr"])
                ground_track.append({
                    "lat": g["latitude"],
                    "lon": g["longitude"],
                    "time_offset_min": i * track_step
                })

    # orbit ellipse vertices (ECI frame coordinates)
    orbit_ellipse = []
    if period_min > 0:
        ellipse_step = period_min / 120.0
        for i in range(120):
            t_offset = now_dt + timedelta(minutes=i * ellipse_step)
            p = propagate_record(tle_rec, t_offset)
            if p:
                orbit_ellipse.append({
                    "x": p["position_km"][0],
                    "y": p["position_km"][1],
                    "z": p["position_km"][2]
                })

    # 4. History Trends
    mm_drift = 0.0
    inc_drift = 0.0
    ecc_drift = 0.0
    decay_rate_km_day = 0.0
    tle_age_hours = 0.0

    tle_epoch = tle_rec["epoch"]
    if isinstance(tle_epoch, str):
        try:
            tle_epoch = datetime.fromisoformat(tle_epoch)
        except:
            pass
    elif isinstance(tle_epoch, (int, float)):
        # Julian to datetime
        unix_seconds = (tle_epoch - 2440587.5) * 86400.0
        tle_epoch = datetime.fromtimestamp(unix_seconds, tz=timezone.utc)

    if tle_epoch:
        tle_age_hours = (now_dt - tle_epoch).total_seconds() / 3600.0

    if len(history) >= 2:
        old = history[0]
        latest = history[-1]
        old_epoch = old["epoch"]
        latest_epoch = latest["epoch"]
        if isinstance(old_epoch, (int, float)):
            old_epoch = datetime.fromtimestamp((old_epoch - 2440587.5) * 86400.0, tz=timezone.utc)
        if isinstance(latest_epoch, (int, float)):
            latest_epoch = datetime.fromtimestamp((latest_epoch - 2440587.5) * 86400.0, tz=timezone.utc)

        dt_days = (latest_epoch - old_epoch).total_seconds() / 86400.0
        if dt_days > 0.05:
            mm_drift = (latest["mean_motion_rev_per_day"] - old["mean_motion_rev_per_day"]) / dt_days
            inc_drift = (latest["inclination_deg"] - old["inclination_deg"]) / dt_days
            ecc_drift = (latest["eccentricity"] - old["eccentricity"]) / dt_days
            decay_rate_km_day = ((latest["apogee_km"] + latest["perigee_km"]) - (old["apogee_km"] + old["perigee_km"])) / (2.0 * dt_days)

    trends = {
        "mean_motion_drift_rev_day2": mm_drift,
        "inclination_drift_deg_day": inc_drift,
        "eccentricity_drift_day": ecc_drift,
        "decay_rate_km_day": decay_rate_km_day
    }

    # 5. Nearby objects (under 1500km threshold)
    nearby_entities = []
    async with pool.acquire() as raw_conn:
        conn = scoped(raw_conn, scope)
        all_tles = await conn.fetch(
            """
            SELECT DISTINCT ON (e.id)
                e.id AS entity_id, e.name, e.object_type, e.norad_id,
                t.line1, t.line2, t.element_format, t.omm
            FROM entities e
            JOIN __ELEMENTS__ t ON t.entity_id = e.id
            WHERE e.id != $1
              AND t.apogee_km >= $2
              AND t.perigee_km <= $3
            ORDER BY e.id, t.epoch DESC
            """,
            entity_id, perigee_km - 1500.0, apogee_km + 1500.0
        )

    for r in all_tles:
        p = propagate_record(r, now_dt)
        if not p:
            continue
        p_other = p["position_km"]
        dx = p_other[0] - eci_pos[0]
        dy = p_other[1] - eci_pos[1]
        dz = p_other[2] - eci_pos[2]
        dist_km = math.sqrt(dx*dx + dy*dy + dz*dz)
        if dist_km <= 1500.0:
            v_other = p["velocity_km_s"]
            dvx = v_other[0] - vel_vec[0]
            dvy = v_other[1] - vel_vec[1]
            dvz = v_other[2] - vel_vec[2]
            rel_vel_km_s = math.sqrt(dvx*dvx + dvy*dvy + dvz*dvz)
            nearby_entities.append({
                "entity_id": r["entity_id"],
                "norad_id": r["norad_id"],
                "name": r["name"],
                "object_type": r["object_type"],
                "distance_km": dist_km,
                "relative_velocity_km_s": rel_vel_km_s,
                "is_docked": dist_km < 1.0,
            })

    nearby_entities.sort(key=lambda x: x["distance_km"])
    nearby_entities = nearby_entities[:5]

    # 6. Incident record: only a retrieved record that names this object (NORAD id or
    #    catalogue name); semantic similarity alone is not a match. No text is generated here.
    rag_incident = None
    rag_incident_id = None
    rag_incident_source_url = None
    try:
        hit = incident_for_entity(get_client(), entity["name"], entity["norad_id"])
        if hit:
            rag_incident, rag_incident_id = hit["text"], hit["id"]
            rag_incident_source_url = hit.get("source_url")
    except Exception as e:
        print(f"RAG query failed: {e}")

    await log_action(actor, "view", "entity_orbit_details", entity_id, {})

    return {
        "norad_id": entity["norad_id"],
        "name": entity["name"],
        "object_type": entity["object_type"],
        "country": satcat.get("OWNER") or entity["country"] or "UNKNOWN",
        "launch_date": satcat.get("LAUNCH_DATE") or (str(entity["launch_date"]) if entity["launch_date"] else "N/A"),
        "launch_site": satcat.get("LAUNCH_SITE") or "N/A",
        "decay_date": satcat.get("DECAY_DATE") or "N/A",
        "rcs_size_class": rcs_size,
        "cospar_id": cospar_id,
        "tle_epoch": str(tle_rec["epoch"]),
        "tle_age_hours": tle_age_hours,
        "inclination_deg": inclination,
        "raan_deg": raan,
        "eccentricity": eccentricity,
        "arg_perigee_deg": elements["arg_perigee_deg"],
        "mean_anomaly_deg": elements["mean_anomaly_deg"],
        "mean_motion_rev_day": mean_motion,
        "bstar": bstar,
        "rev_at_epoch": rev_at_epoch,
        "semi_major_axis_km": semi_major_axis_km,
        "apogee_km": apogee_km,
        "perigee_km": perigee_km,
        "period_min": period_min,
        "orbit_class": orbit_class,
        "is_sso": is_sso,
        "dynamic_state": dynamic,
        "ground_track": ground_track,
        "orbit_ellipse": orbit_ellipse,
        "trends": trends,
        "nearby_entities": nearby_entities,
        "open_alert_count": open_alert_count,
        "rag_incident": rag_incident,
        "rag_incident_id": rag_incident_id,
        "rag_incident_source_url": rag_incident_source_url,
        "provenance_data_source": "CelesTrak (TLE/SATCAT)"
    }


@router.get("/norad/{norad_id}/orbit_details")
async def get_orbit_details_by_norad(norad_id: int, response: Response, actor: str = Query("anonymous"),
                                     request: Request = None):
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT id FROM entities WHERE norad_id = $1", norad_id)
        if not row:
            raise HTTPException(404, f"NORAD ID {norad_id} not found in catalog")
        entity_id = row["id"]
    return await get_orbit_details(entity_id, actor=actor, request=request, response=response)
