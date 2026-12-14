"""Application service: transactional actions, explicit projections, immutable versions."""
import json
import shutil
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID
from psycopg.types.json import Jsonb
from factory.contracts import digest
from factory.files import verified
from factory.graph import code_revision
from factory.executor_patch import permission as executor_permission
from factory.store import Store, Conflict
from .purge import PURGED_SQL, status as purge_status, available as purge_available
from .catalog import stage_label, group_for, profile_for
from .provider_review import holds, error as approval_error
from .subscription import records as subscription_records, summarize as subscription_summary
from .presenter_selection import apply_profile, projection, request_data, recovered

ACTIVE = {'queued', 'running', 'waiting_account', 'waiting_external'}
TRASH_SQL = "COALESCE((SELECT e.type FROM events e WHERE e.job_id=j.id AND e.type IN ('studio_deleted','studio_restored') ORDER BY e.id DESC LIMIT 1),'')='studio_deleted'"
CONTROL_EVENTS = ('studio_purge_started','studio_purged','studio_deleted','studio_restored','pause','resume','cancel','retry','revision_requested','executor_patch_authorized','provider_reviewed','repair_started','repair_applied','repair_attention')

class BoundStore(Store):
    def __init__(self, store, connection):
        super().__init__(store.settings)
        self.connection = connection

    @contextmanager
    def tx(self):
        yield self.connection

def public_error(error, key=''):
    if not error:
        return None
    from factory.donor_access import public_diagnostic
    source_error = public_diagnostic(error)
    if source_error:
        return source_error
    text = error.lower()
    if text.startswith('codex configuration'):
        return {'message':'Ошибка схемы запроса цеха.', 'hint':'Нужно исправить формат запроса к Codex. Сохранённые этапы доступны; повторный вход в аккаунт не требуется.', 'kind':'configuration'}
    if text.startswith('codex transient_account'):
        return {'message':'Временно недоступен Codex.', 'hint':'Цех повторит обращение к модели после паузы. Повторный вход в YouTube не требуется.', 'kind':'account'}
    if text.startswith('codex quota'):
        return {'message':'Ожидаем лимит Codex.', 'hint':'Цех продолжит работу, когда станет доступен аккаунт Codex. Вход в YouTube не требуется.', 'kind':'account'}
    if text.startswith('codex auth'):
        return {'message':'Codex отклонил авторизацию.', 'hint':'Нужно проверить подключение Codex на сервере. Это отдельное подключение, вход в YouTube его не меняет.', 'kind':'account'}
    if key in {'revision_plan','compose'} and any('\u0400' <= ch <= '\u04ff' for ch in error):
        return {'message':'Правка требует уточнения.', 'hint':error[:1200], 'kind':'review'}
    if error.startswith('Source cleanup needs revision: '):
        return {'message':'План кадрирования требует правки.', 'hint':error.split(': ',1)[1][:2200], 'kind':'media'}
    if error.startswith('Выбранный голос ElevenLabs'):
        return {'message':'Выбранный голос недоступен.', 'hint':error, 'kind':'voice_selection'}
    if 'uncertain' in text or 'reconcile' in text:
        return {'message':'Сервис мог принять запрос, но подтверждение не получено.', 'hint':'Нужна сверка существующей генерации. Повторный платный запрос автоматически не отправляется.', 'kind':'provider'}
    if 'editorial' in text or 'critics' in text or 'revision' in text and 'executor' not in text:
        return {'message':'Проверка нашла замечания к ролику.', 'hint':'Откройте замечания и повторите нужный шаг с описанием исправления.', 'kind':'review'}
    if 'executor' in text:
        return {'message':'Этот заказ создан в прежней версии производства.', 'hint':'Создайте новый выпуск по тому же донору. Старые материалы сохранены.', 'kind':'version'}
    if 'voice' in text or 'speech' in text or 'windows' in text:
        return {'message':'Ожидаем озвучку.', 'hint':'Проверьте подключение рабочего компьютера. Существующий запрос сохранён.', 'kind':'voice'}
    if 'heygen' in text:
        return {'message':'Ожидаем генерацию ведущего.', 'hint':'Статус обновляется автоматически. Заказ можно поставить на паузу.', 'kind':'avatar'}
    if 'auth' in text or 'account' in text or 'quota' in text:
        return {'message':'Ожидаем доступный аккаунт.', 'hint':'Проверьте состояние подключений в разделе «Цех».', 'kind':'account'}
    if 'crop' in text or 'caption' in text or 'timing' in text:
        return {'message':'Материалы или тайминг требуют исправления.', 'hint':'Повторите соответствующий шаг с описанием нужного изменения.', 'kind':'media'}
    return {'message':f'Шаг «{stage_label(key)}» остановлен.' if key else 'Производство остановлено.',
            'hint':'Сохранённые шаги останутся на месте. Повторите шаг или укажите, что исправить.', 'kind':'task'}

class Studio:
    def __init__(self, store=None):
        self.store = store or Store()
        self._health = None

    def revision(self, c, job):
        return c.execute('SELECT COALESCE(max(id),0) n FROM events WHERE job_id=%s AND type=ANY(%s)', (job, list(CONTROL_EVENTS))).fetchone()['n']

    def deleted(self, c, job):
        event=c.execute("SELECT type FROM events WHERE job_id=%s AND type IN ('studio_deleted','studio_restored') ORDER BY id DESC LIMIT 1",(job,)).fetchone()
        return bool(event and event['type']=='studio_deleted')

    def project_job(self, c, row):
        stages = c.execute("SELECT key,state,attempts,error,spec->>'kind' kind,spec->>'producer_protocol' producer_protocol FROM stages WHERE job_id=%s ORDER BY ordinal", (row['id'],)).fetchall()
        progress_stages = [s for s in stages if not(s['kind']=='repair_agent' and s['state']=='cancelled')]
        done = sum(s['state']=='succeeded' for s in stages)
        current = [s for s in stages if s['state'] in {'running','waiting_external','waiting_account','failed'}]
        payload = row['payload']
        blocked=bool(holds(c,row['id']))
        error=approval_error() if blocked else public_error(row['error'], current[0]['key'] if current else '')
        if row['state'] == 'waiting_account' and not blocked:
            waiting = next((s for s in current if s['state'] == 'waiting_account'), None)
            error = public_error(waiting['error'], waiting['key']) if waiting and waiting['error'] else {
                'message':'Ожидаем доступ к Codex.',
                'hint':'Все подключения Codex пока недоступны. Проверьте их состояние в разделе «Цех». Это не ожидание входа в YouTube.',
                'kind':'account'}
        if row['state']=='failed' and not blocked and (error or {}).get('kind') != 'source':
            attention=c.execute("""SELECT data FROM events WHERE job_id=%s AND type='repair_attention'
                AND id>COALESCE((SELECT max(id) FROM events WHERE job_id=%s AND type IN
                ('repair_started','repair_applied','retry','revision_requested')),0) ORDER BY id DESC LIMIT 1""",(row['id'],row['id'])).fetchone()
            if attention:
                error={'message':'Агенту исправлений нужно решение.', 'hint':attention['data'].get('reason','')[:4200], 'kind':'repair'}
        return {'id': str(row['id']), 'state': row['state'], 'donor_url': payload['donor_url'],
                'deleted':self.deleted(c,row['id']), 'purge_pending':bool(purge_status(c,row['id'])),
                'video_id':payload['video_id'], 'title': self.source_title(c, row),
                'own_cta':payload.get('own_cta',''), 'notes':payload.get('notes',''),
                'created_at':row['created_at'], 'updated_at':row['updated_at'],
                'progress':{'done':done,'total':len(progress_stages)},
                'current':[{'key':s['key'],'title':stage_label(s['key'],s.get('producer_protocol'))} for s in current],
                'error':error,
                'provider_blocked':blocked,
                'revision':self.revision(c, row['id']),
                'compatible':bool(executor_permission(self.store,row,c)),
                'profile_version':row['manifest'].get('profile',{}).get('version','—'),
                'profile_id':row['manifest'].get('profile',{}).get('id',''),
                'presenter':projection(row['manifest'].get('profile',{})),
                'replay':bool(payload.get('accepted_replay'))}

    def source_title(self, c, row):
        if row.get('source_title'):
            return row['source_title']
        # Metadata belongs to validated result JSON, never expose arbitrary output files.
        out = c.execute("SELECT output FROM stages WHERE job_id=%s AND key='acquire'", (row['id'],)).fetchone()
        if out and out['output']:
            try:
                result = json.loads(verified(self.store.settings.root/str(row['id']), out['output']).read_text())
                return result.get('metadata',{}).get('title') or row['payload']['video_id']
            except (ValueError, OSError):
                pass
        return row['payload']['video_id']

    def listing(self, query='', state='all', offset=0, limit=30):
        # Incrementally index acquired titles; filter/paginate in SQL, not in the browser.
        with self.store.tx() as c:
            missing=c.execute("""SELECT j.id,j.payload,s.output FROM jobs j JOIN stages s ON s.job_id=j.id AND s.key='acquire'
                LEFT JOIN studio_job_titles t ON t.job_id=j.id WHERE s.output IS NOT NULL AND
                (t.job_id IS NULL OR t.output_hash<>s.output->>'sha256') LIMIT 200""").fetchall()
            for row in missing:
                try:
                    result=json.loads(verified(self.store.settings.root/str(row['id']),row['output']).read_text())
                    title=result.get('metadata',{}).get('title') or row['payload']['video_id']
                    c.execute('''INSERT INTO studio_job_titles(job_id,title,output_hash) VALUES(%s,%s,%s)
                        ON CONFLICT(job_id) DO UPDATE SET title=excluded.title,output_hash=excluded.output_hash''',
                        (row['id'],title,row['output']['sha256']))
                except (ValueError,OSError):pass
            counts=c.execute(f"""WITH visible AS (SELECT j.state,({TRASH_SQL}) deleted FROM jobs j WHERE NOT ({PURGED_SQL}))
                SELECT count(*) FILTER(WHERE NOT deleted) AS all,
                count(*) FILTER(WHERE NOT deleted AND state IN ('queued','running','waiting_external','waiting_account')) AS active,
                count(*) FILTER(WHERE NOT deleted AND state='failed') AS attention,
                count(*) FILTER(WHERE NOT deleted AND state='completed') AS completed,
                count(*) FILTER(WHERE NOT deleted AND state='paused') AS paused,
                count(*) FILTER(WHERE deleted) AS trash FROM visible""").fetchone()
            criteria=[f"NOT ({PURGED_SQL})", f"({TRASH_SQL})" if state=='trash' else f"NOT ({TRASH_SQL})"];args=[]
            if state=='active':criteria.append('j.state=ANY(%s)');args.append(list(ACTIVE))
            elif state=='library':criteria.append("EXISTS(SELECT 1 FROM events e WHERE e.job_id=j.id AND e.stage_key='delivery' AND e.type='succeeded')")
            elif state not in {'all','trash'}:criteria.append('j.state=%s');args.append('failed' if state=='attention' else state)
            if query.strip():
                criteria.append("strpos(lower(COALESCE(t.title,'')||' '||(j.payload->>'video_id')||' '||COALESCE(j.payload->>'notes','')),lower(%s))>0")
                args.append(query.strip())
            where=' WHERE '+' AND '.join(criteria) if criteria else ''
            join=' FROM jobs j LEFT JOIN studio_job_titles t ON t.job_id=j.id'
            total=c.execute('SELECT count(*) n'+join+where,args).fetchone()['n']
            rows=c.execute('SELECT j.*,t.title source_title'+join+where+' ORDER BY j.created_at DESC,j.id DESC LIMIT %s OFFSET %s',args+[limit,offset]).fetchall()
            projected=[self.project_job(c,r) for r in rows]
            provider_holds=holds(c)
        return {'items':projected,'total':total,'counts':counts,'offset':offset,'limit':limit,'provider_holds':provider_holds}

    def versions(self, c, job):
        rows = c.execute("SELECT id,at,data FROM events WHERE job_id=%s AND stage_key='delivery' AND type='succeeded' ORDER BY id DESC", (job,)).fetchall()
        result=[]
        for n,r in enumerate(rows):
            try:
                payload=json.loads(verified(self.store.settings.root/str(job), r['data']['output']).read_text())
                ref=payload['video']
                result.append({'id':r['id'], 'number':len(rows)-n, 'created_at':r['at'], 'sha256':ref['sha256'],
                    'bytes':ref['bytes'], 'url':f'/api/jobs/{job}/versions/{r["id"]}/video',
                    'download_url':f'/api/jobs/{job}/versions/{r["id"]}/video?download=true'})
            except (KeyError,ValueError,OSError):
                continue
        return result

    def detail(self, job):
        with self.store.tx() as c:
            row = c.execute('SELECT * FROM jobs WHERE id=%s', (job,)).fetchone()
            if not row: raise KeyError(job)
            purging=purge_status(c,job)
            if purging and purging['type']=='studio_purged':raise KeyError(job)
            if purging:return dict(self.project_job(c,row),versions=[],stages=[],costs={'entries':[]},related_revisions=[])
            result=self.project_job(c,row)
            from factory.latency import read as read_latency
            result['latency']=read_latency(c,row)
            stages=c.execute('SELECT key,state,attempts,error,spec,deps FROM stages WHERE job_id=%s ORDER BY ordinal',(job,)).fetchall()
            attempts=c.execute('SELECT stage_key,state,started_at,ended_at,usage FROM attempts WHERE job_id=%s ORDER BY started_at DESC LIMIT 200',(job,)).fetchall()
            protocols={s['key']:s['spec'].get('producer_protocol') for s in stages}
            result['stages']=[{'key':s['key'],'title':stage_label(s['key'],protocols[s['key']]), 'group':group_for(s['key']),
                'producer_protocol':protocols[s['key']],
                'state':s['state'],'attempts':s['attempts'],'error':approval_error() if result['provider_blocked'] and s['key']=='avatar' else public_error(s['error'],s['key']), 'deps':s['deps']} for s in stages]
            result['attempts']=[dict(a,title=stage_label(a['stage_key'],protocols.get(a['stage_key']))) for a in attempts]
            review=c.execute("SELECT data FROM events WHERE job_id=%s AND type='frames_reviewed' ORDER BY id DESC LIMIT 1",(job,)).fetchone()
            result['frame_review']={k:review['data'][k] for k in ('reviewed','total','source_total','scope','phase','focus_reviewed','focus_total') if k in review['data']} if review else None
            result['versions']=self.versions(c,job)
            events=c.execute("SELECT id,type,stage_key,at,data FROM events WHERE job_id=%s AND type<>'frames_reviewed' ORDER BY id DESC LIMIT 100",(job,)).fetchall()
            result['events']=[{'id':e['id'],'type':e['type'],'stage':stage_label(e['stage_key'],protocols.get(e['stage_key'])) if e['stage_key'] else '',
                'at':e['at'],'reason':e['data'].get('reason','')} for e in events]
            result['reviews']=[]
            for s in c.execute("SELECT key,output FROM stages WHERE job_id=%s AND state='succeeded' AND (key LIKE 'critic_%%' OR key IN ('editorial','visual_review'))",(job,)):
                try:
                    data=json.loads(verified(self.store.settings.root/str(job),s['output']).read_text())
                    review=data.get('result',data)
                    result['reviews'].append({'title':stage_label(s['key']),'decision':review.get('decision'),
                        'issues':review.get('issues',[]),'limitations':review.get('limitations',[])})
                except (ValueError,OSError): pass
            result['costs']=self.costs(c,job)
            parent=row['payload'].get('revision') or row['payload'].get('speech_parent',{})
            result['parent_job']=parent.get('parent_job')
            result['parent_version']=parent.get('parent_version')
            result['preset']=row['manifest']['profile'].get('studio_preset')
            result['feedback_revision']=c.execute('SELECT COALESCE(sum(revision),0) n FROM studio_notes WHERE job_id=%s',(job,)).fetchone()['n']
            result['related_revisions']=c.execute('SELECT n.id,n.version_id,n.at_seconds,n.body,n.child_job_id,j.state FROM studio_notes n JOIN jobs j ON j.id=n.child_job_id WHERE n.job_id=%s ORDER BY n.created_at DESC',(job,)).fetchall()
            return result

    def costs(self,c,job=None):
        where=' WHERE job_id=%s' if job else ''
        args=(job,) if job else ()
        calls=c.execute('SELECT id,job_id,provider,state,created_at FROM provider_calls'+where+' ORDER BY created_at DESC',args).fetchall()
        expenses=c.execute('SELECT * FROM studio_expenses'+where+' ORDER BY created_at DESC',args).fetchall()
        usage=c.execute('SELECT job_id,usage FROM attempts'+where,args).fetchall()
        totals={}
        for e in expenses: totals[e['currency']]=totals.get(e['currency'],0)+e['amount']
        tokens={k:sum(int((u['usage'] or {}).get(k,0) or 0) for u in usage) for k in ('input_tokens','cached_input_tokens','output_tokens')}
        missing=sum(call['state'] not in ('prepared','blocked') and not any(str(e['job_id'])==str(call['job_id']) and e['provider']==call['provider'] for e in expenses) for call in calls)
        measured=subscription_records(self.store.settings.root.parent/'subscription-usage')
        expected={}
        for row in usage:
            key=str(row['job_id']);expected[key]=expected.get(key,0)+int((row['usage'] or {}).get('model_calls',0) or 0)
        result={'calls':calls,'entries':expenses,'totals':totals,'tokens':tokens,'unpriced_generations':missing,
                'pricing_note':'Суммы вносятся по списаниям сервисов. Без подтверждения стоимость не считается нулевой.'}
        if job:
            result['subscription']=subscription_summary(measured,str(job),expected.get(str(job),0))
        else:
            jobs=c.execute("""SELECT j.id,COALESCE(t.title,j.payload->>'video_id') title
                FROM jobs j LEFT JOIN studio_job_titles t ON t.job_id=j.id ORDER BY j.created_at DESC,j.id DESC""").fetchall()
            result['subscription_jobs']=[{'job_id':str(row['id']),'title':row['title'],
                'subscription':subscription_summary(measured,str(row['id']),expected.get(str(row['id']),0))} for row in jobs]
        return result

    def action(self, job, body):
        if body.action=='purge':
            from .purge import purge
            return purge(self,job,body)
        data=body.model_dump(mode='json');data.pop('confirm_job_id',None); key=data.pop('request_key'); ih=digest({'job':str(job),'data':data})
        with self.store.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('studio:'+key,))
            old=c.execute('SELECT * FROM studio_actions WHERE request_key=%s',(key,)).fetchone()
            if old:
                if old['input_hash']!=ih: raise Conflict('Ключ действия уже использован с другими параметрами.')
                return old['result']
            # Same lock order as the scheduler, with control and idempotency in one commit.
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(self.store.settings.schema+':scheduler',))
            row=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job,)).fetchone()
            if not row:raise KeyError(job)
            if data['revision']!=self.revision(c,job):raise Conflict('Заказ уже изменён в другой вкладке. Обновите данные.')
            purge_available(c,job)
            deleted=self.deleted(c,job)
            if data['action'] in {'delete','restore'}:
                removing=data['action']=='delete'
                if removing:
                    if row['state'] in ACTIVE:raise Conflict('Сначала поставьте ролик на паузу, затем удалите его.')
                    if c.execute("SELECT 1 FROM stages WHERE job_id=%s AND (state='running' OR lease_until>now()) LIMIT 1",(job,)).fetchone():
                        raise Conflict('Текущий шаг ещё завершается. Подождите немного и повторите удаление.')
                if removing!=deleted:
                    self.store.event(c,job,None,'studio_deleted' if removing else 'studio_restored')
                result={'id':str(job),'deleted':removing,'revision':self.revision(c,job)}
                c.execute('INSERT INTO studio_actions(request_key,input_hash,result) VALUES(%s,%s,%s)',(key,ih,Jsonb(result)))
                return result
            if deleted:raise Conflict('Сначала восстановите ролик из корзины.')
            if data['action'] in {'retry','resume','rerun'} and holds(c):
                raise Conflict(approval_error()['hint'])
            execution=executor_permission(self.store,row,c)
            if data['action'] in {'retry','resume','rerun'} and not execution:
                raise Conflict('Для этого заказа нужен прежний выпуск исполнителя. Создайте новый ролик по тому же донору.')
            bound=BoundStore(self.store,c)
            if data['action']=='rerun':
                if execution and 'allowed_stages' in execution and data['stage'] not in execution['allowed_stages']:
                    raise Conflict('Эта правка выходит за границы обновления исполнителя. Создайте новый выпуск; прежний сохранён.')
                if row['state'] in ACTIVE:raise Conflict('Сначала поставьте заказ на паузу.')
                result=bound.rerun(job,data['stage'],data['reason'])
            else:result=bound.control(job,data['action'])
            c.execute('INSERT INTO studio_actions(request_key,input_hash,result) VALUES(%s,%s,%s)',(key,ih,Jsonb(result)))
            return result

    def enqueue(self, body):
        from factory.contracts import youtube_url
        for donor in body.donors:youtube_url(donor.donor_url)
        data={'op':'enqueue','data':request_data(body)}
        previous=recovered(self.store,body.request_key,data)
        if previous is not None:return previous
        profile=profile_for(body.format_id);donors=[d.model_dump() for d in body.donors]
        if body.preset_id:
            from .workspace import preset_profile
            with self.store.tx() as c:
                c.execute('SET TRANSACTION READ ONLY')
                profile,preset=preset_profile(c,body.preset_id,body.preset_version)
            if preset['format_id']!=body.format_id:raise ValueError('Пресет относится к другому формату.')
            for d,source in zip(donors,body.donors):
                for name in ('own_cta','notes'):
                    if name not in source.model_fields_set:d[name]=preset[name]
        elif body.preset_version:raise ValueError('Не указан пресет.')
        profile=apply_profile(profile,body.presenter)
        if profile.get('presenter_selection') and any(d.get('accepted_replay') for d in donors):
            raise ValueError('Принятый образец нельзя повторить с другим ведущим или голосом.')
        with self.store.tx() as c:
            # An existing request must still recover its result after a later hold.
            existing=c.execute('SELECT 1 FROM jobs WHERE request_key=%s',(str(body.request_key)+':0',)).fetchone()
            if not existing and holds(c):raise Conflict(approval_error()['hint'])
            ih=digest(data)
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('studio:'+str(body.request_key),))
            old=c.execute('SELECT * FROM studio_actions WHERE request_key=%s',(body.request_key,)).fetchone()
            if old:
                if old['input_hash']!=ih:raise Conflict('Ключ запуска уже использован с другим пресетом или заданием.')
                return old['result']
            result=BoundStore(self.store,c).enqueue(donors,str(body.request_key),profile)
            c.execute('INSERT INTO studio_actions(request_key,input_hash,result) VALUES(%s,%s,%s)',(body.request_key,ih,Jsonb(result)))
            return result

    def add_expense(self, body):
        data=body.model_dump(mode='json');key=data.pop('request_key');ih=digest(data)
        with self.store.tx() as c:
            c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('studio:'+key,))
            old=c.execute('SELECT * FROM studio_actions WHERE request_key=%s',(key,)).fetchone()
            if old:
                if old['input_hash']!=ih:raise Conflict('Ключ расхода уже использован.')
                return old['result']
            if not c.execute('SELECT 1 FROM jobs WHERE id=%s',(body.job_id,)).fetchone():raise KeyError(body.job_id)
            c.execute('INSERT INTO studio_expenses(id,job_id,provider,amount,currency,note) VALUES(%s,%s,%s,%s,%s,%s)',
                (key,body.job_id,body.provider,body.amount,body.currency,body.note))
            result={'id':key}
            c.execute('INSERT INTO studio_actions VALUES(%s,%s,%s,now())',(key,ih,Jsonb(result)))
            return result

    def video(self,job,version):
        with self.store.tx() as c:
            purge_available(c,job)
            row=c.execute("SELECT data FROM events WHERE id=%s AND job_id=%s AND stage_key='delivery' AND type='succeeded'",(version,job)).fetchone()
            if not row:raise KeyError(version)
        base=self.store.settings.root/str(job)
        payload=json.loads(verified(base,row['data']['output']).read_text())
        return verified(base,payload['video']),payload['video']['sha256']

    def health(self):
        if self._health and time.monotonic()-self._health[0]<10:return self._health[1]
        services=[]
        # Owner 2026-10-19: the old Factory queue and workers are off; the panel watches the services that start orders now.
        for name,title in [('own-broll-dispatch.path','Запуск роликов'),('carousel-dispatch.path','Запуск каруселей')]:
            try:
                p=subprocess.run(['systemctl','is-active',name],capture_output=True,text=True,timeout=2)
                services.append({'name':title,'state':'ready' if p.returncode==0 else 'unavailable'})
            except (OSError,subprocess.TimeoutExpired):services.append({'name':title,'state':'unknown'})
        with self.store.tx() as c:
            accounts=c.execute('SELECT name,state,updated_at FROM accounts ORDER BY name').fetchall()
            provider_holds=holds(c)
            bridge=None
            if c.execute("SELECT to_regclass('voice_bridge.workers') n").fetchone()['n']:
                row=c.execute('SELECT max(last_seen) seen FROM voice_bridge.workers').fetchone()
                bridge={'name':'Голосовой компьютер','state':'ready' if row['seen'] and (datetime.now(timezone.utc)-row['seen']).total_seconds()<90 else 'unavailable','last_seen':row['seen']}
        if bridge:services.append(bridge)
        if provider_holds:services.append({'name':'HeyGen · генерация ведущего','state':'unavailable'})
        disk=shutil.disk_usage(self.store.settings.root)
        result={'services':services,'accounts':accounts,'provider_holds':provider_holds,'disk':{'total':disk.total,'free':disk.free},
                'checked_at':datetime.now(timezone.utc),'limits':{'parallel_roles':self.store.settings.codex_limit,
                'parallel_media':self.store.settings.media_limit,'active_jobs':self.store.settings.active_jobs_limit}}
        self._health=(time.monotonic(),result)
        return result
