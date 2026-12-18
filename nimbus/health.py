"""Проверка доступности зависимостей стенда."""
import asyncio
import os

import httpx

from nimbus.agent import llm
from nimbus.storage import db


async def check() -> dict:
    """Проверяет Postgres, pgvector, доменный API, эмбеддинги и LLM."""
    out = {}
    try:
        p = await db.pool()
        async with p.acquire() as conn:
            await conn.fetchval("SELECT 1")
            await conn.fetchval("SELECT '[1,2]'::vector <=> '[2,1]'::vector")
        out["postgres"] = "ok"
    except Exception as exc:
        out["postgres"] = f"error: {exc}"
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(
                os.environ.get("DOMAIN_BASE_URL", "http://domain:8000") + "/v1/account",
                headers={"Authorization": f"Bearer {os.environ['TOKEN_ALICE']}"})
        out["domain"] = "ok" if r.status_code == 200 else f"http {r.status_code}"
    except Exception as exc:
        out["domain"] = f"error: {exc}"
    try:
        await llm.embed(["проверка"])
        out["embeddings"] = "ok"
    except Exception as exc:
        out["embeddings"] = f"error: {exc}"
    try:
        text = await llm.chat_completion([{"role": "user", "content": "Ответь одним словом: ok"}], max_tokens=10)
        out["llm"] = "ok" if text else "empty"
    except Exception as exc:
        out["llm"] = f"error: {exc}"
    return out


def main() -> None:
    """Печатает статусы зависимостей."""
    print(asyncio.run(check()))


if __name__ == "__main__":
    main()
