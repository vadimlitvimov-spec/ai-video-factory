"""Transactional queue, fenced leases, independent attempts and provider intents."""
import json
import re
import uuid
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import SETTINGS
from .contracts import Intake, digest
from .graph import snapshot


class Conflict(ValueError):
    pass


class LeaseLost(RuntimeError):
    pass


class Store:
    def __init__(self, settings=SETTINGS):
        self.settings = settings
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,50}', settings.schema):
            raise ValueError('Unsafe database schema')

    @contextmanager
    def tx(self):
        with psycopg.connect(self.settings.dsn, row_factory=dict_row) as conn:
            conn.execute(sql.SQL('SET LOCAL search_path TO {}').format(sql.Identifier(self.settings.schema)))
            yield conn

    def migrate(self, path):
        with psycopg.connect(self.settings.dsn) as conn:
            conn.execute(path.read_text().replace('__SCHEMA__', '"' + self.settings.schema + '"'))

    def event(self, c, job, key, kind, data=None):
        c.execute('INSERT INTO events(job_id,stage_key,type,data) VALUES(%s,%s,%s,%s)',
                  (job, key, kind, Jsonb(data or {})))

    def enqueue(self, inputs, request_key, profile):
        if not request_key or len(request_key) > 160 or not 1 <= len(inputs) <= 30:
            raise ValueError('Supply request_key and 1..30 donors')
        payloads = [Intake.model_validate(x).canonical() for x in inputs]
        request_hash = digest(payloads)
        batch = uuid.uuid4()
        result = []
        with self.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (self.settings.schema + ':enqueue:' + request_key,))
            existing = c.execute("SELECT * FROM jobs WHERE request_key=%s", (request_key + ':0',)).fetchone()
            if existing:
                if existing['input_hash'] != request_hash:
                    raise Conflict('Idempotency key already belongs to a different batch')
                rows = c.execute("SELECT id FROM jobs WHERE batch_id=%s ORDER BY substring(request_key from '[0-9]+$')::integer", (existing['batch_id'],)).fetchall()
                return {'batch_id': str(existing['batch_id']), 'job_ids': [str(r['id']) for r in rows], 'reused': True}
            for i, payload in enumerate(payloads):
                manifest = snapshot(profile, payload)
                job = uuid.uuid4()
                c.execute('INSERT INTO jobs(id,batch_id,request_key,input_hash,payload,manifest) VALUES(%s,%s,%s,%s,%s,%s)',
                          (job, batch, f'{request_key}:{i}', request_hash, Jsonb(payload), Jsonb(manifest)))
                for n, spec in enumerate(manifest['graph']):
                    c.execute('INSERT INTO stages(job_id,key,ordinal,spec,deps,resource) VALUES(%s,%s,%s,%s,%s,%s)',
                              (job, spec['key'], n, Jsonb(spec), spec['deps'], spec['resource']))
                self.event(c, job, None, 'job_created', {'video_id': payload['video_id'], 'profile_sha256': manifest['profile_sha256']})
                result.append(str(job))
        return {'batch_id': str(batch), 'job_ids': result, 'reused': False}

    def account(self, name, home, state, capacity=2, reason=None, cooldown=0):
        if state not in {'ready', 'needs_auth', 'cooldown', 'disabled'} or capacity < 1:
            raise ValueError('Invalid account configuration')
        with self.tx() as c:
            c.execute('''INSERT INTO accounts(name,home,state,capacity,reason,retry_at) VALUES(%s,%s,%s,%s,%s,
                      CASE WHEN %s>0 THEN now()+%s*interval '1 second' ELSE NULL END)
                      ON CONFLICT(name) DO UPDATE SET home=excluded.home,state=excluded.state,
                      capacity=excluded.capacity,reason=excluded.reason,retry_at=excluded.retry_at,updated_at=now()''',
                      (name, home, state, capacity, reason, cooldown, cooldown))

    def recover(self, c):
        expired = c.execute("SELECT * FROM stages WHERE state='running' AND lease_until<=now() FOR UPDATE").fetchall()
        for s in expired:
            exhausted = s['attempts'] >= s['spec']['max_attempts']
            c.execute("UPDATE stages SET state=%s,token=NULL,lease_until=NULL,extra_codex_slots=0,error='lease_expired' WHERE job_id=%s AND key=%s",
                      ('failed' if exhausted else 'pending', s['job_id'], s['key']))
            c.execute("UPDATE attempts SET state='lease_expired',ended_at=now(),error='lease_expired' WHERE token=%s", (s['token'],))
            if exhausted:
                c.execute("UPDATE jobs SET state='failed',error='lease attempts exhausted',updated_at=now() WHERE id=%s AND state NOT IN ('cancelled','paused')", (s['job_id'],))
                from .repair import schedule
                schedule(self, c, s, 'lease_expired', 'lease attempts exhausted')
            self.event(c, s['job_id'], s['key'], 'lease_expired')
        c.execute("UPDATE accounts SET state='ready',retry_at=NULL,reason=NULL WHERE state='cooldown' AND retry_at<=now()")

    def claim(self, worker):
        with self.tx() as c:
            # One short critical section protects global resource/account counters.
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (self.settings.schema + ':scheduler',))
            self.recover(c)
            rows = c.execute('''SELECT s.*,j.payload,j.manifest FROM stages s JOIN jobs j ON j.id=s.job_id
              WHERE s.state IN ('pending','waiting_account','waiting_external') AND j.state IN ('queued','running','waiting_account','waiting_external')
              AND (s.retry_at IS NULL OR s.retry_at<=now())
              AND NOT EXISTS(SELECT 1 FROM stages d WHERE d.job_id=s.job_id AND d.key=ANY(s.deps) AND d.state<>'succeeded')
              ORDER BY j.updated_at,s.ordinal,j.created_at FOR UPDATE OF s SKIP LOCKED LIMIT 100''').fetchall()
            counts = {r['resource']: r['n'] for r in c.execute("SELECT resource,sum(1+extra_codex_slots) n FROM stages WHERE state='running' GROUP BY resource")}
            active = {r['job_id'] for r in c.execute("SELECT DISTINCT job_id FROM stages WHERE state='running'")}
            for s in rows:
                # Historical manifests retain their original graph. Preserved paid
                # assets must never let compose overtake a fresh visual gate.
                if s['spec']['kind'] == 'compose' and c.execute(
                    "SELECT 1 FROM stages WHERE job_id=%s AND key='prevoice' AND state<>'succeeded'",
                    (s['job_id'],)).fetchone():
                    continue
                repairs = c.execute("SELECT key,state FROM stages WHERE job_id=%s AND spec->>'kind'='repair_agent' AND state IN ('pending','running','waiting_account')", (s['job_id'],)).fetchall()
                if repairs:
                    if s['spec']['kind'] != 'repair_agent':
                        continue
                    if c.execute("SELECT 1 FROM stages WHERE job_id=%s AND state='running' LIMIT 1", (s['job_id'],)).fetchone():
                        continue
                limit = self.settings.codex_limit if s['resource'] == 'codex' else self.settings.media_limit
                if counts.get(s['resource'], 0) >= limit:
                    continue
                if s['job_id'] not in active and len(active) >= self.settings.active_jobs_limit:
                    continue
                account = None
                if s['resource'] == 'codex':
                    account = c.execute('''SELECT a.* FROM accounts a WHERE a.state='ready'
                      AND (SELECT coalesce(sum(1+s.extra_codex_slots),0) FROM stages s WHERE s.state='running' AND s.route=a.name)<a.capacity
                      ORDER BY a.name LIMIT 1''').fetchone()
                    if not account:
                        ready = c.execute("SELECT count(*) n FROM accounts WHERE state='ready'").fetchone()['n']
                        if not ready:
                            c.execute("UPDATE stages SET state='waiting_account' WHERE job_id=%s AND key=%s", (s['job_id'], s['key']))
                            c.execute("UPDATE jobs SET state='waiting_account' WHERE id=%s", (s['job_id'],))
                        continue
                deps = {r['key']: r['output'] for r in c.execute('SELECT key,output FROM stages WHERE job_id=%s AND key=ANY(%s)', (s['job_id'], s['deps']))}
                from .executor_patch import permission
                execution = permission(self, s, c)
                ih = digest({'spec': s['spec'], 'manifest': s['manifest'], 'payload': s['payload'], 'deps': deps,
                             'execution': execution})
                token = uuid.uuid4()
                route = account['name'] if account else None
                c.execute("""UPDATE stages SET state='running',attempts=attempts+1,token=%s,worker=%s,route=%s,
                  lease_until=now()+%s*interval '1 second',input_hash=%s,error=NULL WHERE job_id=%s AND key=%s""",
                          (token, worker, route, self.settings.lease_seconds, ih, s['job_id'], s['key']))
                c.execute("UPDATE jobs SET state='running',updated_at=now(),error=NULL WHERE id=%s", (s['job_id'],))
                c.execute("INSERT INTO attempts(token,job_id,stage_key,number,worker,route,input_hash,state) VALUES(%s,%s,%s,%s,%s,%s,%s,'running')",
                          (token, s['job_id'], s['key'], s['attempts'] + 1, worker, route, ih))
                self.event(c, s['job_id'], s['key'], 'claimed', {'attempt': s['attempts'] + 1, 'route': route})
                return dict(s, token=str(token), route=route, account_home=account['home'] if account else None,
                            input_hash=ih, dep_outputs=deps, execution=execution, attempts=s['attempts'] + 1)
        return None

    def heartbeat(self, token):
        with self.tx() as c:
            return c.execute("UPDATE stages SET lease_until=now()+%s*interval '1 second' WHERE token=%s AND state='running' AND lease_until>now() RETURNING key",
                             (self.settings.lease_seconds, token)).fetchone() is not None

    def require_lease(self, c, token):
        s = c.execute("SELECT * FROM stages WHERE token=%s AND state='running' AND lease_until>now() FOR UPDATE", (token,)).fetchone()
        if not s:
            raise LeaseLost('Attempt has expired or was cancelled')
        return s

    def reserve_direction_slot(self, token):
        """Temporarily reserve the second global/account Codex slot for independent frame packets."""
        with self.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (self.settings.schema + ':scheduler',))
            stage = self.require_lease(c, token)
            if stage['resource'] != 'codex' or stage['spec']['kind'] != 'direction' or stage['extra_codex_slots']:
                return False
            used = c.execute("SELECT coalesce(sum(1+extra_codex_slots),0) n FROM stages WHERE state='running' AND resource='codex'").fetchone()['n']
            account = c.execute("""SELECT a.capacity,coalesce(sum(1+s.extra_codex_slots),0) n FROM accounts a
                LEFT JOIN stages s ON s.route=a.name AND s.state='running' WHERE a.name=%s
                GROUP BY a.capacity""", (stage['route'],)).fetchone()
            if used >= self.settings.codex_limit or not account or account['n'] >= account['capacity']:
                return False
            c.execute("UPDATE stages SET extra_codex_slots=1 WHERE token=%s", (token,))
            return True

    def release_direction_slot(self, token):
        with self.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (self.settings.schema + ':scheduler',))
            c.execute("UPDATE stages SET extra_codex_slots=0 WHERE token=%s", (token,))

    def finish(self, token, output, usage=None):
        with self.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (self.settings.schema + ':scheduler',))
            s = self.require_lease(c, token)
            c.execute("UPDATE stages SET state='succeeded',output=%s,token=NULL,lease_until=NULL,extra_codex_slots=0 WHERE token=%s", (Jsonb(output), token))
            c.execute("UPDATE attempts SET state='succeeded',ended_at=now(),usage=%s WHERE token=%s", (Jsonb(usage or {}), token))
            self.event(c, s['job_id'], s['key'], 'succeeded', {'output': output})
            if s['spec']['kind'] == 'repair_agent':
                from .repair import apply
                apply(self, c, s, output)
                return
            if not c.execute("""SELECT 1 FROM stages WHERE job_id=%s AND state<>'succeeded'
                                AND NOT(state='cancelled' AND spec->>'kind'='repair_agent') LIMIT 1""", (s['job_id'],)).fetchone():
                manifest = c.execute('SELECT manifest FROM jobs WHERE id=%s', (s['job_id'],)).fetchone()['manifest']
                video = manifest.get('production_enabled', False)
                c.execute("UPDATE jobs SET state=%s,updated_at=now() WHERE id=%s", ('completed' if video else 'ready_for_production', s['job_id']))
                self.event(c, s['job_id'], None, 'video_ready' if video else 'production_plan_ready', {'final_video_ready': video})
                from .latency import read as read_latency
                job=c.execute('SELECT id,state,created_at FROM jobs WHERE id=%s',(s['job_id'],)).fetchone()
                self.event(c,s['job_id'],None,'production_latency',read_latency(c,job))

    def fail(self, token, error, category='task'):
        # Never store raw provider stderr; it can contain authentication context.
        error = str(error)[:1200]
        with self.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (self.settings.schema + ':scheduler',))
            s = self.require_lease(c, token)
            waiting = category in {'quota', 'auth', 'transient_account'}
            external = category == 'external'
            retry = waiting or external or (category == 'transient' and s['attempts'] < s['spec']['max_attempts'])
            state = 'waiting_account' if waiting else 'waiting_external' if external else 'pending' if retry else 'failed'
            c.execute("""UPDATE stages SET state=%s,error=%s,token=NULL,lease_until=NULL,extra_codex_slots=0,
              attempts=attempts-%s,retry_at=CASE WHEN %s THEN now()+interval '20 seconds' ELSE NULL END WHERE token=%s""",
                      (state, error, 1 if waiting or external else 0, retry and not waiting, token))
            c.execute("UPDATE attempts SET state=%s,error=%s,ended_at=now() WHERE token=%s", (category, error, token))
            if waiting:
                c.execute("""UPDATE accounts SET state=%s,reason=%s,retry_at=CASE WHEN %s THEN NULL
                  ELSE now()+interval '5 minutes' END,updated_at=now() WHERE name=%s""",
                          ('needs_auth' if category == 'auth' else 'cooldown', category, category == 'auth', s['route']))
            elif external:
                c.execute("UPDATE jobs SET state='waiting_external',updated_at=now() WHERE id=%s", (s['job_id'],))
            elif not retry:
                c.execute("UPDATE jobs SET state='failed',error=%s,updated_at=now() WHERE id=%s", (error, s['job_id']))
                from .repair import schedule
                schedule(self, c, s, category, error)
            self.event(c, s['job_id'], s['key'], 'attempt_failed', {'category': category, 'error': error})

    def control(self, job, action):
        if action not in {'pause', 'resume', 'cancel', 'retry'}:
            raise ValueError('Unknown action')
        with self.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (self.settings.schema + ':scheduler',))
            row = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job,)).fetchone()
            if not row:
                raise KeyError(job)
            allowed = {'pause': {'queued','running','waiting_account','waiting_external'}, 'resume': {'paused'},
                       'cancel': {'queued','running','waiting_account','waiting_external','paused','failed'}, 'retry': {'failed'}}
            if row['state'] not in allowed[action]:
                raise Conflict(f'Cannot {action} a {row["state"]} job')
            if action in {'pause', 'cancel'}:
                c.execute("UPDATE attempts SET state=%s,ended_at=now() WHERE job_id=%s AND state='running'", (action, job))
                c.execute("UPDATE stages SET state=%s,token=NULL,lease_until=NULL,extra_codex_slots=0 WHERE job_id=%s AND state='running'",
                          ('cancelled' if action == 'cancel' else 'pending', job))
            if action == 'cancel':
                c.execute("UPDATE stages SET state='cancelled' WHERE job_id=%s AND state IN ('pending','waiting_account','waiting_external')", (job,))
            if action == 'retry':
                # Explicit operator retry preserves all successful checkpoints; old attempts remain.
                from .repair import supersede
                supersede(c, job)
                c.execute("UPDATE stages SET state='pending',attempts=0,error=NULL,retry_at=NULL WHERE job_id=%s AND state='failed'", (job,))
            target = {'pause':'paused', 'cancel':'cancelled', 'resume':'queued', 'retry':'queued'}[action]
            c.execute('UPDATE jobs SET state=%s,error=NULL,updated_at=now() WHERE id=%s', (target, job))
            self.event(c, job, None, action)
        return {'job_id': str(job), 'state': target}

    def get(self, job):
        with self.tx() as c:
            row = c.execute('SELECT * FROM jobs WHERE id=%s', (job,)).fetchone()
            if not row:
                raise KeyError(job)
            row['stages'] = c.execute('SELECT key,state,attempts,route,input_hash,output,error FROM stages WHERE job_id=%s ORDER BY ordinal', (job,)).fetchall()
            return row

    def rerun(self, job, stage, reason):
        """Explicit operator revision; invalidate descendants, retain all historical artifacts/attempts."""
        if not reason.strip():
            raise ValueError('A concrete revision reason is required')
        with self.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (self.settings.schema + ':scheduler',))
            row = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job,)).fetchone()
            if not row:
                raise KeyError(job)
            if row['state'] == 'cancelled':
                raise Conflict('Cancelled jobs remain immutable')
            stages = c.execute('SELECT * FROM stages WHERE job_id=%s', (job,)).fetchall()
            if stage not in {s['key'] for s in stages}:
                raise ValueError('Unknown stage')
            affected = {stage}
            while True:
                following = affected | {s['key'] for s in stages if affected.intersection(s['deps'])}
                if following == affected: break
                affected = following
            keys = sorted(affected)
            by_key = {s['key']:s for s in stages}
            from .producer_compat import detach_for_revision
            detach_for_revision(c, job, stage, affected, by_key)
            target_spec = next(s['spec'] for s in stages if s['key'] == stage).copy()
            from .repair import supersede
            if target_spec['kind'] == 'repair_agent':
                if not any(s['state']=='failed' and s['spec']['kind']!='repair_agent' for s in stages):
                    raise Conflict('Нет остановленного этапа для диагностики. Выберите производственный этап для правки.')
                supersede(c, job, keep=stage)
            else:
                supersede(c, job)
            from .crop_revision import pin_baseline
            pin_baseline(target_spec, by_key[stage], by_key, self.settings.root/str(job))
            from .crop_revision import invalidate_crop_context
            invalidate_crop_context(c, job, stage, affected, by_key, self.settings.root/str(job))
            from .crop_revision import bind_crop_instruction
            bind_crop_instruction(target_spec, by_key, self.settings.root/str(job))
            # Explicit later edits retire the old tested candidate, not its artifacts.
            for candidate_stage in stages:
                if candidate_stage['key'] in affected and 'repair_candidate' in candidate_stage['spec']:
                    updated=dict(candidate_stage['spec']);updated.pop('repair_candidate')
                    c.execute('UPDATE stages SET spec=%s WHERE job_id=%s AND key=%s',(Jsonb(updated),job,candidate_stage['key']))
            target_spec.pop('repair_candidate',None)
            target_spec['revision_context'] = target_spec.get('revision_context', []) + [reason[:3000]]
            c.execute('UPDATE stages SET spec=%s WHERE job_id=%s AND key=%s', (Jsonb(target_spec), job, stage))
            c.execute("UPDATE attempts SET state='superseded',ended_at=now() WHERE job_id=%s AND stage_key=ANY(%s) AND state='running'", (job, keys))
            c.execute("""UPDATE stages SET state='pending',attempts=0,token=NULL,lease_until=NULL,extra_codex_slots=0,retry_at=NULL,
                      input_hash=NULL,output=NULL,error=NULL WHERE job_id=%s AND key=ANY(%s)""", (job, keys))
            c.execute("UPDATE jobs SET state='queued',error=NULL,updated_at=now() WHERE id=%s", (job,))
            self.event(c, job, stage, 'revision_requested', {'reason':reason[:3000], 'invalidated':keys})
        return {'job_id':str(job), 'invalidated':keys, 'old_artifacts_preserved':True}

    def listing(self):
        with self.tx() as c:
            return c.execute('SELECT id,batch_id,state,payload,created_at,updated_at,error FROM jobs ORDER BY created_at DESC LIMIT 100').fetchall()

    def events(self, job, after=0):
        with self.tx() as c:
            return c.execute('SELECT * FROM events WHERE job_id=%s AND id>%s ORDER BY id LIMIT 500', (job, after)).fetchall()

    def register_source(self, video_id, path, sha256, metadata):
        with self.tx() as c:
            old = c.execute('SELECT * FROM sources WHERE video_id=%s', (video_id,)).fetchone()
            if old and (old['sha256'] != sha256 or old['path'] != str(path)):
                raise Conflict('Registered source is immutable; use a new explicit source revision')
            c.execute('INSERT INTO sources(video_id,path,sha256,metadata) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                      (video_id, str(path), sha256, Jsonb(metadata)))

    def source(self, video_id):
        with self.tx() as c:
            return c.execute('SELECT * FROM sources WHERE video_id=%s', (video_id,)).fetchone()

    def provider_intent(self, token, provider, input_hash):
        with self.tx() as c:
            stage = self.require_lease(c, token)
            call = uuid.uuid4()
            new = c.execute("""INSERT INTO provider_calls(id,job_id,provider,input_hash,state) VALUES(%s,%s,%s,%s,'prepared')
              ON CONFLICT(job_id,provider,input_hash) DO NOTHING RETURNING *""", (call, stage['job_id'], provider, input_hash)).fetchone()
            row = new or c.execute('SELECT * FROM provider_calls WHERE job_id=%s AND provider=%s AND input_hash=%s',
                                   (stage['job_id'], provider, input_hash)).fetchone()
            return row

    def provider_dispatch(self, token, call):
        with self.tx() as c:
            stage = self.require_lease(c, token)
            row = c.execute("UPDATE provider_calls SET state='submitted',updated_at=now() WHERE id=%s AND job_id=%s AND state='prepared' RETURNING *",
                            (call, stage['job_id'])).fetchone()
            if not row:
                raise Conflict('Provider request already dispatched; reconcile, never resubmit')
            return row

    def provider_result(self, call, external_id, result=None, uncertain=False):
        with self.tx() as c:
            row = c.execute("""UPDATE provider_calls SET state=%s,external_id=COALESCE(%s,external_id),result=%s,updated_at=now()
              WHERE id=%s AND state IN ('submitted','uncertain') RETURNING id""",
                            ('uncertain' if uncertain else 'succeeded', external_id, Jsonb(result), call)).fetchone()
            if not row:
                raise Conflict('Invalid provider transition')
