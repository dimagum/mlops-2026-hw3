import asyncio

import asyncpg
from fastapi import FastAPI, Header, HTTPException, Response

from nimbus.api.auth import Identity, identity_from_token
from nimbus.storage import db

app = FastAPI(title="NimbusDesk domain")

_CONTENT_FIELDS = ("service_id", "subject", "description", "priority")
_armed_fault: str | None = None


def arm_fault(name: str) -> None:
    """Взводит одноразовый управляемый сбой для следующего создания обращения."""
    global _armed_fault
    _armed_fault = name


def _bearer(authorization: str) -> Identity:
    return identity_from_token(authorization.removeprefix("Bearer ").strip())


def _check_replay(existing, payload: dict) -> dict:
    if any(existing[f] != payload[f] for f in _CONTENT_FIELDS):
        raise HTTPException(status_code=409, detail="idempotency key conflict")
    return dict(existing)


@app.get("/v1/account")
async def get_account(authorization: str = Header()) -> dict:
    """Тариф и параметры организации, определённой по токену."""
    identity = _bearer(authorization)
    p = await db.pool()
    async with p.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM domain.accounts WHERE tenant_id = $1", identity.tenant_id)
    if row is None:
        raise HTTPException(status_code=404, detail="account not found")
    return dict(row)


@app.get("/v1/status")
async def get_service_status(service_id: str, authorization: str = Header()) -> dict:
    """Статус сервиса в регионе своей организации."""
    identity = _bearer(authorization)
    p = await db.pool()
    async with p.acquire() as conn:
        allowed = {r["service_id"] for r in await conn.fetch(
            "SELECT DISTINCT service_id FROM domain.service_statuses")}
        if service_id not in allowed:
            raise HTTPException(status_code=404, detail="unknown service")
        account = await conn.fetchrow(
            "SELECT region FROM domain.accounts WHERE tenant_id = $1", identity.tenant_id)
        row = await conn.fetchrow(
            "SELECT * FROM domain.service_statuses WHERE service_id = $1 AND region = $2",
            service_id, account["region"])
    if row is None:
        raise HTTPException(status_code=404, detail="status not found")
    return dict(row)


@app.get("/v1/tickets/{ticket_id}")
async def get_ticket(ticket_id: str, authorization: str = Header()) -> dict:
    """Обращение текущего пользователя."""
    identity = _bearer(authorization)
    p = await db.pool()
    async with p.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM domain.tickets WHERE ticket_id = $1", ticket_id)
    if row is None:
        raise HTTPException(status_code=404, detail="ticket not found")
    owner = row["user_id"] == identity.user_id
    operator = identity.role == "operator" and row["tenant_id"] == identity.tenant_id
    if not (owner or operator):
        raise HTTPException(status_code=404, detail="ticket not found")
    return dict(row)


@app.post("/v1/tickets", status_code=201)
async def create_ticket(
    payload: dict,
    response: Response,
    authorization: str = Header(),
    x_fault: str | None = Header(default=None),
) -> dict:
    """Идемпотентное создание обращения."""
    global _armed_fault
    identity = _bearer(authorization)
    required = (*_CONTENT_FIELDS, "idempotency_key")
    if any(not payload.get(f) for f in required):
        raise HTTPException(status_code=400, detail="missing required fields")
    p = await db.pool()
    async with p.acquire() as conn:
        allowed = {r["service_id"] for r in await conn.fetch(
            "SELECT DISTINCT service_id FROM domain.service_statuses")}
        if payload["service_id"] not in allowed:
            raise HTTPException(status_code=400, detail="unknown service")
        if payload["priority"] not in {"P1", "P2", "P3"}:
            raise HTTPException(status_code=400, detail="invalid priority")
        existing = await conn.fetchrow(
            "SELECT * FROM domain.tickets WHERE user_id = $1 AND idempotency_key = $2",
            identity.user_id, payload["idempotency_key"])
        if existing is not None:
            response.status_code = 200
            return _check_replay(existing, payload)
        ticket_id = "T" + str(await conn.fetchval("SELECT nextval('domain.ticket_seq')"))
        try:
            row = await conn.fetchrow(
                """
                INSERT INTO domain.tickets
                    (ticket_id, user_id, tenant_id, service_id,
                     subject, description, priority, status, idempotency_key)
                VALUES ($1, $2, $3, $4, $5, $6, $7, 'open', $8)
                RETURNING *
                """,
                ticket_id, identity.user_id, identity.tenant_id,
                payload["service_id"], payload["subject"], payload["description"],
                payload["priority"], payload["idempotency_key"])
        except asyncpg.UniqueViolationError:
            existing = await conn.fetchrow(
                "SELECT * FROM domain.tickets WHERE user_id = $1 AND idempotency_key = $2",
                identity.user_id, payload["idempotency_key"])
            response.status_code = 200
            return _check_replay(existing, payload)
    fault = x_fault
    armed = _armed_fault
    if armed:
        _armed_fault = None
    if armed == "lost_write_response_once":
        raise ConnectionError("lost write response")
    if fault == "lost_write_response_once":
        await asyncio.sleep(30)
    return dict(row)