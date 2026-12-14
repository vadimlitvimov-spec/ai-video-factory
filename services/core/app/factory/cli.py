"""Operator CLI, run as factory on the server. JSON output never includes credentials."""
import argparse
import json
import subprocess
import sys
import uuid
from pathlib import Path

from .config import SETTINGS
from .contracts import youtube_url
from .files import file_hash
from .store import Store


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='command', required=True)
    p = sub.add_parser('migrate'); p.add_argument('--sql', type=Path, default=Path('/opt/video-factory/infra/production.sql'))
    p = sub.add_parser('enqueue'); p.add_argument('--json', type=Path, required=True)
    sub.add_parser('list')
    sub.add_parser('summary')
    p = sub.add_parser('status'); p.add_argument('job', type=uuid.UUID)
    p = sub.add_parser('events'); p.add_argument('job', type=uuid.UUID)
    p = sub.add_parser('rerun'); p.add_argument('job', type=uuid.UUID); p.add_argument('stage'); p.add_argument('reason')
    p = sub.add_parser('control'); p.add_argument('job', type=uuid.UUID); p.add_argument('action', choices=['pause','resume','retry','cancel'])
    p = sub.add_parser('register-source'); p.add_argument('url'); p.add_argument('path', type=Path); p.add_argument('--title', default='')
    sub.add_parser('refresh-accounts')
    a = ap.parse_args()
    store = Store()
    if a.command == 'migrate':
        store.migrate(a.sql); result = {'schema': SETTINGS.schema, 'migrated': True}
    elif a.command == 'enqueue':
        data = json.loads(a.json.read_text(encoding='utf-8-sig'))
        result = store.enqueue(data['donors'], data['request_key'], json.loads(SETTINGS.profile.read_text()))
    elif a.command == 'list':
        result = store.listing()
    elif a.command == 'summary':
        result = []
        for row in store.listing():
            job = store.get(row['id'])
            result.append({'id':str(row['id']), 'state':row['state'],
                           'stages':{s['key']:s['state'] for s in job['stages']}, 'error':row['error']})
    elif a.command == 'status':
        result = store.get(a.job)
    elif a.command == 'events':
        result = store.events(a.job)
    elif a.command == 'rerun':
        result = store.rerun(a.job, a.stage, a.reason)
    elif a.command == 'control':
        result = store.control(a.job, a.action)
    elif a.command == 'register-source':
        url, video_id = youtube_url(a.url)
        path = a.path.resolve()
        if not path.is_relative_to(Path('/srv/video-factory/projects')) or not path.is_file() or path.suffix.lower() != '.mp4':
            raise ValueError('Register an existing MP4 under server projects')
        sha = file_hash(path)
        store.register_source(video_id, path, sha, {'title': a.title, 'webpage_url':url, 'registered_by':'operator'})
        result = {'video_id':video_id, 'sha256':sha}
    elif a.command == 'refresh-accounts':
        import os
        result = []
        for name in ['primary','secondary']:
            with store.tx() as connection:
                configured = connection.execute('SELECT state FROM accounts WHERE name=%s', (name,)).fetchone()
            if configured and configured['state'] == 'disabled':
                result.append({'name':name, 'state':'disabled'})
                continue
            home = '/var/lib/video-factory/codex-' + name
            env = dict(os.environ, CODEX_HOME=home)
            p = subprocess.run(['codex','login','status'], env=env, capture_output=True, timeout=30)
            state = 'ready' if p.returncode == 0 and b'Logged in' in p.stdout + p.stderr else 'needs_auth'
            store.account(name, home, state, reason=None if state == 'ready' else 'Login required')
            result.append({'name':name,'state':state})
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))


if __name__ == '__main__':
    main()
