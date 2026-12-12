-- Initial schema for Personal Finance Tracker.
-- Money is NUMERIC(14,2); calendar dates are DATE (no time zone shifting).
-- Ownership: every user-owned row carries user_id, and cross-table references use
-- composite foreign keys that include user_id, so the database itself refuses
-- links between rows of different users.

CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email           TEXT NOT NULL CHECK (length(email) BETWEEN 3 AND 254),
    password_hash   TEXT NOT NULL,
    display_name    TEXT CHECK (display_name IS NULL OR length(display_name) <= 80),
    base_currency   CHAR(3) NOT NULL DEFAULT 'KZT' CHECK (base_currency ~ '^[A-Z]{3}$'),
    timezone        TEXT NOT NULL DEFAULT 'Asia/Almaty',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email));

CREATE TABLE sessions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  CHAR(64) NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL,
    revoked_at  TIMESTAMPTZ,
    CHECK (expires_at > created_at)
);
CREATE INDEX ix_sessions_user ON sessions (user_id);

CREATE TABLE categories (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 60),
    kind        TEXT NOT NULL CHECK (kind IN ('income', 'expense')),
    color       TEXT CHECK (color IS NULL OR color ~ '^#[0-9a-fA-F]{6}$'),
    icon        TEXT CHECK (icon IS NULL OR length(icon) <= 40),
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    is_default  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_categories_id_user_kind UNIQUE (id, user_id, kind)
);
CREATE UNIQUE INDEX uq_categories_user_kind_name ON categories (user_id, kind, lower(name));

CREATE TABLE import_jobs (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename                TEXT NOT NULL CHECK (length(filename) <= 255),
    file_sha256             CHAR(64) NOT NULL,
    file_size               INTEGER NOT NULL CHECK (file_size >= 0),
    encoding                TEXT NOT NULL,
    delimiter               TEXT NOT NULL,
    headers                 JSONB NOT NULL,
    rows                    JSONB NOT NULL,
    mapping                 JSONB,
    validation              JSONB,
    status                  TEXT NOT NULL DEFAULT 'uploaded'
                            CHECK (status IN ('uploaded', 'validated', 'committed', 'discarded')),
    imported_count          INTEGER NOT NULL DEFAULT 0 CHECK (imported_count >= 0),
    skipped_duplicate_count INTEGER NOT NULL DEFAULT 0 CHECK (skipped_duplicate_count >= 0),
    rejected_count          INTEGER NOT NULL DEFAULT 0 CHECK (rejected_count >= 0),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    committed_at            TIMESTAMPTZ,
    CONSTRAINT uq_import_jobs_id_user UNIQUE (id, user_id)
);
CREATE INDEX ix_import_jobs_user ON import_jobs (user_id, created_at DESC);
-- The same file (by content hash) can only be committed once per user.
CREATE UNIQUE INDEX uq_import_jobs_committed_file
    ON import_jobs (user_id, file_sha256) WHERE status = 'committed';

CREATE TABLE recurring_rules (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type            TEXT NOT NULL CHECK (type IN ('income', 'expense')),
    amount          NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    currency        CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    category_id     UUID NOT NULL,
    description     TEXT CHECK (description IS NULL OR length(description) <= 255),
    payee           TEXT CHECK (payee IS NULL OR length(payee) <= 120),
    frequency       TEXT NOT NULL CHECK (frequency IN ('daily', 'weekly', 'monthly', 'yearly')),
    interval_count  INTEGER NOT NULL DEFAULT 1 CHECK (interval_count BETWEEN 1 AND 365),
    start_date      DATE NOT NULL,
    end_date        DATE CHECK (end_date IS NULL OR end_date >= start_date),
    next_occurrence DATE,
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'ended')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_recurring_rules_id_user UNIQUE (id, user_id),
    CONSTRAINT fk_recurring_category FOREIGN KEY (category_id, user_id, type)
        REFERENCES categories (id, user_id, kind) ON DELETE RESTRICT
);
CREATE INDEX ix_recurring_due ON recurring_rules (status, next_occurrence);
CREATE INDEX ix_recurring_user ON recurring_rules (user_id);

CREATE TABLE transactions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type                TEXT NOT NULL CHECK (type IN ('income', 'expense')),
    amount              NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    currency            CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    category_id         UUID NOT NULL,
    transaction_date    DATE NOT NULL,
    description         TEXT CHECK (description IS NULL OR length(description) <= 255),
    payee               TEXT CHECK (payee IS NULL OR length(payee) <= 120),
    notes               TEXT CHECK (notes IS NULL OR length(notes) <= 2000),
    import_job_id       UUID,
    recurring_rule_id   UUID,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_transactions_id_user UNIQUE (id, user_id),
    CONSTRAINT fk_transactions_category FOREIGN KEY (category_id, user_id, type)
        REFERENCES categories (id, user_id, kind) ON DELETE RESTRICT,
    CONSTRAINT fk_transactions_import FOREIGN KEY (import_job_id, user_id)
        REFERENCES import_jobs (id, user_id) ON DELETE SET NULL (import_job_id),
    CONSTRAINT fk_transactions_rule FOREIGN KEY (recurring_rule_id, user_id)
        REFERENCES recurring_rules (id, user_id) ON DELETE SET NULL (recurring_rule_id)
);
CREATE INDEX ix_transactions_user_date ON transactions (user_id, transaction_date DESC, created_at DESC);
CREATE INDEX ix_transactions_user_type_date ON transactions (user_id, type, transaction_date);
CREATE INDEX ix_transactions_user_category_date ON transactions (user_id, category_id, transaction_date);
CREATE INDEX ix_transactions_import ON transactions (import_job_id) WHERE import_job_id IS NOT NULL;

CREATE TABLE recurring_occurrences (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_id         UUID NOT NULL,
    user_id         UUID NOT NULL,
    scheduled_date  DATE NOT NULL,
    transaction_id  UUID REFERENCES transactions(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Idempotency key: a rule can produce at most one occurrence per scheduled date.
    CONSTRAINT uq_occurrence_rule_date UNIQUE (rule_id, scheduled_date),
    CONSTRAINT fk_occurrence_rule FOREIGN KEY (rule_id, user_id)
        REFERENCES recurring_rules (id, user_id) ON DELETE CASCADE
);

CREATE TABLE budgets (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    month               DATE NOT NULL CHECK (EXTRACT(DAY FROM month) = 1),
    category_id         UUID,
    category_kind       TEXT NOT NULL DEFAULT 'expense' CHECK (category_kind = 'expense'),
    amount              NUMERIC(14, 2) NOT NULL CHECK (amount >= 0),
    currency            CHAR(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
    warn_threshold_pct  INTEGER NOT NULL DEFAULT 80 CHECK (warn_threshold_pct BETWEEN 1 AND 100),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- category_id NULL means the overall monthly budget; NULLS NOT DISTINCT keeps it unique too.
    CONSTRAINT uq_budgets_user_month_category UNIQUE NULLS NOT DISTINCT (user_id, month, category_id),
    CONSTRAINT fk_budgets_category FOREIGN KEY (category_id, user_id, category_kind)
        REFERENCES categories (id, user_id, kind) ON DELETE RESTRICT
);
CREATE INDEX ix_budgets_user_month ON budgets (user_id, month);

CREATE TABLE audit_events (
    id          BIGSERIAL PRIMARY KEY,
    user_id     UUID REFERENCES users(id) ON DELETE SET NULL,
    action      TEXT NOT NULL CHECK (length(action) <= 64),
    entity_type TEXT CHECK (entity_type IS NULL OR length(entity_type) <= 40),
    entity_id   UUID,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    ip_address  TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_user_created ON audit_events (user_id, created_at DESC);
