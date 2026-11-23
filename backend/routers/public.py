"""
Public-front content endpoints: live space news (Spaceflight News API) and
NASA's Astronomy Picture of the Day. Both are free, public APIs, proxied
through the backend so no API key ever needs to live in frontend code and
so CORS is never a concern for the browser.
"""

import os
import httpx
from fastapi import APIRouter

router = APIRouter(prefix="/public", tags=["public"])

SPACEFLIGHT_NEWS_URL = "https://api.spaceflightnewsapi.net/v4/articles/"
NASA_APOD_URL = "https://api.nasa.gov/planetary/apod"

# NASA's shared DEMO_KEY works out of the box at a low rate limit (30/hr,
# 50/day). Get a free personal key at api.nasa.gov for higher limits --
# see SETUP_GUIDE for exactly where.
NASA_API_KEY = os.environ.get("NASA_API_KEY", "DEMO_KEY")


@router.get("/space-news")
async def space_news(limit: int = 6):
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(SPACEFLIGHT_NEWS_URL, params={"limit": limit, "ordering": "-published_at"})
        resp.raise_for_status()
        data = resp.json()

    return [
        {
            "id": item["id"],
            "title": item["title"],
            "summary": item.get("summary", "")[:220],
            "url": item["url"],
            "image_url": item.get("image_url"),
            "news_site": item.get("news_site"),
            "published_at": item.get("published_at"),
        }
        for item in data.get("results", [])
    ]


@router.get("/apod")
async def astronomy_picture_of_the_day():
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(NASA_APOD_URL, params={"api_key": NASA_API_KEY})
    
    try:
        resp.raise_for_status()
        return resp.json()
    except Exception:
        # Fallback dummy data if the NASA DEMO_KEY is rate-limited
        return {
            "title": "NASA API Rate Limited",
            "explanation": "The DEMO_KEY is currently out of requests.",
            "url": "https://images.unsplash.com/photo-1462331940025-496dfbfc7564?q=80&w=1000",
            "media_type": "image"
        }

    return {
        "title": data.get("title"),
        "explanation": data.get("explanation"),
        "url": data.get("url"),
        "media_type": data.get("media_type"),
        "date": data.get("date"),
    }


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

