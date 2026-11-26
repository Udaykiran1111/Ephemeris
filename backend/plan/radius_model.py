"""
Screening-radius models for provided-trajectory screens (Plan V2; radius-v3 = owner decision D5, option A).

Both models answer the same questions, so the V1 screen and the sweep engine use them identically:
  * info(rec)                      -> ObjectInfo (class index, regime index, unbounded reason or None)
  * radius_km(info, age_days)      -> radius used for the inside test at one sample
  * radius_vec(cls, reg, unb, ages)-> the same, vectorised (equal to radius_km, tested)
  * final_status(info, age_final)  -> None | "cannot_bound_position" | "radius_over_300_km"
                                      (at the final sample of a liftoff; staleness is separate)

radius-v2 (`RadiusModelV2`): the previous rule, unchanged: max(50 km, 25 km x age factor) x 1.5.

radius-v3 (`RadiusModelV3`, default for provided screens): R = max(75 km, 2 x q99 + 8 km) from the
versioned table backend/plan/data/radius_v3.json (q99 by class, orbit regime and age bin, from the B8
consistency run). Never below 75 km. Station-keeping constellations / crewed stations and objects with
perigee below 400 km get no radius: they are unresolved ("manoeuvring or drag-affected: public element
set cannot bound position"). An object whose radius would exceed 300 km is unresolved the same way.
Unresolved objects are still listed as low-confidence approaches within the 75 km floor, for
information only; they never set a verdict.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from backend.plan.conjunction import CONFIDENCE_SCREENING_MULTIPLIER, compute_tle_scaled_screening_radius

BASE_RADIUS_KM_DEFAULT = 50.0          # the provided screen's threshold under radius-v2

DATA_FILE = Path(__file__).parent / "data" / "radius_v3.json"
R_EARTH_WGS72 = 6378.135
UNBOUNDED_LABEL = "manoeuvring or drag-affected: public element set cannot bound position"
CAP_LABEL = "screening radius would exceed 300 km: public element set cannot bound position"


@dataclass(frozen=True)
class ObjectInfo:
    cls: int            # 0 debris/rocket body, 1 other payload/unknown, 2 station-keeping
    regime: int         # 0 <400, 1 400-800, 2 800-2000, 3 >2000 km (perigee)
    unbounded: str | None


def _perigee_km(rec: dict) -> float | None:
    from backend.elements import satrec_from_record
    try:
        s = satrec_from_record(rec)
    except Exception:
        return None
    return s.a * R_EARTH_WGS72 * (1.0 - s.ecco) - R_EARTH_WGS72


class RadiusModelV2:
    name = "radius-v2"
    label = "radius-v2: max(50 km, 25 km x age factor) x 1.5 (75 km below about 8.6 d)"
    floor_km = 75.0

    def info(self, rec: dict) -> ObjectInfo:
        return ObjectInfo(1, 1, None)

    def radius_km(self, info: ObjectInfo, age_days: float) -> float:
        scaled, _ = compute_tle_scaled_screening_radius(max(age_days, 0.0), base_radius_km=25.0)
        return max(BASE_RADIUS_KM_DEFAULT, scaled) * CONFIDENCE_SCREENING_MULTIPLIER["provided"]

    def radius_vec(self, cls, reg, unb, ages) -> np.ndarray:
        a = np.maximum(ages, 0.0)
        f = np.where(a <= 3.0, 1.0, np.where(a <= 7.0, 1.0 + 0.15 * (a - 3.0),
                     np.where(a <= 14.0, 1.6 + 0.25 * (a - 7.0), np.minimum(10.0, 3.35 + 0.50 * (a - 14.0)))))
        return np.maximum(BASE_RADIUS_KM_DEFAULT, 25.0 * f) * CONFIDENCE_SCREENING_MULTIPLIER["provided"]

    def final_status(self, info: ObjectInfo, age_final_days: float, max_age_days: float = 14.0) -> str | None:
        return None

    def capped_vec(self, cls, reg, ages) -> np.ndarray:
        return np.zeros(np.shape(ages), dtype=bool)


class RadiusModelV3:
    name = "radius-v3"

    def __init__(self, path: Path = DATA_FILE):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.data = data
        f = data["formula"]
        self.floor_km, self.k, self.added_km, self.cap_km = f["floor_km"], f["k"], f["added_km"], f["cap_km"]
        self.edges = np.array([hi for _, hi in data["age_bins_days"]])            # upper edges, last = 14 d
        self.pattern = re.compile(data["unbounded"]["station_keeping_name_pattern"], re.IGNORECASE)
        self.perigee_floor = data["unbounded"]["perigee_below_km"]
        self.class_map = data["class_map"]
        regimes = [r["label"] for r in data["regimes"]]
        # table[class 0..1, regime 0..3, bin 0..4] = radius (km); regime 0 (< 400 km) is never used (unbounded)
        self.table = np.full((2, 4, len(self.edges)), np.inf)
        for ci, cname in enumerate(("debris_and_rocket_bodies", "other_payloads")):
            for rlabel, row in data["q99_km"][cname].items():
                ri = regimes.index(rlabel)
                for bi, cell in enumerate(row):
                    self.table[ci, ri, bi] = max(self.floor_km, self.k * cell["q99_km"] + self.added_km)
        self.label = (f"radius-v3 ({data['created_utc']}): max(75 km, 2 x q99 + 8 km) by object class, orbit regime "
                      f"and element-set age; manoeuvring/drag-affected objects and radii over {self.cap_km:g} km "
                      "unresolved")

    # objects ------------------------------------------------------------------------
    def info(self, rec: dict) -> ObjectInfo:
        name, otype = rec.get("name") or "", rec.get("object_type") or "unknown"
        if otype == "payload" and self.pattern.match(name):
            cls = 2
        else:
            cls = 0 if self.class_map.get(otype, "other_payloads") == "debris_and_rocket_bodies" else 1
        perigee = _perigee_km(rec)
        if perigee is None:
            regime = 1                                   # unbuildable records are unresolved anyway
        else:
            regime = 0 if perigee < 400.0 else 1 if perigee < 800.0 else 2 if perigee < 2000.0 else 3
        unbounded = None
        if cls == 2:
            unbounded = "station-keeping constellation or crewed station"
        elif perigee is not None and perigee < self.perigee_floor:
            unbounded = "perigee below 400 km"
        return ObjectInfo(cls, regime, unbounded)

    # radius -------------------------------------------------------------------------
    def _table_radius(self, cls, reg, ages):
        bins = np.searchsorted(self.edges, ages, side="left")
        inside = bins < len(self.edges)
        r = np.full(np.shape(ages), np.inf)
        c = np.minimum(cls, 1)
        r[inside] = self.table[np.broadcast_to(c, np.shape(ages))[inside],
                               np.broadcast_to(reg, np.shape(ages))[inside], bins[inside]]
        return r

    def radius_vec(self, cls, reg, unb, ages) -> np.ndarray:
        ages = np.maximum(np.asarray(ages, dtype=float), 0.0)
        r = self._table_radius(np.asarray(cls), np.asarray(reg), ages)
        listing = np.asarray(unb, dtype=bool) | (np.asarray(reg) == 0) | ~(r <= self.cap_km)
        return np.where(listing, self.floor_km, r)

    def radius_km(self, info: ObjectInfo, age_days: float) -> float:
        return float(self.radius_vec(np.array([info.cls]), np.array([info.regime]),
                                     np.array([info.unbounded is not None]), np.array([age_days]))[0])

    def capped_vec(self, cls, reg, ages) -> np.ndarray:
        """True where the table radius at this age exceeds the cap (ages within the table only)."""
        ages = np.maximum(np.asarray(ages, dtype=float), 0.0)
        bins = np.searchsorted(self.edges, ages, side="left")
        r = self._table_radius(np.broadcast_to(cls, ages.shape), np.broadcast_to(reg, ages.shape), ages)
        return (bins < len(self.edges)) & ~(r <= self.cap_km)

    def final_status(self, info: ObjectInfo, age_final_days: float, max_age_days: float = 14.0) -> str | None:
        if info.unbounded is not None:
            return "cannot_bound_position"
        if age_final_days < 0.0 or age_final_days > max_age_days:
            return None                                   # epoch-after / stale are reported separately
        r = self._table_radius(np.array([info.cls]), np.array([info.regime]), np.array([max(age_final_days, 0.0)]))[0]
        return "radius_over_300_km" if not r <= self.cap_km else None


@lru_cache(maxsize=1)
def radius_v3() -> RadiusModelV3:
    return RadiusModelV3()


RADIUS_V2 = RadiusModelV2()
