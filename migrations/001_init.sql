CREATE TABLE credentials (
    name       text PRIMARY KEY,               -- e.g. alder_feed, birch_finance
    token_hash text NOT NULL UNIQUE,           -- sha256 of a random token; token is never stored
    company    text NOT NULL,
    role       text NOT NULL CHECK (role IN ('feed', 'operations', 'finance'))
);

-- Current state: one row per (company, document). Highest applied revision wins.
CREATE TABLE documents (
    company      text    NOT NULL,
    document_id  text    NOT NULL,
    revision     integer NOT NULL CHECK (revision > 0),
    withdrawn    boolean NOT NULL,             -- withdrawal marker
    supplier     text,
    visibility   text CHECK (visibility IN ('operations', 'finance')),
    excerpt      text,
    supplier_key text GENERATED ALWAYS AS (lower(regexp_replace(supplier, '^\s+|\s+$', '', 'g'))) STORED,
    PRIMARY KEY (company, document_id),
    CHECK (withdrawn OR (supplier IS NOT NULL AND visibility IS NOT NULL AND excerpt IS NOT NULL))
);
CREATE INDEX documents_supplier_idx ON documents (company, supplier_key);

-- Append-only log of every accepted event (applied, stale, retry-safe, duplicate_revision).
CREATE TABLE events (
    company      text    NOT NULL,
    event_id     text    NOT NULL,
    document_id  text    NOT NULL,
    revision     integer NOT NULL CHECK (revision > 0),
    status       text    NOT NULL CHECK (status IN ('applied', 'stale', 'duplicate_revision')),
    payload      jsonb   NOT NULL,
    received_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company, event_id)
);
CREATE INDEX events_doc_rev_idx ON events (company, document_id, revision);
