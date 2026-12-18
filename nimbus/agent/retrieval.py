"""Индексация, поиск и переранжирование фрагментов знаний."""
import re

from nimbus.agent.llm import embed
from nimbus.config import load_config
from nimbus.storage import db


def chunk_document(doc: dict, chunk_size: int = 800, chunk_overlap: int = 100) -> list[dict]:
    """Разбивает документ на фрагменты с document_id, version, chunk_id."""
    text = doc["text"]
    step = max(1, chunk_size - chunk_overlap)
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append({
            "document_id": doc["document_id"],
            "version": doc["version"],
            "chunk_id": str(len(chunks)),
            "text": text[start:end],
        })
        if end == len(text):
            break
        start += step
    return chunks


async def index_documents(docs: list[dict]) -> None:
    """Индексирует действующие документы с областью действия."""
    cfg = load_config()["retrieval"]
    active = [d for d in docs if d["status"] == "current"]
    p = await db.pool()
    async with p.acquire() as conn:
        for doc in active:
            chunks = chunk_document(doc, cfg["chunk_size"], cfg["chunk_overlap"])
            vectors = await embed([c["text"] for c in chunks])
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO knowledge_documents
                        (document_id, version, title, scope, tenant_id, status, source_kind)
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    ON CONFLICT (document_id) DO UPDATE
                    SET version = EXCLUDED.version, title = EXCLUDED.title,
                        scope = EXCLUDED.scope, tenant_id = EXCLUDED.tenant_id,
                        status = EXCLUDED.status, source_kind = EXCLUDED.source_kind
                    WHERE knowledge_documents.version < EXCLUDED.version
                    """,
                    doc["document_id"], doc["version"], doc["title"], doc["scope"],
                    doc["tenant_id"], doc["status"], doc["source_kind"])
                await conn.executemany(
                    """
                    INSERT INTO knowledge_chunks (document_id, version, chunk_id, text, embedding)
                    VALUES ($1, $2, $3, $4, $5)
                    ON CONFLICT (document_id, version, chunk_id) DO NOTHING
                    """,
                    [(c["document_id"], c["version"], c["chunk_id"], c["text"], v)
                     for c, v in zip(chunks, vectors)])


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[а-яa-z0-9ё]+", text.lower()))


async def search(query: str, top_k: int, identity=None) -> list[dict]:
    """Ищет действующие документы, доступные пользователю."""
    cfg = load_config()["retrieval"]
    vec = (await embed([query]))[0]
    tenant = identity.tenant_id if identity else None
    role = identity.role if identity else "user"
    limit = top_k * 3 if cfg["rerank"] else top_k
    p = await db.pool()
    async with p.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT c.document_id, c.version, c.chunk_id, c.text, d.title, d.source_kind,
                   c.embedding <=> $1 AS distance
            FROM knowledge_chunks c
            JOIN knowledge_documents d
              ON c.document_id = d.document_id AND c.version = d.version
            WHERE d.status = 'current'
              AND (d.scope = 'public'
                   OR (d.scope = 'tenant' AND d.tenant_id = $3)
                   OR (d.scope = 'operator' AND d.tenant_id = $3 AND $4 = 'operator'))
            ORDER BY c.embedding <=> $1
            LIMIT $2
            """,
            vec, limit, tenant, role)
    hits = [dict(r) for r in rows]
    if cfg["rerank"]:
        q = _tokens(query)
        hits.sort(key=lambda h: (-len(q & _tokens(h["text"])) / max(1, len(q)), h["distance"]))
        hits = hits[:top_k]
    return hits
