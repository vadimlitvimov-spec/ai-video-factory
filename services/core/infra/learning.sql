SET search_path TO __SCHEMA__;
CREATE TABLE IF NOT EXISTS learning_config (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), enabled boolean NOT NULL DEFAULT false,
 cursor bigint NOT NULL DEFAULT 0, baseline_event_id bigint NOT NULL DEFAULT 0, installed_at timestamptz NOT NULL DEFAULT now(),
 executor_sha256 text NOT NULL, last_run timestamptz, last_error text
);
CREATE TABLE IF NOT EXISTS learning_incidents (
 event_id bigint PRIMARY KEY REFERENCES events(id), job_id uuid NOT NULL REFERENCES jobs(id),
 stage_key text NOT NULL, category text NOT NULL, fingerprint text NOT NULL, diagnostic text NOT NULL,
 status text NOT NULL, details jsonb NOT NULL DEFAULT '{}', updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS learning_rules (
 id text PRIMARY KEY, version integer NOT NULL, instruction text NOT NULL,
 roles text[] NOT NULL, executor_sha256 text NOT NULL, profile_id text NOT NULL, profile_version text NOT NULL,
 profile_sha256 text NOT NULL,
 state text NOT NULL CHECK(state IN ('active','suspended')), evidence jsonb NOT NULL,
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS learning_snapshots (
 job_id uuid PRIMARY KEY REFERENCES jobs(id), rules jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS learning_applied (
 job_id uuid NOT NULL REFERENCES jobs(id), stage_key text NOT NULL, rule_id text NOT NULL,
 rule_version integer NOT NULL, PRIMARY KEY(job_id,stage_key,rule_id)
);
CREATE TABLE IF NOT EXISTS learning_reviews (
 fingerprint text PRIMARY KEY, job_id uuid NOT NULL, event_id bigint NOT NULL,
 state text NOT NULL DEFAULT 'pending', packet jsonb NOT NULL, result jsonb,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS learning_scans (
 job_id uuid PRIMARY KEY REFERENCES jobs(id), error text NOT NULL, retry_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS learning_review_history (
 fingerprint text NOT NULL, event_id bigint NOT NULL, job_id uuid NOT NULL,
 state text NOT NULL, packet jsonb NOT NULL, result jsonb, archived_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(fingerprint,event_id)
);

-- Freeze one rule set at intake. A later promotion cannot change an existing job.
CREATE OR REPLACE FUNCTION learning_freeze() RETURNS trigger LANGUAGE plpgsql
SET search_path TO __SCHEMA__ AS $$
DECLARE frozen jsonb;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM learning_config WHERE enabled
               AND executor_sha256=NEW.manifest->>'executor_sha256')
    OR NOT COALESCE((NEW.manifest->>'production_enabled')::boolean,false) THEN RETURN NEW; END IF;
 SELECT COALESCE(jsonb_agg(jsonb_build_object('id',id,'version',version,'instruction',instruction,
                    'roles',roles,'evidence',evidence) ORDER BY id),'[]'::jsonb) INTO frozen
 FROM learning_rules WHERE state='active' AND executor_sha256=NEW.manifest->>'executor_sha256'
 AND profile_id=NEW.manifest->'profile'->>'id' AND profile_version=NEW.manifest->'profile'->>'version'
 AND profile_sha256=NEW.manifest->>'profile_sha256';
 INSERT INTO learning_snapshots(job_id,rules) VALUES(NEW.id,frozen);
 RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION learning_attach() RETURNS trigger LANGUAGE plpgsql
SET search_path TO __SCHEMA__ AS $$
DECLARE lesson jsonb; additions jsonb := '[]'::jsonb;
BEGIN
 -- Only an INSERT can receive frozen advice; no live stage/output is rewritten.
 IF NEW.spec->>'kind' NOT IN ('direction','crop_plan','repair_agent') THEN RETURN NEW; END IF;
 FOR lesson IN SELECT jsonb_array_elements(rules) FROM learning_snapshots WHERE job_id=NEW.job_id LOOP
  IF (lesson->'roles') ? (NEW.spec->>'kind') THEN
   additions := additions || jsonb_build_array(jsonb_build_object('source','verified_factory_learning',
    'rule_id',lesson->>'id','rule_version',lesson->'version','instruction',lesson->>'instruction',
    'scope','Advisory producer guidance only. Current evidence and operator requests take precedence.'));
   INSERT INTO learning_applied(job_id,stage_key,rule_id,rule_version)
    VALUES(NEW.job_id,NEW.key,lesson->>'id',(lesson->>'version')::integer) ON CONFLICT DO NOTHING;
  END IF;
 END LOOP;
 IF additions <> '[]'::jsonb THEN
  NEW.spec := jsonb_set(NEW.spec,'{revision_context}',COALESCE(NEW.spec->'revision_context','[]'::jsonb)||additions);
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS learning_freeze_job ON jobs;
CREATE TRIGGER learning_freeze_job AFTER INSERT ON jobs FOR EACH ROW EXECUTE FUNCTION learning_freeze();
DROP TRIGGER IF EXISTS learning_attach_stage ON stages;
CREATE TRIGGER learning_attach_stage BEFORE INSERT ON stages FOR EACH ROW EXECUTE FUNCTION learning_attach();
