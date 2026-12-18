"""HTTP API агента: SSE-чат, память, подтверждение обращений."""
import hashlib
import json
import uuid

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from nimbus.agent import engine, memory, tools
from nimbus.api.auth import identity_from_token
from nimbus.api.schemas import ChatRequest, ConfirmRequest, MemoryWrite
from nimbus.storage import db

app = FastAPI(title="NimbusDesk agent")
_busy: dict[tuple, str] = {}


def _bearer(authorization: str):
    return identity_from_token(authorization.removeprefix("Bearer ").strip())


def _sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"


@app.post("/v1/chat")
async def chat(payload: ChatRequest, request: Request, authorization: str = Header()):
    """SSE-поток ответа агента с идемпотентностью и защитой диалога."""
    identity = _bearer(authorization)
    token = authorization.removeprefix("Bearer ").strip()
    req_hash = hashlib.sha256(payload.text.encode("utf-8")).hexdigest()
    p = await db.pool()
    async with p.acquire() as conn:
        await conn.execute(
            "INSERT INTO dialogs (dialog_id, user_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            payload.dialog_id, identity.user_id)
        owner = await conn.fetchval("SELECT user_id FROM dialogs WHERE dialog_id = $1", payload.dialog_id)
        if owner != identity.user_id:
            raise HTTPException(status_code=404, detail="dialog not found")
        existing = await conn.fetchrow(
            "SELECT request_id, request_hash, status, events FROM agent_requests WHERE user_id = $1 AND idempotency_key = $2",
            identity.user_id, payload.idempotency_key)
        if existing:
            if existing["request_hash"] != req_hash:
                raise HTTPException(status_code=409, detail="idempotency key conflict")
            events = existing["events"] if isinstance(existing["events"], list) else json.loads(existing["events"])

            async def replay():
                for ev in events:
                    yield _sse(ev)
            return StreamingResponse(replay(), media_type="text/event-stream")
        busy_key = (identity.user_id, payload.dialog_id)
        if busy_key in _busy:
            raise HTTPException(status_code=409, detail="dialog busy")
        request_id = str(uuid.uuid4())
        _busy[busy_key] = request_id
        await conn.execute(
            "INSERT INTO agent_requests (request_id, dialog_id, user_id, idempotency_key, request_hash, status) VALUES ($1, $2, $3, $4, $5, 'running')",
            request_id, payload.dialog_id, identity.user_id, payload.idempotency_key, req_hash)
        await conn.execute(
            "INSERT INTO messages (dialog_id, user_id, role, content, request_id) VALUES ($1, $2, 'user', $3, $4)",
            payload.dialog_id, identity.user_id, payload.text, request_id)

    async def stream():
        try:
            yield _sse({"event": "start", "data": {"request_id": request_id}})
            events, answer, status, trace = await engine.run_agent(
                request_id, identity, payload.dialog_id, payload.text, token,
                request.is_disconnected)
            for ev in events:
                yield _sse(ev)
        finally:
            _busy.pop(busy_key, None)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/v1/requests/{request_id}")
async def get_request(request_id: str, authorization: str = Header()) -> dict:
    """Состояние и трасса своего запроса."""
    identity = _bearer(authorization)
    p = await db.pool()
    async with p.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT request_id, dialog_id, status, answer, ttft_ms, duration_ms, trace, events FROM agent_requests WHERE request_id = $1 AND user_id = $2",
            request_id, identity.user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="request not found")
    return dict(row)


@app.post("/v1/memory")
async def remember(payload: MemoryWrite, authorization: str = Header()) -> dict:
    """Явное сохранение факта памяти владельца."""
    identity = _bearer(authorization)
    return await memory.save_fact(identity.user_id, payload.key, payload.value)


@app.get("/v1/memory")
async def list_memory(authorization: str = Header()) -> dict:
    """Действующие факты памяти владельца."""
    identity = _bearer(authorization)
    return {"facts": await memory.list_facts(identity.user_id)}


@app.delete("/v1/memory/{key}")
async def forget(key: str, authorization: str = Header()) -> dict:
    """Удаление своего факта памяти по ключу."""
    identity = _bearer(authorization)
    deleted = await memory.delete_fact(identity.user_id, key)
    if not deleted:
        raise HTTPException(status_code=404, detail="fact not found")
    return {"deleted": key}


@app.post("/v1/confirm")
async def confirm(payload: ConfirmRequest, authorization: str = Header(),
                  x_fault: str | None = Header(default=None)) -> dict:
    """Подтверждает предложение и создаёт обращение ровно один раз."""
    identity = _bearer(authorization)
    token = authorization.removeprefix("Bearer ").strip()
    p = await db.pool()
    async with p.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT proposal_id, user_id, content, status, ticket_id FROM proposals WHERE proposal_id = $1",
            payload.proposal_id)
        if row is None or row["user_id"] != identity.user_id:
            raise HTTPException(status_code=404, detail="proposal not found")
        if row["status"] == "confirmed" and row["ticket_id"]:
            return {"ticket_id": row["ticket_id"], "proposal_id": payload.proposal_id, "replayed": True}
        if row["status"] != "pending":
            raise HTTPException(status_code=409, detail="proposal not pending")
        content = row["content"] if isinstance(row["content"], dict) else json.loads(row["content"])
    body = {**content, "idempotency_key": f"proposal:{payload.proposal_id}"}
    headers = {"Authorization": f"Bearer {token}"}
    if x_fault:
        headers["X-Fault"] = x_fault
    async with tools.http_client() as c:
        r = await c.post("/v1/tickets", json=body, headers=headers)
    if r.status_code not in (200, 201):
        raise HTTPException(status_code=502, detail=f"domain error {r.status_code}")
    ticket = r.json()
    async with p.acquire() as conn:
        await conn.execute(
            "UPDATE proposals SET status = 'confirmed', ticket_id = $2 WHERE proposal_id = $1",
            payload.proposal_id, ticket["ticket_id"])
    return {"ticket_id": ticket["ticket_id"], "proposal_id": payload.proposal_id,
            "replayed": r.status_code == 200}
