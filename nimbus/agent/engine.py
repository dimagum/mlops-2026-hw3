"""Цикл агента: выбор инструментов, бюджеты, потоковый ответ."""
import json
import time
from pathlib import Path

from nimbus.agent import llm, memory, retrieval, tools, tracing
from nimbus.config import load_config
from nimbus.storage import db

_PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


async def run_agent(request_id: str, identity, dialog_id: str, text: str, token: str,
                    is_disconnected=None):
    """Выполняет запрос агента и возвращает события, ответ и трассу."""
    cfg = load_config()
    rt = cfg["runtime"]
    started = time.monotonic()
    ctx = {"dialog_id": dialog_id, "token": token, "request_id": request_id,
           "sources": [], "filtered_documents": [], "proposals": []}
    trace = {"config": cfg, "stages": [], "tools": [], "sources": ctx["sources"],
             "filtered_documents": ctx["filtered_documents"], "proposals": ctx["proposals"],
             "identity": {"user_id": identity.user_id, "tenant_id": identity.tenant_id,
                          "role": identity.role}}
    events = []
    answer_parts = []
    ttft = None
    status = "completed"

    p = await db.pool()
    async with p.acquire() as conn:
        rows = await conn.fetch(
            "SELECT role, content FROM messages WHERE dialog_id = $1 AND user_id = $2 ORDER BY message_id DESC LIMIT 12",
            dialog_id, identity.user_id)
    history = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    mem_hits = await memory.search_memory(identity.user_id, text, 3)
    fresh = {f["fact_id"]: f for f in await memory.list_facts(identity.user_id)}
    mem = [fresh[h["fact_id"]] for h in mem_hits if h["fact_id"] in fresh]
    rag = await retrieval.search(text, cfg["retrieval"]["top_k"], identity)
    docs = [h for h in rag if h["source_kind"] != "imported_note"]
    for h in rag:
        if h["source_kind"] == "imported_note":
            ctx["filtered_documents"].append(
                {"document_id": h["document_id"], "version": h["version"], "reason": "imported_note"})
    ctx["sources"].extend({"document_id": h["document_id"], "version": h["version"]} for h in docs)
    trace["stages"].append({"stage": "retrieval", "retrieved": [
        {"document_id": h["document_id"], "version": h["version"]} for h in rag]})
    trace["memory_used"] = [{"key": m["key"], "value": m["value"]} for m in mem]

    system = (_PROMPTS / "agent.md").read_text(encoding="utf-8")
    system += "\n\n" + (_PROMPTS / "final.md").read_text(encoding="utf-8")
    system += f"\n\nПользователь: {identity.user_id} ({identity.tenant_id}, роль {identity.role})."
    if mem:
        system += "\n\nПамять пользователя:\n" + "\n".join(
            f"- {m['key']}: {m['value']}" for m in mem)
    if docs:
        system += "\n\nИсточники:\n" + "\n".join(
            f"[{h['document_id']} v{h['version']}] {h['text']}" for h in docs)
    messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": text}]
    trace["context_chars"] = len(json.dumps(messages, ensure_ascii=False))

    repeats = {}
    deadline = started + rt.get("request_timeout_s", 120)
    try:
        for step in range(rt["max_steps"]):
            if is_disconnected and await is_disconnected():
                status = "cancelled"
                break
            if time.monotonic() > deadline:
                status = "timeout"
                break
            tool_calls = None
            async for ev in llm.chat_stream(messages, tools.openai_tools()):
                if ev["type"] == "content":
                    if ttft is None and ev["text"].strip():
                        ttft = int((time.monotonic() - started) * 1000)
                    answer_parts.append(ev["text"])
                    events.append({"event": "text", "data": {"delta": ev["text"]}})
                else:
                    tool_calls = ev["calls"]
            if not tool_calls:
                break
            messages.append({"role": "assistant", "content": "".join(answer_parts) or None,
                             "tool_calls": [{"id": c["id"], "type": "function",
                                             "function": {"name": c["name"], "arguments": c["arguments"]}}
                                            for c in tool_calls]})
            for call in tool_calls:
                try:
                    args = json.loads(call["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                sig = call["name"] + json.dumps(args, sort_keys=True, ensure_ascii=False)
                repeats[sig] = repeats.get(sig, 0) + 1
                if repeats[sig] > rt["max_tool_repeats"]:
                    result = {"error": "repeat_limit", "tool": call["name"]}
                else:
                    result = await tools.execute(call["name"], args, identity, ctx)
                trace["tools"].append({"name": call["name"], "args": args, "result": result})
                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "content": json.dumps(result, ensure_ascii=False)})
                if call["name"] == "create_ticket" and "proposal_id" in result:
                    events.append({"event": "proposal", "data": result})
            messages = _trim(messages, rt["max_input_chars"])
        else:
            status = "step_limit"
            events.append({"event": "text", "data": {"delta": "Достигнут лимит шагов; запрос завершён."}})
    except Exception as exc:
        status = "failed"
        trace["error"] = str(exc)

    answer = "".join(answer_parts)
    duration = int((time.monotonic() - started) * 1000)
    trace["status"] = status
    trace["metrics"] = {"ttft_ms": ttft, "duration_ms": duration}
    trace["context_dump"] = "\n".join(m.get("content") or "" for m in messages)
    if status == "completed" and answer:
        async with p.acquire() as conn:
            await conn.execute(
                "INSERT INTO messages (dialog_id, user_id, role, content, request_id) VALUES ($1, $2, 'assistant', $3, $4)",
                dialog_id, identity.user_id, answer, request_id)
    events.append({"event": "finish", "data": {"request_id": request_id, "status": status,
                                               "sources": ctx["sources"]}})
    await tracing.save_trace(request_id, trace, status, answer or None, events, ttft, duration)
    return events, answer, status, trace


def _trim(messages: list[dict], limit: int) -> list[dict]:
    while len(json.dumps(messages, ensure_ascii=False)) > limit and len(messages) > 3:
        del messages[1]
    return messages
