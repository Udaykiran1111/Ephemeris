"""SATCAT decay-date refresh (owner-approved, manual, one request).

Scope is deliberately narrow: this stage updates ONLY entities.decay_date (and
satcat_updated_at) where CelesTrak's SATCAT reports a decay date that differs
from ours. It does not insert entities, rename objects, change object types or
operational status, and never clears a decay date (a would-be clear is counted
and reported, not applied).

One GET to SATCAT_URL with the pipeline's honest User-Agent; no retry, no
cached fallback. Every stage is recorded in ingestion_runs with feed_group
'satcat' and element_format NULL, so it never counts toward element-set
freshness (pipeline.status filters on element_format).
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

import hashlib
from pathlib import Path

from pipeline import runs
from pipeline.celestrak_omm import REQUEST_TIMEOUT_SEC, USER_AGENT

SATCAT_URL = "https://celestrak.org/pub/satcat.csv"
FEED_GROUP = "satcat"
SANITY_FLOOR = 25_000          # the full SATCAT has > 60k rows; fewer means a truncated/odd response
MIN_FETCH_INTERVAL = timedelta(hours=2)
REQUIRED_COLUMNS = ("NORAD_CAT_ID", "DECAY_DATE")
# Step 14: SATCAT columns explaining why an object has no public element set (kept in the raw file and,
# after migration 009, in satcat_staging).
STATUS_COLUMNS = ("DATA_STATUS_CODE", "ORBIT_CENTER", "ORBIT_TYPE")
RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "satcat"


RAW_KEEP = 3          # owner rule (Step 16): keep the newest 3 raw SATCAT files


def prune_raw(raw_dir: Path, keep: int = RAW_KEEP) -> list[str]:
    """Remove all but the newest `keep` satcat_*.csv files (names sort by UTC timestamp). Returns removed names.
    Only files matching the exact pattern written by keep_raw are touched."""
    files = sorted(p for p in raw_dir.glob("satcat_*.csv")
                   if len(p.stem) == len("satcat_20260101T000000Z") and p.stem[7:].replace("T", "").rstrip("Z").isdigit())
    removed = []
    for p in files[:-keep] if keep > 0 else files:
        p.unlink()
        removed.append(p.name)
    return removed


def keep_raw(text: str, when: datetime, raw_dir: Path = RAW_DIR, keep: int = RAW_KEEP) -> dict:
    """Write the fetched CSV unchanged (UTF-8), prune to the newest `keep`, return {path, bytes, sha256, pruned}."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    path = raw_dir / f"satcat_{when:%Y%m%dT%H%M%SZ}.csv"
    path.write_bytes(data)
    pruned = prune_raw(raw_dir, keep)
    return {"path": str(path), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "pruned": pruned}


def parse_status_columns(text: str) -> dict[int, dict[str, str]]:
    """NORAD id -> {DATA_STATUS_CODE, ORBIT_CENTER, ORBIT_TYPE} (stripped; '' when blank). Pure."""
    out: dict[int, dict[str, str]] = {}
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        nid = (row.get("NORAD_CAT_ID") or "").strip()
        if nid.isdigit():
            out[int(nid)] = {c: (row.get(c) or "").strip() for c in STATUS_COLUMNS}
    return out


@dataclass
class SatcatFetch:
    status: str                      # success | empty | http_error | parse_error
    http_status: int | None = None
    message: str | None = None
    text: str = ""


@dataclass
class SatcatParse:
    decay: dict[int, date | None] = field(default_factory=dict)
    rows: int = 0
    rejected: list[dict] = field(default_factory=list)
    duplicates: int = 0


def classify_satcat_response(http_status: int | None, body: str) -> SatcatFetch:
    if http_status != 200:
        return SatcatFetch("http_error", http_status, (body or "").strip()[:300] or None)
    if not (body or "").strip():
        return SatcatFetch("empty", http_status, "empty body")
    header = body.lstrip("﻿").splitlines()[0]
    missing = [c for c in REQUIRED_COLUMNS if c not in header.split(",")]
    if missing:
        return SatcatFetch("parse_error", http_status, f"missing columns {missing}; header: {header[:200]}")
    return SatcatFetch("success", http_status, None, body)


async def fetch_satcat(http_client: Any) -> SatcatFetch:
    """Exactly one GET (no retry). `http_client` is injected so tests never touch the network."""
    try:
        resp = await http_client.get(SATCAT_URL, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_SEC * 2)
    except Exception as exc:
        return SatcatFetch("http_error", None, f"{type(exc).__name__}: {exc}"[:300])
    return classify_satcat_response(resp.status_code, resp.text)


def parse_satcat(text: str) -> SatcatParse:
    out = SatcatParse()
    for i, row in enumerate(csv.DictReader(io.StringIO(text.lstrip("﻿")))):
        out.rows += 1
        raw_id = (row.get("NORAD_CAT_ID") or "").strip()
        raw_decay = (row.get("DECAY_DATE") or "").strip()
        if not raw_id.isdigit():
            out.rejected.append({"row": i + 2, "reason": "NORAD_CAT_ID not an integer", "value": raw_id[:20]})
            continue
        norad = int(raw_id)
        try:
            decay = datetime.strptime(raw_decay, "%Y-%m-%d").date() if raw_decay else None
        except ValueError:
            out.rejected.append({"row": i + 2, "reason": "DECAY_DATE not YYYY-MM-DD", "value": raw_decay[:20]})
            continue
        if norad in out.decay:
            out.duplicates += 1
        out.decay[norad] = decay
    return out


async def apply_decay_dates(conn: Any, decay: dict[int, date | None]) -> dict:
    """Set decay_date where SATCAT has one that differs from ours. Never clears, never inserts."""
    current = await conn.fetch("SELECT norad_id, decay_date FROM entities")
    ours = {r["norad_id"]: r["decay_date"] for r in current}
    newly, changed, would_clear = [], [], []
    for norad, theirs in decay.items():
        if norad not in ours:
            continue
        mine = ours[norad]
        if theirs is None:
            if mine is not None:
                would_clear.append(norad)
        elif mine is None:
            newly.append(norad)
        elif mine != theirs:
            changed.append(norad)
    to_set = newly + changed
    if to_set:
        await conn.execute(
            """
            UPDATE entities e
            SET decay_date = v.decay_date, satcat_updated_at = now()
            FROM unnest($1::int[], $2::date[]) AS v(norad_id, decay_date)
            WHERE e.norad_id = v.norad_id AND e.decay_date IS DISTINCT FROM v.decay_date
            """,
            to_set, [decay[n] for n in to_set],
        )
    return {
        "newly_decayed": len(newly), "decay_date_changed": len(changed),
        "would_clear_not_applied": len(would_clear),
        "not_in_entities": sum(1 for n in decay if n not in ours),
        "newly_decayed_norads": sorted(newly)[:500], "changed_norads": sorted(changed)[:200],
        "would_clear_norads": sorted(would_clear)[:200],
    }


async def run_satcat(conn: Any, http_client: Any, *, now: datetime | None = None,
                     respect_interval: bool = True, raw_dir: Path | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if respect_interval:
        last = await runs.last_fetch_attempt(conn, FEED_GROUP)
        if last is not None and now - last < MIN_FETCH_INTERVAL:
            return {"status": "skipped", "reason": f"last SATCAT fetch attempt {last.isoformat()} is < 2 h ago"}

    run_id = runs.new_run_id()
    sid = await runs.start_stage(conn, run_id=run_id, stage="fetch", feed_group=FEED_GROUP,
                                 request_url=SATCAT_URL, element_format=None)
    fetched = await fetch_satcat(http_client)
    raw = keep_raw(fetched.text, now, raw_dir) if raw_dir is not None and fetched.status == "success" else None
    await runs.finish_stage(conn, sid, status=fetched.status, http_status=fetched.http_status,
                            records_received=None, message=fetched.message,
                            detail={"bytes": len(fetched.text), **({"raw_file": raw} if raw else {})})
    if fetched.status != "success":
        return {"status": fetched.status, "http_status": fetched.http_status, "message": fetched.message}

    sid = await runs.start_stage(conn, run_id=run_id, stage="validate", feed_group=FEED_GROUP, element_format=None)
    parsed = parse_satcat(fetched.text)
    ok = len(parsed.decay) >= SANITY_FLOOR
    await runs.finish_stage(conn, sid, status="success" if ok else "failed", records_received=parsed.rows,
                            records_valid=len(parsed.decay), records_rejected=len(parsed.rejected),
                            message=None if ok else f"only {len(parsed.decay)} valid rows (< {SANITY_FLOOR} sanity floor)",
                            detail={"rejected_sample": parsed.rejected[:20], "duplicates": parsed.duplicates})
    if not ok:
        return {"status": "failed", "valid_rows": len(parsed.decay)}

    sid = await runs.start_stage(conn, run_id=run_id, stage="normalize", feed_group=FEED_GROUP, element_format=None)
    try:
        async with conn.transaction():
            applied = await apply_decay_dates(conn, parsed.decay)
    except Exception as exc:
        await runs.finish_stage(conn, sid, status="failed", records_valid=len(parsed.decay),
                                message=f"{type(exc).__name__}: {exc}"[:300])
        raise
    rows = applied["newly_decayed"] + applied["decay_date_changed"]
    await runs.finish_stage(conn, sid, status="success", records_received=parsed.rows,
                            records_valid=len(parsed.decay), records_rejected=len(parsed.rejected),
                            rows_inserted=rows, message="decay_date only", detail=applied)
    return {"status": "success", "raw_file": raw, "rows": parsed.rows, "valid": len(parsed.decay),
            "rejected": len(parsed.rejected), **{k: v for k, v in applied.items() if not k.endswith("_norads")},
            "newly_decayed_norads": applied["newly_decayed_norads"]}
