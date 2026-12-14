"""Original-MP4 fallback. Streams to disk; registration is immutable and repeatable."""
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from factory.files import file_hash
from factory.graph import code_revision
from factory.store import Conflict
from psycopg.types.json import Jsonb

MAX_BYTES=1024**3

def eligible(store,job,c=None):
    if c is None:
        with store.tx() as connection:return eligible(store,job,connection)
    row=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job,)).fetchone()
    if not row:raise KeyError(job)
    from .purge import available
    available(c,job)
    stage=c.execute("SELECT state FROM stages WHERE job_id=%s AND key='acquire'",(job,)).fetchone()
    if row['manifest'].get('executor_sha256')!=code_revision():
        raise Conflict('Создайте новый выпуск в текущей версии производства.')
    if row['state'] not in {'failed','paused'} or stage['state'] not in {'failed','pending'}:
        raise Conflict('Исходник можно загрузить до получения материала, когда заказ остановлен.')
    return row

def probe_original(path):
    with path.open('rb') as f:
        if f.read(12)[4:8]!=b'ftyp':raise ValueError('Нужен исходный файл MP4.')
    try:
        p=subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file,pipe',
            '-show_streams','-show_format','-of','json',str(path)],capture_output=True,timeout=45,check=True)
        data=json.loads(p.stdout);duration=float(data['format']['duration'])
    except (subprocess.SubprocessError,ValueError,KeyError):raise ValueError('Не удалось прочитать исходный MP4.')
    if not math.isfinite(duration) or not 0<duration<=900:raise ValueError('Длительность должна быть от 0 до 15 минут.')
    types={s.get('codec_type') for s in data['streams']}
    if not {'video','audio'}<=types:raise ValueError('В исходнике нужны видео и речь.')
    return duration

def register(studio,job,path,sha,size):
    duration=probe_original(path);store=studio.store
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        row=eligible(store,job,c);video_id=row['payload']['video_id']
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':source:'+video_id,))
        old=c.execute('SELECT * FROM sources WHERE video_id=%s',(video_id,)).fetchone()
        if old:
            if old['sha256']!=sha or not Path(old['path']).is_file() or file_hash(Path(old['path']))!=sha:
                raise Conflict('Для этого донора уже сохранён другой исходник. Прежний файл не изменён.')
            return {'ok':True,'sha256':sha,'bytes':size,'reused':True}
        folder=store.settings.root/'operator-sources'/video_id;folder.mkdir(parents=True,exist_ok=True)
        target=folder/(sha+'.mp4')
        try:os.link(path,target)
        except FileExistsError:
            if file_hash(target)!=sha:raise Conflict('Контрольная сумма сохранённого файла не совпадает.')
        metadata={'id':video_id,'title':video_id,'duration':duration,'webpage_url':row['payload']['donor_url'],
                  'provenance':'operator_uploaded_original','uploaded_for_job':str(job)}
        c.execute('INSERT INTO sources(video_id,path,sha256,metadata) VALUES(%s,%s,%s,%s)',
                  (video_id,str(target),sha,Jsonb(metadata)))
        store.event(c,job,'acquire','source_attached',{'sha256':sha,'bytes':size})
    return {'ok':True,'sha256':sha,'bytes':size,'reused':False}

async def upload(studio,job,request):
    eligible(studio.store,job)
    try:size=int(request.headers.get('content-length','0'))
    except ValueError:raise HTTPException(400,'Некорректный размер файла.')
    if not 12<=size<=MAX_BYTES:raise HTTPException(413,'Выберите MP4 размером до 1 ГБ.')
    root=studio.store.settings.root;root.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(root).free<size+1024**3:raise HTTPException(507,'На сервере недостаточно места для исходника.')
    folder=root/'.uploads';folder.mkdir(exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='source-',suffix='.mp4',dir=folder);path=Path(name)
    total=0;digest=hashlib.sha256()
    try:
        with os.fdopen(fd,'wb') as output:
            async for chunk in request.stream():
                total+=len(chunk)
                if total>size or total>MAX_BYTES:raise HTTPException(413,'Размер файла превысил допустимый предел.')
                output.write(chunk);digest.update(chunk)
            if total!=size:raise HTTPException(400,'Файл передан не полностью. Выберите его ещё раз.')
            output.flush();os.fsync(output.fileno())
        return await run_in_threadpool(register,studio,job,path,digest.hexdigest(),total)
    finally:path.unlink(missing_ok=True)
