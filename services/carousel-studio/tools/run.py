"""Runner of one carousel order. Since 2026-10-10 every order goes to the light mode (owner: «заменим старый режим на
новый»; three carousels in a row scored 9–10): scriptwriter → editor → director → builders, no critic — tools/lite.py.
The classic producer + critic is archived in /opt/video-factory-carousel-classic-20261010 (its run.py, agent/, critic/).
The launcher starts it through systemd-run as factory:
    run.py <slug>
"""
import json
import os
import sys
from pathlib import Path

CODE = Path('/opt/video-factory-carousel')
JOBS = Path('/srv/video-factory/projects/carousel-mode/jobs')


def main():
    slug = sys.argv[1]
    job = JOBS / slug / 'job.json'
    data = json.loads(job.read_text(encoding='utf-8'))
    if data.get('pipeline') != 'lite':  # the panel and the CLI make orders without it
        data['pipeline'] = 'lite'
        tmp = job.with_name('.job.json.partial')
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(job)
    os.execv(sys.executable, [sys.executable, str(CODE / 'tools' / 'lite.py'), slug])


if __name__ == '__main__':
    main()
