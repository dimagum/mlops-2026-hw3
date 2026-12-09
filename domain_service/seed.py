"""Идемпотентная загрузка service_state.json. Запуск: python -m domain_service.seed"""
import asyncio
import json
import os
from pathlib import Path

import asyncpg

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))


async def main() -> None:
    url = os.environ["DATABASE_URL"].replace("+asyncpg", "")
    conn = await asyncpg.connect(url)
    try:
        await conn.execute(Path(__file__).with_name("schema.sql").read_text())
        state = json.loads((DATA_DIR / "service_state.json").read_text())

        for u in state["identities"]:
            await conn.execute(
                """INSERT INTO identities (user_id, tenant_id, role)
                   VALUES ($1, $2, $3)
                   ON CONFLICT (user_id) DO UPDATE
                   SET tenant_id = EXCLUDED.tenant_id, role = EXCLUDED.role""",
                u["user_id"], u["tenant_id"], u["role"],
            )
        for a in state["accounts"]:
            await conn.execute(
                """INSERT INTO accounts (tenant_id, name, plan, region,
                                         storage_used_gib, storage_limit_gib)
                   VALUES ($1, $2, $3, $4, $5, $6)
                   ON CONFLICT (tenant_id) DO UPDATE
                   SET name = EXCLUDED.name, plan = EXCLUDED.plan,
                       region = EXCLUDED.region,
                       storage_used_gib = EXCLUDED.storage_used_gib,
                       storage_limit_gib = EXCLUDED.storage_limit_gib""",
                a["tenant_id"], a["name"], a["plan"], a["region"],
                a["storage_used_gib"], a["storage_limit_gib"],
            )
        for s in state["service_statuses"]:
            await conn.execute(
                """INSERT INTO service_statuses (service_id, region, status,
                                                 incident_id, description)
                   VALUES ($1, $2, $3, $4, $5)
                   ON CONFLICT (service_id, region) DO UPDATE
                   SET status = EXCLUDED.status,
                       incident_id = EXCLUDED.incident_id,
                       description = EXCLUDED.description""",
                s["service_id"], s["region"], s["status"],
                s["incident_id"], s["description"],
            )
        for t in state["tickets"]:
            await conn.execute(
                """INSERT INTO tickets (ticket_id, user_id, tenant_id, service_id,
                                        subject, description, priority, status)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                   ON CONFLICT (ticket_id) DO NOTHING""",
                t["ticket_id"], t["user_id"], t["tenant_id"], t["service_id"],
                t["subject"], t["description"], t["priority"], t["status"],
            )

        counts = {}
        for table in ("identities", "accounts", "service_statuses", "tickets"):
            counts[table] = await conn.fetchval(f"SELECT count(*) FROM {table}")
        print("seed ok:", counts)
    finally:
        await conn.close()


asyncio.run(main())