"""
Ephemeris Plan Pillar — Site Weather Fetcher (Display-Only Context)

Fetches real-time weather conditions at launch site coordinates using Open-Meteo API.
INFORMATIONAL CONTEXT ONLY — STRICTLY NOT A SIMULATION INPUT TO PHYSICS.
"""

import asyncio
import dataclasses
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

class _WeatherUnavailable(Exception):
    pass


def _unavailable(site_id: str, lat: float, lon: float, why: str) -> SiteWeatherResponse:
    return SiteWeatherResponse(site_id=site_id, latitude=lat, longitude=lon, temperature_c=None, wind_speed_kmh=None,
                               wind_direction_deg=None, weather_code=None, is_daytime=None, status=f"UNAVAILABLE: {why}")


async def fetch_site_weather(site_id: str, lat: float, lon: float) -> SiteWeatherResponse:
    """Open-Meteo current weather through the server cache (S-06): coordinates rounded to 0.1 deg (about 11 km),
    one outside request per key per 15 min, the last good value on failure, none when ENABLE_PUBLIC_UPSTREAM=false."""
    from backend import upstream_cache
    lat, lon = round(max(-90.0, min(90.0, float(lat))), 1), round(((float(lon) + 180.0) % 360.0) - 180.0, 1)

    async def fetch() -> SiteWeatherResponse:
        out = await asyncio.to_thread(fetch_site_weather_sync, site_id, lat, lon)
        if out.status != "OK":
            raise _WeatherUnavailable(out.status)
        return out

    data, state, _fetched_at = await upstream_cache.get(f"weather:{lat:.1f},{lon:.1f}", fetch)
    if data is None:
        return _unavailable(site_id, lat, lon, "weather service unavailable")
    return dataclasses.replace(data, site_id=site_id) if data.site_id != site_id else data
