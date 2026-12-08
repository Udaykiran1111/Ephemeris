"""Limits for Provided Trajectory V1 / OEM screens (2026-12-06, owner decision).

* At most MAX_SCREEN_POINTS states per screened trajectory: checked when a file is validated (OEM and V1 JSON)
  and again when a screen starts (422), so a stored trajectory with more points is refused clearly, not slowly.
  States are never dropped or decimated silently.
  Stored trajectories are never changed.
* One running V1/OEM screen per user at a time (409 for a second one); the global worker cap
  (backend.plan.workers.V1_CONCURRENCY) still applies on top.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

# 2026-12-06 (0b): measured on the owner laptop, frozen 23,556-object catalogue: a screen costs about 3 s fixed
# (catalogue build, cull) plus about 6-7 ms per state: 61 states 4.1 s, 120 4.5 s, 480 6.6 s, 1,000 8.3 s,
# 2,000 14-15 s (peak working set 114 MB), 2,400 17.2 s. Arm VM assumed 1.5x slower: 2,000 states ~ 22 s,
# under the 30 s target with margin for a concurrent screen. Real OEM files (hundreds of states) fit as they are.
MAX_SCREEN_POINTS = 2000
BUSY_MESSAGE = "You already have a screen running. Wait for it to finish, then try again."


def point_limit_error(n_points: int) -> str | None:
    if n_points <= MAX_SCREEN_POINTS:
        return None
    return (f"The trajectory has {n_points} points; a screen accepts at most {MAX_SCREEN_POINTS}. "
            f"Resample it to fewer states (for example one every 10–15 s) or split it into parts of at most "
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


# Global admission (open-access audit, 2026-12-08): a V1 request used to load the catalogue and then WAIT for one of
# the V1_CONCURRENCY worker slots, with no bound on how many waited. Now at most V1_CONCURRENCY screens run and
# V1_WAITING wait; any further request is refused at once (409), before the catalogue is loaded.
V1_WAITING = 1
ENGINE_BUSY_MESSAGE = "The screening engine is busy (screens running and one waiting). Try again in a minute."
_admitted = {"n": 0}


def admission_limit() -> int:
    from backend.plan.workers import V1_CONCURRENCY
    return V1_CONCURRENCY + V1_WAITING


@contextmanager
def v1_admission(user: str | None):
    """The user's single screen slot plus one global admission place, for the whole request."""
    with user_screen_slot(user):
        with _lock:
            if _admitted["n"] >= admission_limit():
                raise ScreenBusy(ENGINE_BUSY_MESSAGE)
            _admitted["n"] += 1
        try:
            yield
        finally:
            with _lock:
                _admitted["n"] -= 1


def running_users() -> int:
    with _lock:
        return len(_running)
