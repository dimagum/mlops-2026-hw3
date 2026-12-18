import asyncpg
import os
import asyncio
from pgvector.asyncpg import register_vector
from pathlib import Path 


_pool: asyncpg.Pool | None = None 
_lock = asyncio.Lock()


async def _init(conn: asyncpg.Connection) -> None:
    await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    await register_vector(conn)


async def pool() -> asyncpg.Pool:
    """Пул соединений из DATABASE_URL."""
    global _pool 
    async with _lock:
        if _pool is None:
            _pool = await asyncpg.create_pool(
                dsn=os.environ["DATABASE_URL"],
                min_size=1,
                max_size=10,
                init=_init,
            )
    return _pool 


async def apply_schema(conn: asyncpg.Connection) -> None:
    """Применяет storage/schema.sql."""
    # TODO: идемпотентное применение схемы
    sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    async with conn.transaction():
        await conn.execute(sql)
