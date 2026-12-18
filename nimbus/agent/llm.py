"""Клиент OpenAI-совместимого сервера: эмбеддинги и генерация."""
import os

from openai import AsyncOpenAI

from nimbus.config import load_config

_client: AsyncOpenAI | None = None


def client() -> AsyncOpenAI:
    """Клиент OpenAI-совместимого сервера модели."""
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            base_url=os.environ.get("LLM_BASE_URL", "http://ollama:11434/v1"),
            api_key=os.environ.get("LLM_API_KEY", "ollama"),
        )
    return _client


async def embed(texts: list[str]) -> list[list[float]]:
    """Эмбеддинги текстов через /v1/embeddings."""
    model = load_config()["embeddings"]["name"]
    out = []
    for i in range(0, len(texts), 32):
        r = await client().embeddings.create(model=model, input=texts[i:i + 32])
        out.extend(d.embedding for d in r.data)
    return out


def _no_think(messages: list[dict]) -> list[dict]:
    out = [dict(m) for m in messages]
    for m in reversed(out):
        if m["role"] == "user":
            m["content"] = (m.get("content") or "") + " /no_think"
            break
    return out


async def chat_stream(messages: list[dict], tools: list[dict] | None = None):
    """Потоковый вызов модели: фрагменты текста и накопленные tool_calls."""
    cfg = load_config()["model"]
    kwargs = dict(
        model=cfg["name"], messages=_no_think(messages),
        temperature=cfg["temperature"], max_tokens=cfg["max_output_tokens"], stream=True)
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"
    acc: dict[int, dict] = {}
    stream = await client().chat.completions.create(**kwargs)
    async for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta.content:
            yield {"type": "content", "text": delta.content}
        for tc in delta.tool_calls or []:
            slot = acc.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
            if tc.id:
                slot["id"] += tc.id
            if tc.function and tc.function.name:
                slot["name"] += tc.function.name
            if tc.function and tc.function.arguments:
                slot["arguments"] += tc.function.arguments
    if acc:
        yield {"type": "tool_calls", "calls": [acc[i] for i in sorted(acc)]}


async def chat_completion(messages: list[dict], max_tokens: int = 512) -> str:
    """Одиночный непотоковый вызов модели."""
    cfg = load_config()["model"]
    r = await client().chat.completions.create(
        model=cfg["name"], messages=_no_think(messages),
        temperature=0.0, max_tokens=max_tokens, stream=False)
    return r.choices[0].message.content or ""
