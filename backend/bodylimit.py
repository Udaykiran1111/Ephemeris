"""Request-body size limit (security audit S-01).

Without it any client, signed in or not, could POST a body of any size: FastAPI reads and parses the whole body
before authentication runs, so a few large requests could exhaust the single API worker's memory.

MAX_REQUEST_BYTES (default 6 MiB: the 5 MiB trajectory/OEM file limit plus JSON overhead). A declared
Content-Length over the limit is refused before reading; a chunked body is counted while it streams and cut off
at the limit. Answer: 413 {"detail": "..."}. Caddy enforces the same limit at the edge (deploy/Caddyfile).
"""
from __future__ import annotations

import json
import os

DEFAULT_LIMIT = 6 * 1024 * 1024


def max_request_bytes(environ=None) -> int:
    try:
        return max(1024, int((os.environ if environ is None else environ).get("MAX_REQUEST_BYTES", DEFAULT_LIMIT)))
    except (TypeError, ValueError):
        return DEFAULT_LIMIT


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app, limit: int | None = None):
        self.app = app
        self.limit = limit

    async def _refuse(self, send, limit: int) -> None:
        body = json.dumps({"detail": f"Request body too large (limit {limit:,} bytes)."}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = self.limit or max_request_bytes()
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > limit:
                    return await self._refuse(send, limit)
            except ValueError:
                return await self._refuse(send, limit)
        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _TooLarge
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLarge:
            if not started:
                await self._refuse(send, limit)
