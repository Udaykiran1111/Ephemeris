"""
Plan V2 window sweep engine (Step B5). Design: docs/internal/plan_v2_design.md section 3.

For a Provided Trajectory V2 and a liftoff window [W0, W1] (W1 may equal W0: a single liftoff),
every liftoff second L = W0 + k (k = 0..K) is screened.

Earth-fixed formulation (section 3.1): at absolute time tau every liftoff whose sample
t = tau - L lies on the trajectory places the vehicle at the same Earth-fixed point, so the
trajectory is one fixed curve. Per tau the catalogue objects are propagated once (SGP4 objects
built once per worker), rotated TEME -> PEF (no EOP: D1), and tested against a KD-tree over the
curve with each object's own screening radius. Cost depends on (window + duration), not on the
number of liftoff times.

Rules are the V1 rules, shared code where possible:
  * radius per object and sample: conjunction.effective_screening_radius (age-scaled, x1.5
    "provided"; 75 km below about 8.6 d), threshold 50 km;
  * per liftoff: stale > 14 d / epoch after the final sample / unreadable epoch / does not
    propagate at a sample -> unresolved; decayed before the liftoff date -> not in orbit;
  * verdict per liftoff second in the approved order: CLOSE_APPROACH (resolved object inside
    its radius) -> CANNOT_SCREEN (any unresolved in band) -> CLEAR;
  * the per-liftoff detail (`detail(k)`) is assembled by provided_screen.prepare_screen /
    finish_screen from an engine-built report, and its reported miss distance and relative
    velocity are recomputed exactly as V1 computes them, so it equals the single V1-path screen.

Aggregation is NumPy: closest approach per (liftoff second, object). Workers: backend.plan.workers.
No database access and no writes here; the caller supplies the catalogue.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import numpy as np
from sgp4.api import jday

from backend.elements import satrec_from_record
from backend.plan import chart_data, frames
from backend.plan.conjunction import (
    CONFIDENCE_SCREENING_MULTIPLIER, MAX_SCREENABLE_TLE_AGE_DAYS, classify_catalog_epochs, classify_radius_status,
    effective_screening_radius, finalize_report, get_sat_epoch_dt_from_rec, risk_level,
)
from backend.plan.radius_model import RadiusModelV2, radius_v3
from backend.plan.models import ConjunctionMatch
from backend.plan.provided_screen import (
    BASE_RADIUS_KM, cannot_be_clear_banner, category_counts, finish_screen, prepare_screen, unresolved_objects,
)
from backend.plan.screen_v2 import (
    CONJUNCTION_ASSESSMENT_WARNING, FIXED_AZIMUTH_ASSUMPTION, PLANNING_LABEL, SYNTHETIC_BANNER,
    decorate_v2, resample, to_v1_at_liftoff,
)
from backend.plan.trajectory_v2 import ProvidedTrajectoryV2

BLOCK_S = 60
INTERVAL_LIST_CAP = 500
OBJECTS_PER_INTERVAL_CAP = 25
TOP_OBJECTS_CAP = 25
REDUCE_EVERY_ROWS = 2_000_000


class SweepStopped(RuntimeError):
    """Cancelled or stopped by the hard stop; the message says which."""


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def effective_radius_vec(age_days: np.ndarray) -> np.ndarray:
    """Vectorised conjunction.effective_screening_radius for the 'provided' confidence (tested equal)."""
    a = np.maximum(age_days, 0.0)
    f = np.where(a <= 3.0, 1.0,
                 np.where(a <= 7.0, 1.0 + 0.15 * (a - 3.0),
                          np.where(a <= 14.0, 1.6 + 0.25 * (a - 7.0), np.minimum(10.0, 3.35 + 0.50 * (a - 14.0)))))
    return np.maximum(BASE_RADIUS_KM, 25.0 * f) * CONFIDENCE_SCREENING_MULTIPLIER["provided"]


# ─── Worker side ───────────────────────────────────────────────────────────────

@dataclass
class _Group:
    """Trajectory samples sharing one fractional-second offset (normally just one group: 0)."""
    frac: float
    t: np.ndarray            # sample times (s since liftoff)
    idx: np.ndarray          # indices into the full sample grid
    points: np.ndarray       # Earth-fixed positions (km)
    m_min: int
    m_max: int


@dataclass
class SweepInputs:
    records: list[dict]      # minimal records of the propagated objects (ok objects only)
    epoch_rel_s: np.ndarray  # element-set epoch minus W0, seconds
    groups: list[_Group]
    w0_jd: float
    w0_fr: float
    K: int
    model: Any = None                    # radius model (radius-v3 by default)
    cls: np.ndarray | None = None        # per ok object: class, regime, unbounded flag
    reg: np.ndarray | None = None
    unb: np.ndarray | None = None
    propagator: Callable | None = None   # tests: (inputs, jd, fr) -> (err (n,T), r (n,T,3)) TEME


_W: dict = {}


def _init_worker(inputs: SweepInputs) -> None:
    from scipy.spatial import cKDTree
    _W.clear()
    _W["inputs"] = inputs
    if inputs.propagator is None:
        from sgp4.api import SatrecArray
        _W["arr"] = SatrecArray([satrec_from_record(r) for r in inputs.records])
    _W["trees"] = [cKDTree(g.points) for g in inputs.groups]
    _W["centres"] = [g.points.mean(axis=0) for g in inputs.groups]
    _W["bs"] = [float(np.linalg.norm(g.points - g.points.mean(axis=0), axis=1).max()) for g in inputs.groups]


def _reduce(k, o, d, j, n):
    """Closest approach per (liftoff second, object)."""
    if len(k) == 0:
        return k, o, d, j
    key = k.astype(np.int64) * n + o
    order = np.lexsort((d, key))
    ks = key[order]
    first = np.ones(len(ks), dtype=bool)
    first[1:] = ks[1:] != ks[:-1]
    sel = order[first]
    return k[sel], o[sel], d[sel], j[sel]


def _block(spec: tuple[int, int, int]) -> dict:
    g_i, m0, count = spec
    inp: SweepInputs = _W["inputs"]
    grp = inp.groups[g_i]
    tree, centre, bs = _W["trees"][g_i], _W["centres"][g_i], _W["bs"][g_i]
    n = len(inp.records)
    taus = grp.frac + np.arange(m0, m0 + count, dtype=float)
    jd = np.full(count, inp.w0_jd)
    fr = inp.w0_fr + taus / 86400.0
    t0 = time.perf_counter()
    if inp.propagator is not None:
        err, r = inp.propagator(inp, jd, fr)
    else:
        err, r, _v = _W["arr"].sgp4(jd, fr)
    t1 = time.perf_counter()
    theta = frames.gmst82(jd, fr)
    bad = (err != 0) | ~np.isfinite(r[:, :, 0])
    eo, ec = np.nonzero(bad)
    ks_all, os_all, ds_all, js_all = [], [], [], []
    for c in range(count):
        tau = taus[c]
        ok = ~bad[:, c]
        eff = inp.model.radius_vec(inp.cls, inp.reg, inp.unb, (tau - inp.epoch_rel_s) / 86400.0)
        x, y, z = r[:, c, 0], r[:, c, 1], r[:, c, 2]
        cs, sn = math.cos(theta[c]), math.sin(theta[c])
        p = np.column_stack((cs * x + sn * y, -sn * x + cs * y, z))          # TEME -> PEF (= ITRF, no EOP)
        with np.errstate(invalid="ignore"):
            near = ok & (np.linalg.norm(p - centre, axis=1) <= bs + eff)
        idx = np.nonzero(near)[0]
        if len(idx) == 0:
            continue
        lists = tree.query_ball_point(p[idx], r=eff[idx])
        for ii, lst in zip(idx, lists):
            if not lst:
                continue
            js = np.asarray(lst, dtype=np.int64)
            kf = tau - grp.t[js]
            kr = np.rint(kf)
            valid = (kr >= 0) & (kr <= inp.K) & (np.abs(kf - kr) < 1e-6)
            if not valid.any():
                continue
            js, kr = js[valid], kr[valid]
            d = np.linalg.norm(grp.points[js] - p[ii], axis=1)
            keep = d <= eff[ii]
            if not keep.any():
                continue
            ks_all.append(kr[keep].astype(np.int32))
            os_all.append(np.full(int(keep.sum()), ii, dtype=np.int32))
            ds_all.append(d[keep])
            js_all.append(grp.idx[js[keep]].astype(np.int32))
    t2 = time.perf_counter()
    if ks_all:
        k, o, d, j = (np.concatenate(ks_all), np.concatenate(os_all), np.concatenate(ds_all), np.concatenate(js_all))
        k, o, d, j = _reduce(k, o, d, j, n)
    else:
        k = o = j = np.zeros(0, dtype=np.int32)
        d = np.zeros(0)
    return {"k": k, "o": o, "d": d, "j": j, "err_o": eo.astype(np.int32), "err_tau": taus[ec], "err_g": g_i,
            "sgp4_s": t1 - t0, "screen_s": t2 - t1, "taus": count}


# ─── Engine ───────────────────────────────────────────────────────────────────

class SweepEngine:
    def __init__(self, traj: ProvidedTrajectoryV2, window_start: datetime, window_end: datetime,
                 catalog: list[dict], ingestion: dict, feeds: dict | None = None, no_elements: int | None = None,
                 name: str = "provided-trajectory-v2", propagator: Callable | None = None,
                 radius_model: Any = None, max_age_days: float = MAX_SCREENABLE_TLE_AGE_DAYS):
        self.traj, self.catalog, self.ingestion = traj, catalog, ingestion
        self.model = radius_model or radius_v3()
        self.max_age = float(max_age_days)
        self.feeds, self.no_elements, self.name = feeds or {"groups": [], "since": None}, no_elements, name
        self.w0 = window_start.astimezone(timezone.utc)
        self.w1 = window_end.astimezone(timezone.utc)
        self.K = int(math.floor((self.w1 - self.w0).total_seconds() + 1e-9))
        self.grid, self.r_itrf, self.v_itrf, self.sampling = resample(traj)
        self.t_last = float(self.grid[-1])
        self.conversion = {"frame": "ITRF → TEME (SGP4 convention: GMST82 and polar motion)",
                           **frames.no_eop_bound(float(np.linalg.norm(self.r_itrf, axis=1).max()))}
        # The V1 context at W0 decides the band (same altitude cut for every liftoff) and the freshness gate.
        v1_0, _, _ = to_v1_at_liftoff(traj, self.w0)
        self.ctx0 = prepare_screen(v1_0, catalog, ingestion, name=name, feeds=self.feeds, no_elements=no_elements,
                                   radius_model=self.model, max_age_days=self.max_age)
        self.gated = self.ctx0["result"].get("outcome") == "CANNOT_SCREEN"
        self.band: list[dict] = self.ctx0["band"]
        self.propagator = propagator
        self._prepare_objects()
        self._prepare_groups()
        self.rows = None
        self.err_marks: dict[int, np.ndarray] = {}
        self.stats = {"blocks": 0, "tau_steps": 0, "sgp4_cpu_s": 0.0, "screen_cpu_s": 0.0, "candidate_rows": 0}
        self._acc: list[tuple] = []
        self._acc_rows = 0

    # objects ----------------------------------------------------------------
    def _prepare_objects(self) -> None:
        n_band = len(self.band)
        self.built = np.zeros(n_band, dtype=bool)
        self.epoch = np.full(n_band, np.nan)               # seconds after W0
        for b, rec in enumerate(self.band):
            ep = get_sat_epoch_dt_from_rec(rec)
            if ep is not None:
                self.epoch[b] = (ep - self.w0).total_seconds()
            try:
                satrec_from_record(rec)
                self.built[b] = True
            except Exception:
                pass
        self.unreadable = np.isnan(self.epoch)
        infos = [self.model.info(rec) for rec in self.band]
        self.info = infos
        self.cls = np.array([i.cls for i in infos], dtype=np.int64)
        self.reg = np.array([i.regime for i in infos], dtype=np.int64)
        self.unb = np.array([i.unbounded is not None for i in infos], dtype=bool)
        # Propagated (and screened) objects: build OK and readable epoch (V1 skips matches without an epoch).
        self.ok_b = np.nonzero(self.built & ~self.unreadable)[0]
        # First liftoff index at which the object is decayed (SATCAT date before the liftoff date).
        self.k_decay = np.full(n_band, self.K + 1, dtype=np.int64)
        for b, rec in enumerate(self.band):
            dd = rec.get("decay_date")
            if dd is None:
                continue
            first = datetime(dd.year, dd.month, dd.day, tzinfo=timezone.utc) + timedelta(days=1)   # L.date() > dd
            k = math.ceil((first - self.w0).total_seconds())
            self.k_decay[b] = max(0, min(self.K + 1, k))

    def _prepare_groups(self) -> None:
        frac = np.round(self.grid - np.floor(self.grid), 9)
        self.groups: list[_Group] = []
        for f in np.unique(frac):
            sel = np.nonzero(frac == f)[0]
            t = self.grid[sel]
            self.groups.append(_Group(frac=float(f), t=t, idx=sel, points=self.r_itrf[sel],
                                      m_min=int(math.floor(t.min())), m_max=int(math.floor(t.max())) + self.K))

    def inputs(self) -> SweepInputs:
        keep = ("line1", "line2", "omm", "element_format", "norad_id")
        records = [{k: self.band[b].get(k) for k in keep} for b in self.ok_b]
        jd, fr = jday(self.w0.year, self.w0.month, self.w0.day, self.w0.hour, self.w0.minute,
                      self.w0.second + self.w0.microsecond / 1e6)
        return SweepInputs(records=records, epoch_rel_s=self.epoch[self.ok_b], groups=self.groups,
                           w0_jd=jd, w0_fr=fr, K=self.K, model=self.model, cls=self.cls[self.ok_b],
                           reg=self.reg[self.ok_b], unb=self.unb[self.ok_b], propagator=self.propagator)

    def block_specs(self) -> list[tuple[int, int, int]]:
        specs = []
        for g_i, g in enumerate(self.groups):
            m = g.m_min
            while m <= g.m_max:
                count = min(BLOCK_S, g.m_max - m + 1)
                specs.append((g_i, m, count))
                m += count
        return specs

    # run --------------------------------------------------------------------
    def run(self, workers: int, progress: Callable[[int, int], None] | None = None,
            should_stop: Callable[[], str | None] | None = None) -> None:
        specs = [] if self.gated or len(self.ok_b) == 0 else self.block_specs()
        total = len(specs)
        if progress:
            progress(0, total)
        if workers <= 0:
            _init_worker(self.inputs())
            for i, spec in enumerate(specs):
                reason = should_stop() if should_stop else None
                if reason:
                    raise SweepStopped(reason)
                self._accept(_block(spec))
                if progress:
                    progress(i + 1, total)
        elif specs:
            import multiprocessing as mp

            from backend.plan.workers import new_pool
            pool = new_pool(min(workers, total), initializer=_init_worker, initargs=(self.inputs(),))
            try:
                it = pool.imap_unordered(_block, specs, chunksize=1)
                done = 0
                while done < total:
                    reason = should_stop() if should_stop else None
                    if reason:
                        raise SweepStopped(reason)
                    try:
                        out = it.next(timeout=0.5)
                    except mp.TimeoutError:
                        continue
                    self._accept(out)
                    done += 1
                    if progress:
                        progress(done, total)
            finally:
                pool.terminate()
                pool.join()
        self._finish_rows()

    def _accept(self, out: dict) -> None:
        self.stats["blocks"] += 1
        self.stats["tau_steps"] += out["taus"]
        self.stats["sgp4_cpu_s"] += out["sgp4_s"]
        self.stats["screen_cpu_s"] += out["screen_s"]
        self.stats["candidate_rows"] += len(out["k"])
        if len(out["k"]):
            self._acc.append((out["k"], out["o"], out["d"], out["j"]))
            self._acc_rows += len(out["k"])
            if self._acc_rows > REDUCE_EVERY_ROWS:
                self._compact()
        if len(out["err_o"]):
            grp = self.groups[out["err_g"]]
            for o, tau in zip(out["err_o"], out["err_tau"]):
                kf = tau - grp.t
                kr = np.rint(kf)
                valid = (kr >= 0) & (kr <= self.K) & (np.abs(kf - kr) < 1e-6)
                if valid.any():
                    mark = self.err_marks.setdefault(int(o), np.zeros(self.K + 1, dtype=bool))
                    mark[kr[valid].astype(np.int64)] = True

    def _compact(self) -> None:
        if not self._acc:
            return
        k, o, d, j = (np.concatenate([a[i] for a in self._acc]) for i in range(4))
        self._acc = [_reduce(k, o, d, j, len(self.ok_b))]
        self._acc_rows = len(self._acc[0][0])

    def _finish_rows(self) -> None:
        self._compact()
        if self._acc:
            k, o, d, j = self._acc[0]
        else:
            k = o = j = np.zeros(0, dtype=np.int32)
            d = np.zeros(0)
        b = self.ok_b[o] if len(o) else np.zeros(0, dtype=np.int64)
        alive = k < self.k_decay[b]                       # drop objects decayed by that liftoff date
        self.rows = {"k": k[alive].astype(np.int64), "o": o[alive], "b": b[alive], "d": d[alive], "j": j[alive]}
        self._acc = []
        self._unresolved_matrix()

    # per-liftoff status -------------------------------------------------------
    def _unresolved_matrix(self) -> None:
        """U[c, k]: band object c is in orbit and unresolved at liftoff k (only objects that ever are)."""
        n_band = len(self.band)
        ks = np.arange(self.K + 1)
        ok_index = {int(b): i for i, b in enumerate(self.ok_b)}
        cand, mats = [], []
        for b in range(n_band):
            in_band = ks < self.k_decay[b]
            if not self.built[b] or self.unreadable[b] or self.unb[b]:
                u = np.ones(self.K + 1, dtype=bool)
            else:
                age_final = (ks + self.t_last - self.epoch[b]) / 86400.0
                in_limit = (age_final >= 0.0) & (age_final <= self.max_age)
                u = ((age_final > self.max_age) | (age_final < 0.0)
                     | (in_limit & self.model.capped_vec(self.cls[b], self.reg[b], age_final)))
                mark = self.err_marks.get(ok_index[b])
                if mark is not None:
                    u = u | mark
            u = u & in_band
            if u.any():
                cand.append(b)
                mats.append(u)
        self.u_index = np.full(n_band, -1, dtype=np.int64)
        self.u_index[cand] = np.arange(len(cand))
        self.U = np.array(mats, dtype=bool).reshape(len(cand), self.K + 1)
        self.unresolved_count = self.U.sum(axis=0) if len(cand) else np.zeros(self.K + 1, dtype=np.int64)
        r = self.rows
        ui = self.u_index[r["b"]]
        self.rows["unresolved"] = (ui >= 0) & self.U[np.maximum(ui, 0), r["k"]] if len(cand) else np.zeros(len(r["k"]), bool)
        res = ~self.rows["unresolved"]
        self.close = np.zeros(self.K + 1, dtype=bool)
        self.close[r["k"][res]] = True
        self.low = np.zeros(self.K + 1, dtype=bool)
        self.low[r["k"][~res]] = True
        if self.gated:
            self.verdict = np.full(self.K + 1, "CANNOT_SCREEN", dtype=object)
        else:
            self.verdict = np.where(self.close, "CLOSE_APPROACH",
                                    np.where(self.unresolved_count > 0, "CANNOT_SCREEN", "CLEAR")).astype(object)

    # exact V1 match for one object -------------------------------------------
    @staticmethod
    def _sample_times(timeline):
        dts = [datetime.fromisoformat(p.timestamp) for p in timeline.points]
        parts = [jday(d.year, d.month, d.day, d.hour, d.minute, d.second + d.microsecond / 1e6) for d in dts]
        return dts, np.array([p[0] for p in parts]), np.array([p[1] for p in parts])

    def _radius(self, rec_info, age: float) -> tuple[float, float]:
        """(effective radius, radius reported on the match), as the V1 loop computes them for this model."""
        if isinstance(self.model, RadiusModelV2):
            return effective_screening_radius(age, BASE_RADIUS_KM, "provided")
        r = self.model.radius_km(rec_info, age)
        return r, r

    def _v1_match(self, rec: dict, v1, timeline, times, info) -> ConjunctionMatch | None:
        """V1's own closest sampled approach for this object at this liftoff: same propagation inputs,
        same radius rule, same rounding and the same 'first strictly smaller rounded miss' selection."""
        dts, jd, fr = times
        e, rs, vs = satrec_from_record(rec).sgp4_array(jd, fr)
        tle_dt = get_sat_epoch_dt_from_rec(rec)
        if tle_dt is None:
            return None
        pos = np.array([p.pos_eci_km for p in v1.points])
        rough = np.linalg.norm(pos - rs, axis=1)
        best: ConjunctionMatch | None = None
        for i in np.nonzero((e == 0) & (rough <= 400.0))[0]:          # 400 km > any radius (375 km cap)
            point = v1.points[int(i)]
            dist = float(np.linalg.norm(np.array(point.pos_eci_km, dtype=float) - np.array(rs[i], dtype=float)))
            age = max(0.0, (dts[i] - tle_dt).total_seconds() / 86400.0)
            eff, scaled = self._radius(info, age)
            if dist > eff:
                continue
            miss = round(dist, 3)
            if best is None or miss < best.miss_distance_km:
                rel = float(np.linalg.norm(np.array(point.vel_eci_kms, dtype=float) - np.array(vs[i], dtype=float)))
                best = ConjunctionMatch(
                    norad_id=rec["norad_id"], entity_name=rec.get("name"),
                    trajectory_timestamp=timeline.points[int(i)].timestamp, t_sec=point.t_sec,
                    miss_distance_km=miss, relative_velocity_km_s=round(rel, 3), risk_level=risk_level(dist),
                    tle_age_days=round(age, 1), screening_radius_km=round(scaled, 1))
        return best

    def detail(self, k: int) -> dict:
        """The V1-shaped result for liftoff W0 + k seconds (equal to the single V1-path screen)."""
        if not 0 <= k <= self.K:
            raise ValueError("liftoff outside the swept window")
        liftoff = self.w0 + timedelta(seconds=k)
        v1, sampling, conversion = to_v1_at_liftoff(self.traj, liftoff)
        ctx = prepare_screen(v1, self.catalog, self.ingestion, name=self.name, feeds=self.feeds,
                             no_elements=self.no_elements, radius_model=self.model, max_age_days=self.max_age)
        if ctx["result"].get("outcome") == "CANNOT_SCREEN":
            return decorate_v2(ctx["result"], self.traj, liftoff, sampling, conversion)
        timeline, culled = ctx["timeline"], ctx["band"]
        final_dt = datetime.fromisoformat(timeline.points[-1].timestamp)
        stale, future, unreadable = classify_catalog_epochs(culled, final_dt, self.max_age)
        infos, cannot_bound, capped = (classify_radius_status(culled, final_dt, self.model, self.max_age)
                                       if not isinstance(self.model, RadiusModelV2) else ({}, [], []))
        culled_norads = {rec["norad_id"] for rec in culled}
        ok_index = {int(b): i for i, b in enumerate(self.ok_b)}
        unprop = set()
        for b, rec in enumerate(self.band):
            if rec["norad_id"] not in culled_norads:
                continue
            if not self.built[b]:
                unprop.add(rec["norad_id"])
            elif b in ok_index:
                mark = self.err_marks.get(ok_index[b])
                if mark is not None and mark[k]:
                    unprop.add(rec["norad_id"])
        sel = self.rows["k"] == k
        matches = []
        times = self._sample_times(timeline)
        for b in self.rows["b"][sel]:
            rec = self.band[int(b)]
            if rec["norad_id"] not in culled_norads:
                continue
            m = self._v1_match(rec, v1, timeline, times, self.info[int(b)])
            if m is not None:
                matches.append(m)
        matches.sort(key=lambda m: m.miss_distance_km)
        report = finalize_report(
            timeline=timeline, catalog_count=len(ctx["in_orbit"]), culled_catalog=culled,
            sampled_count=len(timeline.points), matches=matches, complete_propagation=not unprop,
            stale_norads=stale, future_epoch_norads=future, unreadable_epoch_norads=unreadable, unpropagated=unprop,
            cannot_bound_norads=cannot_bound, radius_cap_norads=capped)
        result = finish_screen(ctx, report)
        result = decorate_v2(result, self.traj, liftoff, sampling, conversion)
        result["engine"] = "sweep engine (Earth-fixed formulation), single liftoff"
        return result

    def k_of(self, liftoff: datetime) -> int:
        k = (liftoff.astimezone(timezone.utc) - self.w0).total_seconds()
        if abs(k - round(k)) > 1e-6:
            raise ValueError("liftoff must be a whole number of seconds after the window start")
        return int(round(k))

    # window summary --------------------------------------------------------------
    def _relvel(self, b: int, j: int, k: int) -> float | None:
        rec = self.band[b]
        liftoff = self.w0 + timedelta(seconds=k)
        t = float(self.grid[j])
        _, v_t = frames.teme_from_itrf(liftoff, t, self.r_itrf[j], self.v_itrf[j])
        when = liftoff + timedelta(seconds=t)
        jd, fr = jday(when.year, when.month, when.day, when.hour, when.minute, when.second + when.microsecond / 1e6)
        e, _rs, vs = satrec_from_record(rec).sgp4(jd, fr)
        return None if e != 0 else round(float(np.linalg.norm(v_t[0] - np.array(vs))), 3)

    def _object_entry(self, b: int, d: float, k: int, j: int, seconds: int) -> dict:
        rec = self.band[b]
        t = float(self.grid[j])
        age = max(0.0, (k + t - self.epoch[b]) / 86400.0)
        eff, _ = self._radius(self.info[b], age)
        return {"norad_id": rec["norad_id"], "name": rec.get("name"), "object_type": rec.get("object_type"),
                "min_miss_km": round(float(d), 3), "at_liftoff_utc": _iso(self.w0 + timedelta(seconds=int(k))),
                "at_t_sec": t, "relative_velocity_km_s": self._relvel(b, j, int(k)),
                "element_age_days": round(age, 1), "radius_km": round(eff, 1), "liftoff_seconds": int(seconds)}

    def _intervals(self, mask: np.ndarray, rows_sel: np.ndarray) -> tuple[list[dict], int]:
        if not mask.any():
            return [], 0
        edges = np.diff(np.r_[0, mask.astype(np.int8), 0])
        starts, ends = np.nonzero(edges == 1)[0], np.nonzero(edges == -1)[0] - 1
        r = self.rows
        k_all, b_all, d_all, j_all = r["k"][rows_sel], r["b"][rows_sel], r["d"][rows_sel], r["j"][rows_sel]
        out = []
        for s, e in zip(starts[:INTERVAL_LIST_CAP], ends[:INTERVAL_LIST_CAP]):
            inside = (k_all >= s) & (k_all <= e)
            kb, bb, db, jb = k_all[inside], b_all[inside], d_all[inside], j_all[inside]
            objects = []
            for b in np.unique(bb):
                m = bb == b
                i = int(np.argmin(db[m]))
                objects.append((float(db[m][i]), int(b), int(kb[m][i]), int(jb[m][i]), int(len(np.unique(kb[m])))))
            objects.sort()
            out.append({"start_utc": _iso(self.w0 + timedelta(seconds=int(s))),
                        "end_utc": _iso(self.w0 + timedelta(seconds=int(e))),
                        "liftoff_seconds": int(e - s + 1), "objects_total": len(objects),
                        "objects": [self._object_entry(b, d, k, j, n) for d, b, k, j, n in objects[:OBJECTS_PER_INTERVAL_CAP]]})
        return out, len(starts)

    def _top_objects(self, rows_sel: np.ndarray) -> list[dict]:
        r = self.rows
        b_all, k_all, d_all, j_all = r["b"][rows_sel], r["k"][rows_sel], r["d"][rows_sel], r["j"][rows_sel]
        stats = []
        for b in np.unique(b_all):
            m = b_all == b
            i = int(np.argmin(d_all[m]))
            stats.append((int(len(np.unique(k_all[m]))), float(d_all[m][i]), int(b), int(k_all[m][i]), int(j_all[m][i])))
        stats.sort(key=lambda s: (-s[0], s[1]))
        return [self._object_entry(b, d, k, j, n) for n, d, b, k, j in stats[:TOP_OBJECTS_CAP]]

    def closest_per_second(self, resolved: bool = True) -> tuple[list, list, dict]:
        """Per liftoff second: the closest sampled approach (km, engine distance) and its NORAD id, by resolved
        objects inside their radius (resolved=True) or by unresolved objects within the listing radius
        (resolved=False, the low-confidence row), and counts per strip tier. None where nothing is inside."""
        r = self.rows
        res = ~r["unresolved"] if resolved else r["unresolved"]
        k, d, b = r["k"][res], r["d"][res], r["b"][res]
        dist: list = [None] * (self.K + 1)
        norad: list = [None] * (self.K + 1)
        if len(k):
            order = np.lexsort((d, k))
            ks = k[order]
            first = np.ones(len(ks), dtype=bool)
            first[1:] = ks[1:] != ks[:-1]
            for i in order[first]:
                dist[int(k[i])] = round(float(d[i]), 3)
                norad[int(k[i])] = self.band[int(b[i])]["norad_id"]
        tiers = {"under_10_km": 0, "10_to_25_km": 0, "25_km_to_radius": 0, "none_inside_radius": 0}
        for v in dist:
            if v is None:
                tiers["none_inside_radius"] += 1
            elif v < 10.0:
                tiers["under_10_km"] += 1
            elif v < 25.0:
                tiers["10_to_25_km"] += 1
            else:
                tiers["25_km_to_radius"] += 1
        return dist, norad, tiers

    def summary(self) -> dict:
        total = self.K + 1
        closest_km, closest_norad, closest_tiers = self.closest_per_second()
        low_km, low_norad, low_tiers = self.closest_per_second(resolved=False)
        runs: list = []
        for v in self.verdict:
            if runs and runs[-1][0] == v:
                runs[-1][1] += 1
            else:
                runs.append([v, 1])
        lookup: dict = {}
        by_norad = {rec["norad_id"]: (b, rec) for b, rec in enumerate(self.band)}
        for n in {x for x in closest_norad + low_norad if x is not None}:
            b, rec = by_norad[n]
            lookup[str(n)] = {"name": rec.get("name"), "object_type": rec.get("object_type"),
                              "unbounded": self.info[b].unbounded}
        counts = {v: int((self.verdict == v).sum()) for v in ("CLOSE_APPROACH", "CANNOT_SCREEN", "CLEAR")}
        res_rows = ~self.rows["unresolved"]
        blocked, blocked_total = self._intervals(self.close & (self.verdict == "CLOSE_APPROACH"), res_rows)
        low, low_total = self._intervals(self.low, ~res_rows)
        # Window-level unresolved list: every object unresolved at any liftoff in the window.
        report_like = _UnionReport()
        for c, b in enumerate(np.nonzero(self.u_index >= 0)[0]):
            norad = self.band[b]["norad_id"]
            if not self.built[b]:
                report_like.unpropagated_norads.append(norad)
            elif self.unreadable[b]:
                report_like.unreadable_epoch_norads.append(norad)
            else:
                age_end = (self.K + self.t_last - self.epoch[b]) / 86400.0
                age_start = (self.t_last - self.epoch[b]) / 86400.0
                if self.unb[b]:
                    report_like.cannot_bound_norads.append(norad)
                elif self.model.capped_vec(self.cls[b], self.reg[b], np.array([min(age_end, self.max_age)]))[0] \
                        and age_start <= self.max_age:
                    report_like.radius_cap_norads.append(norad)
                if age_end > self.max_age:
                    report_like.stale_norads.append(norad)
                if age_start < 0.0:
                    report_like.future_epoch_norads.append(norad)
                if self.err_marks.get(int(np.nonzero(self.ok_b == b)[0][0])) is not None:
                    report_like.unpropagated_norads.append(norad)
        at_end = self.w1 + timedelta(seconds=self.t_last)
        unresolved = [] if self.gated else unresolved_objects(report_like, self.band, at_end, self.feeds,
                                                              self.max_age, self.model)
        fraction = counts["CLOSE_APPROACH"] / total
        if self.gated:
            outcome = "CANNOT_SCREEN"
            statement = self.ctx0["result"]["statement"]
        else:
            outcome = ("CLEAR" if counts["CLEAR"] == total else
                       "CANNOT_SCREEN" if counts["CANNOT_SCREEN"] else "CLOSE_APPROACH")
            statement = (f"Screened {total:,} liftoff time(s) at 1-s steps from {_iso(self.w0)} to {_iso(self.w1)}. "
                         f"Approaches inside the screening radius by objects with element sets ≤ {self.max_age:g} days old: "
                         f"{counts['CLOSE_APPROACH']:,} liftoff time(s) ({100.0 * fraction:.1f} %), in "
                         f"{blocked_total:,} interval(s).")
            if counts["CANNOT_SCREEN"]:
                statement += (f" {counts['CANNOT_SCREEN']:,} other liftoff time(s) cannot be CLEAR because "
                              f"unresolved objects are in the altitude band.")
            if counts["CLEAR"]:
                statement += (f" {counts['CLEAR']:,} liftoff time(s): no qualifying encounter in the available "
                              "catalogue at this sampling resolution.")
        return {
            "format": "v2-sweep",
            "label": PLANNING_LABEL,
            "warning": CONJUNCTION_ASSESSMENT_WARNING,
            "synthetic": self.traj.source.synthetic,
            "synthetic_banner": SYNTHETIC_BANNER if self.traj.source.synthetic else None,
            "fixed_azimuth_assumption": FIXED_AZIMUTH_ASSUMPTION,
            "launch_site": self.traj.launch_site.model_dump(),
            "valid_liftoff_window_utc": {"start": _iso(self.traj.valid_liftoff_window_utc.start),
                                         "end": _iso(self.traj.valid_liftoff_window_utc.end)},
            "window_utc": {"start": _iso(self.w0), "end": _iso(self.w1)},
            "liftoff_step_s": 1, "liftoff_times": total,
            "sampling": self.sampling, "frame_conversion": self.conversion, "radius_model": self.model.label,
            "radius_model_name": self.model.name, "max_element_age_days": self.max_age,
            "freshness": self.ctx0["freshness"],
            "window_outcome": outcome, "window_statement": statement,
            "liftoff_seconds": counts, "fraction_close_approach": round(fraction, 6),
            "blocked_intervals_total": blocked_total, "blocked_intervals": blocked,
            "low_confidence_intervals_total": low_total, "low_confidence_intervals": low,
            "low_confidence_note": ("Approaches by unresolved objects (element sets older than 14 days, or otherwise "
                                    "unresolved): low confidence; they never set a verdict on their own."),
            "top_close_approach_objects": self._top_objects(res_rows),
            "closest_approach_per_second": {
                "note": ("Per liftoff second from the window start: closest sampled approach (km) by an object with an "
                         "element set ≤ 14 days old, inside its screening radius; null where none is inside. Engine "
                         "distance; the per-liftoff detail gives the V1 value."),
                "km": closest_km, "norad_id": closest_norad, "tiers": closest_tiers},
            "low_confidence_closest_per_second": {
                "note": ("Per liftoff second: closest sampled approach (km) by an UNRESOLVED object (stale, manoeuvring "
                         "or drag-affected, or radius over 300 km) within the 75 km listing radius; low confidence, "
                         "never blocking; null where none."),
                "km": low_km, "norad_id": low_norad, "tiers": low_tiers},
            "verdict_runs": runs,
            "objects_lookup": lookup,
            "unresolved_total": len(unresolved), "unresolved": unresolved[:500],
            "unresolved_banner": cannot_be_clear_banner(unresolved, self.max_age),
            "unresolved_by_category": category_counts(unresolved),
            "not_screened_note": self.ctx0["result"].get("not_screened_note"),
            "objects_screened": len(self.band),
            "track": chart_data.track_from_itrf(self.grid, self.r_itrf, self.v_itrf),
            "heatmap": chart_data.heatmap(self.rows["k"], self.rows["j"], self.rows["d"], self.rows["unresolved"],
                                          total, self.grid),
            "engine": {**self.stats, "sgp4_cpu_s": round(self.stats["sgp4_cpu_s"], 1),
                       "screen_cpu_s": round(self.stats["screen_cpu_s"], 1)},
        }


class _UnionReport:
    """The fields of a ConjunctionReport that unresolved_objects() reads, for the whole window."""
    def __init__(self):
        self.stale_norads: list[int] = []
        self.future_epoch_norads: list[int] = []
        self.unreadable_epoch_norads: list[int] = []
        self.unpropagated_norads: list[int] = []
        self.cannot_bound_norads: list[int] = []
        self.radius_cap_norads: list[int] = []
