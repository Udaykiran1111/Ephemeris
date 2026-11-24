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

SCREENING_MODEL = "provided-screen-v2 (14-day rule; unresolved objects block CLEAR; 75 km gate)"
FORMATS = {"oem": "OEM", "json": "PROVIDED_JSON"}


def _pyd_errors(exc: ValidationError) -> list[str]:
    out = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e.get("loc", ()))
        msg = str(e.get("msg", "")).replace("Value error, ", "")
        out.append(f"{loc}: {msg}" if loc else msg)
    return out


def validate_raw(raw: bytes, fmt: str) -> dict:
    """{'ok', 'errors', 'notes', 'sha256', 'summary', 'metadata', 'trajectory'} for OEM or V1 JSON bytes."""
    if fmt == "oem":
        return parse_oem(raw).as_dict()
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
    try:
        traj = ProvidedTrajectory.model_validate(doc)
    except ValidationError as exc:
        out["errors"] = _pyd_errors(exc)
        return out
    ts = [p.t_sec for p in traj.points]
    out.update(ok=True, trajectory=traj.model_dump(mode="json"), summary={
        "states": len(ts), "duration_s": ts[-1], "max_gap_s": max(b - a for a, b in zip(ts, ts[1:])),
        "reference_epoch_utc": traj.reference_epoch_utc.isoformat().replace("+00:00", "Z"),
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


async def save_screen(conn: Any, sha: str, result: dict, snapshot: dict, created_by: str | None) -> dict:
    row = await conn.fetchrow(
        """
        INSERT INTO plan_screen_results (trajectory_sha256, verdict, launch_time_utc, catalogue_snapshot,
                                         unresolved, unresolved_total, result, screening_model, created_by)
        VALUES ($1, $2, $3::timestamptz, $4::jsonb, $5::jsonb, $6, $7::jsonb, $8, $9)
        RETURNING id, created_at
        """,
        sha, result["outcome"], _parse_ts(result["launch_time_utc"]),
        json.dumps(snapshot, default=str), json.dumps(result.get("unresolved") or [], default=str),
        int(result.get("unresolved_total") or 0), json.dumps(result, default=str), SCREENING_MODEL, created_by,
    )
    return {"screen_id": row["id"], "created_at": row["created_at"]}


def _parse_ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _screen_row(row) -> dict:
    d = dict(row)
    for k in ("catalogue_snapshot", "result", "unresolved"):
        if k in d and isinstance(d[k], str):
            d[k] = json.loads(d[k])
    return d


async def get_screen(conn: Any, screen_id: int) -> dict | None:
    row = await conn.fetchrow(
        """SELECT s.id AS screen_id, s.trajectory_sha256, s.verdict, s.launch_time_utc, s.catalogue_snapshot,
                  s.unresolved_total, s.result, s.screening_model, s.created_at, s.created_by,
                  t.source_format, t.size_bytes, t.state_count, t.source_metadata->>'OBJECT_NAME' AS object_name
           FROM plan_screen_results s JOIN plan_trajectories t ON t.sha256 = s.trajectory_sha256
           WHERE s.id = $1""", screen_id)
    return _screen_row(row) if row else None


async def list_screens(conn: Any, limit: int = 20) -> list[dict]:
    rows = await conn.fetch(
        """SELECT s.id AS screen_id, s.trajectory_sha256, s.verdict, s.launch_time_utc, s.unresolved_total,
                  s.created_at, t.source_format, t.source_metadata->>'OBJECT_NAME' AS object_name
           FROM plan_screen_results s JOIN plan_trajectories t ON t.sha256 = s.trajectory_sha256
           ORDER BY s.created_at DESC, s.id DESC LIMIT $1""", limit)
    return [dict(r) for r in rows]
