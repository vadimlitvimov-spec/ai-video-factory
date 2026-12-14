"""Owner 2026-11-14: one planned release as an order whose graphics are made by the studio (tools/studio_graphics.py).
As start_skill.py, but the engine profile studio-claude. Run as root, once: start_studio.py <release id>."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, '/opt/video-factory-network')
from network import common, producer, registry

RID = sys.argv[1]
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')

with common.lock('tick', wait=True):
    release = registry.get_release(RID)
    if release['state'] != 'planned':
        raise SystemExit(f"состояние изменилось: {release['state']}")
    summary = {'started': 0, 'produced': 0, 'failed': 0, 'retried': 0}
    common.video_engine = lambda: 'studio-claude'   # obr init sets studio_graphics; the queue knows it needs Claude
    producer._start(release, common.config(), common.now(), summary)
    release = registry.get_release(RID)
    print(summary, release['state'], release['order_slug'], release.get('error'))
    if release['state'] != 'producing':
        registry.set_release(RID, state='planned', error=None)
        raise SystemExit('заказ не стартовал, выпуск возвращён в план')
    path = JOBS / release['order_slug'] / 'job.json'
    job = json.loads(path.read_text(encoding='utf-8'))
    job.update(studio_graphics=True, engine_profile='studio-claude')
    job.pop('broll_skill', None)
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding='utf-8')
    stat = path.stat()
    os.chmod(temporary, stat.st_mode & 0o777)
    os.chown(temporary, stat.st_uid, stat.st_gid)
    os.replace(temporary, path)
    saved = json.loads(path.read_text(encoding='utf-8'))
    print({k: saved.get(k) for k in ('slug', 'studio_graphics', 'engine_profile', 'pipeline', 'account')})
