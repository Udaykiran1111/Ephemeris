# archive/

Historical scripts and outputs kept as evidence. **Nothing here is part of the
application or the test suite, and nothing here should be executed.**

| Folder | Contents |
|---|---|
| `tmp_2026/` | One-off investigations, probes, Plan V3–V4 / vehicle-simulator verification and their outputs (from the old `tmp/`). Many contain the local docker-compose DB URL and connect to the live DB. |
| `tmp_2026/DESTRUCTIVE_do_not_run/` | Scripts that **write to or delete from the database, run migrations, or start FastAPI with background jobs**. Kept only as a record of what was done to the DB. |
| `root_2026/` | Loose scripts/outputs formerly at the repository root. |
| `ingestion_v2/` | Unused `entities_v2` migration/ingestion one-offs. |
| `ephemeris_report_bundle_2026-11-18/` | Portable copy of `arectretrue/` (which remains the source of truth). |

Per-file classification and reasons: [`docs/tmp_classification.md`](../docs/tmp_classification.md).
Exact move ledger: [`docs/moves_step2.tsv`](../docs/moves_step2.tsv).

Scripts here use hard-coded absolute paths such as `d:/Downloads/ephemeris1/tmp/...`
that no longer exist. That is expected; do not "fix" and run them.
