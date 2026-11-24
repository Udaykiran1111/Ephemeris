"""Stage 1 (fetch): CelesTrak GP data as CCSDS OMM JSON.

Policy (CelesTrak asks clients not to re-download unchanged GP data; it updates
roughly every 2 hours and answers repeat downloads with HTTP 403 "has not
updated since your last successful download"):

* honest, generic User-Agent identifying this software (no browser spoofing,
  no personal contact details);
* never more often than MIN_FETCH_INTERVAL per group (enforced by pipeline.run
  from the ingestion_runs ledger);
* every response maps to an explicit status; nothing is silently skipped.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

GP_URL = "https://celestrak.org/NORAD/elements/gp.php"
USER_AGENT = "Ephemeris/0.3 (orbital-awareness research prototype; python-httpx)"
REQUEST_TIMEOUT_SEC = 60

# Groups previously requested by the legacy client. 'last-30-days' (404) and
# 'geostationary' (79-byte non-data reply) in the Nov 2026 logs are excluded;
# add a group only after confirming its name on celestrak.org.
KNOWN_GROUPS = (
    "stations", "active", "starlink", "science",
    "cosmos-1408-debris", "fengyun-1c-debris", "iridium-33-debris", "cosmos-2251-debris",
    "planet",   # Planet Labs (FLOCK etc.); added 2026-11-24 for the owner-approved targeted fetch
)


def group_url(group: str) -> str:
    if group not in KNOWN_GROUPS:
        raise ValueError(f"Unknown/unsupported CelesTrak group: {group!r}")
    return f"{GP_URL}?GROUP={group}&FORMAT=json"


@dataclass
class FetchResult:
    group: str
    url: str
    status: str                      # success | not_modified | empty | http_error | parse_error | failed
    http_status: int | None = None
    records: list[dict] = field(default_factory=list)
    message: str | None = None


def classify_response(group: str, url: str, http_status: int, body: str) -> FetchResult:
    """Pure mapping from an HTTP response to a FetchResult (unit-tested)."""
    text = body or ""
    if http_status == 403 and "has not updated" in text.lower():
        return FetchResult(group, url, "not_modified", http_status,
                           message="CelesTrak: data not updated since last successful download")
    if http_status != 200:
        return FetchResult(group, url, "http_error", http_status, message=text.strip()[:300] or None)
    stripped = text.strip()
    if not stripped:
        return FetchResult(group, url, "empty", http_status, message="empty body")
    try:
        data: Any = json.loads(stripped)
    except json.JSONDecodeError:
        # CelesTrak answers unknown groups / no data with a plain-text 200.
        return FetchResult(group, url, "parse_error", http_status, message=stripped[:300])
    if not isinstance(data, list):
        return FetchResult(group, url, "parse_error", http_status, message="JSON root is not a list")
    if not data:
        return FetchResult(group, url, "empty", http_status, message="zero records")
    if not all(isinstance(r, dict) for r in data):
        return FetchResult(group, url, "parse_error", http_status, message="non-object records")
    return FetchResult(group, url, "success", http_status, records=data)


async def fetch_group(http_client, group: str) -> FetchResult:
    """One GET. `http_client` is an httpx.AsyncClient (injected so tests never hit the network)."""
    url = group_url(group)
    try:
        resp = await http_client.get(url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_SEC)
    except Exception as exc:  # timeouts, DNS, TLS
        return FetchResult(group, url, "http_error", None, message=f"{type(exc).__name__}: {exc}"[:300])
    return classify_response(group, url, resp.status_code, resp.text)
