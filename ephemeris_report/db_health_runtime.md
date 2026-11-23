# Ephemeris database health report
_generated 2026-10-17 20:13 UTC_

## Flags
- **WARN** - newest TLE is 59.1 h old - ingestion may be stalled
- **WARN** - only 0% of objects with a TLE have one from the last 3 days
- **WARN** - 52139 of 70980 entities have no TLE (see 2b)
- **WARN** - malformed TLE rows exist (see 3b)
- **WARN** - 982 entities have NORAD ids above 99999 (cannot be stored as classic TLEs)
- **WARN** - 72 of 75 maneuver alerts were measured over < 12 h gaps (likely TLE noise)
- **INFO** - 171 objects have only TLEs older than 30 days (the patched Machine tab will exclude them: decayed or no longer tracked)

## Details

### Environment
- database `ephemeris` (519 MB), PostgreSQL 16.4 (Debian 16.4-1.pgdg110+2) on x86_64-pc-linux-gnu
- checked at 2026-10-17 20:13 UTC

### 1. Tables (approx rows, size)
| table_name | approx_rows | size |
|---|---|---|
| tle_history | 0 | 388 MB |
| alerts | 0 | 40 MB |
| entities | 0 | 36 MB |
| satcat_staging | 0 | 24 MB |
| audit_log | 0 | 7296 kB |
| spatial_ref_sys | 0 | 7144 kB |
| entities_v2 | 0 | 3360 kB |
| pagc_rules | 0 | 856 kB |
| pagc_lex | 0 | 336 kB |
| pagc_gaz | 0 | 128 kB |
| street_type_lookup | 0 | 128 kB |
| state_lookup | 0 | 104 kB |
| loader_lookuptables | 0 | 64 kB |
| launches | 0 | 64 kB |
| launch_subscriptions | 0 | 48 kB |
| addrfeat | 0 | 48 kB |
| users | 0 | 48 kB |
| direction_lookup | 0 | 40 kB |
| secondary_unit_lookup | 0 | 40 kB |
| edges | 0 | 40 kB |
| faces | 0 | 40 kB |
| state | 0 | 40 kB |
| launch_conjunctions | 0 | 32 kB |
| featnames | 0 | 32 kB |
| cases | 0 | 32 kB |

_(25 more rows not shown)_

### 1b. Columns of the tables the Machine tab and anomaly engine use
| table_name | columns |
|---|---|
| alerts | id bigint, entity_id bigint, related_entity_id bigint, rule text, trigger_value double precision, threshold_value double precision, detail jsonb, created_at timestamp with time zone, status text |
| case_alerts | case_id bigint, alert_id bigint |
| cases | id bigint, title text, status text, created_by text, created_at timestamp with time zone, updated_at timestamp with time zone, notes text |
| entities | id bigint, norad_id integer, name text, object_type text, country text, launch_date date, first_seen timestamp with time zone, last_seen timestamp with time zone, metadata jsonb, ops_status_code character varying, satcat_object_type character varying, satcat_updated_at timestamp with time zone, object_type_prev character varying, decay_date date |
| launches | id bigint, launch_library_id text, name text, provider text, vehicle text, net timestamp with time zone, status text, pad_location text, entity_id bigint, fetched_at timestamp with time zone, raw_payload jsonb |
| tle_history | id bigint, entity_id bigint, epoch timestamp with time zone, line1 text, line2 text, inclination_deg double precision, eccentricity double precision, raan_deg double precision, arg_perigee_deg double precision, mean_anomaly_deg double precision, mean_motion_rev_per_day double precision, bstar double precision, apogee_km double precision, perigee_km double precision, source text, fetched_at timestamp with time zone, raw_payload jsonb |

### 1c. Indexes and unique constraints
| tablename | indexname | indexdef |
|---|---|---|
| alerts | alerts_pkey | CREATE UNIQUE INDEX alerts_pkey ON public.alerts USING btree (id) |
| alerts | idx_alerts_entity | CREATE INDEX idx_alerts_entity ON public.alerts USING btree (entity_id, created_at DESC) |
| case_alerts | case_alerts_pkey | CREATE UNIQUE INDEX case_alerts_pkey ON public.case_alerts USING btree (case_id, alert_id) |
| cases | cases_pkey | CREATE UNIQUE INDEX cases_pkey ON public.cases USING btree (id) |
| entities | entities_norad_id_key | CREATE UNIQUE INDEX entities_norad_id_key ON public.entities USING btree (norad_id) |
| entities | entities_pkey | CREATE UNIQUE INDEX entities_pkey ON public.entities USING btree (id) |
| entities | idx_entities_last_seen | CREATE INDEX idx_entities_last_seen ON public.entities USING btree (last_seen) |
| entities | idx_entities_object_type | CREATE INDEX idx_entities_object_type ON public.entities USING btree (object_type) |
| tle_history | idx_tle_entity_epoch | CREATE INDEX idx_tle_entity_epoch ON public.tle_history USING btree (entity_id, epoch DESC) |
| tle_history | idx_tle_fetched_at | CREATE INDEX idx_tle_fetched_at ON public.tle_history USING btree (fetched_at DESC) |
| tle_history | tle_history_entity_id_epoch_key | CREATE UNIQUE INDEX tle_history_entity_id_epoch_key ON public.tle_history USING btree (entity_id, epoch) |
| tle_history | tle_history_pkey | CREATE UNIQUE INDEX tle_history_pkey ON public.tle_history USING btree (id) |

### 2a. Catalog coverage and freshness (your queries 1-3)
Age = time since the newest TLE of each object. The Machine tab refuses a catalog whose newest TLE is older than 72 h and ignores objects older than 30 days.
| entities | with_any_tle | fresh_1d | fresh_3d | fresh_7d | older_30d | age_days_p50_p90_p99_max | newest_tle_age_hours |
|---|---|---|---|---|---|---|---|
| 70980 | 18841 | 0 | 1 | 18143 | 171 | [3.718, 4.411, 29.249, 95.065] | 59.1372425208333333 |

### 2b. Entities by type: with / without a TLE, and fresh in 3 days
| object_type | entities | no_tle | fresh_3d |
|---|---|---|---|
| debris | 35911 | 33197 | 0 |
| payload | 27973 | 11872 | 1 |
| rocket_body | 6931 | 6905 | 0 |
| unknown | 165 | 165 | 0 |

### 2c. Latest-TLE perigee altitude distribution (which objects a launch corridor can meet)
| <200 km | 200-400 | 400-600 | 600-1000 | 1000-2000 | 2000-35000 | >35000 |
|---|---|---|---|---|---|---|
| 52 | 1157 | 12095 | 3563 | 1189 | 202 | 583 |

### 3a. TLEs per day by epoch, last 21 days (gaps = ingestion outages)
| day | tles | objects |
|---|---|---|
| 2026-10-15 | 1 | 1 |
| 2026-10-14 | 13323 | 13323 |
| 2026-10-13 | 18742 | 16290 |
| 2026-10-12 | 2905 | 2897 |
| 2026-10-11 | 302 | 300 |
| 2026-10-10 | 164 | 163 |
| 2026-10-09 | 140 | 140 |
| 2026-10-08 | 78 | 78 |
| 2026-10-07 | 37 | 37 |
| 2026-10-06 | 54 | 54 |
| 2026-10-05 | 39 | 39 |
| 2026-10-04 | 26 | 26 |
| 2026-10-03 | 17 | 17 |
| 2026-10-02 | 25 | 25 |
| 2026-10-01 | 16 | 16 |
| 2026-09-30 | 11 | 11 |
| 2026-09-29 | 9 | 9 |
| 2026-09-28 | 5 | 5 |
| 2026-09-27 | 4 | 4 |
| 2026-09-26 | 2 | 2 |

### 3a2. Rows ingested per day by `fetched_at` (real ingestion activity)
| day | rows |
|---|---|
| 2026-10-14 | 17294 |
| 2026-10-13 | 18636 |

### 3b. TLE text integrity
| rows | null_lines | bad_length | bad_prefix | line1_line2_id_mismatch |
|---|---|---|---|---|
| 601068 | 0 | 1 | 0 | 0 |

### 3c. Duplicates and identifier problems
norad_above_99999 matters: classic 2-line TLEs cannot hold 6-digit catalog numbers. Those objects need the OMM/JSON feed.
| duplicate_entity_epoch | entities_null_norad | norad_above_99999 | duplicate_norad_entities | tle_vs_entity_norad_mismatch |
|---|---|---|---|---|
| 0 | 0 | 982 | 0 | 0 |

### 4a. TLE history depth per object (needed to measure each object's own prediction error)
| objects | ge5_tles | ge10_tles | ge30_tles | tles_last30d_p10_p50_p90 | oldest_epoch | newest_epoch |
|---|---|---|---|---|---|---|
| 18841 | 18759 | 18441 | 14780 | [2, 3, 3] | 2026-07-01 00:00 | 2026-10-15 09:05 |

### 4b. Spacing between consecutive TLEs, last 30 days (hours)
| pairs | spacing_h_p10_p50_p90 |
|---|---|
| 32758 | [20.32, 32.042, 597.167] |

### 5. Derived orbital columns (used by the anomaly engine)
| rows | null_inclination_deg | null_perigee_km | null_apogee_km | null_eccentricity | null_mean_motion_rev_per_day | perigee_above_apogee | mean_motion_out_of_range |
|---|---|---|---|---|---|---|---|
| 601068 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

### 6a. Spot-check of well-known objects
| norad_id | name | tles | newest_epoch | age_h | tles_30d |
|---|---|---|---|---|---|
| 20580 | HST | 35 | 2026-10-13 14:56 | 101.3 | 3 |
| 25544 | ISS (ZARYA) | 42 | 2026-10-13 19:43 | 96.5 | 3 |
| 25994 | TERRA | 41 | 2026-10-14 07:28 | 84.8 | 3 |
| 27424 | AQUA | 38 | 2026-10-14 06:30 | 85.7 | 3 |
| 48274 | CSS (TIANHE) | 38 | 2026-10-14 06:49 | 85.4 | 3 |

### 6b. ISS: last 14 TLEs (reboosts show as perigee/apogee steps - the benchmark for maneuver detection)
| epoch | inclination_deg | perigee_km | apogee_km |
|---|---|---|---|
| 2026-10-13 19:43 | 51.633 | 415.511 | 424.634 |
| 2026-10-13 02:41 | 51.632 | 415.527 | 424.67 |
| 2026-09-18 18:54 | 51.631 | 415.877 | 422.439 |
| 2026-09-17 04:12 | 51.631 | 415.947 | 422.493 |
| 2026-09-16 03:25 | 51.631 | 415.924 | 422.595 |
| 2026-09-15 21:14 | 51.631 | 415.927 | 422.619 |
| 2026-09-09 10:24 | 51.63 | 416.116 | 422.844 |
| 2026-09-09 04:13 | 51.629 | 416.09 | 422.875 |
| 2026-08-27 12:44 | 51.633 | 412.485 | 422.977 |
| 2026-08-27 03:27 | 51.633 | 412.518 | 422.98 |
| 2026-08-27 03:27 | 51.633 | 412.518 | 422.98 |
| 2026-08-26 11:58 | 51.633 | 412.508 | 423.047 |
| 2026-08-16 13:36 | 51.633 | 413.128 | 423.471 |
| 2026-08-16 04:19 | 51.633 | 413.146 | 423.479 |

### 7a. Alerts by rule
'latest' per rule shows whether each background loop (anomaly 12 h, conjunction 6 h) is alive.
| rule | total | last_7d | last_30d | objects | latest |
|---|---|---|---|---|---|
| catalog_gap | 37554 | 827 | 1170 | 18835 | 2026-10-14 17:10 |
| orbit_decay_anomaly | 2353 | 70 | 119 | 1967 | 2026-10-14 17:10 |
| conjunction_risk | 127 | 24 | 37 | 10 | 2026-10-14 17:14 |
| maneuver_detected | 75 | 1 | 1 | 65 | 2026-10-14 17:10 |
| co_orbital_proximity | 2 | 0 | 0 | 1 | 2026-08-14 11:10 |

### 7b. Maneuver alerts per day, last 30 days (floods = noisy detector)
| day | maneuver_alerts | objects |
|---|---|---|
| 2026-10-14 | 1 | 1 |

### 7c. Objects with the most maneuver alerts, last 30 days
| norad_id | name | alerts |
|---|---|---|
| 38332 | VINASAT-2 | 1 |

### 7d. Maneuver alert quality: size of the signal and the gap it was measured over
Short gaps and tiny angle changes mean TLE noise, not maneuvers (defect D-28).
| alerts | inc_rate_deg_day_p50_p90_p99 | measured_over_lt_12h | inc_change_below_0p01deg |
|---|---|---|---|
| 75 | [0.14, 0.284, 0.393] | 72 | 10 |

### 7e. Alert status
| status | alerts |
|---|---|
| open | 40107 |
| acknowledged | 4 |

### 8a. Cases by creator and status
| created_by | status | cases |
|---|---|---|
| alice | under_review | 1 |

### 8b. Cases with no linked alerts (what /public/delete-mock would delete) and Plan-Fuse cases
| cases_without_alerts | plan_fuse_cases | plan_fuse_without_alerts |
|---|---|---|
| 0 | 0 | 0 |

### 9. Launches table
| launches | upcoming | latest_net |
|---|---|---|
| 0 | 0 | - |

### 10. TLE quality probe (latest TLE per object, sample of up to 30000)
- checksum failures: **0** of 18841
- unparsable by sgp4: **0**

| propagated | objects | sgp4_errors | error_share |
|---|---|---|---|
| at epoch | 18841 | 0 | 0.00% |
| epoch + 3 d | 18841 | 29 | 0.15% |
| epoch + 7 d | 18841 | 49 | 0.26% |
| epoch + 14 d | 18841 | 99 | 0.53% |
