"""Трассировка этапов запроса с очисткой секретов."""
import os

from nimbus.storage import db

_SECRET_ENVS = ("TOKEN_ALICE", "TOKEN_ANTON", "TOKEN_OLGA", "TOKEN_BORIS", "LLM_API_KEY")


def redact(obj):
    """Убирает известные секреты из снимка трассы."""
    secrets = [os.environ[k] for k in _SECRET_ENVS if os.environ.get(k)]
    if isinstance(obj, str):
        for s in secrets:
            obj = obj.replace(s, "[redacted]")
        return obj
    if isinstance(obj, dict):
        return {k: redact(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


async def save_trace(request_id: str, trace: dict, status: str, answer: str | None,
                     events: list, ttft_ms: int | None, duration_ms: int | None) -> None:
    """Сохраняет итоговое состояние запроса и трассу."""
    p = await db.pool()
    async with p.acquire() as conn:
        await conn.execute(
            """
            UPDATE agent_requests
            SET status = $2, answer = $3, events = $4::jsonb, trace = $5::jsonb,
                ttft_ms = $6, duration_ms = $7
            WHERE request_id = $1
            """,
            request_id, status, answer, _dumps(events), _dumps(redact(trace)),
            ttft_ms, duration_ms)


def _dumps(obj) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False, default=str)
