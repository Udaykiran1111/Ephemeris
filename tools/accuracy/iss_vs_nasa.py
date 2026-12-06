"""ISS accuracy sanity check: SGP4 element sets vs NASA's precise ISS ephemeris (one object only).

    venv\\Scripts\\python.exe -m tools.accuracy.iss_vs_nasa --oem PATH\\ISS.OEM_J2K_EPH.txt --from-db [--step-min 10]
    venv\\Scripts\\python.exe -m tools.accuracy.iss_vs_nasa --oem FILE --elements iss_sets.txt

What it does
* Reads a CCSDS OEM (KVN) such as NASA's public ISS file: REF_FRAME EME2000, TIME_SYSTEM UTC, km and km/s.
* For every sample time t (thinned to --step-min), takes the ISS element set that was CURRENT at t (the newest
  set with epoch <= t), propagates it with SGP4 (sgp4 package, WGS72 as in the catalogue), converts the TEME
  position to GCRS with astropy, and differences it with the NASA state.
* Frames: EME2000 (J2000 mean equator and equinox) is taken as GCRS. The two differ only by the constant frame
  bias (< 23 mas), which is < 0.8 m at the ISS's radius; tested in tests/test_accuracy_iss.py. TEME -> GCRS uses
  astropy (TEME -> ITRS -> GCRS); the UT1 used in both rotations cancels, so offline IERS data are enough.
* Errors are resolved in the NASA state's radial / along-track / cross-track frame and binned by element-set age.

What it is not: ONE object (the ISS: crewed, frequently reboosted, high drag, about 410 km), so it is a sanity
check on the radius model (radius-v3 = max(75 km, 2 x q99 + 8 km)), not a calibration of it. The NASA file is
itself mostly a PREDICTION (it changes after each reboost) and SGP4 sets are fitted to tracking with their own
errors; the result measures the difference between the two.
Nothing is written to any database (--from-db opens a read-only transaction).
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

AGE_BINS_H = [(0, 6), (6, 12), (12, 24), (24, 48), (48, 72), (72, 120), (120, 168), (168, 336), (336, 10_000)]
RADIUS_V3 = "max(75 km, 2 x q99 + 8 km)"


@dataclass
class State:
    t: datetime
    r: tuple[float, float, float]      # km, EME2000 ~ GCRS
    v: tuple[float, float, float]      # km/s


@dataclass
class ElementSet:
    epoch: datetime
    line1: str | None = None
    line2: str | None = None
    omm: dict | None = None


# ---------------------------------------------------------------- OEM
_DATA = re.compile(r"^\s*(\d{4}-\d{2}-\d{2}T[\d:.]+Z?)\s+([-+\d.eE]+)\s+([-+\d.eE]+)\s+([-+\d.eE]+)"
                   r"\s+([-+\d.eE]+)\s+([-+\d.eE]+)\s+([-+\d.eE]+)\s*$")


def parse_time(s: str) -> datetime:
    s = s.rstrip("Z")
    if "." in s:
        head, frac = s.split(".")
        s = f"{head}.{(frac + '000000')[:6]}"
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def parse_oem(text: str) -> tuple[dict, list[State]]:
    """States from every data block; covariance blocks and comments skipped. Refuses frames/time systems other
    than EME2000 / UTC and units other than km (the CCSDS default)."""
    meta: dict = {}
    states: list[State] = []
    in_cov = False
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("COMMENT"):
            continue
        if s.startswith("COVARIANCE_START"):
            in_cov = True
        elif s.startswith("COVARIANCE_STOP"):
            in_cov = False
        elif in_cov:
            continue
        elif "=" in s and not _DATA.match(s):
            k, v = (x.strip() for x in s.split("=", 1))
            meta.setdefault(k, v)
            if k == "REF_FRAME" and v != "EME2000":
                raise ValueError(f"REF_FRAME {v}: this tool handles EME2000 only")
            if k == "TIME_SYSTEM" and v != "UTC":
                raise ValueError(f"TIME_SYSTEM {v}: this tool handles UTC only")
            if k == "CENTER_NAME" and v.upper() != "EARTH":
                raise ValueError(f"CENTER_NAME {v}: Earth-centred states only")
        else:
            m = _DATA.match(s)
            if m:
                x = [float(g) for g in m.groups()[1:]]
                states.append(State(parse_time(m.group(1)), (x[0], x[1], x[2]), (x[3], x[4], x[5])))
    if not states:
        raise ValueError("no state vectors found")
    states.sort(key=lambda st: st.t)
    return meta, states


def write_oem(states: list[State], object_name: str = "SYNTHETIC") -> str:
    """A minimal EME2000/UTC OEM (used by the tests to build synthetic truth)."""
    out = ["CCSDS_OEM_VERS = 2.0", "CREATION_DATE = 2026-12-06T00:00:00", "ORIGINATOR = EPHEMERIS-TEST", "",
           "META_START", f"OBJECT_NAME = {object_name}", "OBJECT_ID = 1998-067A", "CENTER_NAME = EARTH",
           "REF_FRAME = EME2000", "TIME_SYSTEM = UTC", f"START_TIME = {states[0].t:%Y-%m-%dT%H:%M:%S.%f}Z",
           f"STOP_TIME = {states[-1].t:%Y-%m-%dT%H:%M:%S.%f}Z", "META_STOP", ""]
    for st in states:
        out.append(f"{st.t:%Y-%m-%dT%H:%M:%S.%f}Z " + " ".join(f"{c:.6f}" for c in st.r) + " "
                   + " ".join(f"{c:.9f}" for c in st.v))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- frames and propagation
def _astropy():
    from astropy.utils import iers
    iers.conf.auto_download = False
    iers.conf.iers_degraded_accuracy = "ignore"


def teme_to_gcrs(r_teme_km, when: datetime):
    """TEME position (km) -> GCRS position (km) at `when` (astropy)."""
    _astropy()
    from astropy import units as u
    from astropy.coordinates import GCRS, TEME, CartesianRepresentation
    from astropy.time import Time
    t = Time(when)
    g = TEME(CartesianRepresentation(list(r_teme_km) * u.km), obstime=t).transform_to(GCRS(obstime=t))
    return tuple(float(c) for c in g.cartesian.xyz.to_value(u.km))


def gcrs_to_teme(r_gcrs_km, when: datetime):
    _astropy()
    from astropy import units as u
    from astropy.coordinates import GCRS, TEME, CartesianRepresentation
    from astropy.time import Time
    t = Time(when)
    g = GCRS(CartesianRepresentation(list(r_gcrs_km) * u.km), obstime=t).transform_to(TEME(obstime=t))
    return tuple(float(c) for c in g.cartesian.xyz.to_value(u.km))


def satrec(es: ElementSet):
    from sgp4.api import Satrec
    if es.line1 and es.line2:
        return Satrec.twoline2rv(es.line1, es.line2)
    from sgp4 import omm
    sat = Satrec()
    omm.initialize(sat, {k: str(v) for k, v in (es.omm or {}).items()})
    return sat


def sgp4_teme(sat, when: datetime):
    from sgp4.api import jday
    jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second + when.microsecond / 1e6)
    e, r, v = sat.sgp4(jd, fr)
    if e != 0:
        raise ValueError(f"sgp4 error {e} at {when}")
    return r, v


def ric(err, r, v) -> tuple[float, float, float]:
    """Error vector resolved on the reference state's radial / along-track / cross-track axes."""
    def unit(a):
        n = math.sqrt(sum(c * c for c in a))
        return tuple(c / n for c in a)

    def cross(a, b):
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    rh = unit(r)
    ch = unit(cross(r, v))
    ah = cross(ch, rh)
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))  # noqa: E731
    return dot(err, rh), dot(err, ah), dot(err, ch)


# ---------------------------------------------------------------- comparison
def compare(states: list[State], sets: list[ElementSet], step_min: float = 10.0) -> list[dict]:
    sets = sorted(sets, key=lambda s: s.epoch)
    epochs = [s.epoch for s in sets]
    cache: dict[int, object] = {}
    rows: list[dict] = []
    last_t = None
    for st in states:
        if last_t is not None and (st.t - last_t).total_seconds() < step_min * 60 - 1e-6:
            continue
        i = bisect.bisect_right(epochs, st.t) - 1          # the set current at t (epoch <= t)
        if i < 0:
            continue
        last_t = st.t
        sat = cache.setdefault(i, satrec(sets[i]))
        r_teme, _v = sgp4_teme(sat, st.t)
        r_g = teme_to_gcrs(r_teme, st.t)
        err = tuple(a - b for a, b in zip(r_g, st.r))
        rad, along, crs = ric(err, st.r, st.v)
        rows.append({"t": st.t.isoformat(), "set_epoch": sets[i].epoch.isoformat(),
                     "age_h": (st.t - sets[i].epoch).total_seconds() / 3600,
                     "err_km": math.sqrt(sum(c * c for c in err)), "radial_km": rad, "along_km": along,
                     "cross_km": crs})
    return rows


def quantile(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summarise(rows: list[dict]) -> list[dict]:
    out = []
    for lo, hi in AGE_BINS_H:
        b = [r for r in rows if lo <= r["age_h"] < hi]
        if not b:
            continue
        tot = [r["err_km"] for r in b]
        q99 = quantile(tot, 0.99)
        out.append({"age_h": f"{lo}-{hi}" if hi < 10_000 else f">{lo}", "n": len(b),
                    "median_km": quantile(tot, 0.5), "q95_km": quantile(tot, 0.95), "q99_km": q99,
                    "max_km": max(tot),
                    "radial_q99_km": quantile([abs(r["radial_km"]) for r in b], 0.99),
                    "along_q99_km": quantile([abs(r["along_km"]) for r in b], 0.99),
                    "cross_q99_km": quantile([abs(r["cross_km"]) for r in b], 0.99),
                    "radius_v3_from_this_q99_km": max(75.0, 2 * q99 + 8.0)})
    return out


def table(summary: list[dict]) -> str:
    lines = ["| Set age (h) | n | median km | q95 km | q99 km | max km | radial / along / cross q99 km | "
             "max(75, 2*q99+8) km |", "|---|---|---|---|---|---|---|---|"]
    for s in summary:
        lines.append(f"| {s['age_h']} | {s['n']} | {s['median_km']:.2f} | {s['q95_km']:.2f} | {s['q99_km']:.2f} | "
                     f"{s['max_km']:.2f} | {s['radial_q99_km']:.2f} / {s['along_q99_km']:.2f} / "
                     f"{s['cross_q99_km']:.2f} | {s['radius_v3_from_this_q99_km']:.0f} |")
    return "\n".join(lines)


# ---------------------------------------------------------------- element-set sources
def read_elements_file(path: Path) -> list[ElementSet]:
    """TLE pairs (line 1 / line 2, optional name lines) or a JSON list of OMM dicts."""
    text = path.read_text(encoding="utf-8")
    if text.lstrip().startswith("["):
        return [ElementSet(parse_time(o["EPOCH"]), omm=o) for o in json.loads(text)]
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    out = []
    for a, b in zip(lines, lines[1:]):
        if a.startswith("1 ") and b.startswith("2 "):
            out.append(ElementSet(tle_epoch(a), a, b))
    return out


def tle_epoch(line1: str) -> datetime:
    yy, doy = int(line1[18:20]), float(line1[20:32])
    year = 2000 + yy if yy < 57 else 1900 + yy
    return datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=doy - 1)


async def read_elements_db(database_url: str) -> list[ElementSet]:
    """ISS (NORAD 25544) element sets from the shared view, in a READ ONLY transaction."""
    import asyncpg
    conn = await asyncpg.connect(database_url, server_settings={"default_transaction_read_only": "on"})
    try:
        rows = await conn.fetch("""SELECT DISTINCT ON (t.epoch) t.epoch, t.line1, t.line2, t.omm
                                   FROM tle_history_shared t JOIN entities e ON e.id = t.entity_id
                                   WHERE e.norad_id = 25544 ORDER BY t.epoch, t.fetched_at DESC""")
    finally:
        await conn.close()
    return [ElementSet(r["epoch"], r["line1"], r["line2"],
                       (r["omm"] if isinstance(r["omm"], dict) else json.loads(r["omm"])) if r["omm"] else None)
            for r in rows]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--oem", required=True, help="NASA ISS OEM file (EME2000, UTC)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--elements", help="TLE pairs or a JSON list of OMMs for NORAD 25544")
    src.add_argument("--from-db", action="store_true", help="read ISS sets from DATABASE_URL (read-only)")
    ap.add_argument("--step-min", type=float, default=10.0)
    ap.add_argument("--json", help="write rows and summary here")
    args = ap.parse_args(argv)
    meta, states = parse_oem(Path(args.oem).read_text(encoding="utf-8", errors="replace"))
    if args.from_db:
        import asyncio

        from backend.config import load_settings
        sets = asyncio.run(read_elements_db(load_settings().database_url))
    else:
        sets = read_elements_file(Path(args.elements))
    rows = compare(states, sets, args.step_min)
    summary = summarise(rows)
    print(f"OEM {meta.get('OBJECT_NAME')} {states[0].t:%Y-%m-%d %H:%M} .. {states[-1].t:%Y-%m-%d %H:%M} UTC, "
          f"{len(states)} states; {len(sets)} element sets; {len(rows)} comparisons (every {args.step_min:g} min)")
    print(table(summary))
    print("ONE object (ISS). A sanity check on radius-v3 = " + RADIUS_V3 + ", not a calibration.")
    if args.json:
        Path(args.json).write_text(json.dumps({"meta": meta, "summary": summary, "rows": rows}, indent=1,
                                              default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
