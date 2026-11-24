"""Time scrubber support for /entities/positions/bulk?at= (Step 8c).

Positions are propagated from each object's latest usable element set to a
requested time within ±48 h of now. Requests are snapped to a 60-second bucket:
the bucket is both the propagation time and the cache key, so a client dragging
a slider reuses results instead of triggering a propagation per pixel.

Accuracy falls with distance from each element set's epoch; the UI says so.
"""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta, timezone

MAX_OFFSET = timedelta(hours=48)
BUCKET_SECONDS = 60
SCRUB_CACHE_MAX_ENTRIES = 24          # each entry can be a few MB for 20k objects
SCRUB_CACHE_TTL_SEC = 15 * 60.0       # element sets change only on ingestion


class ScrubTimeError(ValueError):
    pass


def resolve_scrub_time(at: datetime | None, now: datetime) -> datetime | None:
    """None for live. Otherwise the UTC bucket start for `at`, or ScrubTimeError if out of range."""
    if at is None:
        return None
    if at.tzinfo is None or at.utcoffset() is None:
        raise ScrubTimeError("at must include a UTC offset (for example '2026-11-24T12:00:00Z')")
    at = at.astimezone(timezone.utc)
    if abs(at - now) > MAX_OFFSET:
        raise ScrubTimeError(f"at must be within ±48 h of now ({now.isoformat()}); got {at.isoformat()}")
    epoch_s = int(at.timestamp())
    return datetime.fromtimestamp(epoch_s - epoch_s % BUCKET_SECONDS, tz=timezone.utc)


class ScrubCache:
    """Small LRU + TTL cache keyed by (query..., bucket)."""

    def __init__(self, max_entries: int = SCRUB_CACHE_MAX_ENTRIES, ttl_sec: float = SCRUB_CACHE_TTL_SEC):
        self.max_entries, self.ttl_sec = max_entries, ttl_sec
        self._data: OrderedDict[tuple, tuple[float, bytes, int]] = OrderedDict()

    def get(self, key: tuple, now_ts: float) -> tuple[bytes, int] | None:
        hit = self._data.get(key)
        if hit is None:
            return None
        stored_at, body, count = hit
        if now_ts - stored_at > self.ttl_sec:
            del self._data[key]
            return None
        self._data.move_to_end(key)
        return body, count

    def put(self, key: tuple, body: bytes, count: int, now_ts: float) -> None:
        self._data[key] = (now_ts, body, count)
        self._data.move_to_end(key)
        while len(self._data) > self.max_entries:
            self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)
