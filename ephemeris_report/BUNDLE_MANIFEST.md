# Ephemeris Report Bundle Manifest

**Bundle created:** 2026-11-18 (Asia/Kolkata)  
**Source:** `D:\Downloads\ephemeris1\arectretrue`  
**Purpose:** portable download bundle of all preserved audit reports, validation reports, offline fixtures/tests, and read-only audit helpers. The source reports are retained unchanged in `arectretrue/`.

## Start here

1. Read [ephemrisreport.md](ephemrisreport.md) for the end-to-end knowledge graph, edit ledger, diagrams, present stop point, and next safe actions.
2. Read [PHASE2B_SCIENTIFIC_VALIDATION.md](PHASE2B_SCIENTIFIC_VALIDATION.md) for the latest live database evidence and the **NO-GO** decision.
3. Use [README.md](README.md) as the index for the underlying audit record.

## Included evidence

- Baseline architecture, test, hygiene, source-control and database-access reports.
- Maneuver detector static/runtime audits, validation design, immutable offline fixture, provenance implementation report, and independent-evidence research.
- Machine / Provided Trajectory V1 design and live Phase 2B scientific validation.
- Offline validation source/tests and the Phase 2B read-only snapshot helper.
- Existing bytecode test artefacts are retained exactly as copied; they are not source-of-truth evidence and do not need to be executed.

## Safety boundary

This bundle is documentation and validation evidence. It does not contain database backups or secrets. Do not start the backend, ingestion, background jobs, migrations, Docker resets, or scripts under `tmp/` based solely on this bundle. The contained `phase2b_live_snapshot.py` is an inspection helper designed for a configured database and explicitly uses a rollback-only read-only transaction; review it before use in another environment.

## File-integrity list

SHA-256 values below were calculated immediately after copying. This manifest itself is intentionally excluded from the list because it was created after the hashes.

| SHA-256 | Relative path |
|---|---|
| `2C1DBC83FED85B00DB3B0FC99C6380EA112DEC0F22885EBC4E88CAF68753678A` | `AUDIT_REPORT.md` |
| `A6885EC9F6A1A2F4602BB9F35E80197E0B63D07E17CD193746A1ED11CE185690` | `db_health_runtime.md` |
| `C3C81B7F00034F0FF4A09C8813F4F174BA099C743B32FB29FDB1D43795DD03E5` | `ephemrisreport.md` |
| `57BB3DD86D45B01B34EE476FE0AE5F398E2149A695778BA144A993B372A2EC4C` | `MACHINE_PROVIDED_TRAJECTORY_V1.md` |
| `B5877A05B7426B1908C1DA89A86785EF21A42D37C66722D14B7879414B04E345` | `MANEUVER_DETECTION_AUDIT_RUNTIME.md` |
| `694F685237861E43EC8C484C6943C6772937BD28BA1A528806EAFAD6A16D6840` | `MANEUVER_DETECTION_AUDIT.md` |
| `CB6512868CFBD473201948BEB989287CE7867FEEFE64823EEEFAFC95C3BD3B00` | `MANEUVER_DETECTOR_PHASE2.md` |
| `818FA9FB7164DFF626E9E67B52A59DDD71B0CAF5E385BDFC4357B33BA7A3E862` | `MANEUVER_DETECTOR_PHASE3.md` |
| `BC130AFCE44FD6C2909265548F3BA42BFE6A26F34EB379D12269634778192E39` | `MANEUVER_DETECTOR_PHASE4A.md` |
| `CC113555B1BC2B4F4C54088B307F27F74359F4336F560C182E983EFBF6C6CF4D` | `MANEUVER_DETECTOR_PHASE4B.md` |
| `EF39F1DB1D7C208F1BE61D8E6256FC5578270B5FD7613AB57A6E2F0E835168FC` | `PHASE1_BASELINE_REPORT.md` |
| `E64C7F8B42C25B94C6B59212C46A2C71C11432A094A8A37BBA9D758C9F67CE30` | `phase2b_live_snapshot.py` |
| `56F7964AAB2BA31830AE71257BE868F581EA0D38279C8E217BE19989FC72A6AD` | `PHASE2B_SCIENTIFIC_VALIDATION.md` |
| `1E2FDF6A74EA04231340C446221C1A327E2BD216D3425C3C7E7C9E7257E89AF1` | `phase3_offline/__pycache__/offline_validation.cpython-313.pyc` |
| `4AEB7E96E702368C2AA9932A6DA4562DB59B7B53EDA4560CF3E2489BC0CB7DB1` | `phase3_offline/__pycache__/test_offline_validation.cpython-313.pyc` |
| `B3BD1CCFBEDAA514BA24B28EED7C21142A52D46D7F5FFDB6C0F903F66F98B7A4` | `phase3_offline/maneuver_pair_fixtures.json` |
| `50EA2E84BD02E6396AB4926FD1E940D69CF3295EB86B215F820337E44FA57CE0` | `phase3_offline/offline_validation.py` |
| `F9DBA42F662AF1F2287CBB1863CDC59606F38F1FA40C94059C29AF31856EC8FF` | `phase3_offline/test_offline_validation.py` |
| `3BF03AD573377129A9380A5EABCDE109B203317B27D6E81A356408788A3581ED` | `phase4a_offline/__pycache__/test_maneuver_provenance.cpython-313.pyc` |
| `433F17C653AA9739AC8A30E9C0970A8B0E73F749BACAD8A7556E99E921D0A454` | `phase4a_offline/test_maneuver_provenance.py` |
| `FF993FD9265AEDC7DE2F9EA934D1A74F93D15CEA99CFE29512319B9CA7A01AD3` | `README.md` |
| `2F21DD393D8A4CF331401CA7F4AE5E3D5891CC06B7B5F3493AC0452FE61C9C4F` | `REPOSITORY_HYGIENE_REPORT.md` |
| `B61361BD530F384509F93E68F838EB5783A9F407B37E78DB5DE4D4FEA63FFA60` | `Run-Phase1Baseline.ps1` |
| `ABAC5257FD4EFF1175CA60279A52D4314FADFD09788B355438E0425DB6CA4D17` | `SYSTEM_ARCHITECTURE.md` |
| `96BFD29CBE2574B9945283CD56BBDB2AA888435FA17A273CBC7F84F3F0B8A0CD` | `TEST_EVIDENCE.md` |

## Current conclusion carried with this bundle

**NO-GO for scientific/operational Provided Trajectory screening claims.** The next safe step is authorized catalogue refresh through normal ingestion, then a fresh read-only snapshot plus a real, properly framed customer trajectory and independently specified closest-approach comparison. Full reasoning is in `ephemrisreport.md` and `PHASE2B_SCIENTIFIC_VALIDATION.md`.
