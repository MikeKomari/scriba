-- Scriba v1 schema. Money is numeric, never float. Migrations are additive (TSD "Rollback").

CREATE TABLE documents (
    id              uuid PRIMARY KEY,
    file_sha256     char(64) NOT NULL UNIQUE,          -- ADR 0006
    filename        text NOT NULL,
    media_type      text NOT NULL,
    page_count      int NOT NULL,
    size_bytes      bigint NOT NULL,
    status          text NOT NULL CHECK (status IN
                    ('processing','auto_approved','in_review','failed','approved','rejected','exported')),
    review_reasons  jsonb NOT NULL DEFAULT '[]',
    -- copied from the current extraction for listing, search and duplicate checks
    vendor_name     text,
    vendor_npwp     text,
    invoice_number  text,
    total           numeric,
    currency        text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    processed_at    timestamptz,
    approved_at     timestamptz,
    exported_at     timestamptz,
    last_error      text,
    version         int NOT NULL DEFAULT 1             -- optimistic locking for reviews
);
CREATE INDEX documents_status_created ON documents (status, created_at);
CREATE INDEX documents_approved ON documents (approved_at) WHERE approved_at IS NOT NULL;
CREATE INDEX documents_dup ON documents (lower(invoice_number), total);

CREATE TABLE jobs (                                     -- ADR 0005
    id          uuid PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES documents (id),
    state       text NOT NULL CHECK (state IN ('queued','done','failed')),
    attempts    int NOT NULL DEFAULT 0,
    run_after   timestamptz NOT NULL DEFAULT now(),
    last_error  text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX jobs_claim ON jobs (run_after) WHERE state = 'queued';

CREATE TABLE extractions (
    id               uuid PRIMARY KEY,
    document_id      uuid NOT NULL REFERENCES documents (id),
    version          int NOT NULL,
    extractor        text NOT NULL CHECK (extractor IN ('agent','baseline','human')),
    schema_version   int NOT NULL,
    data             jsonb NOT NULL,
    field_confidence jsonb NOT NULL DEFAULT '{}',
    validation       jsonb NOT NULL DEFAULT '[]',
    revision_rounds  int NOT NULL DEFAULT 0,
    is_current       bool NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, version)
);
CREATE UNIQUE INDEX extractions_one_current ON extractions (document_id) WHERE is_current;

CREATE TABLE trace_steps (                              -- ADR 0007; may hold document text
    id          bigserial PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES documents (id),
    run_id      uuid NOT NULL,
    seq         int NOT NULL,
    kind        text NOT NULL,
    name        text NOT NULL,
    input       jsonb,
    output      jsonb,
    error       text,
    latency_ms  int NOT NULL DEFAULT 0,
    model       text,
    tokens_in   int NOT NULL DEFAULT 0,
    tokens_out  int NOT NULL DEFAULT 0,
    cost_usd    numeric,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX trace_steps_doc ON trace_steps (document_id, run_id, seq);

CREATE TABLE ocr_words (
    id          bigserial PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES documents (id),
    page        int NOT NULL,          -- from 1
    text        text NOT NULL,
    box         real[] NOT NULL        -- x0, y0, x1, y1 as page fractions
);
CREATE INDEX ocr_words_doc ON ocr_words (document_id, page);

CREATE TABLE reviews (
    id              uuid PRIMARY KEY,
    document_id     uuid NOT NULL REFERENCES documents (id),
    action          text NOT NULL CHECK (action IN ('approve','correct_and_approve','reject')),
    override_reason text,
    reviewed_at     timestamptz NOT NULL DEFAULT now(),
    seconds_spent   int NOT NULL DEFAULT 0
);

CREATE TABLE corrections (                              -- labelled data (PRD R-12)
    id              uuid PRIMARY KEY,
    review_id       uuid NOT NULL REFERENCES reviews (id),
    document_id     uuid NOT NULL REFERENCES documents (id),
    field_path      text NOT NULL,
    suggested_value jsonb,
    corrected_value jsonb,
    confidence_was  text
);

CREATE TABLE vendors (
    id             uuid PRIMARY KEY,
    name           text NOT NULL,
    npwp           text,
    bank_name      text,
    account_number text
);

CREATE TABLE outbox_events (                            -- ADR 0009
    id          uuid PRIMARY KEY,                       -- sent to receivers as the event id
    document_id uuid NOT NULL REFERENCES documents (id),
    target      text NOT NULL CHECK (target IN ('webhook','catena')),
    type        text NOT NULL,
    payload     jsonb NOT NULL,
    state       text NOT NULL CHECK (state IN ('pending','delivered','dead')),
    attempts    int NOT NULL DEFAULT 0,
    run_after   timestamptz NOT NULL DEFAULT now(),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX outbox_claim ON outbox_events (run_after) WHERE state = 'pending';

CREATE TABLE webhook_deliveries (
    id          bigserial PRIMARY KEY,
    event_id    uuid NOT NULL REFERENCES outbox_events (id),
    attempt     int NOT NULL,
    status_code int,
    error       text,
    at          timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE usage_daily (
    day            date PRIMARY KEY,
    uploads        int NOT NULL DEFAULT 0,
    model_cost_usd numeric NOT NULL DEFAULT 0
);

CREATE TABLE audit_log (                                -- account-number reveals and reviews
    id          bigserial PRIMARY KEY,
    document_id uuid REFERENCES documents (id),
    action      text NOT NULL,
    at          timestamptz NOT NULL DEFAULT now()
);
