# ISS "duplicate" element set (2026-12-04 22:34:13): read-only finding

Checked 2026-12-06 with read-only SQL (`default_transaction_read_only = on`). No row was changed.

## The two rows (entity 1, NORAD 25544)

| | row 1438292 | row 1457537 |
|---|---|---|
| stored `epoch` (UTC) | 22:34:13.069921 | 22:34:13.069076 |
| OMM `EPOCH` string | 22:34:13.069920 | 22:34:13.069056 |
| source / format | celestrak / OMM | celestrak / OMM |
| feed, ingestion run | `active`, normalize row 492 (run 062f96d9…) | `active`, normalize row 507 (run 29abf58e…) |
| fetched_at | 2026-12-05 07:37:47 UTC | 2026-12-05 11:00:41 UTC |
| `ELEMENT_SET_NO` / `REV_AT_EPOCH` | 999 / 59822 | 999 / 59822 |
| md5(omm) = md5(raw_payload) | dca82c28… | 50d81e96… |

**Not identical.** Four OMM fields differ, all in the last digits:

| Field | Row 1438292 | Row 1457537 |
|---|---|---|
| `EPOCH` | .069920 | .069056 (0.864 ms earlier) |
| `MEAN_MOTION` | 15.49720823 | 15.49720822 |
| `ECCENTRICITY` | 0.00073251 | 0.0007325 |
| `BSTAR` | 0.0001389626 | 0.00013896 |

Everything else is equal. 0.864 ms is exactly one step of the TLE epoch's 8-decimal day fraction, and the
second row has TLE-precision eccentricity and B\*. So CelesTrak republished the **same element set** (same set
number and revolution) in a second precision a few hours later. Physically the two differ by metres.

## Should the unique key have stopped it?

No. `tle_history_entity_id_epoch_key (entity_id, epoch)` only rejects an *identical* epoch, and these epochs
differ by 845 µs. The key works as defined. It is the wrong identity for "the same element set" when the
publisher changes the precision.

## How common (all of `tle_history`, pairs with epochs within 2 ms for one object)

| Formats | Pairs | Same set no. and rev | Fetched |
|---|---:|---:|---|
| OMM / OMM (staged pipeline) | 29,955 | 29,953 | 2026-11-24 → 2026-12-06 |
| TLE / TLE (legacy loaders) | 13,888 | n/a | 2026-08-02 → 2026-10-14 |
| TLE / OMM | 177 | n/a | 2026-11-23 → 2026-11-24 |

44,020 pairs over 14,826 objects; the largest gap is 1.73 ms. It is systematic, not an ISS one-off.

## Effect

- **Small but real.** History stores the same set twice: about 30,000 extra OMM rows since 2026-11-24, at about 1.2 kB each.
- History charts and history counts show a double point.
- "Newest set" picks either copy, which changes positions by metres only.
- No rate blows up: the maneuver detector only compares sets ≥ 1 h apart (`backend/anomaly.py`).

A side note: the stored `epoch` comes from the SGP4 Julian date (float). It can differ from the OMM `EPOCH` string by up to about 20 µs (row 1457537: .069076 vs .069056). This is harmless; the comparison above uses both.

## Proposed fix (not applied; needs approval)

In the pipeline's normalize stage, skip an incoming OMM row as a **republished duplicate** when the same entity
already has a row with:
- `|epoch difference| ≤ 2 ms`, and
- the same `ELEMENT_SET_NO` and `REV_AT_EPOCH`.

Count it in the run's `detail` (for example `duplicates_republished`), and add a test with these two OMMs.

- **No schema change.**
- **Existing rows stay untouched** (standing rule: rows are never modified or deleted).
- Read paths that should show one point per set (history charts) can collapse pairs the same way.
