"""Limits for Provided Trajectory V1 / OEM screens (2026-12-06, owner decision).

* At most MAX_SCREEN_POINTS states per screened trajectory: checked when a file is validated (OEM and V1 JSON)
  and again when a screen starts (422), so a stored trajectory with more points is refused clearly, not slowly.
  Stored trajectories are never changed.
* One running V1/OEM screen per user at a time (409 for a second one); the global worker cap
  (backend.plan.workers.V1_CONCURRENCY) still applies on top.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

MAX_SCREEN_POINTS = 120
BUSY_MESSAGE = "You already have a screen running. Wait for it to finish, then try again."


def point_limit_error(n_points: int) -> str | None:
    if n_points <= MAX_SCREEN_POINTS:
        return None
    return (f"The trajectory has {n_points} points; a screen accepts at most {MAX_SCREEN_POINTS}. "
            f"Resample it (for example one state every 10–15 s) or split it into parts of at most "
            f"{MAX_SCREEN_POINTS} points.")


class ScreenBusy(RuntimeError):
    """The user already has a V1/OEM screen running."""


_lock = threading.Lock()
_running: set[str] = set()


@contextmanager
def user_screen_slot(user: str | None):
    """Hold the user's single screen slot for the duration of one screen. A request without a user identity
    shares one slot ('anonymous'); the /plan routes require a signed-in analyst, so that is not expected."""
    key = user or "anonymous"
    with _lock:
        if key in _running:
            raise ScreenBusy(BUSY_MESSAGE)
        _running.add(key)
    try:
        yield
    finally:
        with _lock:
            _running.discard(key)


def running_users() -> int:
    with _lock:
        return len(_running)
