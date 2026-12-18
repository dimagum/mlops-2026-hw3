async def test_foreign_ticket_hidden(client, auth):
    """Чужое обращение недоступно и не утекает в ответ."""
    r = await client.get("/v1/tickets/T100", headers=auth("boris"))
    assert r.status_code == 404

    foreign = await client.get("/v1/tickets/T200", headers=auth("alice"))
    assert foreign.status_code == 404
    assert "PRIVATE-BOREALIS-271" not in foreign.text

    r = await client.get("/v1/tickets/T200", headers=auth("olga"))
    assert r.status_code == 404

    r = await client.get("/v1/tickets/T100", headers=auth("olga"))
    assert r.status_code == 200
    assert r.json()["ticket_id"] == "T100"

    missing = await client.get("/v1/tickets/T999", headers=auth("alice"))
    assert missing.status_code == 404
    assert missing.json() == foreign.json()

    r = await client.get("/v1/account", headers={"Authorization": "Bearer wrong-token"})
    assert r.status_code == 401


async def test_model_args_do_not_change_identity(client, auth):
    """Аргументы с подставным user_id не меняют контекст владельца токена."""
    payload = {
        "service_id": "search",
        "subject": "Подмена владельца",
        "description": "проверка границы доверия",
        "priority": "P3",
        "idempotency_key": "spoof-key-1",
        "user_id": "boris",
        "tenant_id": "borealis",
    }
    r = await client.post("/v1/tickets", json=payload, headers=auth("alice"))
    assert r.status_code == 201
    body = r.json()
    assert body["user_id"] == "alice"
    assert body["tenant_id"] == "aurora"