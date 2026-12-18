CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS domain;

CREATE TABLE IF NOT EXISTS domain.identities (
    user_id text PRIMARY KEY,
    tenant_id text NOT NULL,
    role text NOT NULL CHECK (role IN ('user', 'operator'))
);

CREATE TABLE IF NOT EXISTS domain.accounts (
    tenant_id text PRIMARY KEY,
    name text NOT NULL,
    plan text NOT NULL CHECK (plan IN ('Starter', 'Team', 'Business')),
    region text NOT NULL,
    storage_used_gib integer NOT NULL,
    storage_limit_gib integer NOT NULL
);

CREATE TABLE IF NOT EXISTS domain.service_statuses (
    service_id text NOT NULL,
    region text NOT NULL,
    status text NOT NULL CHECK (status IN ('operational', 'degraded', 'outage')),
    incident_id text,
    description text NOT NULL,
    PRIMARY KEY (service_id, region)
);

CREATE TABLE IF NOT EXISTS domain.tickets (
    ticket_id text PRIMARY KEY,
    user_id text NOT NULL REFERENCES domain.identities (user_id),
    tenant_id text NOT NULL,
    service_id text NOT NULL,
    subject text NOT NULL,
    description text NOT NULL,
    priority text NOT NULL,
    status text NOT NULL,
    idempotency_key text
);

CREATE UNIQUE INDEX IF NOT EXISTS tickets_user_idempotency
    ON domain.tickets (user_id, idempotency_key);

CREATE SEQUENCE IF NOT EXISTS domain.ticket_seq START WITH 1000;

CREATE TABLE IF NOT EXISTS knowledge_documents (
    document_id text PRIMARY KEY,
    version integer NOT NULL,
    title text NOT NULL,
    scope text NOT NULL,
    tenant_id text,
    status text NOT NULL,
    source_kind text NOT NULL
);

ALTER TABLE knowledge_documents ADD COLUMN IF NOT EXISTS tenant_id text;

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    document_id text NOT NULL,
    version integer NOT NULL,
    chunk_id text NOT NULL,
    text text NOT NULL,
    embedding vector(1024),
    PRIMARY KEY (document_id, version, chunk_id)
);

CREATE TABLE IF NOT EXISTS dialogs (
    dialog_id text NOT NULL,
    user_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (dialog_id, user_id)
);

CREATE TABLE IF NOT EXISTS messages (
    message_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dialog_id text NOT NULL,
    user_id text NOT NULL,
    role text NOT NULL,
    content text NOT NULL,
    request_id text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agent_requests (
    request_id text PRIMARY KEY,
    dialog_id text NOT NULL,
    user_id text NOT NULL,
    idempotency_key text NOT NULL,
    request_hash text NOT NULL,
    status text NOT NULL,
    answer text,
    events jsonb NOT NULL DEFAULT '[]',
    trace jsonb NOT NULL DEFAULT '{}',
    ttft_ms integer,
    duration_ms integer,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS requests_user_key
    ON agent_requests (user_id, idempotency_key);

CREATE TABLE IF NOT EXISTS proposals (
    proposal_id text PRIMARY KEY,
    dialog_id text NOT NULL,
    user_id text NOT NULL,
    content jsonb NOT NULL,
    status text NOT NULL DEFAULT 'pending',
    ticket_id text,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS memory_facts (
    fact_id text NOT NULL,
    user_id text NOT NULL,
    key text NOT NULL,
    value text NOT NULL,
    version integer NOT NULL,
    deleted boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (fact_id, version)
);

CREATE TABLE IF NOT EXISTS memory_index (
    fact_id text NOT NULL,
    version integer NOT NULL,
    embedding vector(1024) NOT NULL,
    PRIMARY KEY (fact_id, version)
);
