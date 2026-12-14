-- Stage 2: a narrow speech queue, separate from the future production DAG.
CREATE SCHEMA IF NOT EXISTS voice_bridge;
CREATE TABLE IF NOT EXISTS voice_bridge.jobs (
    id uuid PRIMARY KEY,
    input_hash text NOT NULL UNIQUE,
    payload jsonb NOT NULL,
    state text NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued','claimed','submitted','succeeded','needs_review')),
    worker_id text,
    claim_token uuid,
    lease_until timestamptz,
    attempts integer NOT NULL DEFAULT 0,
    result jsonb,
    error_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS voice_bridge.workers (
    id text PRIMARY KEY,
    last_seen timestamptz NOT NULL DEFAULT now()
);
