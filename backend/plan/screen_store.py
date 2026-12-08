"""
Persistence for provided trajectories and screen results (Step 7, migration 007).

* Trajectories are stored once per distinct raw file, keyed by SHA-256 of the bytes
  (plan_trajectories; the database rejects UPDATE/DELETE/TRUNCATE).
* Each screen is a new row in plan_screen_results with the catalogue snapshot it used.
Nothing is kept in process memory: results are retrievable after an API restart.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from backend.plan.models import ProvidedTrajectory
from backend.plan.oem import MAX_FILE_BYTES, parse_oem, sha256_hex
from backend.plan.trajectory_v2 import WRONG_ENDPOINT_FOR_V2, is_v2_document
from backend.plan.wording import CONJUNCTION_ASSESSMENT_WARNING

# v2 screens saved before 2026-11-26 keep their stored string; the result itself also carries radius_model.
SCREENING_MODEL = ("provided-screen-v3 (radius-v3: max(75 km, 2 x q99 + 8 km) by class, regime and age; "
                   "manoeuvring/drag-affected and > 300 km unresolved; 14-day rule; unresolved objects block CLEAR)")
FORMATS = {"oem": "OEM", "json": "PROVIDED_JSON"}


def _pyd_errors(exc: ValidationError) -> list[str]:
    out = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e.get("loc", ()))
        msg = str(e.get("msg", "")).replace("Value error, ", "")
        out.append(f"{loc}: {msg}" if loc else msg)
    return out


def validate_raw(raw: bytes, fmt: str, window_start=None, window_end=None) -> dict:
    """{'ok', 'errors', 'notes', 'sha256', 'summary', 'metadata', 'trajectory'} for OEM or V1 JSON bytes.
    OEM: the screening window (default the first 2 hours) decides the slice in 'trajectory' (backend.plan.oem)."""
    if fmt == "oem":
        return parse_oem(raw, window_start, window_end).as_dict()
    out = {"ok": False, "errors": [], "notes": [], "sha256": sha256_hex(raw), "summary": None,
           "metadata": {}, "trajectory": None}
    if len(raw) > MAX_FILE_BYTES:
        out["errors"].append(f"Document is {len(raw):,} bytes; the limit is {MAX_FILE_BYTES:,} bytes.")
        return out
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        out["errors"].append(f"Not valid JSON: {exc}")
        return out
    if is_v2_document(doc):
        out["errors"].append(WRONG_ENDPOINT_FOR_V2)
        return out
    try:
        traj = ProvidedTrajectory.model_validate(doc)
    except ValidationError as exc:
        out["errors"] = _pyd_errors(exc)
        return out
    from backend.plan.screen_limits import point_limit_error
    too_many = point_limit_error(len(traj.points))
    if too_many:
        out["errors"] = [too_many]
        return out
    ts = [p.t_sec for p in traj.points]
    out.update(ok=True, trajectory=traj.model_dump(mode="json"), summary={
        "states": len(ts), "duration_s": ts[-1], "max_gap_s": max(b - a for a, b in zip(ts, ts[1:])),
        "reference_epoch_utc": traj.reference_epoch_utc.isoformat().replace("+00:00", "Z"),
        "synthetic": traj.synthetic,
    })
    return out


async def store_trajectory(conn: Any, raw: bytes, fmt: str, validated: dict, created_by: str | None) -> dict:
    """Insert once per SHA-256; an identical re-upload returns the existing row (created=False)."""
    traj = validated["trajectory"]
    sha = validated["sha256"]
    inserted = await conn.fetchval(
        """
        INSERT INTO plan_trajectories (sha256, source_format, raw_content, size_bytes, reference_frame,
                                       reference_epoch_utc, state_count, normalized, source_metadata, created_by)
        VALUES ($1, $2, $3, $4, $5, $6::timestamptz, $7, $8::jsonb, $9::jsonb, $10)
        ON CONFLICT (sha256) DO NOTHING
        RETURNING sha256
        """,
        sha, FORMATS[fmt], raw, len(raw), traj["reference_frame"],
        ProvidedTrajectory.model_validate(traj).reference_epoch_utc, len(traj["points"]),
        json.dumps(traj), json.dumps(validated.get("metadata") or {}), created_by,
    )
    return {"sha256": sha, "created": inserted is not None}


async def load_raw(conn: Any, sha: str) -> bytes | None:
    """The stored file exactly as uploaded (an OEM is re-sliced for each screen window)."""
    return await conn.fetchval("SELECT raw_content FROM plan_trajectories WHERE sha256 = $1", sha)


async def load_trajectory(conn: Any, sha: str) -> dict | None:
    row = await conn.fetchrow(
        """SELECT sha256, source_format, size_bytes, reference_epoch_utc, state_count, normalized,
                  source_metadata, created_at, created_by
           FROM plan_trajectories WHERE sha256 = $1""", sha)
    if row is None:
        return None
    d = dict(row)
    for k in ("normalized", "source_metadata"):
        if isinstance(d[k], str):
            d[k] = json.loads(d[k])
    return d


async def catalogue_snapshot(conn: Any, ingestion: dict) -> dict:
    """Ingestion runs the screen's catalogue came from (latest successful normalize per feed)."""
    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (feed_group) feed_group, id, run_id, element_format, finished_at, newest_epoch,
               records_valid
        FROM ingestion_runs
        WHERE stage = 'normalize' AND status = 'success' AND feed_group IS NOT NULL
        ORDER BY feed_group, finished_at DESC
        """
    )
    return {
        "ingestion_state": ingestion.get("state"),
        "ingestion_last_success_at": ingestion.get("last_success_at"),
        "feeds": {r["feed_group"]: {
            "ingestion_run_row_id": r["id"], "run_id": str(r["run_id"]),
            "kind": "element_sets" if r["element_format"] else "satcat_decay_dates",
            "finished_at": r["finished_at"], "newest_epoch": r["newest_epoch"], "records_valid": r["records_valid"],
        } for r in rows},
    }


# Step 16: the screen's data scope is always in result JSON (works before and after migration 010); with
# 010 applied it is also written to the data_scope / element_sources columns.
SCOPE_COLUMNS_SQL = ("SELECT count(*) FROM information_schema.columns WHERE table_name = 'plan_screen_results' "
                     "AND column_name IN ('data_scope', 'element_sources')")
SCOPE_OF = "COALESCE(s.result->>'data_scope', 'shared')"
INSERT_BASE = """
        INSERT INTO plan_screen_results (trajectory_sha256, verdict, launch_time_utc, catalogue_snapshot,
                                         unresolved, unresolved_total, result, screening_model, created_by)
        VALUES ($1, $2, $3::timestamptz, $4::jsonb, $5::jsonb, $6, $7::jsonb, $8, $9)
        RETURNING id, created_at
        """
INSERT_SCOPED = """
        INSERT INTO plan_screen_results (trajectory_sha256, verdict, launch_time_utc, catalogue_snapshot,
                                         unresolved, unresolved_total, result, screening_model, created_by,
                                         data_scope, element_sources)
        VALUES ($1, $2, $3::timestamptz, $4::jsonb, $5::jsonb, $6, $7::jsonb, $8, $9, $10, $11::jsonb)
        RETURNING id, created_at
        """


def _dumps(obj: Any) -> str:
    """JSON for storage, serialised exactly as the API serialises its response (pydantic: datetimes as
    '2026-12-06T08:30:39.576589Z'), so a reopened screen is identical to the one first returned."""
    from pydantic_core import to_jsonable_python
    return json.dumps(obj, default=to_jsonable_python)


async def save_screen(conn: Any, sha: str, result: dict, snapshot: dict, created_by: str | None) -> dict:
    scope = result.get("data_scope") or "shared"
    args = [sha, result["outcome"], _parse_ts(result["launch_time_utc"]),
            _dumps(snapshot), _dumps(result.get("unresolved") or []),
            int(result.get("unresolved_total") or 0), _dumps(result), SCREENING_MODEL, created_by]
    if await conn.fetchval(SCOPE_COLUMNS_SQL) == 2:
        row = await conn.fetchrow(INSERT_SCOPED, *args, scope, json.dumps(result.get("element_sources") or {}))
    else:
        if scope != "shared":
            raise RuntimeError("an owner-only screen cannot be stored before migration 010")
        row = await conn.fetchrow(INSERT_BASE, *args)
    return {"screen_id": row["id"], "created_at": row["created_at"], "data_scope": scope}


def _parse_ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _screen_row(row) -> dict:
    d = dict(row)
    for k in ("catalogue_snapshot", "result", "unresolved"):
        if k in d and isinstance(d[k], str):
            d[k] = json.loads(d[k])
    result = d.get("result")
    if isinstance(result, dict):
        # Screens stored before 2026-12-06 have no warning in their JSON; the wording is fixed, so it is added
        # on read. Their synthetic status was never recorded: it stays absent (unknown), never claimed false.
        result.setdefault("warning", CONJUNCTION_ASSESSMENT_WARNING)
    return d


# Saved screens are personal, like sweeps: only the user who created a screen can list, read or export it (404
# for anyone else, never 403). Rows stored before created_by was recorded (NULL) are visible to the owner scope
# only. Owner-scope screens additionally stay invisible outside the owner scope.
VISIBLE_SQL = ("($2::text = 'owner' OR " + SCOPE_OF + " = 'shared') "
               "AND (s.created_by = $3 OR (s.created_by IS NULL AND $2::text = 'owner'))")


def _scope_arg(scope: str) -> str:
    return "owner" if scope == "owner" else "shared"


def visible(row: dict, requester: str | None, scope: str) -> bool:
    scope = _scope_arg(scope)
    owner_of = row.get("created_by")
    if owner_of is None:
        mine = scope == "owner"
    else:
        mine = requester is not None and owner_of == requester
    row_scope = ((row.get("result") or {}).get("data_scope") if isinstance(row.get("result"), dict)
                 else row.get("data_scope")) or "shared"
    return mine and (scope == "owner" or row_scope == "shared")


async def get_screen(conn: Any, screen_id: int, scope: str = "shared", requester: str | None = None) -> dict | None:
    """The requester's own screen, or None (-> 404) when it does not exist or belongs to someone else."""
    row = await conn.fetchrow(
        """SELECT s.id AS screen_id, s.trajectory_sha256, s.verdict, s.launch_time_utc, s.catalogue_snapshot,
                  s.unresolved_total, s.result, s.screening_model, s.created_at, s.created_by,
                  t.source_format, t.size_bytes, t.state_count, t.source_metadata->>'OBJECT_NAME' AS object_name
           FROM plan_screen_results s JOIN plan_trajectories t ON t.sha256 = s.trajectory_sha256
           WHERE s.id = $1 AND """ + VISIBLE_SQL, screen_id, _scope_arg(scope), requester)
    if not row:
        return None
    d = _screen_row(row)
    return d if visible(d, requester, scope) else None          # belt and braces: the SQL already filters


async def list_screens(conn: Any, limit: int = 20, scope: str = "shared", requester: str | None = None) -> list[dict]:
    rows = await conn.fetch(
        """SELECT s.id AS screen_id, s.trajectory_sha256, s.verdict, s.launch_time_utc, s.unresolved_total,
                  s.created_at, s.created_by, t.source_format, t.source_metadata->>'OBJECT_NAME' AS object_name,
                  (s.result->>'synthetic')::boolean AS synthetic,
                  """ + SCOPE_OF + """ AS data_scope
           FROM plan_screen_results s JOIN plan_trajectories t ON t.sha256 = s.trajectory_sha256
           WHERE """ + VISIBLE_SQL + """
           ORDER BY s.created_at DESC, s.id DESC LIMIT $1""", limit, _scope_arg(scope), requester)
    return [dict(r) for r in rows if visible(dict(r), requester, scope)]