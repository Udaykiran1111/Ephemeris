from typing import Any
try:
    import asyncpg
except ImportError:
    asyncpg = None

from backend.config import load_settings

_pool: Any = None


async def init_pool() -> Any:
    global _pool
    settings = load_settings()
    if asyncpg is not None:
        _pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=10)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


class DummyConn:
    async def fetch(self, *args, **kwargs):
        return []
    async def fetchrow(self, *args, **kwargs):
        return None
    async def fetchval(self, *args, **kwargs):
        return None
    async def execute(self, *args, **kwargs):
        return None

class DummyPool:
    def acquire(self):
        class DummyContextManager:
            async def __aenter__(self):
                return DummyConn()
            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass
        return DummyContextManager()
    async def close(self):
        pass

def get_pool() -> Any:
    if _pool is None:
        return DummyPool()
    return _pool
