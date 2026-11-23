"""
Ephemeris Plan Pillar — Site Weather Fetcher (Display-Only Context)

Fetches real-time weather conditions at launch site coordinates using Open-Meteo API.
INFORMATIONAL CONTEXT ONLY — STRICTLY NOT A SIMULATION INPUT TO PHYSICS.
"""

import asyncio
import urllib.request
import json
from dataclasses import dataclass

@dataclass
class SiteWeatherResponse:
    site_id: str
    latitude: float
    longitude: float
    temperature_c: float | None
    wind_speed_kmh: float | None
    wind_direction_deg: float | None
    weather_code: int | None
    is_daytime: bool | None
    is_display_only: bool = True
    disclaimer: str = "CURRENT CONDITIONS AT SITE (informational — not a simulation input)"
    status: str = "OK"

def fetch_site_weather_sync(site_id: str, lat: float, lon: float) -> SiteWeatherResponse:
    """Synchronous fetch of current weather at (lat, lon) via Open-Meteo API."""
    url = f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lon:.4f}&current_weather=true"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Ephemeris/4.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
            cw = data.get("current_weather", {})
            return SiteWeatherResponse(
                site_id=site_id,
                latitude=lat,
                longitude=lon,
                temperature_c=cw.get("temperature"),
                wind_speed_kmh=cw.get("windspeed"),
                wind_direction_deg=cw.get("winddirection"),
                weather_code=cw.get("weathercode"),
                is_daytime=bool(cw.get("is_day", 1)),
                status="OK",
            )
    except Exception as e:
        return SiteWeatherResponse(
            site_id=site_id,
            latitude=lat,
            longitude=lon,
            temperature_c=None,
            wind_speed_kmh=None,
            wind_direction_deg=None,
            weather_code=None,
            is_daytime=None,
            status=f"UNAVAILABLE: {e}",
        )

async def fetch_site_weather(site_id: str, lat: float, lon: float) -> SiteWeatherResponse:
    """Async wrapper around Open-Meteo sync fetch."""
    return await asyncio.to_thread(fetch_site_weather_sync, site_id, lat, lon)
