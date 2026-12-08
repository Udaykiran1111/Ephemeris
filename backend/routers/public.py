"""
Public-front content endpoints: live space news (Spaceflight News API) and
NASA's Astronomy Picture of the Day. Both are free, public APIs, proxied
through the backend so no API key ever needs to live in frontend code and
so CORS is never a concern for the browser.
"""

import asyncio
import os
from typing import Any

import httpx
from fastapi import APIRouter, Query, Response

from backend import upstream_cache

router = APIRouter(prefix="/public", tags=["public"])

SPACEFLIGHT_NEWS_URL = "https://api.spaceflightnewsapi.net/v4/articles/"
NASA_APOD_URL = "https://api.nasa.gov/planetary/apod"

# NASA's shared DEMO_KEY works out of the box at a low rate limit (30/hr,
# 50/day). Get a free personal key at api.nasa.gov for higher limits --
# see SETUP_GUIDE for exactly where.
NASA_API_KEY = os.environ.get("NASA_API_KEY", "DEMO_KEY")


# Step 11: short upstream timeout and a clean fallback instead of a 500. S-06: every answer comes from the server
# cache in backend.upstream_cache (one outside request per 15 min at most; last good value on failure;
# ENABLE_PUBLIC_UPSTREAM=false makes no outside request at all).
UPSTREAM_TIMEOUT_S = 3.0


async def _fetch(url: str, params: dict) -> Any:
    async with httpx.AsyncClient(timeout=httpx.Timeout(UPSTREAM_TIMEOUT_S)) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()


async def _get_json(url: str, params: dict) -> Any:
    """Upstream JSON with a TOTAL deadline of UPSTREAM_TIMEOUT_S (httpx's timeout is per phase, so
    connect + read could otherwise add up past it)."""
    return await asyncio.wait_for(_fetch(url, params), timeout=UPSTREAM_TIMEOUT_S)


async def _news_items(limit: int) -> list[dict]:
    data = await _get_json(SPACEFLIGHT_NEWS_URL, {"limit": limit, "ordering": "-published_at"})
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "summary": (item.get("summary") or "")[:220],
            "url": item["url"],
            "image_url": item.get("image_url"),
            "news_site": item.get("news_site"),
            "published_at": item.get("published_at"),
        }
        for item in data.get("results", [])
    ]


@router.get("/space-news")
async def space_news(response: Response, limit: int = Query(6, ge=1, le=20)):
    """Latest articles from the Spaceflight News API (server cache, 15 min). On upstream error/timeout: the last
    good list (header X-Ephemeris-Fallback: stale-cache) or an empty list (X-Ephemeris-Fallback: unavailable)."""
    data, state, fetched_at = await upstream_cache.get(f"space-news:{limit}", lambda: _news_items(limit))
    response.headers.update(upstream_cache.fallback_headers(state, fetched_at))
    return data if data is not None else []


APOD_IMAGE_PREFIX = "https://apod.nasa.gov/apod/image/"


async def _apod_item() -> dict:
    data = await _get_json(NASA_APOD_URL, {"api_key": NASA_API_KEY})
    # Step 12: the API has been seen returning a degraded record whose "image" is the NASA insignia
    # (science.nasa.gov/.../nasa-logo@2x.png, title "NASA Science"). Accept an image only when it is
    # an actual APOD image; otherwise treat the picture as unavailable (last good, or hidden).
    if data.get("media_type") == "image" and not str(data.get("url") or "").startswith(APOD_IMAGE_PREFIX):
        raise ValueError("APOD returned an image outside apod.nasa.gov/apod/image/")
    copyright_holder = (data.get("copyright") or "").strip() or None
    return {
        "available": True,
        # APOD includes "copyright" only for third-party images; without it the image is NASA's
        # (public domain). The landing page shows the image only when public_domain is true.
        "copyright": copyright_holder,
        "public_domain": copyright_holder is None,
        "title": data.get("title"),
        "explanation": data.get("explanation"),
        "url": data.get("url"),
        "media_type": data.get("media_type"),
        "date": data.get("date"),
    }


@router.get("/apod")
async def astronomy_picture_of_the_day(response: Response):
    """NASA Astronomy Picture of the Day (server cache, 15 min). On upstream error/timeout/rate limit: the last
    good picture (X-Ephemeris-Fallback: stale-cache) or {"available": false} — never placeholder content."""
    data, state, fetched_at = await upstream_cache.get("apod", _apod_item)
    response.headers.update(upstream_cache.fallback_headers(state, fetched_at))
    if data is None:
        return {"available": False, "reason": "NASA APOD is unavailable right now."}
    return data


# NOTE: formerly exposed as an UNAUTHENTICATED `POST /public/delete-mock` that
# deleted every conjunction_risk / maneuver_detected alert, real ones included.
# It is no longer routed. The function is kept for reference and now only
# touches rows explicitly marked as demo data.
async def delete_mock_data_unrouted():
    from backend.db import get_pool
    pool = get_pool()
    async with pool.acquire() as conn:
        alerts = await conn.fetch(
            """
            SELECT id, rule, created_at FROM alerts
            WHERE rule IN ('conjunction_risk', 'maneuver_detected')
              AND (detail->>'is_demo_data')::boolean IS TRUE
            """
        )
        alert_logs = [dict(a) for a in alerts]
        alert_ids = [a["id"] for a in alerts]
        
        case_logs = []
        if alert_ids:
            await conn.execute("DELETE FROM alerts WHERE id = ANY($1)", alert_ids)
            empty_cases = await conn.fetch(
                """
                SELECT id, title, created_at FROM cases c
                WHERE c.title LIKE '[DEMO DATA]%'
                  AND NOT EXISTS (
                    SELECT 1 FROM case_alerts ca WHERE ca.case_id = c.id
                )
                """
            )
            case_logs = [dict(c) for c in empty_cases]
            empty_case_ids = [c["id"] for c in empty_cases]
            if empty_case_ids:
                await conn.execute("DELETE FROM cases WHERE id = ANY($1)", empty_case_ids)
                
        return {
            "status": "success",
            "deleted_alerts": [{"id": a["id"], "rule": a["rule"]} for a in alert_logs],
            "deleted_cases": [{"id": c["id"], "title": c["title"]} for c in case_logs]
        }

