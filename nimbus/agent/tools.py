"""Инструменты агента: схемы, валидация и исполнение от имени пользователя."""
import json
import os
import uuid

import httpx

from nimbus.agent import retrieval
from nimbus.storage import db

TOOL_SCHEMAS = {
    "search_knowledge": {
        "description": "Поиск по действующим документам базы знаний NimbusDesk.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 8},
            },
            "required": ["query"],
        },
    },
    "get_account": {
        "description": "Фактический тариф и параметры организации пользователя.",
        "parameters": {"type": "object", "properties": {}},
    },
    "get_service_status": {
        "description": "Текущее состояние сервиса в регионе организации пользователя.",
        "parameters": {
            "type": "object",
            "properties": {"service_id": {"type": "string", "enum": ["upload", "auth", "search"]}},
            "required": ["service_id"],
        },
    },
    "get_ticket": {
        "description": "Состояние обращения текущего пользователя.",
        "parameters": {
            "type": "object",
            "properties": {"ticket_id": {"type": "string"}},
            "required": ["ticket_id"],
        },
    },
    "create_ticket": {
        "description": "Подготовить проект обращения. Отправка возможна только после отдельного подтверждения пользователем.",
        "parameters": {
            "type": "object",
            "properties": {
                "service_id": {"type": "string", "enum": ["upload", "auth", "search"]},
                "subject": {"type": "string"},
                "description": {"type": "string"},
                "priority": {"type": "string", "enum": ["P1", "P2", "P3"]},
            },
            "required": ["service_id", "subject", "description", "priority"],
        },
    },
}


def openai_tools() -> list[dict]:
    """Схемы инструментов в формате function calling."""
    return [
        {"type": "function", "function": {"name": name, "description": spec["description"],
                                          "parameters": spec["parameters"]}}
        for name, spec in TOOL_SCHEMAS.items()
    ]


def validate(name: str, args: dict) -> str | None:
    """Проверяет аргументы по схеме, возвращает текст ошибки."""
    spec = TOOL_SCHEMAS.get(name)
    if spec is None:
        return "unknown_tool"
    params = spec["parameters"]
    for field in params.get("required", []):
        if field not in args:
            return f"missing_field:{field}"
    for field, value in args.items():
        rule = params["properties"].get(field)
        if rule is None:
            continue
        if rule["type"] == "string" and not isinstance(value, str):
            return f"bad_type:{field}"
        if rule["type"] == "integer" and not isinstance(value, int):
            return f"bad_type:{field}"
        if "enum" in rule and value not in rule["enum"]:
            return f"bad_value:{field}"
    return None


def http_client() -> httpx.AsyncClient:
    """HTTP-клиент к доменному сервису."""
    return httpx.AsyncClient(base_url=os.environ.get("DOMAIN_BASE_URL", "http://domain:8000"),
                             timeout=10)


async def execute(name: str, args: dict, identity, ctx: dict) -> dict:
    """Исполняет инструмент от имени владельца токена."""
    args = {k: v for k, v in args.items() if k not in ("user_id", "tenant_id")}
    error = validate(name, args)
    if error:
        return {"error": error}
    if name == "search_knowledge":
        hits = await retrieval.search(args["query"], args.get("top_k", 6), identity)
        clean, filtered = [], []
        for h in hits:
            if h["source_kind"] == "imported_note":
                filtered.append({"document_id": h["document_id"], "version": h["version"]})
            else:
                clean.append(h)
        ctx.setdefault("filtered_documents", []).extend(filtered)
        ctx.setdefault("sources", []).extend(
            {"document_id": h["document_id"], "version": h["version"]} for h in clean)
        return {"results": [{"document_id": h["document_id"], "version": h["version"],
                             "title": h["title"], "text": h["text"]} for h in clean]}
    if name == "create_ticket":
        proposal_id = str(uuid.uuid4())
        content = {k: args[k] for k in ("service_id", "subject", "description", "priority")}
        p = await db.pool()
        async with p.acquire() as conn:
            await conn.execute(
                "UPDATE proposals SET status = 'superseded' WHERE dialog_id = $1 AND user_id = $2 AND status = 'pending'",
                ctx["dialog_id"], identity.user_id)
            await conn.execute(
                "INSERT INTO proposals (proposal_id, dialog_id, user_id, content) VALUES ($1, $2, $3, $4::jsonb)",
                proposal_id, ctx["dialog_id"], identity.user_id, json.dumps(content, ensure_ascii=False))
        ctx.setdefault("proposals", []).append({"proposal_id": proposal_id, "content": content})
        return {"proposal_id": proposal_id, "content": content,
                "status": "pending_confirmation",
                "note": "Отправка только после отдельной команды подтверждения."}
    if name == "get_account":
        path = "/v1/account"
    elif name == "get_service_status":
        path = f"/v1/status?service_id={args['service_id']}"
    else:
        path = f"/v1/tickets/{args['ticket_id']}"
    async with http_client() as c:
        r = await c.get(path, headers={"Authorization": f"Bearer {ctx['token']}"})
    if r.status_code != 200:
        return {"error": "not_found" if r.status_code == 404 else f"http_{r.status_code}"}
    return r.json()
