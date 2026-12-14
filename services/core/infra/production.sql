CREATE SCHEMA IF NOT EXISTS __SCHEMA__;
SET search_path TO __SCHEMA__;
CREATE TABLE IF NOT EXISTS jobs (
 id uuid PRIMARY KEY, batch_id uuid NOT NULL, request_key text NOT NULL UNIQUE,
 input_hash text NOT NULL, payload jsonb NOT NULL, manifest jsonb NOT NULL,
 state text NOT NULL DEFAULT 'queued', created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(), error text
);
CREATE TABLE IF NOT EXISTS stages (
 job_id uuid REFERENCES jobs(id), key text, ordinal integer NOT NULL, spec jsonb NOT NULL,
 deps text[] NOT NULL, resource text NOT NULL, state text NOT NULL DEFAULT 'pending',
 attempts integer NOT NULL DEFAULT 0, token uuid, worker text, route text,
 lease_until timestamptz, retry_at timestamptz, input_hash text, output jsonb, error text,
 PRIMARY KEY (job_id,key)
);
ALTER TABLE stages ADD COLUMN IF NOT EXISTS extra_codex_slots integer NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS stages_ready ON stages(state,resource,retry_at);
CREATE TABLE IF NOT EXISTS attempts (
 token uuid PRIMARY KEY, job_id uuid NOT NULL, stage_key text NOT NULL, number integer NOT NULL,
 worker text NOT NULL, route text, input_hash text, started_at timestamptz NOT NULL DEFAULT now(),
 ended_at timestamptz, state text NOT NULL, usage jsonb, error text
);
CREATE TABLE IF NOT EXISTS events (
 id bigserial PRIMARY KEY, job_id uuid, stage_key text, at timestamptz NOT NULL DEFAULT now(),
 type text NOT NULL, data jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS accounts (
 name text PRIMARY KEY, home text NOT NULL, state text NOT NULL, capacity integer NOT NULL,
 retry_at timestamptz, reason text, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS sources (
 video_id text PRIMARY KEY, path text NOT NULL, sha256 text NOT NULL,
 metadata jsonb NOT NULL, registered_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS provider_calls (
 id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES jobs(id), provider text NOT NULL,
 input_hash text NOT NULL, state text NOT NULL, external_id text, result jsonb,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(job_id,provider,input_hash)
);
