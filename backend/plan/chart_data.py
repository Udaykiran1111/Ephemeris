"""Compact data for the Plan tab charts (S5 phase 4). Additive result fields only; nothing here changes a verdict.

* track(...): at most TRACK_POINTS samples of the screened trajectory: T+ (s), geodetic latitude/longitude (deg,
  WGS-84), altitude (km) and inertial speed (km/s). V1/OEM: from the TEME states, rotated to Earth-fixed with GMST82
  (no polar motion, < 20 m); V2: from the Earth-fixed states it was given.
* heatmap(...): the V2 sweep's closest sampled approach per (liftoff-second bin, T+ bin) cell, at most
  HEAT_ROWS x HEAT_COLS cells, split into resolved objects (inside their radius) and unresolved ones (low confidence).
"""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np

from backend.plan import frames
from backend.plan.geodesy import ecef_to_geodetic

TRACK_POINTS = 400
HEAT_ROWS, HEAT_COLS = 120, 60
OMEGA = frames.OMEGA_EARTH


def _pick(n: int, cap: int) -> np.ndarray:
    return np.unique(np.linspace(0, n - 1, min(n, cap)).round().astype(int))


def _rows(t, r_ecef, speed) -> list[dict]:
    out = []
    for ti, (x, y, z), s in zip(t, r_ecef, speed):
        lat, lon, h = ecef_to_geodetic(float(x), float(y), float(z))
        out.append({"t": round(float(ti), 1), "lat": round(lat, 3), "lon": round(lon, 3),
                    "alt_km": round(h, 1), "speed_kms": round(float(s), 4)})
    return out


def track_from_teme(epoch: datetime, t_sec, r_teme, v_teme) -> list[dict]:
    t = np.asarray(t_sec, dtype=float)
    idx = _pick(len(t), TRACK_POINTS)
    t, r, v = t[idx], np.asarray(r_teme, float)[idx], np.asarray(v_teme, float)[idx]
    r_e, _ = frames.itrf_from_teme(epoch, t, r, v)
    return _rows(t, r_e, np.linalg.norm(v, axis=1))


def track_from_itrf(t_sec, r_itrf, v_itrf) -> list[dict]:
    t = np.asarray(t_sec, dtype=float)
    idx = _pick(len(t), TRACK_POINTS)
    t, r, v = t[idx], np.asarray(r_itrf, float)[idx], np.asarray(v_itrf, float)[idx]
    v_in = v + np.column_stack((-OMEGA * r[:, 1], OMEGA * r[:, 0], np.zeros(len(r))))   # Earth-fixed -> inertial
    return _rows(t, r, np.linalg.norm(v_in, axis=1))


def heatmap(k, j, d, unresolved, liftoff_seconds: int, t_grid) -> dict:
    """Sparse grid of the minimum distance per cell. k: liftoff second index, j: T+ sample index."""
    t_grid = np.asarray(t_grid, dtype=float)
    span_t = float(t_grid[-1]) if len(t_grid) else 0.0
    kb = max(1, math.ceil(liftoff_seconds / HEAT_ROWS))
    tb = max(1.0, math.ceil(span_t / HEAT_COLS)) if span_t else 1.0
    k, j, d = np.asarray(k, dtype=np.int64), np.asarray(j, dtype=np.int64), np.asarray(d, dtype=float)
    u = np.asarray(unresolved, dtype=bool)
    rows, cols = math.ceil(liftoff_seconds / kb), int(span_t // tb) + 1
    grid = np.full((rows, cols, 2), np.inf)
    if len(k):
        np.minimum.at(grid, (np.minimum(k // kb, rows - 1), np.minimum((t_grid[j] // tb).astype(np.int64), cols - 1),
                             u.astype(np.int64)), d)
    a, b, c = np.nonzero(np.isfinite(grid))
    cells = [[int(x), int(y), round(float(grid[x, y, z]), 2), int(z)] for x, y, z in zip(a, b, c)]
    return {
        "note": ("Closest sampled approach per cell (liftoff-second bin x T+ bin). Resolved objects inside their "
                 "screening radius; unresolved objects (low confidence) within the 75 km listing radius. Empty cells: "
                 "nothing inside."),
        "liftoff_bin_s": kb, "t_bin_s": tb,
        "rows": rows, "cols": cols, "cells": cells,
    }
