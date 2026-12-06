"""Single ingestion-health status: OK | DEGRADED | STALE.

This replaces per-object `catalog_gap` alerts as the way staleness is shown.
The status is derived ONLY from the ingestion_runs ledger:

* STALE   - for ANY required group: no successful normalize stage with >= 1
            valid record has been recorded (including: ledger table absent), or
            its last one finished more than STALE_AFTER_HOURS ago, or its newest
            element epoch is older than MAX_ELEMENT_AGE_DAYS. A success for a
            small group (e.g. 'stations') can never make the whole catalogue fresh.
* DEGRADED- every required group is fresh, but the latest fetch for some group
            failed (http_error / parse_error / failed).
* OK      - otherwise.

Rows already in tle_history never make the catalogue "fresh" on their own;
a real, recorded pipeline success is required.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

STALE_AFTER_HOURS = 24.0
MAX_ELEMENT_AGE_DAYS = 3.0
FAILING_FETCH_STATUSES = ("http_error", "parse_error", "failed")
# Groups whose freshness defines catalogue freshness. 'active' is CelesTrak's
# active-satellite set; debris groups are supplementary.
REQUIRED_GROUPS: tuple[str, ...] = ("active",)


def evaluate_status(success_by_group: Mapping[str, Mapping[str, Any]],
                    latest_fetch_by_group: list[Mapping[str, Any]],
                    now: datetime | None = None,
                    required_groups: tuple[str, ...] = REQUIRED_GROUPS) -> dict:
    """success_by_group: {group: {"finished_at", "newest_epoch"}} for each group's
    most recent successful normalize stage (absent group == never succeeded)."""
    now = now or datetime.now(timezone.utc)
    reasons: list[str] = []
    failing = sorted(r["feed_group"] for r in latest_fetch_by_group
                     if r.get("status") in FAILING_FETCH_STATUSES)
    # Freshness is claimed only from REQUIRED groups, and only as fresh as the least
    # fresh of them: a supplementary feed (e.g. a debris group fetched later) must never
    # make the catalogue look fresher than 'active' is. Supplementary groups are listed
    # separately with their own times.
    required = [success_by_group[g] for g in required_groups if g in success_by_group]
    finishes = [s["finished_at"] for s in required if s.get("finished_at")]
    epochs = [s["newest_epoch"] for s in required if s.get("newest_epoch")]
    all_required_ok = len(finishes) == len(required_groups)
    base = {
        "last_success_at": min(finishes) if finishes and all_required_ok else None,
        "newest_epoch": min(epochs) if epochs and len(epochs) == len(required_groups) else None,
        "supplementary_groups": {g: {"finished_at": s.get("finished_at"), "newest_epoch": s.get("newest_epoch")}
                                 for g, s in sorted(success_by_group.items()) if g not in required_groups},
        # republished copies skipped by each group's latest successful normalize run (iss_duplicate_element_sets.md)
        "duplicates_republished": {g: int(s.get("duplicates_republished") or 0)
                                   for g, s in sorted(success_by_group.items())},
        "required_groups": list(required_groups),
        "failing_groups": failing,
        "checked_at": now,
    }
    if not success_by_group:
        reasons.append("No successful ingestion has been recorded in ingestion_runs.")
    for g in required_groups:
        s = success_by_group.get(g)
        if not s:
            if success_by_group:
                reasons.append(f"No successful ingestion recorded for required group '{g}'.")
            continue
        finished, newest = s.get("finished_at"), s.get("newest_epoch")
        if finished is None or now - finished > timedelta(hours=STALE_AFTER_HOURS):
            reasons.append(f"Last successful '{g}' ingestion is older than {STALE_AFTER_HOURS:.0f} h.")
        if newest is None or now - newest > timedelta(days=MAX_ELEMENT_AGE_DAYS):
            reasons.append(f"Newest '{g}' element set is older than {MAX_ELEMENT_AGE_DAYS:.0f} days.")
    if reasons:
        return {**base, "state": "STALE", "reasons": reasons}
    if failing:
        return {**base, "state": "DEGRADED",
                "reasons": [f"Latest fetch failed for: {', '.join(failing)}."]}
    return {**base, "state": "OK", "reasons": []}


async def get_ingestion_status(conn: Any, now: datetime | None = None) -> dict:
    exists = await conn.fetchval("SELECT to_regclass('public.ingestion_runs') IS NOT NULL")
    if not exists:
        return evaluate_status({}, [], now)
    successes = await conn.fetch(
        """
        SELECT DISTINCT ON (feed_group) feed_group, finished_at, newest_epoch,
               coalesce((detail->>'duplicates_republished')::int, 0) AS duplicates_republished
        FROM ingestion_runs
        WHERE stage = 'normalize' AND status = 'success' AND coalesce(records_valid, 0) > 0
          AND feed_group IS NOT NULL
          AND element_format IS NOT NULL   -- element-set feeds only (SATCAT runs carry NULL)
        ORDER BY feed_group, finished_at DESC NULLS LAST
        """
    )
    latest = await conn.fetch(
        """
        SELECT DISTINCT ON (feed_group) feed_group, status, started_at
        FROM ingestion_runs
        WHERE stage = 'fetch' AND feed_group IS NOT NULL
          AND element_format IS NOT NULL
        ORDER BY feed_group, started_at DESC
        """
    )
    return evaluate_status({r["feed_group"]: dict(r) for r in successes},
                           [dict(r) for r in latest], now)
