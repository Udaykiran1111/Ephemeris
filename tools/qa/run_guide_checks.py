"""Automated docs/TEST_GUIDE.md checks: every step that can be checked through the API.

    venv\\Scripts\\python.exe -m tools.qa.run_guide_checks [--scratch-db ephemeris_seed_verify] [--skip-sweeps]

What it runs and where (nothing is written to the live database):
* LIVE part: the read-only screenshot server's app (tools/ui/serve_readonly_api.build_app), in process, on the
  live database with default_transaction_read_only=on, plus the assistant router (offline resolver: LLM keys
  blanked; audit writer a no-op). Sections 2, 5 (read parts), 7, 9 and the read checks of 8.
* SCRATCH part: the same app with --scratch-db (writable, scratch names only). Section 1 (a throwaway account
  is created there), 3 and 4 (screens and sweeps are stored there), and the write-side checks of 8.
* No outbound network: name resolution is refused for anything but localhost, and any refused host is
  reported (must be none). No ports are opened.

Prints one line per step (PASS / FAIL / MANUAL / INFO) and the list of steps that remain manual.
Exit code 1 when any step fails.
"""
from __future__ import annotations

import os

for _k in ("GEMINI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ[_k] = ""                                   # assistant: offline curated-record resolver only
os.environ.update(ENABLE_BACKGROUND_JOBS="false", SEED_DEMO_DATA="false", HF_HUB_OFFLINE="1",
                  TRANSFORMERS_OFFLINE="1", EPHEMERIS_OWNER_USER_ID="")

import argparse  # noqa: E402
import asyncio  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import secrets  # noqa: E402
import socket  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "testpack"
SDS = "18th Space Defense Squadron (18 SDS)"
SLU = "Not for safety-of-life use"
BANNER = "SYNTHETIC TRAJECTORY — not a real vehicle"

# ---------------------------------------------------------------- no outbound network
REFUSED_HOSTS: set[str] = set()
_real_getaddrinfo = socket.getaddrinfo


def _local_only(host, *a, **k):
    h = host.decode() if isinstance(host, bytes) else str(host)
    if h not in ("localhost", "127.0.0.1", "::1", "qa", "None"):
        REFUSED_HOSTS.add(h)
        raise OSError(f"run_guide_checks: outbound name resolution refused for {h}")
    return _real_getaddrinfo(host, *a, **k)


socket.getaddrinfo = _local_only

# ---------------------------------------------------------------- results
RESULTS: list[tuple[str, str, str]] = []
MANUAL = {
    "1.1": "UI layout without sign-in (no tab bar, sign-in button, panel text)",
    "1.4": "Disconnect returns to home; rail texts after sign-out",
    "2.1": "search box is the first control",
    "2.3": "globe centres on the ISS, drawer opens",
    "2.6": "chip tooltips quote the definitions",
    "2.7-2.9": "dot colours per chip and the colour legend",
    "2.14-2.18": "time scrubber, playback and tick marks",
    "2.19-2.21": "tool-rail tooltips and keyboard shortcuts",
    "3.1": "Plan header and badge (text is covered by the honesty lint)",
    "3.10": "'Insert example' buttons (frontend-generated document)",
    "3.13": "second browser tab while a screen runs (the API side is checked as 3.13-api)",
    "4.3": "click a second on the strip (needs a live in-memory sweep in the browser)",
    "5.5-5.6": "acknowledge / close an alert (optional, writes)",
    "6.1-6.3": "Cases tab (not part of this runner)",
    "7 (LLM)": "the deployed Gemini path; this runner checks the offline curated-record resolver only",
    "H11": "colour is never the only cue (visual)",
    "9.2": "compare with a public tracker at the same second (external site)",
    "9.4": "compare the epoch with the set CelesTrak publishes now (one manual fetch)",
}


def rec(step: str, ok: bool | None, detail: str = "") -> None:
    status = "PASS" if ok is True else "FAIL" if ok is False else "INFO"
    RESULTS.append((step, status, detail))
    print(f"{status:5} {step:10} {detail[:170]}", flush=True)


def honesty(texts: list[str]) -> list[str]:
    from tests.test_honesty_lint import violations
    return [v for t in texts for v in violations(t)]


COLLECTED: list[str] = []          # every response body, for the H1-H4 lint


async def get(c, url, **kw):
    r = await c.get(url, **kw)
    COLLECTED.append(r.text)
    return r


async def post(c, url, **kw):
    r = await c.post(url, **kw)
    COLLECTED.append(r.text)
    return r


def app_client(app):
    import httpx
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://qa", timeout=600)


# ---------------------------------------------------------------- LIVE (read-only)
async def live_part(args) -> None:
    from backend.auth import create_token
    from backend.routers import assistant as assistant_router
    from tools.ui.serve_readonly_api import build_app

    app = build_app()

    async def _no_audit(*a, **k):
        return None

    assistant_router.log_action = _no_audit
    app.include_router(assistant_router.router)
    auth = {"Authorization": "Bearer " + create_token("qa-analyst", "analyst", 1)}
    async with app.router.lifespan_context(app):
        from backend import db
        async with db.get_pool().acquire() as conn:
            rec("live-ro", await conn.fetchval("SHOW transaction_read_only") == "on",
                "live pool is read-only (default_transaction_read_only=on)")
        async with app_client(app) as c:
            await section2(c, auth)
            await section5(c, auth)
            await section7(c, auth)
            await section9(c)


async def section2(c, auth) -> None:
    rows = _items((await get(c, "/entities/positions/bulk", params={"q": "ISS"})).json())
    rec("2.2", any(x.get("norad_id") == 25544 and "ISS (ZARYA)" in str(x.get("name")) for x in rows),
        f"search 'ISS' (the UI's /entities/positions/bulk?q=) -> {len(rows)} results incl. ISS (ZARYA) 25544")
    rows = _items((await get(c, "/entities/positions/bulk", params={"q": "25544"})).json())
    rec("2.4", any(x.get("norad_id") == 25544 for x in rows), f"search '25544' finds NORAD 25544 ({len(rows)} results)")

    counts = (await get(c, "/catalog/counts")).json()
    flat = json.dumps(counts)
    tiers = counts.get("tiers", counts)
    have = [k for k in ("in_orbit", "active", "constellations") if k in tiers]
    rec("2.5", len(have) == 3 and "debris" in flat and "rocket_body" in flat,
        f"/catalog/counts has in_orbit, active, constellations, debris, rocket_body ({', '.join(have)})")
    cons = tiers.get("constellations") or {}
    guide = (ROOT / "docs/TEST_GUIDE.md").read_text(encoding="utf-8")
    rec("2.5-guide", isinstance(cons, dict) and cons.get("total", 0) > 0 and "no definition exists yet" not in guide,
        f"Constellations is defined (total {cons.get('total') if isinstance(cons, dict) else cons}) and the guide says so")
    act = tiers.get("active") or {}
    rec("2.10", all(isinstance(act.get(k), int) for k in ("with_current_elements", "with_stale_elements", "without_elements")),
        f"freshness counts: fresh {act.get('with_current_elements')}, stale {act.get('with_stale_elements')}, "
        f"none {act.get('without_elements')} (< {counts.get('current_element_max_age_days')} d)")
    rec("2.10-guide", "do not filter the globe" not in guide and "filters the globe" in guide,
        "guide says the freshness chips filter the globe (as the S2 screenshots show)")

    od = (await get(c, "/entities/1/orbit_details")).json()
    txt = json.dumps(od, default=str)
    rec("2.11", od.get("norad_id") == 25544 and "1998-067A" in txt and ("epoch" in txt) and ("source" in txt),
        "ISS details: NORAD 25544, COSPAR 1998-067A, element-set epoch and source present")
    rcs = next((v for k, v in _walk(od) if "rcs" in k.lower()), "absent")
    decay = next((v for k, v in _walk(od) if "decay" in k.lower()), "absent")
    rec("2.12", rcs in (None, "absent", "", "not available") and decay in (None, "absent", "", "none recorded"),
        f"RCS {rcs!r}, decay {decay!r}: nothing invented")
    rec("2.13", not honesty([txt]) and "probab" not in txt.lower(), "no probability in the inspector data")

    st = (await get(c, "/ingestion/status")).json()
    s = json.dumps(st, default=str)
    rec("2.22", st.get("state") in ("OK", "DEGRADED", "STALE") and "active" in s and "last_success_at" in s
        and "supplementary_groups" in s, f"feeds: state {st.get('state')}, active + named groups with last success")
    sch = await get(c, "/ingestion/scheduler")
    rec("2.22b", sch.status_code == 200 and "satcat" in sch.text.lower(), f"scheduler state incl. SATCAT job ({sch.text[:70]})")
    od_sat = od.get("satcat_source")
    rec("2.22c", bool(od_sat), f"SATCAT copy named in object details: {od_sat}")
    leak = [u for u, h in (("/ingestion/status", {}), ("/ingestion/status", auth), ("/catalog/counts", auth),
                           ("/entities/1/orbit_details", auth)) if "space-track" in (await get(c, u, headers=h)).text.lower()
            and "space-track.org" not in (await get(c, u, headers=h)).text.lower()]
    rec("2.24", not leak, "no Space-Track source shown to a non-owner account" + (f" (seen on {leak})" if leak else ""))


def _diff(x, y, path=""):
    """(path, stored-at-screen-time, reopened) for every differing leaf."""
    if isinstance(x, dict) and isinstance(y, dict):
        for k in sorted(set(x) | set(y)):
            yield from _diff(x.get(k), y.get(k), f"{path}.{k}")
    elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
        for i, (u, v) in enumerate(zip(x, y)):
            yield from _diff(u, v, f"{path}[{i}]")
    elif x != y:
        yield path, x, y


def _items(j):
    if isinstance(j, dict):
        for k in ("positions", "items", "results", "objects"):
            if isinstance(j.get(k), list):
                return j[k]
    return j if isinstance(j, list) else []


def _walk(o, prefix=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield (prefix + k, v) if not isinstance(v, (dict, list)) else (prefix + k, v)
            yield from _walk(v, prefix + k + ".")
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v, prefix)


async def section5(c, auth) -> None:
    ms = (await get(c, "/alerts/monitor-status")).json()
    rec("5.1", ms.get("inactive") is True and str(ms.get("newest_alert_at", "")).startswith("2026-10-19"),
        f"monitors inactive; newest monitor alert {str(ms.get('newest_alert_at'))[:10]}")
    rec("H10", "does not mean there is no risk" in str(ms.get("message")), "inactive message says an absence of alerts is not 'no risk'")
    a14 = (await get(c, "/alerts", params={"hours": 336}, headers=auth)).json()
    rec("5.2", isinstance(a14, list) and len(a14) == 0, f"14 days: {len(a14)} Critical/High alerts")
    a90 = (await get(c, "/alerts", params={"hours": 2160}, headers=auth)).json()
    allt = (await get(c, "/alerts", params={"hours": 24 * 365 * 30, "limit": 5000}, headers=auth)).json()
    sev = sorted({a.get("severity") for a in a90 + allt})
    rec("5.3", len(allt) > 0 and set(sev) <= {"critical", "high"},
        f"90 d: {len(a90)}, all time: {len(allt)} alerts; default severities {sev}")
    conj = [a for a in allt if a.get("rule") in ("conjunction_risk", "co_orbital_proximity")]
    rec("5.3b", all("km" in json.dumps(a, default=str) for a in conj[:50]),
        f"{len(conj)} conjunction/co-orbital alerts carry distances in km")
    rec("5.4", not honesty([json.dumps(allt, default=str)]), "no probability or percentage risk in any alert")


INCIDENT_QS = [("7.1", "What happened to Fengyun-1C?", "china-asat-2007"),
               ("7.2", "Which satellites shadowed USA 245?", "kosmos-2542-2543-2019-2020"),
               ("7.3", "Has any satellite towed a dead satellite to a graveyard orbit?", "sj-21-2022"),
               ("7.4", "How do Starlink satellites avoid collisions?", "starlink-collision-avoidance"),
               ("7.5", "did russia shoot down a satellite in 2021", "nudol-2021")]
NOT_FOUND_QS = [("7.6", "Explain the Kessler syndrome."),
                ("7.7", "What debris did the 2009 Iridium-Cosmos collision create?"),
                ("7.8", "Tell me about India's Mission Shakti ASAT test in 2019."),
                ("7.9", "Did North Korea test an anti-satellite weapon in 2015?"),
                ("7.10", "What was the Starfish Prime nuclear test?")]


async def section7(c, auth) -> None:
    r = await c.post("/assistant/ask", json={"question": "What happened to Fengyun-1C?"})
    rec("7.0", r.status_code == 401, "the assistant needs a login (401 without a token)")
    for step, q, rid in INCIDENT_QS:
        res = (await post(c, "/assistant/ask", json={"question": q}, headers=auth)).json()
        ans = str(res.get("answer", ""))
        cited = json.dumps(res.get("incidents_retrieved", []), default=str) + ans
        mode = (res.get("assistant_quota") or {}).get("mode")
        # The lead sentence is required only for incident-only answers; a named object adds a catalogue record first.
        lead = ans.startswith("The records I have match these:") or ans.startswith("Catalogue record:")
        rec(step, rid in cited and lead and "Ephemeris records show" not in ans and mode == "offline",
            f"{q!r} -> cites {rid}: {rid in cited}; opens {ans[:32]!r}; mode {mode}")
    for step, q in NOT_FOUND_QS:
        res = (await post(c, "/assistant/ask", json={"question": q}, headers=auth)).json()
        ans = str(res.get("answer", ""))
        extra = (" and does not cite nudol" if step == "7.9" else "")
        ok = ans.startswith("Not found in Ephemeris records") and (step != "7.9" or "nudol" not in json.dumps(res).lower())
        rec(step, ok, f"{q!r} -> {ans[:70]!r}{extra}")


async def section9(c) -> None:
    """Accuracy tolerances: Ephemeris's ISS position vs an independent WGS84 conversion (astropy) of the same
    live element set at the same instant: the TEST_GUIDE tolerances are the convention difference."""
    from backend import db
    pos = (await get(c, "/entities/1/position")).json()
    async with db.get_pool().acquire() as conn:
        row = await conn.fetchrow("SELECT line1, line2, omm, element_format, epoch FROM tle_history_shared "
                                  "WHERE entity_id = 1 ORDER BY epoch DESC LIMIT 1")
    lat, lon, alt = independent_geodetic(row, datetime.fromisoformat(str(pos["computed_at"]).replace("Z", "+00:00")))
    dlat, dlon, dalt = lat - pos["latitude"], (lon - pos["longitude"] + 540) % 360 - 180, alt - pos["altitude_km"]
    rec("9.1", all(k in pos for k in ("latitude", "longitude", "altitude_km", "computed_at")),
        f"position at {pos['computed_at']}: {pos['latitude']:.3f}, {pos['longitude']:.3f}, {pos['altitude_km']:.1f} km")
    rec("9.3-lat", abs(dlat) <= 0.20, f"WGS84 - Ephemeris latitude {dlat:+.3f} deg (tolerance +-0.20)")
    rec("9.3-lon", abs(dlon) <= 0.05, f"longitude {dlon:+.4f} deg (tolerance +-0.05)")
    rec("9.3-alt", -2.0 <= dalt <= 15.0, f"altitude {dalt:+.2f} km (tolerance -2..+15)")
    age_h = (datetime.now(timezone.utc) - row["epoch"]).total_seconds() / 3600
    rec("9.5", age_h < 72, f"ISS element set {row['epoch']:%Y-%m-%d %H:%M} UTC, {age_h:.1f} h old (fresh < 3 d)")


def independent_geodetic(row, when: datetime) -> tuple[float, float, float]:
    """SGP4 (sgp4 package) -> TEME -> ITRS -> WGS84 geodetic with astropy (no Ephemeris conversion code)."""
    from astropy import units as u
    from astropy.coordinates import ITRS, TEME, CartesianRepresentation
    from astropy.time import Time
    from astropy.utils import iers
    from sgp4.api import Satrec, jday
    iers.conf.auto_download = False
    iers.conf.iers_degraded_accuracy = "ignore"
    if row["line1"] and row["line2"]:
        sat = Satrec.twoline2rv(row["line1"], row["line2"])
    else:
        from sgp4 import omm
        sat = Satrec()
        fields = row["omm"] if isinstance(row["omm"], dict) else json.loads(row["omm"])
        omm.initialize(sat, {k: str(v) for k, v in fields.items()})
    jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second + when.microsecond / 1e6)
    e, r, _v = sat.sgp4(jd, fr)
    assert e == 0, f"sgp4 error {e}"
    t = Time(when)
    teme = TEME(CartesianRepresentation(r * u.km), obstime=t)
    loc = teme.transform_to(ITRS(obstime=t)).earth_location
    g = loc.to_geodetic("WGS84")
    return float(g.lat.deg), float(g.lon.deg), float(g.height.to_value(u.km))


# ---------------------------------------------------------------- SCRATCH (writable scratch database)
async def scratch_part(args) -> None:
    from backend import accounts, db
    from backend.auth import create_token
    from tools.ui.serve_readonly_api import build_app

    app = build_app(args.scratch_db)
    async with app.router.lifespan_context(app):
        async with db.get_pool().acquire() as conn:
            name = await conn.fetchval("SELECT current_database()")
            rec("scratch-db", name == args.scratch_db and name != "ephemeris", f"Plan writes go to {name}")
            user, pw = "qa_runner", "Qa-" + secrets.token_urlsafe(18)
            if await conn.fetchval("SELECT 1 FROM users WHERE username = $1", user):
                await accounts.reset_password(conn, user, pw)
            else:
                await accounts.create(conn, user, pw, "analyst", created_by="run_guide_checks")
        async with app_client(app) as c:
            await section1(c, user, pw)
            auth = {"Authorization": "Bearer " + create_token(user, "analyst", 1)}
            await section3(c, auth)
            if not args.skip_sweeps:
                await section4(c, auth)
            else:
                rec("4.x", None, "sweeps skipped (--skip-sweeps)")


async def section1(c, user, pw) -> None:
    r = await c.get("/plan/screens")
    rec("1.1-api", r.status_code == 401, "signed out: protected data (saved screens) is refused with 401")
    r = await c.post("/auth/login", json={"username": user, "password": pw + "x"})
    login_ui = (ROOT / "frontend/src/pages/Login.tsx").read_text(encoding="utf-8")
    rec("1.2", r.status_code == 401 and 'throw new Error("Invalid credentials")' in login_ui,
        f"wrong password -> {r.status_code}; the sign-in page shows 'Invalid credentials' for any non-OK answer")
    r = await c.post("/auth/login", json={"username": user, "password": pw})
    tok = r.json().get("access_token") or r.json().get("token") if r.status_code == 200 else None
    ok = bool(tok) and (await c.get("/plan/screens", headers={"Authorization": f"Bearer {tok}"})).status_code == 200
    rec("1.3", ok, "sign-in returns a token that opens the workspace data (scratch account)")


def pack(rel: str) -> bytes:
    return (PACK / rel).read_bytes()


def result_checks(step: str, res: dict, synthetic: bool) -> None:
    t = json.dumps(res, default=str, ensure_ascii=False)
    rec(f"{step}/H5", SDS in str(res.get("warning")) and SLU in str(res.get("warning")), "18 SDS warning on the result")
    rec(f"{step}/H6", "Not screened:" in t and "no element set" in t, "'Not screened: N ... no element set' present")
    if synthetic:
        rec(f"{step}/H7", res.get("synthetic_banner") == BANNER, f"synthetic banner: {res.get('synthetic_banner')!r}")
    else:
        rec(f"{step}/H7", not res.get("synthetic_banner"), "unflagged trajectory: no synthetic banner")
    verdict = res.get("outcome") or res.get("verdict")
    rec(f"{step}/verdict", verdict in ("CLOSE_APPROACH", "CANNOT_SCREEN"), f"verdict {verdict}")


async def screen(c, auth, raw: bytes, fmt: str) -> tuple[int, dict]:
    ct = "application/json" if fmt == "json" else "text/plain"
    up = await post(c, "/plan/trajectories", params={"format": fmt}, content=raw, headers={**auth, "Content-Type": ct})
    if up.status_code != 200:
        return up.status_code, up.json()
    s = await post(c, "/plan/screens", json={"trajectory_sha256": up.json()["sha256"]}, headers=auth)
    return s.status_code, s.json()


async def section3(c, auth) -> None:
    for step, f, must in (("3.2", "v1/v1_bad_frame_gcrf.json", ["reference_frame", "TEME"]),
                          ("3.3", "v1/v1_bad_units_m.json", ["position_units", "km"]),
                          ("3.12", "v1/v1_bad_2001_points.json", ["2001 points", "at most 2000"])):
        r = await post(c, "/plan/trajectories", params={"format": "json"}, content=pack(f),
                       headers={**auth, "Content-Type": "application/json"})
        rec(step, r.status_code == 422 and all(m in r.text for m in must), f"{f.split('/')[-1]} -> {r.status_code} {r.text[:90]}")
    for f, must in (("oem_bad_frame_eme2000.oem", "REF_FRAME = EME2000; V1 accepts only TEME"),
                    ("oem_bad_time_system_tai.oem", "TIME_SYSTEM = TAI; V1 accepts only UTC."),
                    ("oem_bad_two_segments.oem", "2 segments found (META_START at lines 5, 46)"),
                    ("oem_bad_time_not_increasing.oem", "line 26: epoch 2026-12-07T00:00:50+00:00 is earlier")):
        r = await post(c, "/plan/oem/validate", content=pack("oem/" + f), headers={**auth, "Content-Type": "text/plain"})
        j = r.json()
        rec("3.6", (j.get("ok") is False) and must in r.text, f"{f} -> {must[:50]!r} {'found' if must in r.text else 'NOT found'}")
    r = await post(c, "/plan/oem/validate", content=pack("oem/oem_valid_teme_utc.oem"), headers={**auth, "Content-Type": "text/plain"})
    j = r.json()
    rec("3.7-check", j.get("ok") is True and (j.get("summary") or {}).get("synthetic") is True
        and "COMMENT on line 14" in r.text, "valid OEM: ok, SYNTHETIC, marked by the COMMENT on line 14")

    code, res = await screen(c, auth, pack("v1/v1_valid_550km.json"), "json")
    rec("3.5", code == 200, f"v1_valid_550km screened and stored (HTTP {code}), screen #{res.get('screen_id')}")
    if code == 200:
        result_checks("3.5", res["result"], synthetic=True)
    code, res_oem = await screen(c, auth, pack("oem/oem_valid_teme_utc.oem"), "oem")
    rec("3.7", code == 200, f"OEM screened and stored (HTTP {code})")
    if code == 200:
        result_checks("3.7", res_oem["result"], synthetic=True)

    doc = json.loads(pack("v1/v1_valid_550km.json"))
    doc.pop("synthetic", None)
    code, res_u = await screen(c, auth, json.dumps(doc, indent=2).encode(), "json")
    rec("3.11", code == 200, f"unflagged copy screened (HTTP {code})")
    if code == 200:
        result_checks("3.11", res_u["result"], synthetic=False)

    lst = (await get(c, "/plan/screens", params={"limit": 8}, headers=auth)).json()
    ids = [x.get("screen_id") for x in lst]
    sid = res.get("screen_id")
    rec("3.8-list", sid in ids and any(x.get("synthetic") for x in lst), f"saved screens list {ids[:5]}, SYNTHETIC rows flagged")
    one = (await get(c, f"/plan/screens/{sid}", headers=auth)).json()
    same = json.dumps(one.get("result"), sort_keys=True, default=str) == json.dumps(res.get("result"), sort_keys=True, default=str)
    rec("3.8", same and SDS in json.dumps(one), f"saved screen reopens unchanged ({same}), with the 18 SDS warning")
    if not same:
        a, b = one.get("result") or {}, res.get("result") or {}
        rec("3.8-diff", None, "; ".join(f"{k}: {x!r:.60} -> {y!r:.60}" for k, x, y in _diff(b, a))[:400])
    ex = await get(c, f"/plan/screens/{sid}/export", headers=auth)
    keys = list(json.loads(ex.text)) if ex.status_code == 200 else []
    rec("3.9", keys[:2] == ["warning", "synthetic_banner"] and SDS in ex.text, f"export keys start {keys[:3]}")
    from backend.auth import create_token as _tok
    other = {"Authorization": "Bearer " + _tok("qa-other-analyst", "analyst", 1)}
    codes = [(await get(c, u, headers=other)).status_code for u in (f"/plan/screens/{sid}", f"/plan/screens/{sid}/export")]
    other_ids = [x.get("screen_id") for x in (await get(c, "/plan/screens", params={"limit": 100}, headers=other)).json()]
    rec("3.14", codes == [404, 404] and sid not in other_ids,
        f"another analyst: read/export {codes}, listed {sid in other_ids}")
    ex_u = json.loads((await get(c, f"/plan/screens/{res_u.get('screen_id')}/export", headers=auth)).text)
    rec("3.9b", ex_u.get("synthetic_banner") is None, "unflagged export: synthetic_banner is null")

    # 3.13: a second screen by the same user while one runs is refused (busy) and stores nothing
    up = (await post(c, "/plan/trajectories", params={"format": "json"}, content=pack("v1/v1_valid_550km.json"),
                     headers={**auth, "Content-Type": "application/json"})).json()
    before = len((await get(c, "/plan/screens", params={"limit": 50}, headers=auth)).json())
    r1, r2 = await asyncio.gather(c.post("/plan/screens", json={"trajectory_sha256": up["sha256"]}, headers=auth),
                                  c.post("/plan/screens", json={"trajectory_sha256": up["sha256"]}, headers=auth))
    busy = [r for r in (r1, r2) if "already have a screen running" in r.text]
    after = len((await get(c, "/plan/screens", params={"limit": 50}, headers=auth)).json())
    rec("3.13-api", len(busy) == 1 and after == before + 1,
        f"concurrent screens: {r1.status_code}/{r2.status_code}; busy message once; stored {after - before}")


async def section4(c, auth) -> None:
    v = await post(c, "/plan/v2/validate", content=pack("v2/v2_valid_550km_2h.json"), headers=auth)
    s = v.json().get("summary") or {}
    rec("4.1", v.json().get("ok") is True and s.get("states") == 181 and s.get("synthetic") is True
        and s.get("start_offset_from_site_m") == 0, f"valid V2: {s.get('states')} states, {s.get('duration_s')} s, synthetic {s.get('synthetic')}")
    for step, f in (("4.2", "v2_valid_550km_2h.json"), ("4.4", "v2_valid_3000km_2h.json")):
        doc = json.loads(pack("v2/" + f))
        w = doc["valid_liftoff_window_utc"]
        t0 = time.time()
        r = await post(c, "/plan/v2/sweeps", json={"name": f, "trajectory": doc, "window_start_utc": w["start"],
                                                   "window_end_utc": w["end"]}, headers=auth)
        if r.status_code != 202:
            rec(step, False, f"sweep refused {r.status_code} {r.text[:120]}")
            continue
        job = r.json()["job_id"]
        while True:
            j = (await get(c, f"/plan/v2/sweeps/{job}", headers=auth)).json()
            if j.get("status") not in ("QUEUED", "RUNNING"):
                break
            await asyncio.sleep(2)
        res = j.get("result") or {}
        t = json.dumps(res, default=str, ensure_ascii=False)
        rec(step, j.get("status") == "COMPLETED" and (j.get("saved") or {}).get("saved") is True, f"{f}: {j.get('status')} in {time.time() - t0:.0f} s; saved as sweep #{(j.get('saved') or {}).get('id')}")
        rec(f"{step}/H5", SDS in t and SLU in t, "18 SDS warning on the sweep result")
        rec(f"{step}/H6", "Not screened:" in t, "'Not screened' line present")
        rec(f"{step}/H7", BANNER in t, "SYNTHETIC banner on the sweep result")
    doc = json.loads(pack("v2/v2_bad_window_8h.json"))
    st = datetime.fromisoformat(doc["valid_liftoff_window_utc"]["start"].replace("Z", "+00:00"))
    r = await post(c, "/plan/v2/sweeps", json={"trajectory": doc, "window_start_utc": st.isoformat(),
                                               "window_end_utc": (st + timedelta(hours=8)).isoformat()}, headers=auth)
    rec("4.5", r.status_code == 422 and "The sweep window is 8 h; this deployment's limit is 6 h" in r.text, f"{r.status_code} {r.text[:110]}")
    doc = json.loads(pack("v2/v2_bad_liftoff_10d_ahead.json"))
    w = doc["valid_liftoff_window_utc"]
    r = await post(c, "/plan/v2/sweeps", json={"trajectory": doc, "window_start_utc": w["start"],
                                               "window_end_utc": w["end"]}, headers=auth)
    rec("4.6", r.status_code == 422 and "more than 7 days after the newest successful catalogue fetch" in r.text
        and "Re-run closer to the launch" in r.text, f"{r.status_code} {r.text[:110]}")
    for f, must in (("v2_bad_missing_launch_site.json", "launch_site: missing or not an object (lat_deg, lon_deg, alt_m, datum)."),
                    ("v2_bad_time_not_increasing.json", "points[10].t_sec: 45 is not after the previous 45; times must strictly increase.")):
        r = await post(c, "/plan/v2/validate", content=pack("v2/" + f), headers=auth)
        rec("4.7", r.json().get("ok") is False and must in r.text, f"{f}: exact message {'found' if must in r.text else 'NOT found'}")
    sv = (await get(c, "/plan/v2/saved-sweeps", headers=auth)).json()
    items = sv.get("sweeps", sv) if isinstance(sv, dict) else sv
    rec("4.8", len(items) >= 2 and all("radius-v3" in json.dumps(x) for x in items[:2]),
        f"saved sweeps listed newest first: {[x.get('id') for x in items[:4]]}")
    if items:
        one = await get(c, f"/plan/v2/saved-sweeps/{items[0]['id']}", headers=auth)
        rec("4.9", one.status_code == 200 and SDS in one.text and BANNER in one.text, "saved sweep reopens with badge and warning")
        ex = await get(c, f"/plan/v2/saved-sweeps/{items[0]['id']}/export", headers=auth)
        rec("4.10", ex.status_code == 200 and SDS in ex.text[:600], "saved sweep export starts with the 18 SDS warning")


# ---------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scratch-db", default="ephemeris_seed_verify")
    ap.add_argument("--skip-sweeps", action="store_true")
    ap.add_argument("--json", help="also write the results to this file")
    args = ap.parse_args(argv)
    from tools.ui.serve_readonly_api import SCRATCH_DB
    if not SCRATCH_DB.match(args.scratch_db):
        raise SystemExit(f"refused: {args.scratch_db!r} is not a scratch database")
    print(f"TEST_GUIDE checks {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC; live read-only + scratch {args.scratch_db}")
    asyncio.run(live_part(args))
    asyncio.run(scratch_part(args))
    v = honesty(COLLECTED)
    rec("H1-H4", not v, f"honesty lint over {len(COLLECTED)} API responses" + (f": {v[:3]}" if v else ""))
    rec("net", not REFUSED_HOSTS, f"outbound hosts refused: {sorted(REFUSED_HOSTS) or 'none'}")
    fails = [r for r in RESULTS if r[1] == "FAIL"]
    print(f"\n{sum(r[1] == 'PASS' for r in RESULTS)} pass, {len(fails)} fail, {sum(r[1] == 'INFO' for r in RESULTS)} info")
    print("Manual steps (not automated):")
    for k, why in MANUAL.items():
        print(f"  {k:10} {why}")
    if args.json:
        Path(args.json).write_text(json.dumps({"results": RESULTS, "manual": MANUAL}, indent=1), encoding="utf-8")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
