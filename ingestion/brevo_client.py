"""
Brevo (formerly Sendinblue) transactional email client -- free tier,
300 emails/day, no cost at this project's scale.
"""

import httpx

BREVO_SEND_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoClient:
    def __init__(self, api_key: str):
        self.api_key = api_key

    async def send_email(
        self, client: httpx.AsyncClient, to_email: str, subject: str, html_content: str,
        sender_email: str = "alerts@ephemeris.local", sender_name: str = "Ephemeris",
    ) -> None:
        resp = await client.post(
            BREVO_SEND_URL,
            headers={"api-key": self.api_key, "Content-Type": "application/json"},
            json={
                "sender": {"name": sender_name, "email": sender_email},
                "to": [{"email": to_email}],
                "subject": subject,
                "htmlContent": html_content,
            },
            timeout=15,
        )
        resp.raise_for_status()
