"""Private-data boundary (Step 16): which element sets a reader may see.

Space-Track User Agreement: no transfer of data "including the analysis of data" to any other entity
without prior express approval. So anything derived from a Space-Track-only element set is for the account
holder alone. Two scopes:

  shared  default: the public, every other signed-in user, alerts, the assistant (external LLM), every
          export and report. Reads `tle_history_shared` (no Space-Track-only rows).
  owner   only the account named by EPHEMERIS_OWNER_USER_ID, resolved from the authenticated user, never
          from a request parameter. Reads `tle_history_owner`.

All backend SQL that reads element sets writes the token ``__ELEMENTS__`` and passes it through
`scoped_sql(sql, scope)`; a lint test fails on any direct `tle_history_usable` / `tle_history` read outside
the allow-list. An unreplaced token makes the SQL fail loudly (fail-safe).

Before migration 010 the two views do not exist. `initialise(conn)` then checks that there is no
Space-Track row at all; if so both scopes read `tle_history_usable` (identical content), and if not the
API refuses to start. Space-Track rows cannot be written before 010 (the writer refuses).
"""
from __future__ import annotations

import os
from typing import Any, Mapping

SHARED = "shared"
OWNER = "owner"
TOKEN = "__ELEMENTS__"
SHARED_VIEW = "tle_history_shared"
OWNER_VIEW = "tle_history_owner"
FALLBACK_VIEW = "tle_history_usable"
ENV_OWNER = "EPHEMERIS_OWNER_USER_ID"
ENV_DEPLOYMENT = "EPHEMERIS_DEPLOYMENT"

# "views" after initialise() found migration 010; "fallback" before 010 with zero Space-Track rows.
# Unverified processes (offline tools/tests) use the fallback: no Space-Track row can exist before 010.
_state = {"mode": "fallback", "verified": False}


class PrivateDataError(RuntimeError):
    """Raised at startup when the boundary cannot be guaranteed."""


def normalise_scope(scope: str | None) -> str:
    return OWNER if scope == OWNER else SHARED          # anything unknown is shared (fail-safe)


def elements_view(scope: str | None) -> str:
    if _state["mode"] != "views":
        return FALLBACK_VIEW
    return OWNER_VIEW if normalise_scope(scope) == OWNER else SHARED_VIEW


def scoped_sql(sql: str, scope: str | None) -> str:
    if TOKEN not in sql:
        raise ValueError("scoped_sql: SQL has no __ELEMENTS__ token")
    return sql.replace(TOKEN, elements_view(scope))


def owner_user_id(environ: Mapping[str, str] | None = None) -> str:
    return ((os.environ if environ is None else environ).get(ENV_OWNER) or "").strip()


def scope_for_user(user: Mapping[str, Any] | None, environ: Mapping[str, str] | None = None) -> str:
    """owner only when the authenticated username equals EPHEMERIS_OWNER_USER_ID (non-empty)."""
    owner = owner_user_id(environ)
    if owner and user and str(user.get("username") or "") == owner:
        return OWNER
    return SHARED


def scope_from_authorization(authorization: str | None, environ: Mapping[str, str] | None = None) -> str:
    """Scope from a Bearer header; missing/invalid/expired tokens are shared (never an error here).
    AUTH_MODE=open: always shared; the owner scope is unreachable."""
    from backend.identity import is_open
    if is_open(environ):
        return SHARED
    if not isinstance(authorization, str) or not authorization.lower().startswith("bearer "):
        return SHARED
    try:
        from backend.auth import decode_token
        payload = decode_token(authorization.split(" ", 1)[1])
    except Exception:
        return SHARED
    return scope_for_user({"username": payload.get("sub")}, environ)


def scope_from_request(request: Any, environ: Mapping[str, str] | None = None) -> str:
    """Scope for a public route: reads the Authorization header from the Request (not declared as a route
    parameter, so the route stays public in OpenAPI). No request (internal call) -> shared."""
    headers = getattr(request, "headers", None)
    return scope_from_authorization(headers.get("authorization") if headers is not None else None, environ)


def response_headers(scope: str) -> dict[str, str]:
    return {"Cache-Control": "private, no-store"} if normalise_scope(scope) == OWNER else {}


async def initialise(conn: Any) -> dict:
    """Resolve the mode once at startup. Raises PrivateDataError if private rows exist without the views."""
    views = await conn.fetchval(
        "SELECT count(*) FROM pg_views WHERE schemaname = 'public' AND viewname = ANY($1::text[])",
        [SHARED_VIEW, OWNER_VIEW])
    private_rows = await conn.fetchval("SELECT count(*) FROM tle_history WHERE source = 'space-track'")
    if views == 2:
        _state.update(mode="views", verified=True)
    elif private_rows:
        raise PrivateDataError(f"{private_rows} Space-Track row(s) exist but migration 010 views are missing")
    else:
        _state.update(mode="fallback", verified=True)
    return {"mode": _state["mode"], "space_track_rows": int(private_rows or 0)}


async def deployment_check(conn: Any, environ: Mapping[str, str] | None = None) -> list[str]:
    """Oracle rule. Returns the reasons a public deployment must refuse to start (empty = OK).
    Only active when EPHEMERIS_DEPLOYMENT=public."""
    env = os.environ if environ is None else environ
    if (env.get(ENV_DEPLOYMENT) or "").strip().lower() != "public":
        return []
    reasons = []
    if (env.get("ENABLE_LEGACY_TRAJECTORY_TIERS") or "").strip().lower() in ("true", "1", "yes"):
        reasons.append("ENABLE_LEGACY_TRAJECTORY_TIERS is on (machine batch / best-hour routes are owner-machine only)")
    if (env.get("SPACETRACK_ENABLED") or "").strip().lower() == "true":
        reasons.append("SPACETRACK_ENABLED is true")
    if (env.get("SPACETRACK_USER") or "").strip() or (env.get("SPACETRACK_PASSWORD") or "").strip():
        reasons.append("Space-Track credentials are set")         # names only, never values
    if (env.get(ENV_OWNER) or "").strip():
        reasons.append(f"{ENV_OWNER} is set (owner scope is not allowed on a public deployment)")
    n = await conn.fetchval("SELECT count(*) FROM tle_history WHERE source = 'space-track'")
    if n:
        reasons.append(f"{n} Space-Track element set(s) in tle_history")
    if await conn.fetchval("SELECT to_regclass('public.ingestion_runs') IS NOT NULL"):
        r = await conn.fetchval("SELECT count(*) FROM ingestion_runs WHERE source <> 'celestrak'")
        if r:
            reasons.append(f"{r} non-CelesTrak ingestion run(s) (Space-Track-derived ledger rows)")
    has_col = await conn.fetchval(
        "SELECT count(*) FROM information_schema.columns WHERE table_name = 'plan_screen_results' "
        "AND column_name = 'data_scope'")
    if has_col:
        m = await conn.fetchval("SELECT count(*) FROM plan_screen_results WHERE data_scope = 'owner'")
        if m:
            reasons.append(f"{m} owner-only Plan screen(s)")
    if await conn.fetchval("SELECT to_regclass('public.plan_sweep_runs') IS NOT NULL"):
        k = await conn.fetchval("SELECT count(*) FROM plan_sweep_runs WHERE data_scope = 'owner'")
        if k:
            reasons.append(f"{k} owner-only Plan sweep(s)")
    return reasons


def _reset_for_tests(mode: str = "fallback") -> None:
    _state.update(mode=mode, verified=False)


class ScopedConnection:
    """Wraps an asyncpg connection: SQL passed to fetch/fetchrow/fetchval/execute has __ELEMENTS__ replaced
    by the scope's view at call time. Everything else passes through."""

    __slots__ = ("_conn", "scope")

    def __init__(self, conn: Any, scope: str | None):
        self._conn = conn
        self.scope = normalise_scope(scope)

    def _sql(self, sql: str) -> str:
        return sql.replace(TOKEN, elements_view(self.scope)) if TOKEN in sql else sql

    async def fetch(self, sql, *args, **kw):
        return await self._conn.fetch(self._sql(sql), *args, **kw)

    async def fetchrow(self, sql, *args, **kw):
        return await self._conn.fetchrow(self._sql(sql), *args, **kw)

    async def fetchval(self, sql, *args, **kw):
        return await self._conn.fetchval(self._sql(sql), *args, **kw)

    async def execute(self, sql, *args, **kw):
        return await self._conn.execute(self._sql(sql), *args, **kw)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def scoped(conn: Any, scope: str | None) -> ScopedConnection:
    if isinstance(conn, ScopedConnection):
        return conn if conn.scope == normalise_scope(scope) else ScopedConnection(conn._conn, scope)
    return ScopedConnection(conn, scope)


# ---------------------------------------------------------------- Plan screens and exports

EXPORT_REFUSAL = ("This screen used Space-Track data and cannot be exported (Space-Track User Agreement: "
                  "no transfer of data or its analysis to any other entity). Re-run it in the shared scope to export.")


def screen_scope_fields(catalog: list[dict]) -> dict:
    """data_scope + element_sources for a screen from the catalogue rows it screened. A screen that read
    even one Space-Track row is owner-only (conservative: CelesTrak-confirmed copies count too). Pure."""
    sources: dict[str, int] = {}
    for row in catalog:
        src = row.get("element_source") or "celestrak"
        sources[src] = sources.get(src, 0) + 1
    return {"data_scope": OWNER if sources.get("space-track") else SHARED, "element_sources": sources}


def is_owner_only(obj: Any) -> bool:
    if obj is None:
        return False
    if isinstance(obj, Mapping):
        if obj.get("data_scope") == OWNER:
            return True
        inner = obj.get("result")
        return is_owner_only(inner) if isinstance(inner, Mapping) else False
    return getattr(obj, "data_scope", None) == OWNER


def ensure_exportable(*objs: Any) -> None:
    """Raise PermissionError(EXPORT_REFUSAL) if any object is owner-only. Every export path calls this."""
    if any(is_owner_only(o) for o in objs):
        raise PermissionError(EXPORT_REFUSAL)
