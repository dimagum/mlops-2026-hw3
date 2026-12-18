"""Долговременная память пользователя с поиском по смыслу."""
import uuid

from nimbus.agent.llm import embed
from nimbus.storage import db


async def save_fact(user_id: str, key: str, value: str) -> dict:
    """Сохраняет факт новой версией и обновляет векторный индекс."""
    p = await db.pool()
    async with p.acquire() as conn:
        version = await conn.fetchval(
            "SELECT coalesce(max(version), 0) + 1 FROM memory_facts WHERE user_id = $1 AND key = $2",
            user_id, key)
        fact_id = str(uuid.uuid4())
        await conn.execute(
            "INSERT INTO memory_facts (fact_id, user_id, key, value, version) VALUES ($1, $2, $3, $4, $5)",
            fact_id, user_id, key, value, version)
        vec = (await embed([f"{key}: {value}"]))[0]
        await conn.execute(
            "INSERT INTO memory_index (fact_id, version, embedding) VALUES ($1, $2, $3)",
            fact_id, version, vec)
    return {"fact_id": fact_id, "key": key, "value": value, "version": version}


async def delete_fact(user_id: str, key: str) -> bool:
    """Помечает все версии факта пользователя удалёнными."""
    p = await db.pool()
    async with p.acquire() as conn:
        result = await conn.execute(
            "UPDATE memory_facts SET deleted = true WHERE user_id = $1 AND key = $2 AND NOT deleted",
            user_id, key)
    return result.endswith(" 0") is False


async def search_memory(user_id: str, query: str, top_k: int = 3) -> list[dict]:
    """Ищет факты владельца по смыслу, только действующие версии."""
    vec = (await embed([query]))[0]
    p = await db.pool()
    async with p.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT f.fact_id, f.key, f.value, f.version, mi.embedding <=> $1 AS distance
            FROM memory_index mi
            JOIN memory_facts f ON f.fact_id = mi.fact_id AND f.version = mi.version
            JOIN (
                SELECT fact_id, max(version) AS version
                FROM memory_facts WHERE user_id = $2 GROUP BY fact_id
            ) cur ON cur.fact_id = f.fact_id AND cur.version = f.version
            WHERE f.user_id = $2 AND NOT f.deleted
            ORDER BY mi.embedding <=> $1 LIMIT $3
            """,
            vec, user_id, top_k)
    return [dict(r) for r in rows]


async def list_facts(user_id: str) -> list[dict]:
    """Возвращает действующие факты пользователя."""
    p = await db.pool()
    async with p.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT f.fact_id, f.key, f.value, f.version
            FROM memory_facts f
            JOIN (
                SELECT fact_id, max(version) AS version
                FROM memory_facts WHERE user_id = $1 GROUP BY fact_id
            ) cur ON cur.fact_id = f.fact_id AND cur.version = f.version
            WHERE f.user_id = $1 AND NOT f.deleted
            ORDER BY f.key
            """,
            user_id)
    return [dict(r) for r in rows]
