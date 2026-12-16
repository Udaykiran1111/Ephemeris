"""
Persistence of Plan V2 sweeps (step B6, migration 011; design: docs/internal/plan_v2_b6_persistence.md).

* One row per finished sweep job; the summary is gzip-compressed JSON (summary_gzip).
* Visible only to the user who started it (owner_user_id); an owner-scope sweep is never returned in
  shared scope. Every read filters on owner_user_id in SQL; `visible()` repeats the rule in Python.
* Retention: the newest RETENTION_PER_USER rows per user; the database trigger deletes older rows on
  insert (owner decision 2026-11-26). Rows are never updated.
* Until migration 011 is applied the table does not exist: saving is skipped with a stated reason and
  lists are empty. Nothing else depends on it.
"""
from __future__ import annotations

import gzip
import hashlib
import json
from datetime import datetime
from typing import Any

from backend.data_scope import OWNER

RETENTION_PER_USER = 20                 # must equal LIMIT in db/migrations/011_plan_sweep_runs.sql (tested)
NOT_APPLIED = "Sweeps are not saved yet: migration 011 has not been applied to this database."


def canonical_sha256(doc: Any) -> str:
    """SHA-256 of JSON with sorted keys, no spaces, UTF-8: the same trajectory always hashes the same."""
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                     default=str).encode("utf-8")).hexdigest()


def pack_summary(summary: dict) -> tuple[bytes, int, str]:
    raw = json.dumps(summary, separators=(",", ":"), default=str).encode("utf-8")
    return gzip.compress(raw, compresslevel=9, mtime=0), len(raw), hashlib.sha256(raw).hexdigest()


def unpack_summary(blob: bytes, expected_sha256: str | None = None) -> dict:
    raw = gzip.decompress(blob)
    if expected_sha256 and hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("stored sweep summary does not match its SHA-256")
    return json.loads(raw)


def visible(row: dict, requester_sub: str | None, requester_scope: str) -> bool:
    return (requester_sub is not None and row.get("owner_user_id") == requester_sub
            and not (row.get("data_scope") == OWNER and requester_scope != OWNER))


async def table_exists(conn: Any) -> bool:
    return bool(await conn.fetchval("SELECT to_regclass('public.plan_sweep_runs') IS NOT NULL"))


INSERT_SQL = """
INSERT INTO plan_sweep_runs (
    owner_user_id, data_scope, element_sources, status, kind, name, trajectory_sha256, synthetic,
    window_start_utc, window_end_utc, liftoff_times, radius_model_name, radius_model, max_element_age_days,
    element_snapshot_utc, catalogue_snapshot, window_outcome, liftoff_seconds, unresolved_total,
    summary_gzip, summary_bytes, summary_sha256, error, engine)
VALUES ($1, $2, $3::jsonb, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16::jsonb, $17, $18::jsonb, $19,
        $20, $21, $22, $23, $24::jsonb)
RETURNING id, created_at
"""

LIST_SQL = """
SELECT id, created_at, data_scope, status, kind, name, trajectory_sha256, synthetic, window_start_utc,
       window_end_utc, liftoff_times, radius_model_name, max_element_age_days, element_snapshot_utc,
       window_outcome, liftoff_seconds, unresolved_total, summary_bytes, octet_length(summary_gzip) AS stored_bytes,
       error, owner_user_id
FROM plan_sweep_runs
WHERE owner_user_id = $1 AND ($2 OR data_scope <> 'owner')
ORDER BY created_at DESC, id DESC
LIMIT $3
"""

GET_SQL = """
SELECT * FROM plan_sweep_runs
WHERE id = $1 AND owner_user_id = $2 AND ($3 OR data_scope <> 'owner')
"""


def _jsonish(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.isoformat().replace("+00:00", "Z")
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _parse_time(v: Any) -> datetime | None:
    if v is None or isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


async def save_sweep(conn: Any, *, job: Any, meta: dict) -> dict:
    """Insert a finished job. Returns {"saved": bool, "id"?, "reason"?}."""
    if not await table_exists(conn):
        return {"saved": False, "reason": NOT_APPLIED}
    if not meta.get("owner_user_id"):
        return {"saved": False, "reason": "The request had no user identity; the sweep is not saved."}
    result = job.result if job.status == "COMPLETED" else None
    blob = size = sha = None
    if result is not None:
        blob, size, sha = pack_summary(result)
    summary_fields = result or {}
    seconds = summary_fields.get("liftoff_seconds")
    outcome = summary_fields.get("window_outcome") or summary_fields.get("outcome")
    engine = summary_fields.get("engine") if isinstance(summary_fields.get("engine"), dict) else summary_fields.get("engine_stats")
    row = await conn.fetchrow(
        INSERT_SQL,
        meta["owner_user_id"], job.scope, json.dumps(summary_fields.get("element_sources") or meta.get("element_sources")),
        job.status, job.kind, meta.get("name"), meta["trajectory_sha256"], bool(meta["synthetic"]),
        meta["window_start_utc"], meta["window_end_utc"], summary_fields.get("liftoff_times") or meta.get("liftoff_times"),
        meta["radius_model_name"], meta.get("radius_model"), float(meta["max_element_age_days"]),
        _parse_time(meta.get("element_snapshot_utc")), json.dumps(meta.get("catalogue_snapshot") or {}, default=str),
        outcome if outcome in ("CLOSE_APPROACH", "CANNOT_SCREEN", "CLEAR") else None,
        json.dumps(seconds) if seconds is not None else None,
        summary_fields.get("unresolved_total"),
        blob, size, sha, job.error, json.dumps(engine, default=str) if engine else None,
    )
    return {"saved": True, "id": int(row["id"]), "created_at": _jsonish(row["created_at"])}


async def list_sweeps(conn: Any, owner_user_id: str | None, scope: str, limit: int = RETENTION_PER_USER) -> list[dict]:
    if owner_user_id is None or not await table_exists(conn):
        return []
    rows = await conn.fetch(LIST_SQL, owner_user_id, scope == OWNER, limit)
    out = []
    for r in rows:
        d = {k: _jsonish(v) for k, v in dict(r).items()}
        d.pop("owner_user_id", None)
        out.append(d)
    return out


async def get_sweep(conn: Any, sweep_id: int, owner_user_id: str | None, scope: str) -> dict | None:
    """The stored sweep with its summary, or None when it does not exist or is not visible to this user."""
    if owner_user_id is None or not await table_exists(conn):
        return None
    r = await conn.fetchrow(GET_SQL, sweep_id, owner_user_id, scope == OWNER)
    if r is None:
        return None
    d = dict(r)
    if not visible(d, owner_user_id, scope):                 # belt and braces: the SQL already filters
        return None
    blob = d.pop("summary_gzip")
    d.pop("owner_user_id", None)
    d = {k: _jsonish(v) for k, v in d.items()}
    d["summary"] = unpack_summary(bytes(blob), d.get("summary_sha256")) if blob is not None else None
    return d
