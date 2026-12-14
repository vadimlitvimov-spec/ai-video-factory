"""Owner 2026-11-01: one planned release as an order whose whole B-roll is made by the agent on the skill audio-to-broll.
The release stops at «Одобрить» as any other. Run as root, once: start_skill.py <release id>."""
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
    # 2026-11-12: the order is created with its Claude profile at once (obr init sets the same flags as below), so
    # the launcher's queue knows the video needs a Claude account and holds it until one takes it (account_hold).
    common.video_engine = lambda: 'skill-claude'
    producer._start(release, common.config(), common.now(), summary)
    release = registry.get_release(RID)
    print(summary, release['state'], release['order_slug'], release.get('error'))
    if release['state'] != 'producing':   # the tick repeats a release in «starting» without the flags below
        registry.set_release(RID, state='planned', error=None)
        raise SystemExit('заказ не стартовал, выпуск возвращён в план')
    path = JOBS / release['order_slug'] / 'job.json'
    job = json.loads(path.read_text(encoding='utf-8'))
    job.update(scene_style='act', broll_skill=True, engine_profile='skill-claude')
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding='utf-8')
    stat = path.stat()
    os.chmod(temporary, stat.st_mode & 0o777)
    os.chown(temporary, stat.st_uid, stat.st_gid)
    os.replace(temporary, path)
    saved = json.loads(path.read_text(encoding='utf-8'))
    print({k: saved.get(k) for k in ('slug', 'scene_style', 'broll_skill', 'engine_profile', 'pipeline', 'account')})
