"""Version-bound operator feedback and immutable presets."""
import copy
import json
import uuid
from pathlib import Path
from typing import Literal
from fastapi import Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb
from factory.contracts import digest
from factory.files import verified
from factory.revisions import version_bundle, enqueue_revision
from factory.store import Conflict
from .catalog import profile_for, catalog
from .purge import available as purge_available
from .service import BoundStore
from .provider_review import holds, error as approval_error
from .donor_sync import comparison
from .presenter_selection import Presenter, apply_profile, projection, request_data, recovered


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)

class Note(Strict):
    request_key: uuid.UUID
    version_id: int = Field(gt=0)
    video_sha256: str = Field(pattern='^[0-9a-f]{64}$')
    at_seconds: float = Field(ge=0, le=900)
    kind: Literal['captions','visual','speech']
    body: str = Field(min_length=1, max_length=3000)

class NoteAction(Strict):
    request_key: uuid.UUID
    revision: int = Field(ge=1)
    action: Literal['revise','resolve','reopen','edit']
    body: str = Field(default='', max_length=3000)

class Preset(Strict):
    request_key: uuid.UUID
    id: uuid.UUID | None = None
    base_version: int = Field(default=0, ge=0)
    name: str = Field(min_length=1, max_length=80)
    format_id: str = Field(default='donor', max_length=50)
    own_cta: str = Field(min_length=1, max_length=500)
    notes: str = Field(default='', max_length=3000)
    presenter: Presenter | None = None


def once(store, key, data, fn):
    ih = digest(data)
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('studio:'+str(key),))
        old = c.execute('SELECT * FROM studio_actions WHERE request_key=%s', (key,)).fetchone()
        if old:
            if old['input_hash'] != ih: raise Conflict('Ключ действия уже использован с другими параметрами.')
            return old['result']
        result = fn(c)
        c.execute('INSERT INTO studio_actions(request_key,input_hash,result) VALUES(%s,%s,%s)', (key, ih, Jsonb(result)))
        return result


def public_note(row):
    result = {k: v for k,v in row.items() if k != 'audio'}
    result['has_audio'] = bool(row['audio'])
    result['audio_url'] = f'/api/notes/{row["id"]}/audio' if row['audio'] else None
    return result


def timeline(studio, job, version):
    with studio.store.tx() as c:
        bundle, video, _ = version_bundle(studio.store, job, version, c)
        notes = c.execute('SELECT n.*,j.state child_state FROM studio_notes n LEFT JOIN jobs j ON j.id=n.child_job_id WHERE n.job_id=%s AND version_id=%s ORDER BY at_seconds,created_at', (job, version)).fetchall()
    comp = bundle['compose']
    return {'version_id':version, 'video_sha256':video['sha256'], 'duration':comp['duration'],
        'shots': [{k:s[k] for k in ('id','start','end','mode','chapter')} for s in comp['shots']],
        'captions':comp['captions'], 'notes':[public_note(r) for r in notes],
        'capabilities': {'captions':True, 'visual':bool(bundle['visuals'].get('clips')), 'speech':True}}


def save_note(studio, job, body):
    def save(c):
        purge_available(c,job,lock=True)
        bundle, video, _ = version_bundle(studio.store, job, body.version_id, c)
        if video['sha256'] != body.video_sha256: raise Conflict('Плеер показывает другую версию. Обновите страницу.')
        shots = bundle['compose']['shots']
        shot = next((s for s in shots if s['start'] <= body.at_seconds < s['end']), None)
        if not shot: raise ValueError('Таймкод находится за пределами ролика.')
        ident = str(uuid.uuid4())
        c.execute('INSERT INTO studio_notes(id,job_id,version_id,video_sha256,at_seconds,scene_id,kind,body) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',
            (ident,job,body.version_id,body.video_sha256,body.at_seconds,shot['id'],body.kind,body.body))
        return {'id':ident, 'scene_id':shot['id'], 'version_id':body.version_id}
    return once(studio.store, body.request_key, {'job':str(job),'op':'note','body':body.model_dump(mode='json')}, save)


def note_action(studio, ident, body):
    def apply(c):
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (studio.store.settings.schema+':scheduler',))
        row = c.execute('SELECT * FROM studio_notes WHERE id=%s FOR UPDATE', (ident,)).fetchone()
        if not row: raise KeyError(ident)
        purge_available(c,row['job_id'],lock=True)
        if row['revision'] != body.revision: raise Conflict('Замечание изменено в другой вкладке. Обновите данные.')
        if body.action == 'revise':
            if row['child_job_id']: raise Conflict('По этому замечанию уже создана правка. Откройте её результат.')
            if row['state'] != 'open': raise Conflict('Сначала откройте замечание заново.')
            if row['transcription_state'] in {'pending','running'}: raise Conflict('Дождитесь распознавания записи.')
            if row['audio'] and not row['transcript'] and row['body']=='Голосовое замечание':
                raise Conflict('Добавьте точный текст замечания: запись не распознана.')
            note = {k:str(row[k]) if k=='id' else row[k] for k in ('id','scene_id','at_seconds','kind','body')}
            if row['transcript']: note['body'] += '\nРаспознанное замечание: '+row['transcript']
            if row['kind'] == 'speech':
                if holds(c): raise Conflict(approval_error()['hint'])
                parent = c.execute('SELECT * FROM jobs WHERE id=%s', (row['job_id'],)).fetchone()
                bundle,_,_ = version_bundle(studio.store,row['job_id'],row['version_id'],c)
                previous = '\n'.join(b['spoken_text'] for b in bundle['visuals']['script']['beats'])
                # A new speech job gets its own manifest/gate/provider intents. No old job is mutated.
                request = {'donor_url':parent['payload']['donor_url'], 'own_cta':parent['payload']['own_cta'],
                    'notes':('Правка речи на '+str(row['at_seconds'])+' с: '+note['body'])[:3000]}
                out = BoundStore(studio.store,c).enqueue([request], 'speech:'+str(body.request_key), parent['manifest']['profile'])
                child = out['job_ids'][0]
                payload=c.execute('SELECT payload FROM jobs WHERE id=%s',(child,)).fetchone()['payload']
                payload['speech_parent']={'parent_job':str(row['job_id']),'parent_version':row['version_id'],'note_id':str(ident)}
                c.execute('UPDATE jobs SET payload=%s,input_hash=%s WHERE id=%s',(Jsonb(payload),digest(payload),child))
                specs = c.execute("SELECT key,spec FROM stages WHERE job_id=%s AND (key LIKE 'writer_%%' OR key='script')", (child,)).fetchall()
                for s in specs:
                    spec = s['spec'];spec['revision_context'] = ['Previous script:\n'+previous, 'Requested correction:\n'+note['body']]
                    c.execute('UPDATE stages SET spec=%s WHERE job_id=%s AND key=%s',(Jsonb(spec),child,s['key']))
                result = {'job_id':child,'parent_job':str(row['job_id']),'paid_media_reused':False}
            else:
                result = enqueue_revision(studio.store,c,row['job_id'],row['version_id'],note,body.request_key)
            c.execute("UPDATE studio_notes SET child_job_id=%s,state='in_progress',revision=revision+1,updated_at=now() WHERE id=%s", (result['job_id'],ident))
            return result
        if body.action == 'edit':
            if not body.body or row['child_job_id']: raise Conflict('Создайте новое замечание для уже запущенной правки.')
            if row['transcription_state'] in {'pending','running'}: raise Conflict('Дождитесь распознавания записи.')
            c.execute("UPDATE studio_notes SET body=%s,transcript=NULL,transcription_state=CASE WHEN audio IS NULL THEN NULL ELSE 'edited' END,revision=revision+1,updated_at=now() WHERE id=%s", (body.body,ident))
        else:
            c.execute('UPDATE studio_notes SET state=%s,revision=revision+1,updated_at=now() WHERE id=%s', ('resolved' if body.action=='resolve' else 'open',ident))
        return {'id':str(ident),'revision':row['revision']+1}
    return once(studio.store,body.request_key,{'op':'note_action','id':str(ident),'body':body.model_dump(mode='json')},apply)


def presets(studio):
    with studio.store.tx() as c:
        rows = c.execute('SELECT DISTINCT ON(id) * FROM studio_presets ORDER BY id,version DESC').fetchall()
    return {'items':[{'id':r['id'],'version':r['version'],'name':r['name'],'format_id':r['format_id'],
        'own_cta':r['own_cta'],'notes':r['notes'],'avatar':r['profile']['avatar']['name'],
        'voice_speed':r['profile']['voice']['speed'],'presenter':projection(r['profile']),'created_at':r['created_at']} for r in rows], 'catalog':catalog()}


def save_preset(studio, body):
    data={'op':'preset','body':request_data(body)}
    previous=recovered(studio.store,body.request_key,data)
    if previous is not None:return previous
    profile=apply_profile(profile_for(body.format_id),body.presenter)
    def save(c):
        ident = body.id or uuid.uuid4()
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('preset:'+str(ident),))
        current = c.execute('SELECT COALESCE(max(version),0) n FROM studio_presets WHERE id=%s',(ident,)).fetchone()['n']
        if current != body.base_version: raise Conflict('Пресет уже изменён. Обновите список.')
        c.execute('INSERT INTO studio_presets(id,version,name,format_id,profile,profile_sha256,own_cta,notes) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)',
            (ident,current+1,body.name,body.format_id,Jsonb(profile),digest(profile),body.own_cta,body.notes))
        return {'id':str(ident),'version':current+1}
    return once(studio.store,body.request_key,data,save)


def preset_profile(c, ident, version):
    r = c.execute('SELECT * FROM studio_presets WHERE id=%s AND version=%s',(ident,version)).fetchone()
    if not r: raise KeyError(ident)
    if digest(r['profile']) != r['profile_sha256']: raise ValueError('Пресет изменён вне версионного хранилища.')
    p = copy.deepcopy(r['profile']);p['studio_preset']={'id':str(ident),'version':version,'name':r['name']}
    return p,r


def install(app, studio):
    @app.get('/api/jobs/{job}/versions/{version}/donor-comparison')
    def donor_comparison(job: uuid.UUID, version: int):
        with studio.store.tx() as c:
            bundle, video, _ = version_bundle(studio.store, job, version, c)
        return dict(comparison(studio.store.settings.root / str(job), bundle, video), version_id=version)

    @app.get('/api/jobs/{job}/versions/{version}/materials/{kind}')
    def material(job:uuid.UUID,version:int,kind:Literal['source','voice','avatar'],download:bool=True):
        import mimetypes
        with studio.store.tx() as c: bundle,_,_=version_bundle(studio.store,job,version,c)
        ref={'source':bundle['visuals']['source'],'voice':bundle['voice']['audio'],'avatar':bundle['avatar']['video']}[kind]
        path=verified(studio.store.settings.root/str(job),ref)
        return FileResponse(path,filename=kind+path.suffix if download else None,
            media_type='application/octet-stream' if download else mimetypes.guess_type(path.name)[0] or 'application/octet-stream',
            headers={'ETag':'"'+ref['sha256']+'"'})
    @app.get('/api/jobs/{job}/versions/{version}/review')
    def review(job:uuid.UUID,version:int): return timeline(studio,job,version)
    @app.post('/api/jobs/{job}/notes',status_code=201)
    def create_note(job:uuid.UUID,body:Note): return save_note(studio,job,body)
    @app.post('/api/notes/{ident}/actions')
    def update_note(ident:uuid.UUID,body:NoteAction): return note_action(studio,ident,body)
    @app.put('/api/notes/{ident}/audio')
    async def upload(ident:uuid.UUID,request:Request):
        from .note_audio import upload_audio
        return await upload_audio(studio,ident,request)
    @app.get('/api/notes/{ident}/audio')
    def audio(ident:uuid.UUID):
        with studio.store.tx() as c: row=c.execute('SELECT job_id,audio FROM studio_notes WHERE id=%s',(ident,)).fetchone()
        if not row or not row['audio']: raise KeyError(ident)
        return FileResponse(verified(studio.store.settings.root/str(row['job_id']),row['audio']),media_type=row['audio'].get('media_type','audio/webm'))
    @app.get('/api/presets')
    def get_presets(): return presets(studio)
    @app.post('/api/presets',status_code=201)
    def put_preset(body:Preset): return save_preset(studio,body)
    @app.get('/api/storage')
    def storage():
        from .maintenance import inventory
        return inventory(studio.store)
