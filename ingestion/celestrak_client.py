"""
CelesTrak TLE client.

CelesTrak publishes current TLEs grouped by category (active satellites,
debris, stations, etc.) as free, public, no-auth-required text files.
This is the primary, always-available data source for Ephemeris.

Space-Track.org is an optional secondary source for users who register a
free account and want more complete historical/debris coverage. It is NOT
yet implemented in this build (SPACETRACK_USERNAME/PASSWORD in .env are
reserved for it) -- CelesTrak alone is what actually powers ingestion
today, and is sufficient on its own.
"""

import httpx
from datetime import datetime

# CelesTrak GP (General Perturbations) data, TLE format, by group.
#... (identical mapping comments/dicts)
CELESTRAK_GROUPS = {
    "stations": "https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=tle",
    "active": "https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=tle",
    "debris": "https://celestrak.org/NORAD/elements/gp.php?GROUP=cosmos-1408-debris&FORMAT=tle",
    "fengyun-1c-debris": "https://celestrak.org/NORAD/elements/gp.php?GROUP=fengyun-1c-debris&FORMAT=tle",
    "iridium-33-debris": "https://celestrak.org/NORAD/elements/gp.php?GROUP=iridium-33-debris&FORMAT=tle",
    "cosmos-2251-debris": "https://celestrak.org/NORAD/elements/gp.php?GROUP=cosmos-2251-debris&FORMAT=tle",
    "last-30-days": "https://celestrak.org/NORAD/elements/gp.php?GROUP=last-30-days&FORMAT=tle",
    "starlink": "https://celestrak.org/NORAD/elements/gp.php?GROUP=starlink&FORMAT=tle",
    "science": "https://celestrak.org/NORAD/elements/gp.php?GROUP=science&FORMAT=tle",
    "geostationary": "https://celestrak.org/NORAD/elements/gp.php?GROUP=geostationary&FORMAT=tle",
}


def _satcat_group_url(group: str) -> str:
    """Return the official SATCAT endpoint for a Current Data group."""
    if group not in CELESTRAK_GROUPS:
        raise ValueError(f"Unknown CelesTrak group: {group}")
    return f"https://celestrak.org/satcat/records.php?GROUP={group}&FORMAT=JSON"


def parse_tle_text(text: str) -> list[dict]:
    """
    CelesTrak TLE format is 3 lines per object:
      Line 0: object name
      Line 1: TLE line 1 (starts with '1 ')
      Line 2: TLE line 2 (starts with '2 ')
    """
    lines = [l.rstrip("\n") for l in text.strip().splitlines() if l.strip()]
    records = []

    i = 0
    while i + 2 < len(lines):
        name, line1, line2 = lines[i], lines[i + 1], lines[i + 2]
        if not line1.startswith("1 ") or not line2.startswith("2 "):
            i += 1
            continue

        try:
            norad_id = int(line1[2:7])
        except ValueError:
            i += 3
            continue

        records.append({
            "name": name.strip(),
            "norad_id": norad_id,
            "line1": line1,
            "line2": line2,
        })
        i += 3

    return records


class CelesTrakClient:
    async def fetch_group(self, client: httpx.AsyncClient, group: str) -> list[dict]:
        url = CELESTRAK_GROUPS.get(group)
        if not url:
            raise ValueError(f"Unknown CelesTrak group: {group}")

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        
        # Log to query audit log file
        log_line = f"URL: {url} | Action: Fetch | Group: {group}"
        with open("celestrak_queries.log", "a") as f:
            f.write(f"[{datetime.now().isoformat()}] SENDING: {log_line}\n")
            
        resp = await client.get(url, headers=headers, timeout=30)
        
        response_info = f"Status: {resp.status_code} | Bytes: {len(resp.content)}"
        with open("celestrak_queries.log", "a") as f:
            f.write(f"[{datetime.now().isoformat()}] RECEIVED: {log_line} | {response_info}\n")
            
        print(f"[celestrak] URL: {url} | Status: {resp.status_code} | Bytes: {len(resp.content)}")
        
        if resp.status_code == 403 and "has not updated" in resp.text:
            print(f"[celestrak] Group '{group}' has not changed since last successful download. Returning empty records list.")
            return []

        resp.raise_for_status()
        return parse_tle_text(resp.text)

    async def fetch_satcat_group(self, client: httpx.AsyncClient, group: str) -> list[dict]:
        """Fetch authoritative SATCAT records for one CelesTrak Current Data group.

        SATCAT's ``OBJECT_TYPE`` is the source of truth for payload, rocket-body,
        debris, and unknown classification. Callers must treat a failed fetch as
        unavailable data and retain the existing heuristic classification.
        """
        url = _satcat_group_url(group)
        resp = await client.get(url, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, list):
            raise ValueError(f"Unexpected SATCAT response for group '{group}'")
        return data
