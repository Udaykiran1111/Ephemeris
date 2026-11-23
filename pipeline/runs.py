"""ingestion_runs ledger: one row per stage execution."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any


def new_run_id() -> uuid.UUID:
    return uuid.uuid4()


async def start_stage(conn: Any, *, run_id: uuid.UUID, stage: str, feed_group: str | None,
                      request_url: str | None = None, source: str = "celestrak",
                      element_format: str | None = "OMM") -> int:
    return await conn.fetchval(
        """
        INSERT INTO ingestion_runs (run_id, stage, source, feed_group, element_format, request_url, status)
        VALUES ($1, $2, $3, $4, $5, $6, 'running')
        RETURNING id
        """,
        run_id, stage, source, feed_group, element_format, request_url,
    )


async def finish_stage(conn: Any, stage_id: int, *, status: str, http_status: int | None = None,
                       records_received: int | None = None, records_valid: int | None = None,
                       records_rejected: int | None = None, rows_inserted: int | None = None,
                       newest_epoch: datetime | None = None, message: str | None = None,
                       detail: dict | None = None) -> None:
    await conn.execute(
        """
        UPDATE ingestion_runs SET
            finished_at = $2, status = $3, http_status = $4, records_received = $5,
            records_valid = $6, records_rejected = $7, rows_inserted = $8,
            newest_epoch = $9, message = $10, detail = $11::jsonb
        WHERE id = $1
        """,
        stage_id, datetime.now(timezone.utc), status, http_status, records_received,
        records_valid, records_rejected, rows_inserted, newest_epoch, message,
        json.dumps(detail or {}, default=str),
    )


async def last_fetch_attempt(conn: Any, feed_group: str, source: str = "celestrak") -> datetime | None:
    return await conn.fetchval(
        """
        SELECT max(started_at) FROM ingestion_runs
        WHERE stage = 'fetch' AND source = $1 AND feed_group = $2
        """,
        source, feed_group,
    )
