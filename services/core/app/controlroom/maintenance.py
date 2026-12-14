"""Single maintenance loop: local ASR and narrowly scoped scratch cleanup."""
import json
import os
import signal
import subprocess
import threading
import time
from psycopg.types.json import Jsonb
from factory.files import verified
from factory.store import Store


def cleanup(store, now=None):
    now=now or time.time(); removed=[]; total=0
    for name,prefix in [('.studio-scratch','audio-'),('.uploads','source-')]:
        folder=store.settings.root/name
        if not folder.exists() or folder.is_symlink(): continue
        for p in folder.iterdir():
            if p.is_symlink() or not p.is_file() or not p.name.startswith(prefix): continue
            if p.suffix not in {'.partial','.mp4'} or now-p.stat().st_mtime<86400: continue
            if p.resolve().parent != folder.resolve(): continue
            size=p.stat().st_size;p.unlink();removed.append(p.name);total+=size
    result={'removed_count':len(removed),'removed_bytes':total,'scope':'orphan_upload_scratch_older_than_24h'}
    with store.tx() as c: c.execute('INSERT INTO studio_maintenance(result) VALUES(%s)',(Jsonb(result),))
    return result


def inventory(store):
    with store.tx() as c:
        latest=c.execute('SELECT at,result FROM studio_maintenance ORDER BY id DESC LIMIT 1').fetchone()
        count=c.execute("SELECT count(*) n FROM events WHERE type='succeeded' AND stage_key='delivery'").fetchone()['n']
    import shutil
    disk=shutil.disk_usage(store.settings.root)
    return {'disk':{'free':disk.free,'total':disk.total},'saved_versions':count,'last_cleanup':latest,
        'policy':'Готовые версии, исходники и файлы редактируемых проектов сохраняются. Раз в час удаляются только незавершённые загрузки старше суток.'}


def transcribe_one(store):
    with store.tx() as c:
        c.execute("UPDATE studio_notes SET transcription_state='pending' WHERE transcription_state='running' AND updated_at<now()-interval '10 minutes'")
        row=c.execute("SELECT * FROM studio_notes WHERE transcription_state='pending' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1").fetchone()
        if not row:return False
        c.execute("UPDATE studio_notes SET transcription_state='running',updated_at=now() WHERE id=%s",(row['id'],))
    try:
        base=store.settings.root/str(row['job_id']);audio=verified(base,row['audio']);output=audio.with_suffix('.asr.json')
        subprocess.run(['/srv/video-factory/projects/stage5/align-venv/bin/python','/opt/video-factory/app/factory/transcribe.py',str(audio),str(output)],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=240)
        data=json.loads(output.read_text());tx=' '.join(s['text'].strip() for s in data['segments']).strip()[:3000]
        if not tx:raise ValueError('Empty transcript')
        with store.tx() as c:c.execute("UPDATE studio_notes SET transcript=%s,transcription_state='completed',revision=revision+1,updated_at=now() WHERE id=%s",(tx,row['id']))
    except Exception:
        with store.tx() as c:c.execute("UPDATE studio_notes SET transcription_state='failed',revision=revision+1,updated_at=now() WHERE id=%s",(row['id'],))
    return True


def main():
    if os.name=='nt':raise SystemExit('Server only')
    store=Store();stop=threading.Event();last=0
    for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:stop.set())
    with store.tx() as lock:
        if not lock.execute('SELECT pg_try_advisory_lock(hashtext(%s)) ok',(store.settings.schema+':studio-maintenance',)).fetchone()['ok']:return
        with store.tx() as c:c.execute("UPDATE studio_notes SET transcription_state='pending',revision=revision+1,updated_at=now() WHERE transcription_state='running'")
        while not stop.is_set():
            try:
                if time.monotonic()-last>3600: cleanup(store);last=time.monotonic()
                if not transcribe_one(store):stop.wait(3)
            except Exception:stop.wait(10)

if __name__=='__main__':main()
