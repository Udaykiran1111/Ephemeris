"""In-memory fakes for offline tests. No DB, no network."""
from __future__ import annotations

import itertools
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace


class FakeLedgerConn:
    """Implements just enough asyncpg surface for pipeline.runs / pipeline.normalize_omm.

    Keeps ingestion_runs rows in memory, assigns entity ids, and records
    tle_history inserts honouring the (entity_id, epoch) uniqueness rule.
    """

    def __init__(self, *, ledger_exists: bool = True, prior_runs: list[dict] | None = None):
        self.ledger_exists = ledger_exists
        self.runs: list[dict] = list(prior_runs or [])
        self._ids = itertools.count(len(self.runs) + 1)
        self._entity_ids: dict[int, int] = {}
        self._ent_seq = itertools.count(1000)
        self.tle_rows: list[dict] = []
        self.sql_log: list[str] = []

    @asynccontextmanager
    async def _tx(self):
        yield self

    def transaction(self):
        return self._tx()

    async def fetchval(self, sql, *args):
        self.sql_log.append(sql)
        if "to_regclass" in sql:
            return self.ledger_exists
        if "information_schema.columns" in sql:          # Step 16: migration 010 column probe
            return getattr(self, "confirm_column", 0)
        if "pg_views" in sql:
            return getattr(self, "boundary_views", 0)
        if "INSERT INTO ingestion_runs" in sql:
            rid = next(self._ids)
            run_id, stage, source, group, fmt, url = args
            self.runs.append({"id": rid, "run_id": run_id, "stage": stage, "source": source,
                              "feed_group": group, "element_format": fmt, "request_url": url,
                              "status": "running", "started_at": datetime.now(timezone.utc),
                              "finished_at": None})
            return rid
        if "max(started_at)" in sql:
            source, group = args
            times = [r["started_at"] for r in self.runs
                     if r["stage"] == "fetch" and r["source"] == source and r["feed_group"] == group]
            return max(times) if times else None
        raise AssertionError(f"unexpected fetchval: {sql[:80]}")

    async def fetchrow(self, sql, *args):
        self.sql_log.append(sql)
        ok = [r for r in self.runs if r["stage"] == "normalize" and r["status"] == "success"
              and (r.get("records_valid") or 0) > 0 and r.get("finished_at")]
        if not ok:
            return None
        best = max(ok, key=lambda r: r["finished_at"])
        return {"finished_at": best["finished_at"], "newest_epoch": best.get("newest_epoch")}

    async def fetch(self, sql, *args):
        self.sql_log.append(sql)
        if "WITH ORDINALITY AS k(entity_id, epoch, i)" in sql:     # republished-copy probe (normalize_omm)
            import json as _json
            ents, epochs, tol, _source = args                          # fake rows are all one source
            out = []
            for i, (e, ep) in enumerate(zip(ents, epochs), start=1):
                for r in self.tle_rows:
                    if r["entity_id"] == e and r["epoch"] != ep and abs((r["epoch"] - ep).total_seconds()) <= tol:
                        omm = _json.loads(r["omm_json"])
                        out.append({"i": i, "epoch": r["epoch"], "set_no": omm.get("ELEMENT_SET_NO"),
                                    "rev": omm.get("REV_AT_EPOCH")})
            return out
        if "INSERT INTO entities" in sql:
            norads, names, types = args
            out = []
            for n in norads:
                if n not in self._entity_ids:
                    self._entity_ids[n] = next(self._ent_seq)
                out.append({"norad_id": n, "id": self._entity_ids[n]})
            return out
        if "DISTINCT ON (feed_group)" in sql and "stage = 'normalize'" in sql:
            best: dict[str, dict] = {}
            for r in self.runs:
                if (r["stage"] == "normalize" and r["status"] == "success" and r.get("feed_group")
                        and (r.get("records_valid") or 0) > 0 and r.get("finished_at")):
                    g = r["feed_group"]
                    if g not in best or r["finished_at"] >= best[g]["finished_at"]:
                        best[g] = r
            return [{"feed_group": g, "finished_at": r["finished_at"], "newest_epoch": r.get("newest_epoch")}
                    for g, r in best.items()]
        if "DISTINCT ON (feed_group)" in sql:
            latest: dict[str, dict] = {}
            for r in self.runs:
                if r["stage"] == "fetch" and r.get("feed_group"):
                    if r["feed_group"] not in latest or r["started_at"] >= latest[r["feed_group"]]["started_at"]:
                        latest[r["feed_group"]] = r
            return list(latest.values())
        raise AssertionError(f"unexpected fetch: {sql[:80]}")

    async def execute(self, sql, *args):
        self.sql_log.append(sql)
        if sql.lstrip().startswith("UPDATE ingestion_runs"):
            (rid, finished, status, http_status, rec, valid, rejected, inserted,
             newest, message, detail) = args
            row = next(r for r in self.runs if r["id"] == rid)
            row.update(finished_at=finished, status=status, http_status=http_status,
                       records_received=rec, records_valid=valid, records_rejected=rejected,
                       rows_inserted=inserted, newest_epoch=newest, message=message, detail=detail)
            return "UPDATE 1"
        if "INSERT INTO tle_history" in sql:
            entity_id, epoch = args[0], args[1]
            if any(r["entity_id"] == entity_id and r["epoch"] == epoch for r in self.tle_rows):
                return "INSERT 0 0"
            self.tle_rows.append({"entity_id": entity_id, "epoch": epoch, "omm_json": args[2],
                                  "sql": sql})
            return "INSERT 0 1"
        if "SET celestrak_confirmed_at" in sql:            # Step 16 confirm stamp
            self.confirmed = getattr(self, "confirmed", []) + list(zip(args[0], args[1]))
            return f"UPDATE {len(args[0])}"
        raise AssertionError(f"unexpected execute: {sql[:80]}")

    def stages(self):
        return [(r["stage"], r["status"]) for r in self.runs]


class FakeHttp:
    """httpx.AsyncClient stand-in. Records calls; never touches the network."""

    def __init__(self, status: int = 200, text: str = "", exc: Exception | None = None):
        self.status, self.text, self.exc = status, text, exc
        self.calls: list[dict] = []

    async def get(self, url, headers=None, timeout=None):
        self.calls.append({"url": url, "headers": dict(headers or {}), "timeout": timeout})
        if self.exc:
            raise self.exc
        return SimpleNamespace(status_code=self.status, text=self.text)
