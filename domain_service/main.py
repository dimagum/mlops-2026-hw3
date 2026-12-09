import os
from contextlib import asynccontextmanager

import asyncpg
from fastapi import Depends, FastAPI, Header, HTTPException


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = await asyncpg.create_pool(
        os.environ["DATABASE_URL"].replace("+asyncpg", ""),
        min_size=1, max_size=5,
    )
    yield
    await app.state.pool.close()


app = FastAPI(title="NimbusDesk Domain Service", lifespan=lifespan)

TOKEN_TO_USER = {
    os.environ[var]: user
    for var, user in [
        ("TOKEN_ALICE", "alice"), ("TOKEN_ANTON", "anton"),
        ("TOKEN_OLGA", "olga"), ("TOKEN_BORIS", "boris"),
    ]
    if os.environ.get(var)
}


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


async def current_identity(authorization: str = Header(default="")) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    user_id = TOKEN_TO_USER.get(authorization.removeprefix("Bearer "))
    if user_id is None:
        raise HTTPException(401, "unknown token")
    async with app.state.pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT user_id, tenant_id, role FROM identities WHERE user_id = $1",
            user_id,
        )
    if row is None:
        raise HTTPException(401, "unknown identity")
    return dict(row)


@app.get("/v1/account")
async def get_account(identity: dict = Depends(current_identity)):
    async with app.state.pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT tenant_id, name, plan, region,
                      storage_used_gib::float8  AS storage_used_gib,
                      storage_limit_gib::float8 AS storage_limit_gib
               FROM accounts WHERE tenant_id = $1""",
            identity["tenant_id"],
        )
    return dict(row)

ALLOWED_SERVICES = {"upload", "auth", "search"}


@app.get("/v1/services/{service_id}/status")
async def get_service_status(service_id: str, identity: dict = Depends(current_identity)):
    if service_id not in ALLOWED_SERVICES:
        raise HTTPException(404, "unknown service")
    
    async with app.state.pool.acquire() as conn:
        region = await conn.fetchval(
            "SELECT region FROM accounts WHERE tenant_id = $1",
            identity["tenant_id"],
        )
        row = await conn.fetchrow(
            """SELECT service_id, region, status, incident_id, description
               FROM service_statuses WHERE service_id = $1 AND region = $2""",
            service_id, region,
        )
    if row is None:
        raise HTTPException(404, "service status not found")
    return dict(row)


@app.get("/v1/tickets/{ticket_id}")
async def get_ticket(ticket_id: str, identity: dict = Depends(current_identity)):
    async with app.state.pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT ticket_id, user_id, tenant_id, service_id,
                      subject, description, priority, status
               FROM tickets WHERE ticket_id = $1""",
            ticket_id,
        )
    if row is None:
        raise HTTPException(404, "ticket not found")

    own_ticket = row["user_id"] == identity["user_id"]
    operator_same_tenant = (
        identity["role"] == "operator"
        and row["tenant_id"] == identity["tenant_id"]
    )
    if not (own_ticket or operator_same_tenant):
        raise HTTPException(404, "ticket not found")

    return dict(row)
