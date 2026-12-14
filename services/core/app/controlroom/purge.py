"""Explicit permanent deletion of one trashed job directory. No provider calls."""
import os
import shutil
from uuid import UUID
from psycopg.types.json import Jsonb
from factory.contracts import digest
from factory.store import Conflict

PURGED_SQL = "EXISTS(SELECT 1 FROM events ep WHERE ep.job_id=j.id AND ep.type='studio_purged')"

def status(c,job):
    row=c.execute("SELECT type,data FROM events WHERE job_id=%s AND type IN ('studio_purge_started','studio_purged') ORDER BY id DESC LIMIT 1",(job,)).fetchone()
    return row

def available(c,job,lock=False):
    if lock and not c.execute('SELECT id FROM jobs WHERE id=%s FOR UPDATE',(job,)).fetchone():
        raise KeyError(job)
    if status(c,job):raise KeyError(job)

def target(store,job):
    root=store.settings.root.resolve(strict=True)
    path=root/str(UUID(str(job)))
    if path.parent!=root or path.is_symlink() or path.resolve()!=path:
        raise Conflict('Папка ролика имеет нестандартный путь. Удаление остановлено.')
    if path.exists():
        if not path.is_dir() or os.path.ismount(path):raise Conflict('Нельзя удалить этот путь.')
        for folder,dirs,_ in os.walk(path,followlinks=False):
            for name in dirs:
                child=os.path.join(folder,name)
                if not os.path.islink(child) and os.path.ismount(child):
                    raise Conflict('В папке ролика есть подключённый диск. Удаление остановлено.')
    return path

def guards(c,job):
    if c.execute("SELECT 1 FROM stages WHERE job_id=%s AND (state='running' OR lease_until>now()) LIMIT 1",(job,)).fetchone():
        raise Conflict('Текущий шаг ещё завершается. Повторите удаление позже.')
    if c.execute("SELECT 1 FROM studio_notes WHERE job_id=%s AND transcription_state IN ('pending','running') LIMIT 1",(job,)).fetchone():
        raise Conflict('Дождитесь обработки голосового замечания.')
    if c.execute("SELECT 1 FROM studio_approvals WHERE job_id=%s AND state IN ('requested','connecting','awaiting_user','answered','sending') LIMIT 1",(job,)).fetchone():
        raise Conflict('Сначала завершите подтверждение внешнего сервиса.')
    if c.execute("SELECT 1 FROM provider_calls WHERE job_id=%s AND state IN ('submitted','running','pending','uncertain') LIMIT 1",(job,)).fetchone():
        raise Conflict('Внешняя генерация ещё не завершена или требует сверки.')
    # Revision children may read their parent's immutable bundle when restarted.
    if c.execute("""SELECT 1 FROM jobs j WHERE (j.payload->'revision'->>'parent_job'=%s
        OR j.payload->'speech_parent'->>'parent_job'=%s)
        AND NOT ("""+PURGED_SQL+") LIMIT 1",(str(job),str(job))).fetchone():
        raise Conflict('У этого ролика есть отдельные редакции. Сначала удалите их навсегда.')

def purge(studio,job,body):
    if str(body.confirm_job_id)!=str(job):raise Conflict('Подтвердите удаление именно этого ролика.')
    data=body.model_dump(mode='json');key=data.pop('request_key');ih=digest({'job':str(job),'data':data})
    store=studio.store
    # Durable intent commits before touching files. A crash leaves a retryable tombstone.
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('studio:'+key,))
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        old=c.execute('SELECT * FROM studio_actions WHERE request_key=%s',(key,)).fetchone()
        if old:
            if old['input_hash']!=ih:raise Conflict('Ключ действия уже использован с другими параметрами.')
            return old['result']
        row=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job,)).fetchone()
        if not row:raise KeyError(job)
        previous=status(c,job)
        if previous and previous['type']=='studio_purged':raise KeyError(job)
        retry=previous and previous['data'].get('request_key')==key and previous['data'].get('input_hash')==ih
        if not retry and data['revision']!=studio.revision(c,job):raise Conflict('Ролик изменён. Обновите страницу.')
        if not studio.deleted(c,job):raise Conflict('Сначала переместите ролик в корзину.')
        if row['state'] in {'queued','running','waiting_account','waiting_external'}:raise Conflict('Сначала остановите производство.')
        guards(c,job);path=target(store,job)
        # Registered sources are shared by other jobs; never invalidate that registry.
        for source in c.execute('SELECT path FROM sources').fetchall():
            from pathlib import Path
            if Path(source['path']).resolve().is_relative_to(path):
                raise Conflict('В папке хранится общий исходник других выпусков. Требуется перенос исходника перед удалением.')
        if not previous:
            store.event(c,job,None,'studio_purge_started',{'request_key':key,'input_hash':ih,'previous_state':row['state']})
            c.execute("UPDATE jobs SET state='cancelled',updated_at=now() WHERE id=%s",(job,))
    # Serialize actual erasure and completion. Failure does not roll back the durable intent.
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('studio:'+key,))
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        c.execute('SELECT id FROM jobs WHERE id=%s FOR UPDATE',(job,))
        old=c.execute('SELECT * FROM studio_actions WHERE request_key=%s',(key,)).fetchone()
        if old:
            if old['input_hash']!=ih:raise Conflict('Ключ действия уже использован с другими параметрами.')
            return old['result']
        previous=status(c,job)
        if previous and previous['type']=='studio_purged':raise KeyError(job)
        guards(c,job);path=target(store,job)
        if path.exists():shutil.rmtree(path)
        if path.exists():raise OSError('Job directory still exists')
        store.event(c,job,None,'studio_purged',{'request_key':key,'scope':'job_directory','financial_history_preserved':True})
        result={'id':str(job),'purged':True}
        c.execute('INSERT INTO studio_actions(request_key,input_hash,result) VALUES(%s,%s,%s)',(key,ih,Jsonb(result)))
        return result
