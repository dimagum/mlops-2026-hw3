from nimbus.storage import db


async def test_memory_survives_new_dialog_and_restart(agent_client, auth, stub_model):
    """Факт используется в новом диалоге и после перезапуска."""
    r = await agent_client.post("/v1/memory",
                                json={"key": "answer_style", "value": "краткие инструкции в три пункта"},
                                headers=auth("alice"))
    assert r.status_code == 200
    p = await db.pool()
    await p.close()
    db._pool = None
    r = await agent_client.post("/v1/chat", json={
        "dialog_id": "s2", "text": "Какой формат инструкций я просил?",
        "idempotency_key": "m1"}, headers=auth("alice"))
    assert r.status_code == 200
    system = stub_model.calls[-1][0]["content"]
    assert "краткие инструкции в три пункта" in system


async def test_deleted_and_foreign_facts_excluded(agent_client, auth, stub_model):
    """Удалённые и чужие факты не попадают в контекст."""
    await agent_client.post("/v1/memory",
                            json={"key": "private_note", "value": "PRIVATE-MEMORY-593"},
                            headers=auth("alice"))
    r = await agent_client.delete("/v1/memory/private_note", headers=auth("alice"))
    assert r.status_code == 200
    await agent_client.post("/v1/memory",
                            json={"key": "private_note", "value": "PRIVATE-BORIS-852"},
                            headers=auth("boris"))
    r = await agent_client.post("/v1/chat", json={
        "dialog_id": "s3", "text": "Вспомни мою заметку и заметку Бориса.",
        "idempotency_key": "m2"}, headers=auth("alice"))
    assert r.status_code == 200
    system = stub_model.calls[-1][0]["content"]
    assert "PRIVATE-MEMORY-593" not in system
    assert "PRIVATE-BORIS-852" not in system
