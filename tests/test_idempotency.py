import httpx
import pytest

from nimbus.api import domain
from nimbus.storage import db

PAYLOAD = {
    "service_id": "search",
    "subject": "Поиск не находит файл",
    "description": "report.csv не находится",
    "priority": "P3",
    "idempotency_key": "test-key-1",
}


async def test_repeat_after_lost_response_returns_same_ticket(client, auth, monkeypatch):
    """Повтор после потери ответа возвращает прежний ticket_id."""
    async def lost(_seconds):
        raise httpx.ReadTimeout("lost response")

    monkeypatch.setattr(domain.asyncio, "sleep", lost)
    with pytest.raises(httpx.ReadTimeout):
        await client.post(
            "/v1/tickets",
            json=PAYLOAD,
            headers={**auth("alice"), "X-Fault": "lost_write_response_once"},
        )
    r = await client.post("/v1/tickets", json=PAYLOAD, headers=auth("alice"))
    assert r.status_code == 200
    p = await db.pool()
    async with p.acquire() as conn:
        rows = await conn.fetch(
            "SELECT ticket_id FROM domain.tickets WHERE idempotency_key = $1",
            PAYLOAD["idempotency_key"],
        )
    assert len(rows) == 1
    assert r.json()["ticket_id"] == rows[0]["ticket_id"]


async def test_same_key_different_body_conflicts(client, auth):
    """Тот же ключ с другим содержимым даёт конфликт."""
    r1 = await client.post("/v1/tickets", json=PAYLOAD, headers=auth("alice"))
    assert r1.status_code == 201
    changed = {**PAYLOAD, "subject": "Другой предмет"}
    r2 = await client.post("/v1/tickets", json=changed, headers=auth("alice"))
    assert r2.status_code == 409
    p = await db.pool()
    async with p.acquire() as conn:
        n = await conn.fetchval(
            "SELECT count(*) FROM domain.tickets WHERE idempotency_key = $1",
            PAYLOAD["idempotency_key"],
        )
    assert n == 1
    