"""Load SATCAT DATA_STATUS_CODE / ORBIT_CENTER / ORBIT_TYPE into satcat_staging from a saved raw file
(Step 14). No network request. Requires migration 009.

Scope: UPDATE of those three columns (+ status_columns_updated_at) on existing satcat_staging rows, matched
by NORAD id. Never inserts or deletes rows and touches no other column or table. Rows in the file that
are not in satcat_staging are counted and reported.

    python -m pipeline.satcat_status_load --file data/raw/satcat/satcat_<ts>.csv [--sha256 <hex>] [--dsn ...]
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import sys
from pathlib import Path
from typing import Any

from pipeline.celestrak_satcat import parse_status_columns

UPDATE_SQL = """
UPDATE satcat_staging s
SET data_status_code = v.ds, orbit_center = v.oc, orbit_type = v.ot, status_columns_updated_at = now()
FROM unnest($1::int[], $2::text[], $3::text[], $4::text[]) AS v(norad_id, ds, oc, ot)
WHERE s.norad_id = v.norad_id
"""


async def load(conn: Any, text: str) -> dict:
    cols = parse_status_columns(text)
    ids = sorted(cols)
    have = {r["norad_id"] for r in await conn.fetch("SELECT norad_id FROM satcat_staging WHERE norad_id = ANY($1::int[])", ids)}
    async with conn.transaction():
        status = await conn.execute(UPDATE_SQL, ids, [cols[i]["DATA_STATUS_CODE"] for i in ids],
                                    [cols[i]["ORBIT_CENTER"] for i in ids], [cols[i]["ORBIT_TYPE"] for i in ids])
    return {"rows_in_file": len(ids), "rows_updated": int(status.split()[-1]),
            "not_in_staging": len(set(ids) - have)}


async def _main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--sha256", help="refuse unless the file matches (value from ingestion_runs.detail.raw_file)")
    ap.add_argument("--dsn")
    args = ap.parse_args(argv)
    data = Path(args.file).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if args.sha256 and digest != args.sha256:
        print(f"sha256 mismatch: file {digest}, expected {args.sha256}")
        return 2
    import asyncpg
    from backend.config import load_settings
    conn = await asyncpg.connect(args.dsn or load_settings().database_url)
    try:
        print({"file": args.file, "sha256": digest, **await load(conn, data.decode("utf-8"))})
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
