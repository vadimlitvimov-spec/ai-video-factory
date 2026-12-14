SET search_path TO __SCHEMA__;
CREATE TABLE IF NOT EXISTS studio_sessions (
 token_hash text PRIMARY KEY, csrf_hash text NOT NULL,
 expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS studio_tickets (
 token_hash text PRIMARY KEY, expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS studio_actions (
 request_key uuid PRIMARY KEY, input_hash text NOT NULL,
 result jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS studio_expenses (
 id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES jobs(id),
 provider text NOT NULL, amount numeric(12,4) NOT NULL CHECK(amount > 0),
 currency text NOT NULL CHECK(currency IN ('USD','EUR','RUB')),
 note text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS studio_expenses_job ON studio_expenses(job_id);
CREATE TABLE IF NOT EXISTS studio_job_titles (
 job_id uuid PRIMARY KEY REFERENCES jobs(id), title text NOT NULL, output_hash text NOT NULL
);
CREATE INDEX IF NOT EXISTS studio_jobs_created ON jobs(created_at DESC,id DESC);
CREATE INDEX IF NOT EXISTS studio_jobs_state ON jobs(state,created_at DESC);

CREATE TABLE IF NOT EXISTS studio_approvals (
 id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES jobs(id),
 call_id uuid NOT NULL UNIQUE REFERENCES provider_calls(id), state text NOT NULL,
 snapshot jsonb NOT NULL, prompt jsonb, answer jsonb, actor text,
 video_id text, error text, expires_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS studio_notes (
 id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES jobs(id),
 version_id bigint NOT NULL REFERENCES events(id), video_sha256 text NOT NULL,
 at_seconds double precision NOT NULL CHECK(at_seconds >= 0), scene_id text NOT NULL,
 kind text NOT NULL CHECK(kind IN ('captions','visual','speech')), body text NOT NULL,
 revision integer NOT NULL DEFAULT 1, state text NOT NULL DEFAULT 'open',
 audio jsonb, transcript text, transcription_state text,
 child_job_id uuid REFERENCES jobs(id), created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS studio_notes_version ON studio_notes(job_id,version_id,created_at);
CREATE TABLE IF NOT EXISTS studio_presets (
 id uuid NOT NULL, version integer NOT NULL CHECK(version > 0), name text NOT NULL,
 format_id text NOT NULL, profile jsonb NOT NULL, profile_sha256 text NOT NULL,
 own_cta text NOT NULL, notes text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(id,version)
);
CREATE TABLE IF NOT EXISTS studio_maintenance (
 id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), result jsonb NOT NULL
);
