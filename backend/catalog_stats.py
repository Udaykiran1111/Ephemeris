"""Single source of truth for catalogue counts.

Every count shown anywhere (dashboard, explore page, situation report PDF,
/entities/stats/summary, /catalog/counts) comes from ``get_catalog_counts``.
Each number has one written definition (``DEFINITIONS``) and an ``as_of``
timestamp. Element-set freshness uses the same 3-day threshold as the alert
severity model, and only usable (non-quarantined) element sets count.

Tiers (nested: active ⊂ in_orbit ⊂ all):
  all        every catalogued entity
  in_orbit   entities with no SATCAT decay date
  active     in-orbit payloads whose SATCAT operational status is + P B X
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from backend.alerting.severity import STALE_ELEMENT_AGE_DAYS
from backend.data_scope import SHARED, scoped

CATALOG_COUNTS_VERSION = "catalog-counts-v1"
ACTIVE_OPS_STATUS = ("+", "P", "B", "X")
TIERS = ("all", "in_orbit", "active")
OBJECT_TYPES = ("payload", "rocket_body", "debris", "unknown")
CACHE_TTL_SEC = 60.0

DEFINITIONS = {
    "all": "Every object in the Ephemeris catalogue (SATCAT and element-set sources), including decayed objects.",
    "in_orbit": "Catalogued objects with no SATCAT decay date.",
    "active": "In-orbit payloads whose SATCAT operational status is + (operational), P, B or X (partially operational, backup, extended mission).",
    "with_current_elements": f"Objects whose newest usable element set is at most {STALE_ELEMENT_AGE_DAYS:g} days old (same threshold as the alert severity model).",
    "with_stale_elements": f"Objects whose newest usable element set is more than {STALE_ELEMENT_AGE_DAYS:g} days old.",
    "without_elements": "Objects with no usable element set at all (cannot be positioned).",
    "plotted": "Not a catalogue count: the number of objects the globe successfully propagated for the current view and request limit.",
}

COUNTS_SQL = """
WITH latest AS (
    SELECT entity_id, max(epoch) AS epoch FROM __ELEMENTS__ GROUP BY entity_id
), e AS (
    SELECT e.object_type,
           (e.decay_date IS NULL) AS in_orbit,
           (e.object_type = 'payload' AND e.decay_date IS NULL AND e.ops_status_code = ANY($1::text[])) AS active,
           CASE WHEN l.epoch IS NULL THEN 'none'
                WHEN now() - l.epoch <= make_interval(secs => $2 * 86400) THEN 'current'
                ELSE 'stale' END AS freshness
    FROM entities e LEFT JOIN latest l ON l.entity_id = e.id
)
SELECT object_type, in_orbit, active, freshness, count(*) AS n, now() AS as_of
FROM e GROUP BY object_type, in_orbit, active, freshness
"""


def _empty_tier() -> dict:
    return {"total": 0, "by_type": {t: 0 for t in OBJECT_TYPES},
            "with_current_elements": 0, "with_stale_elements": 0, "without_elements": 0}


def aggregate(rows: list[dict]) -> dict[str, dict]:
    """Fold grouped rows into the three nested tiers (pure; unit-tested)."""
    tiers = {t: _empty_tier() for t in TIERS}
    for r in rows:
        member = {"all": True, "in_orbit": bool(r["in_orbit"]), "active": bool(r["active"])}
        otype = r["object_type"] if r["object_type"] in OBJECT_TYPES else "unknown"
        key = {"current": "with_current_elements", "stale": "with_stale_elements"}.get(r["freshness"], "without_elements")
        for tier, inside in member.items():
            if not inside:
                continue
            t = tiers[tier]
            t["total"] += int(r["n"])
            t["by_type"][otype] += int(r["n"])
            t[key] += int(r["n"])
    return tiers


_cache: dict[str, Any] = {}


def clear_cache() -> None:
    _cache.clear()


async def get_catalog_counts(conn: Any, *, use_cache: bool = True) -> dict:
    """{'version', 'as_of', 'current_element_max_age_days', 'tiers': {all, in_orbit, active}, 'definitions'}."""
    now = time.monotonic()
    if use_cache and _cache.get("value") is not None and now - _cache["at"] < CACHE_TTL_SEC:
        return _cache["value"]
    rows = [dict(r) for r in await scoped(conn, SHARED).fetch(COUNTS_SQL, list(ACTIVE_OPS_STATUS), float(STALE_ELEMENT_AGE_DAYS))]
    as_of: datetime | None = rows[0]["as_of"] if rows else None
    value = {
        "version": CATALOG_COUNTS_VERSION,
        "as_of": as_of,
        "current_element_max_age_days": STALE_ELEMENT_AGE_DAYS,
        "tiers": aggregate(rows),
        "definitions": DEFINITIONS,
    }
    _cache.update(value=value, at=now)
    return value
