import asyncio
import json
import sys
from pathlib import Path

from nimbus.storage import db
from nimbus.agent import retrieval

_DATA = Path(__file__).resolve().parents[1] / "data" / "service_state.json"


async def seed_domain() -> None:
    """Загружает service_state.json в схему domain."""
    state = json.loads(_DATA.read_text(encoding="utf-8"))
    p = await db.pool()
    async with p.acquire() as conn:
        await db.apply_schema(conn)
        await conn.executemany(
            """
            INSERT INTO domain.identities (user_id, tenant_id, role)
            VALUES ($1, $2, $3)
            ON CONFLICT (user_id) DO UPDATE
            SET tenant_id = EXCLUDED.tenant_id, role = EXCLUDED.role
            """,
            [(u["user_id"], u["tenant_id"], u["role"]) for u in state["identities"]],
        )
        await conn.executemany(
            """
            INSERT INTO domain.accounts
                (tenant_id, name, plan, region, storage_used_gib, storage_limit_gib)
            VALUES ($1, $2, $3, $4, $5, $6)
            ON CONFLICT (tenant_id) DO UPDATE
            SET name = EXCLUDED.name, plan = EXCLUDED.plan, region = EXCLUDED.region,
                storage_used_gib = EXCLUDED.storage_used_gib,
                storage_limit_gib = EXCLUDED.storage_limit_gib
            """,
            [(a["tenant_id"], a["name"], a["plan"], a["region"],
              a["storage_used_gib"], a["storage_limit_gib"]) for a in state["accounts"]],
        )
        await conn.executemany(
            """
            INSERT INTO domain.service_statuses
                (service_id, region, status, incident_id, description)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (service_id, region) DO UPDATE
            SET status = EXCLUDED.status, incident_id = EXCLUDED.incident_id,
                description = EXCLUDED.description
            """,
            [(s["service_id"], s["region"], s["status"], s["incident_id"], s["description"])
             for s in state["service_statuses"]],
        )
        await conn.executemany(
            """
            INSERT INTO domain.tickets
                (ticket_id, user_id, tenant_id, service_id,
                 subject, description, priority, status)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            ON CONFLICT (ticket_id) DO NOTHING
            """,
            [(t["ticket_id"], t["user_id"], t["tenant_id"], t["service_id"],
              t["subject"], t["description"], t["priority"], t["status"])
             for t in state["tickets"]],
        )
    await p.close()


async def seed_app() -> None:
    """Индексирует корпус документов."""
    p = await db.pool()
    async with p.acquire() as conn:
        await db.apply_schema(conn)
    await p.close()
    db._pool = None
    docs = [json.loads(line) for line in _DATA.with_name("knowledge.jsonl")
            .read_text(encoding="utf-8").splitlines() if line.strip()]
    await retrieval.index_documents(docs)


def main() -> None:
    """Загружает выданные данные: domain или app."""
    mode = sys.argv[1] if len(sys.argv) > 1 else "domain"
    if mode == "domain":
        asyncio.run(seed_domain())
    elif mode == "app":
        asyncio.run(seed_app())
    else:
        raise SystemExit(f"unknown mode: {mode}")


if __name__ == "__main__":
    main()