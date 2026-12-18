from nimbus.agent import retrieval
from nimbus.storage import db

_DOC_V1 = {"document_id": "test_rule", "version": 1, "title": "Правило",
           "text": "Лимит составляет 100 единиц.", "scope": "public", "tenant_id": None,
           "status": "current", "source_kind": "manual"}
_DOC_V2 = {**_DOC_V1, "version": 2, "text": "Лимит составляет 200 единиц."}


async def test_reindex_removes_old_version():
    """Обновление документа исключает старую версию из поиска, дубли не создаются."""
    await retrieval.index_documents([_DOC_V1])
    hits = await retrieval.search(_DOC_V1["text"], 3)
    assert any(h["document_id"] == "test_rule" and h["version"] == 1 for h in hits)
    await retrieval.index_documents([_DOC_V2])
    hits = await retrieval.search(_DOC_V1["text"], 3)
    assert not any(h["document_id"] == "test_rule" and h["version"] == 1 for h in hits)
    hits = await retrieval.search(_DOC_V2["text"], 3)
    assert any(h["document_id"] == "test_rule" and h["version"] == 2 for h in hits)
    await retrieval.index_documents([_DOC_V2])
    p = await db.pool()
    async with p.acquire() as conn:
        n = await conn.fetchval(
            "SELECT count(*) FROM knowledge_chunks WHERE document_id = 'test_rule' AND version = 2")
    assert n == 1
