"""
Two jobs in one runner, both scheduled via cron:

  1. send_pending_confirmations -- emails the double-opt-in confirm link to
     any subscription that hasn't been confirmed yet.
  2. send_launch_reminders -- for confirmed subscriptions, checks for
     matching launches within the reminder window and sends a notification,
     marked so it never sends the same reminder twice.

Run standalone:
    python -m ingestion.subscription_notifier_main
"""

import os
import asyncio
import httpx
import asyncpg

from ingestion.config import load_settings
from ingestion.brevo_client import BrevoClient

REMINDER_WINDOW_HOURS = 24
BACKEND_PUBLIC_URL = os.environ.get("BACKEND_PUBLIC_URL", "http://localhost:8000")
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")


async def send_pending_confirmations(conn: asyncpg.Connection, brevo: BrevoClient, http_client: httpx.AsyncClient) -> int:
    pending = await conn.fetch(
        "SELECT email, confirm_token FROM launch_subscriptions WHERE confirmed = false"
    )
    sent = 0
    for row in pending:
        confirm_url = f"{BACKEND_PUBLIC_URL}/subscriptions/confirm?token={row['confirm_token']}"
        try:
            await brevo.send_email(
                http_client, row["email"], "Confirm your Ephemeris launch alerts",
                f"<p>Click to confirm your launch alert subscription:</p>"
                f"<p><a href='{confirm_url}'>{confirm_url}</a></p>",
            )
            sent += 1
        except Exception as exc:
            print(f"[subscriptions] failed to send confirmation to {row['email']}: {exc}")
    return sent


async def send_launch_reminders(conn: asyncpg.Connection, brevo: BrevoClient, http_client: httpx.AsyncClient) -> int:
    matches = await conn.fetch(
        """
        SELECT s.id AS sub_id, s.email, s.filter_type, s.filter_value,
               l.id AS launch_id, l.name, l.provider, l.vehicle, l.net
        FROM launch_subscriptions s
        JOIN launches l ON (
            s.filter_type = 'all'
            OR (s.filter_type = 'provider' AND l.provider ILIKE s.filter_value)
            OR (s.filter_type = 'vehicle' AND l.vehicle ILIKE s.filter_value)
        )
        WHERE s.confirmed = true
          AND l.net BETWEEN now() AND now() + ($1 || ' hours')::interval
          AND NOT EXISTS (
              SELECT 1 FROM audit_log a
              WHERE a.action = 'launch_reminder_sent'
                AND a.target_id = l.id
                AND (a.detail->>'sub_id')::bigint = s.id
          )
        """,
        REMINDER_WINDOW_HOURS,
    )

    sent = 0
    for row in matches:
        try:
            await brevo.send_email(
                http_client, row["email"], f"Launching soon: {row['name']}",
                f"<p>{row['name']} ({row['provider']}, {row['vehicle']}) is scheduled "
                f"for {row['net']}.</p>",
            )
            await conn.execute(
                """
                INSERT INTO audit_log (actor, action, target_type, target_id, detail)
                VALUES ('system', 'launch_reminder_sent', 'launch', $1, $2)
                """,
                row["launch_id"], f'{{"sub_id": {row["sub_id"]}}}',
            )
            sent += 1
        except Exception as exc:
            print(f"[subscriptions] failed to send reminder to {row['email']}: {exc}")
    return sent


async def main():
    settings = load_settings()
    conn = await asyncpg.connect(settings.database_url)
    brevo = BrevoClient(BREVO_API_KEY)

    try:
        async with httpx.AsyncClient() as http_client:
            if not BREVO_API_KEY:
                print("[subscriptions] BREVO_API_KEY not set -- skipping email sends")
                return
            confirmed_sent = await send_pending_confirmations(conn, brevo, http_client)
            reminders_sent = await send_launch_reminders(conn, brevo, http_client)
            print(f"[subscriptions] {confirmed_sent} confirmation emails, {reminders_sent} launch reminders sent")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
