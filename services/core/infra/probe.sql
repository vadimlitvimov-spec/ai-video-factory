-- Infrastructure acceptance only, not the production DAG or billing ledger.
CREATE SCHEMA IF NOT EXISTS infra_probe;
CREATE TABLE IF NOT EXISTS infra_probe.jobs (
    id uuid PRIMARY KEY,
    state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','succeeded')),
    lease_until timestamptz,
    claim_token uuid,
    attempts integer NOT NULL DEFAULT 0,
    payload jsonb NOT NULL,
    result jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
