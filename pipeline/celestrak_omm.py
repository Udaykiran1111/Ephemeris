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
import re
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


# Per-launch query (owner-approved 2026-11-27): one launch = one request, gp.php?INTDES=<yyyy-nnn>&FORMAT=json.
# Recorded in ingestion_runs as feed_group 'intdes:<yyyy-nnn>'. Shared CelesTrak data (source 'celestrak').
LAUNCH_PREFIX = "intdes:"
_INTDES = re.compile(r"^(19[5-9]\d|20\d\d)-\d{3}$")


def is_launch_feed(feed: str) -> bool:
    return feed.startswith(LAUNCH_PREFIX)


def launch_url(intdes: str) -> str:
    """Strictly yyyy-nnn (no piece letter, no wildcard): the whole launch, nothing else."""
    if not _INTDES.match(intdes or ""):
        raise ValueError(f"Not a launch designator yyyy-nnn: {intdes!r}")
    return f"{GP_URL}?INTDES={intdes}&FORMAT=json"


def feed_url(feed: str) -> str:
    """URL for a ledger feed name: a named group, or 'intdes:<yyyy-nnn>'."""
    if is_launch_feed(feed):
        return launch_url(feed[len(LAUNCH_PREFIX):])
    return group_url(feed)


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
    """One GET. `http_client` is an httpx.AsyncClient (injected so tests never hit the network).
    `group` is a named group or 'intdes:<yyyy-nnn>' (feed_url). TLS verification is httpx's default (on);
    this module never changes it."""
    url = feed_url(group)
    try:
        resp = await http_client.get(url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_SEC)
    except Exception as exc:  # timeouts, DNS, TLS
        return FetchResult(group, url, "http_error", None, message=f"{type(exc).__name__}: {exc}"[:300])
    return classify_response(group, url, resp.status_code, resp.text)
