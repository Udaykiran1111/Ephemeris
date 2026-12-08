"""Audit log: one row per write or sign-in, never per plain read.

Rows are written for sign-ins, alert acknowledge/close, case create/update/delete, Plan uploads,
screens and sweeps (start, save, cancel), exports (PDF and JSON) and assistant/correlation queries.
Plain reads (positions bulk/compact, entity list/detail/history, orbit details, alert and case lists)
write nothing: a globe load or a 30-s landing poll must not add database rows.
"""
import json
from backend.db import get_pool


async def log_action(actor: str, action: str, target_type: str | None, target_id: int | None, detail: dict) -> None:
    # AUTH_MODE=open: anonymous browsers' actions are not logged (the privacy page promises that only their saved
    # items and IP-based rate limiting are kept). Visitor keys start with "b:" (backend/identity.py).
    from backend.identity import is_open, is_visitor_key
    if is_visitor_key(actor) or (is_open() and actor in ("anonymous", None)):
        return
    pool = get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO audit_log (actor, action, target_type, target_id, detail)
            VALUES ($1, $2, $3, $4, $5)
            """,
            actor, action, target_type, target_id, json.dumps(detail),
        )
