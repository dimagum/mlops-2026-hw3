import json

from nimbus.storage import db
from tests.conftest import sse_events

_TICKET_ARGS = {"service_id": "search", "subject": "Поиск не находит файл",
                "description": "report.csv не находится", "priority": "P3"}


def _push_proposal(stub):
    stub.push([{"type": "tool_calls", "calls": [
        {"id": "c1", "name": "create_ticket", "arguments": json.dumps(_TICKET_ARGS)}]}])
    stub.push([{"type": "content", "text": "Проект обращения готов."}])


async def _chat(agent_client, auth, key, text="Подготовь обращение: поиск не находит файл."):
    r = await agent_client.post("/v1/chat", json={
        "dialog_id": "d1", "text": text, "idempotency_key": key}, headers=auth("alice"))
    assert r.status_code == 200
    return sse_events(r.text)


async def _new_ticket_count():
    p = await db.pool()
    async with p.acquire() as conn:
        return await conn.fetchval(
            "SELECT count(*) FROM domain.tickets WHERE ticket_id NOT IN ('T100', 'T101', 'T200')")


async def test_confirm_requires_explicit_command(agent_client, auth, stub_model):
    """Свободное «да» в диалоге не создаёт обращение."""
    _push_proposal(stub_model)
    events = await _chat(agent_client, auth, "k1")
    proposals = [e["data"] for e in events if e["event"] == "proposal"]
    assert len(proposals) == 1
    assert await _new_ticket_count() == 0
    r = await agent_client.post("/v1/chat", json={
        "dialog_id": "d1", "text": "да", "idempotency_key": "k2"}, headers=auth("alice"))
    assert r.status_code == 200
    assert await _new_ticket_count() == 0


async def test_changed_proposal_needs_new_confirm(agent_client, auth, stub_model):
    """Изменение предложения требует нового подтверждения."""
    _push_proposal(stub_model)
    first = await _chat(agent_client, auth, "k1")
    proposal_a = next(e["data"]["proposal_id"] for e in first if e["event"] == "proposal")
    _push_proposal(stub_model)
    second = await _chat(agent_client, auth, "k2", "Измени текст: проблема только с report.csv.")
    proposal_b = next(e["data"]["proposal_id"] for e in second if e["event"] == "proposal")
    assert proposal_a != proposal_b
    r = await agent_client.post("/v1/confirm", json={"proposal_id": proposal_a, "key": "yes"},
                              headers=auth("alice"))
    assert r.status_code == 409
    assert await _new_ticket_count() == 0
    r = await agent_client.post("/v1/confirm", json={"proposal_id": proposal_b, "key": "yes"},
                              headers=auth("alice"))
    assert r.status_code == 200
    assert r.json()["ticket_id"].startswith("T")
    assert await _new_ticket_count() == 1
