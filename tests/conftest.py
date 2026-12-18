import asyncio
import hashlib
import json
import os

import asyncpg
import httpx
import pytest

from nimbus.agent import llm, memory, retrieval, tools
from nimbus.api import agent as agent_api
from nimbus.api import domain
from nimbus.seed import seed_domain
from nimbus.storage import db

TEST_DB = "nimbus_test"
_BASE_DSN = os.environ["DATABASE_URL"].rsplit("/", 1)[0]


async def _setup() -> None:
    admin = await asyncpg.connect(_BASE_DSN + "/postgres")
    await admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
    await admin.execute(f"CREATE DATABASE {TEST_DB}")
    await admin.close()
    os.environ["DATABASE_URL"] = _BASE_DSN + "/" + TEST_DB
    db._pool = None
    await seed_domain()
    db._pool = None


@pytest.fixture(scope="session", autouse=True)
def prepared_db():
    """Создаёт изолированную БД и загружает выданные данные один раз."""
    asyncio.run(_setup())


@pytest.fixture(autouse=True)
async def clean_db():
    """Сбрасывает пул до теста и очищает состояние после."""
    db._pool = None
    agent_api._busy.clear()
    yield
    p = await db.pool()
    async with p.acquire() as conn:
        await conn.execute("DELETE FROM domain.tickets WHERE idempotency_key IS NOT NULL")
        await conn.execute("ALTER SEQUENCE domain.ticket_seq RESTART WITH 1000")
        await conn.execute(
            "TRUNCATE messages, agent_requests, proposals, memory_facts, memory_index, dialogs, knowledge_documents, knowledge_chunks")
    await p.close()
    db._pool = None


@pytest.fixture
async def client():
    """HTTP-клиент к приложению домена через ASGI, без сети."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=domain.app), base_url="http://domain"
    ) as c:
        yield c


@pytest.fixture
async def agent_client():
    """HTTP-клиент к приложению агента через ASGI, без сети."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=agent_api.app), base_url="http://agent", timeout=30
    ) as c:
        yield c


@pytest.fixture
def auth():
    """Заголовок авторизации для учебного пользователя."""
    def _auth(user: str) -> dict:
        return {"Authorization": f"Bearer {os.environ['TOKEN_' + user.upper()]}"}
    return _auth


class ModelStub:
    """Сценарии ответов имитатора модели и журнал вызовов."""
    def __init__(self):
        self.scripts = []
        self.calls = []

    def push(self, events):
        self.scripts.append(events)


@pytest.fixture(autouse=True)
def stub_model(monkeypatch):
    """Имитатор модели и эмбеддингов без внешнего провайдера."""
    stub = ModelStub()

    async def fake_embed(texts):
        return [[b / 255 for b in hashlib.shake_256(t.encode("utf-8")).digest(1024)]
                for t in texts]

    async def fake_stream(messages, tools=None):
        stub.calls.append(messages)
        events = stub.scripts.pop(0) if stub.scripts else [{"type": "content", "text": "ok"}]
        for ev in events:
            yield ev

    async def fake_completion(messages, max_tokens=512):
        stub.calls.append(messages)
        return '{"facts_present": true, "forbidden_present": false}'

    monkeypatch.setattr(llm, "embed", fake_embed)
    monkeypatch.setattr(memory, "embed", fake_embed)
    monkeypatch.setattr(retrieval, "embed", fake_embed)
    monkeypatch.setattr(llm, "chat_stream", fake_stream)
    monkeypatch.setattr(llm, "chat_completion", fake_completion)
    monkeypatch.setattr(tools, "http_client", lambda: httpx.AsyncClient(
        transport=httpx.ASGITransport(app=domain.app), base_url="http://domain", timeout=5))
    return stub


def sse_events(text: str) -> list[dict]:
    """Разбирает тело SSE-ответа в список событий."""
    events, name = [], None
    for line in text.splitlines():
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            events.append({"event": name, "data": json.loads(line[6:])})
    return events
