import json
from backend.db import get_pool


async def log_action(actor: str, action: str, target_type: str | None, target_id: int | None, detail: dict) -> None:
    pool = get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO audit_log (actor, action, target_type, target_id, detail)
            VALUES ($1, $2, $3, $4, $5)
            """,
            actor, action, target_type, target_id, json.dumps(detail),
        )
