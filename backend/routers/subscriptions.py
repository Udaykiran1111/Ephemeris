"""
Public launch-alert subscription endpoints. No auth required to subscribe
(same as any newsletter signup), but double opt-in is enforced -- a
subscription only becomes active after the confirmation link is clicked,
so mistyped or someone-else's-email signups never actually send mail.
"""

import secrets
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
try:
    from pydantic import EmailStr
except ImportError:
    EmailStr = str

from backend.db import get_pool
from backend import production


def _offered() -> None:
    """E-mail launch alerts collect addresses and need an e-mail sender (Brevo). Not offered on the public
    deployment unless the owner sets ENABLE_LAUNCH_SUBSCRIPTIONS=true (and updates the privacy page)."""
    import os
    if production.is_production() and os.environ.get("ENABLE_LAUNCH_SUBSCRIPTIONS", "").lower() != "true":
        raise HTTPException(404, "E-mail launch alerts are not offered on this site.")

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


class SubscribeRequest(BaseModel):
    email: str
    filter_type: str  # 'all' | 'provider' | 'vehicle'
    filter_value: str | None = None


@router.post("/launches")
async def subscribe_to_launches(body: SubscribeRequest):
    _offered()
    if body.filter_type not in ("all", "provider", "vehicle"):
        raise HTTPException(400, "filter_type must be 'all', 'provider', or 'vehicle'")
    if body.filter_type != "all" and not body.filter_value:
        raise HTTPException(400, "filter_value is required unless filter_type is 'all'")

    token = secrets.token_urlsafe(24)
    pool = get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO launch_subscriptions (email, filter_type, filter_value, confirm_token)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (email, filter_type, filter_value)
            DO UPDATE SET confirm_token = $4, confirmed = false
            """,
            body.email, body.filter_type, body.filter_value, token,
        )

    # In production this token goes out via email (see ingestion/subscription_confirm_main.py
    # for the send step); returned here too so the flow is testable without email wired up yet.
    if production.is_production():
        return {"status": "pending_confirmation"}          # the token goes out only by e-mail
    return {"status": "pending_confirmation", "confirm_token": token}


@router.get("/confirm")
async def confirm_subscription(token: str = Query(...)):
    _offered()
    pool = get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE launch_subscriptions SET confirmed = true WHERE confirm_token = $1",
            token,
        )
    if result == "UPDATE 0":
        raise HTTPException(404, "Invalid or expired confirmation token")
    return {"status": "confirmed"}
