"""Durable microphone uploads; recognition is a server maintenance task."""
import hashlib
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb
from factory.files import artifact, verified
from factory.store import Conflict

MAX_BYTES = 12*1024**2

def register(studio, ident, path, sha):
    try:
        p = subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_format','-of','json',str(path)], capture_output=True, check=True, timeout=20)
        info = json.loads(p.stdout); duration = float(info['format'].get('duration',0))
        if not duration:
            p = subprocess.run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',str(path),'-t','121','-vn','-ac','1','-ar','8000','-f','s16le','-'],capture_output=True,check=True,timeout=30)
            duration = len(p.stdout)/16000
        if not math.isfinite(duration) or not .1<=duration<=120 or {s['codec_type'] for s in info['streams']} != {'audio'}:
            raise ValueError('Нужна аудиозапись до двух минут.')
    except (subprocess.SubprocessError,KeyError,ValueError) as e:
        raise ValueError('Не удалось прочитать запись. Нужен аудиофайл до двух минут.') from e
    with studio.store.tx() as c:
        row = c.execute('SELECT * FROM studio_notes WHERE id=%s FOR UPDATE',(ident,)).fetchone()
        if not row: raise KeyError(ident)
        from .purge import available
        available(c,row['job_id'],lock=True)
        if row['audio']:
            verified(studio.store.settings.root/str(row['job_id']),row['audio'])
            if row['audio']['sha256'] != sha: raise Conflict('У замечания уже есть другая запись. Создайте новое замечание.')
            return {'ok':True,'reused':True}
        if row['child_job_id']: raise Conflict('Правка уже запущена. Создайте новое замечание.')
        base = studio.store.settings.root/str(row['job_id']); folder = base/'operator-notes';folder.mkdir(exist_ok=True)
        target = folder/(str(ident)+'-'+sha+'.audio')
        try: os.link(path,target)
        except FileExistsError: pass
        ref=artifact(base,target)
        if ref['sha256'] != sha: raise Conflict('Сохранённая запись повреждена.')
        fmt=info['format'].get('format_name','')
        ref['media_type']=next((mime for tag,mime in [('webm','audio/webm'),('ogg','audio/ogg'),('wav','audio/wav'),('mp3','audio/mpeg'),('mp4','audio/mp4')] if tag in fmt),'application/octet-stream')
        c.execute("UPDATE studio_notes SET audio=%s,transcription_state='pending',revision=revision+1,updated_at=now() WHERE id=%s",(Jsonb(ref),ident))
    return {'ok':True,'reused':False}


async def upload_audio(studio, ident, request):
    with studio.store.tx() as c:
        if not c.execute('SELECT 1 FROM studio_notes WHERE id=%s',(ident,)).fetchone(): raise KeyError(ident)
    size = int(request.headers.get('content-length',0))
    if not 1<=size<=MAX_BYTES: raise HTTPException(413,'Максимальный размер записи — 12 МБ.')
    folder = studio.store.settings.root/'.studio-scratch'; folder.mkdir(exist_ok=True)
    fd,name = tempfile.mkstemp(prefix='audio-',suffix='.partial',dir=folder); path=Path(name)
    total=0; sha=hashlib.sha256()
    try:
        with os.fdopen(fd,'wb') as output:
            async for chunk in request.stream():
                total+=len(chunk)
                if total>size or total>MAX_BYTES: raise HTTPException(413,'Запись слишком большая.')
                output.write(chunk);sha.update(chunk)
            if total!=size: raise HTTPException(400,'Запись передана не полностью.')
            output.flush();os.fsync(output.fileno())
        return await run_in_threadpool(register,studio,ident,path,sha.hexdigest())
    finally: path.unlink(missing_ok=True)
