"""
The Space Devs' Launch Library 2 client -- free, public, no API key
required for the public (rate-limited) tier.
"""

import httpx

LAUNCH_LIBRARY_URL = "https://ll.thespacedevs.com/2.2.0/launch/upcoming/"


class LaunchLibraryClient:
    async def fetch_upcoming(self, client: httpx.AsyncClient, limit: int = 20) -> list[dict]:
        resp = await client.get(LAUNCH_LIBRARY_URL, params={"limit": limit}, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        launches = []
        for item in data.get("results", []):
            launches.append({
                "launch_library_id": item["id"],
                "name": item.get("name", "Unknown"),
                "provider": (item.get("launch_service_provider") or {}).get("name"),
                "vehicle": (item.get("rocket") or {}).get("configuration", {}).get("name"),
                "net": item.get("net"),  # "no earlier than" scheduled time, ISO 8601
                "status": (item.get("status") or {}).get("name"),
                "pad_location": (
                    (item.get("pad") or {}).get("location", {}).get("name")
                    if item.get("pad") else None
                ),
                "raw": item,
            })
        return launches
