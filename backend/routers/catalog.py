"""Catalogue counts: the single source every UI and report uses."""
from fastapi import APIRouter

from backend.catalog_stats import get_catalog_counts
from backend.db import get_pool

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/counts")
async def catalog_counts():
    """Read-only. Tiers all ⊃ in_orbit ⊃ active, element-set freshness, as_of and definitions."""
    pool = get_pool()
    async with pool.acquire() as conn:
        return await get_catalog_counts(conn)
