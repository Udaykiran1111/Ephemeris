from fastapi import APIRouter, Depends, HTTPException, Query
from backend.db import get_pool
from backend.schemas import CaseOut, CaseCreate, CaseUpdate, AlertOut
from backend.auth import ROLE_RANK, require_role, get_current_user
from backend.audit import log_action
from backend.data_scope import SHARED, scoped

router = APIRouter(prefix="/cases", tags=["cases"])


# AUTH_MODE=open: cases are personal to the anonymous browser that created them (404 for everyone else).
# AUTH_MODE=login: cases stay team-shared, as before.
def _owner(user: dict) -> str | None:
    return user["username"] if user.get("visitor") else None


async def owns_case(conn, case_id: int, user: dict) -> bool:
    return bool(await conn.fetchval(
        "SELECT 1 FROM cases WHERE id = $1 AND ($2::text IS NULL OR created_by = $2)", case_id, _owner(user)))


@router.get("", response_model=list[CaseOut])
async def list_cases(
    status: str | None = Query(None, pattern="^(open|under_review|closed|escalated)$"),
    user: dict = Depends(get_current_user),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, title, status, created_by, created_at, updated_at, notes
            FROM cases
            WHERE ($1::text IS NULL OR status = $1)
              AND ($2::text IS NULL OR created_by = $2)
            ORDER BY updated_at DESC
            """,
            status, _owner(user),
        )
    return [dict(r) for r in rows]


@router.post("", response_model=CaseOut)
async def create_case(
    body: CaseCreate,
    user: dict = Depends(require_role("analyst")),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                INSERT INTO cases (title, created_by, notes)
                VALUES ($1, $2, $3)
                RETURNING id, title, status, created_by, created_at, updated_at, notes
                """,
                body.title, user["username"], body.notes,
            )
            for alert_id in body.alert_ids:
                await conn.execute(
                    "INSERT INTO case_alerts (case_id, alert_id) VALUES ($1, $2)",
                    row["id"], alert_id,
                )
    await log_action(user["username"], "create_case", "case", row["id"], {"alert_ids": body.alert_ids})
    return dict(row)


@router.patch("/{case_id}", response_model=CaseOut)
async def update_case(
    case_id: int,
    body: CaseUpdate,
    user: dict = Depends(require_role("analyst")),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE cases
            SET status = COALESCE($2, status),
                notes = COALESCE($3, notes),
                updated_at = now()
            WHERE id = $1 AND ($4::text IS NULL OR created_by = $4)
            RETURNING id, title, status, created_by, created_at, updated_at, notes
            """,
            case_id, body.status, body.notes, _owner(user),
        )
    if not row:
        raise HTTPException(404, "Case not found")
    await log_action(user["username"], "update_case", "case", case_id, body.model_dump(exclude_none=True))
    return dict(row)


@router.delete("/{case_id}")
async def delete_case(
    case_id: int,
    user: dict = Depends(get_current_user),
):
    # login mode: supervisors and up; open mode: a visitor may delete only their own cases
    if not user.get("visitor") and ROLE_RANK[user["role"]] < ROLE_RANK["supervisor"]:
        raise HTTPException(403, "Requires role 'supervisor' or higher")
    pool = get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute("DELETE FROM cases WHERE id = $1 AND ($2::text IS NULL OR created_by = $2)",
                                    case_id, _owner(user))
    if result == "DELETE 0":
        raise HTTPException(404, "Case not found")
    await log_action(user["username"], "delete_case", "case", case_id, {})
    return {"deleted": case_id}


@router.get("/{case_id}/alerts", response_model=list[AlertOut])
async def get_case_alerts(case_id: int, user: dict = Depends(get_current_user)):
    pool = get_pool()
    async with pool.acquire() as conn:
        if not await owns_case(conn, case_id, user):
            raise HTTPException(404, "Case not found")
        rows = await conn.fetch(
            """
            SELECT a.id, a.entity_id, a.related_entity_id, a.rule, a.trigger_value,
                   a.threshold_value, a.detail, a.created_at, a.status
            FROM alerts a
            JOIN case_alerts ca ON ca.alert_id = a.id
            WHERE ca.case_id = $1
            ORDER BY a.created_at DESC
            """,
            case_id,
        )
    return [dict(r) for r in rows]


@router.get("/{case_id}/tracking")
async def get_case_tracking(case_id: int, user: dict = Depends(get_current_user)):
    """
    Returns live tracking data for all entities linked to a case.
    Includes: latest TLE-derived orbital elements, current propagated position,
    and the last 5 alerts for each entity.
    Designed to power continuous monitoring on the case detail screen.
    """
    import json as _json
    from backend.propagation import propagate_record, eci_to_geodetic
    from backend.elements import has_elements

    pool = get_pool()
    async with pool.acquire() as conn:
        # Verify case exists
        case_exists = await owns_case(conn, case_id, user)
        if not case_exists:
            raise HTTPException(404, f"Case {case_id} not found")

        # Get all distinct entities linked via case_alerts
        entity_rows = await conn.fetch(
            """
            SELECT DISTINCT e.id, e.norad_id, e.name, e.object_type, e.country
            FROM alerts a
            JOIN case_alerts ca ON ca.alert_id = a.id
            JOIN entities e ON e.id = a.entity_id
            WHERE ca.case_id = $1
            """,
            case_id,
        )

        tracking = []
        for ent in entity_rows:
            entity_id = ent["id"]

            # Latest TLE
            tle_row = await scoped(conn, SHARED).fetchrow(
                """
                SELECT line1, line2, element_format, omm, epoch, inclination_deg, eccentricity,
                       perigee_km, apogee_km, mean_motion_rev_per_day
                FROM __ELEMENTS__
                WHERE entity_id = $1
                ORDER BY epoch DESC LIMIT 1
                """,
                entity_id,
            )

            position = None
            if tle_row and has_elements(tle_row):
                try:
                    prop = propagate_record(tle_row)
                    if prop:
                        geo = eci_to_geodetic(prop["position_km"], prop["jd"], prop["fr"])
                        position = {
                            "latitude":    round(geo["latitude"], 5),
                            "longitude":   round(geo["longitude"], 5),
                            "altitude_km": round(geo["altitude_km"], 3),
                        }
                except Exception:
                    position = None

            # Last 5 alerts for this entity
            recent_alerts = await conn.fetch(
                """
                SELECT id, rule, trigger_value, threshold_value, detail, status, created_at
                FROM alerts
                WHERE entity_id = $1
                ORDER BY created_at DESC
                LIMIT 5
                """,
                entity_id,
            )
            alerts_out = []
            for r in recent_alerts:
                d = r["detail"] if isinstance(r["detail"], dict) else {}
                if isinstance(d, str):
                    try:
                        d = _json.loads(d)
                    except Exception:
                        d = {}
                alerts_out.append({
                    "id":              r["id"],
                    "rule":            r["rule"],
                    "trigger_value":   float(r["trigger_value"]) if r["trigger_value"] is not None else None,
                    "threshold_value": float(r["threshold_value"]) if r["threshold_value"] is not None else None,
                    "status":          r["status"],
                    "created_at":      r["created_at"].isoformat(),
                    "detail":          d,
                })

            tracking.append({
                "entity_id":   entity_id,
                "norad_id":    ent["norad_id"],
                "name":        ent["name"],
                "object_type": ent["object_type"],
                "country":     ent["country"],
                "tle": {
                    "epoch":                str(tle_row["epoch"]) if tle_row and tle_row["epoch"] else None,
                    "inclination_deg":      float(tle_row["inclination_deg"]) if tle_row and tle_row["inclination_deg"] else None,
                    "eccentricity":         float(tle_row["eccentricity"]) if tle_row and tle_row["eccentricity"] else None,
                    "perigee_km":           float(tle_row["perigee_km"]) if tle_row and tle_row["perigee_km"] else None,
                    "apogee_km":            float(tle_row["apogee_km"]) if tle_row and tle_row["apogee_km"] else None,
                    "mean_motion_rev_per_day": float(tle_row["mean_motion_rev_per_day"]) if tle_row and tle_row["mean_motion_rev_per_day"] else None,
                } if tle_row else None,
                "live_position": position,
                "recent_alerts": alerts_out,
            })

    return {"case_id": case_id, "tracked_entities": tracking}


