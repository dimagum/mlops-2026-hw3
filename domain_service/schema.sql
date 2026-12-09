CREATE TABLE IF NOT EXISTS identities (
    user_id   TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    role      TEXT NOT NULL CHECK (role IN ('user', 'operator'))
);

CREATE TABLE IF NOT EXISTS accounts (
    tenant_id         TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    plan              TEXT NOT NULL,
    region            TEXT NOT NULL,
    storage_used_gib  NUMERIC NOT NULL,
    storage_limit_gib NUMERIC NOT NULL
);

CREATE TABLE IF NOT EXISTS service_statuses (
    service_id  TEXT NOT NULL,
    region      TEXT NOT NULL,
    status      TEXT NOT NULL,
    incident_id TEXT,
    description TEXT NOT NULL,
    PRIMARY KEY (service_id, region)
);

CREATE TABLE IF NOT EXISTS tickets (
    ticket_id       TEXT PRIMARY KEY,
    user_id         TEXT NOT NULL REFERENCES identities(user_id),
    tenant_id       TEXT NOT NULL,
    service_id      TEXT NOT NULL,
    subject         TEXT NOT NULL,
    description     TEXT NOT NULL,
    priority        TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'open',
    idempotency_key TEXT UNIQUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE SEQUENCE IF NOT EXISTS ticket_seq START WITH 1000;

ALTER TABLE tickets DROP CONSTRAINT IF EXISTS tickets_idempotency_key_key;
CREATE UNIQUE INDEX IF NOT EXISTS tickets_user_idem
    ON tickets (user_id, idempotency_key);