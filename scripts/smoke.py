#!/usr/bin/env python3
"""Check a running local installation with one offline MP4 and a carousel. Never publish."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4
import zipfile

import httpx
from runtime_env import setup


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def wait_for_order(client, kind, account, studio=None):
    url = f'/api/{kind}/orders'
    body = {'request_key': str(uuid4()), 'text': 'Проверяем монтаж. Голос и титры идут вместе.',
            'title': 'Проверка сборки', 'writer': 'manual', 'account':account}
    if studio is not None:
        body.update(production=True)
        if kind == 'own-broll':
            body.update(studio=studio, text='Первый кадр. Привет!')
    first = client.post(url, json=body).raise_for_status().json()
    require(first.get('ok') and first.get('slug'), 'Order was not accepted')
    require(client.post(url, json=body).raise_for_status().json() == first, 'Duplicate order on retry')
    item_url = url + '/' + first['slug']
    end = time.monotonic() + 420
    while time.monotonic() < end:
        order = client.get(item_url).raise_for_status().json()
        if order['state'] == 'completed':
            return order
        require(order['state'] in ('queued', 'running', 'starting'), str(order.get('current')))
        time.sleep(1)
    raise SystemExit('Render timeout')


def main():
    setup()
    require(os.getenv('VF_LOCAL_MODE') == '1' and os.getenv('NET_DRY_RUN') == '1',
            'This check requires VF_LOCAL_MODE=1 and NET_DRY_RUN=1.')
    from controlroom.auth import issue_ticket
    from factory.store import Store
    base = 'http://127.0.0.1:' + os.getenv('VF_STUDIO_PORT', '8879')
    with httpx.Client(base_url=base, trust_env=False, timeout=30, headers={'Origin':base}) as c:
        require(c.get('/health').raise_for_status().json().get('ok'), 'Panel is not ready')
        require(c.get('/api/session').status_code == 401, 'Missing session guard')
        c.post('/api/login', json={'ticket':issue_ticket(Store())}).raise_for_status()
        c.headers['X-CSRF-Token'] = c.cookies['factory_csrf']
        for route in ['session', 'own-broll/orders', 'carousel/orders', 'network/accounts', 'network/limits']:
            c.get('/api/' + route).raise_for_status()
        # A local user card, with no external sign-in or rights to publish.
        account = 'check-' + uuid4().hex[:8]
        card = {'id':account, 'nick':account.replace('-', '_'), 'title':'Проверка без авторизации'}
        c.post('/api/network/accounts', json=card).raise_for_status()
        require(any(a['id'] == account for a in c.get('/api/network/accounts').json()), 'Missing account')
        video = wait_for_order(c, 'own-broll', account)
        v = video['versions'][0]
        content = c.get(v['download_url']).raise_for_status().content
        require(hashlib.sha256(content).hexdigest() == v['sha256'], 'Downloaded file hash mismatch')
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'result.mp4'
            path.write_bytes(content)
            streams = json.loads(subprocess.check_output([
                'ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(path)], timeout=15))['streams']
            require(any(s['codec_name'] == 'h264' and s['width'] == 1080 and s['height'] == 1920
                        and float(s['duration']) > 1 for s in streams), 'Missing 1080x1920 H.264 video')
            require(any(s['codec_name'] == 'aac' and float(s['duration']) > 1 for s in streams), 'Missing audio')
        c.get(video['thumb']['url']).raise_for_status()
        print('OK  login, retry protection, vertical MP4, audio, thumbnail and download')
        slides = wait_for_order(c, 'carousel', account)
        data = c.get(slides['zip']).raise_for_status().content
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            require(archive.testzip() is None and 'slide-01.png' in archive.namelist(), 'Invalid carousel archive')
        print('OK  carousel and ZIP download')
        import sys
        cmd = [sys.executable, Path(__file__).with_name('runtime.py'), 'net', 'publish-local', video['slug'],
               account, 'youtube', '--title', 'Проверка без отправки']
        preview = json.loads(subprocess.check_output(cmd, timeout=30))
        require(preview['dry_run'] and preview['state'] == 'preview', 'Expected offline preview')
        print('OK  local channel card and offline publication preview')
        if '--production' in sys.argv:
            schedule = '/api/production/schedule'
            require(not c.get(schedule).raise_for_status().json()['enabled'], 'Scheduling must be off')
            from datetime import datetime, timedelta, timezone
            task = dict(kind='video', at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),
                        request={'account': account, 'text': 'Пример', 'production': True, 'studio': 'crab'},
                        client_id=str(uuid4()))
            item = c.post(schedule, json=task).raise_for_status().json()
            require(not item['enabled'], 'Saving a draft must not enable scheduled launches')
            again = c.post(schedule, json=task).raise_for_status().json()
            require(again['id'] == item['id'], 'Schedule retry made a duplicate')
            c.delete(schedule + '/' + item['id']).raise_for_status()
            print('OK  saved and removed a scheduled draft without enabling automatic launches')
            for name in ('kinetic', 'crab'):
                order = wait_for_order(c, 'own-broll', account, name)
                job = Path(os.environ.get('OWN_BROLL_ROOT', '/srv/video-factory/projects/own-broll-mode')) / 'jobs' / order['slug']
                for role in ('writer', 'editor', 'director'):
                    require((job / 'script' / (role+'.json')).is_file(), 'Missing ' + role)
                review = json.loads((job / 'delivery/review.json').read_text())
                require(review['studio'] == name and review['checks']['frames'] > 0 and
                        review['checks']['audio_peak'] >= 100, 'Incomplete production checks')
                mp4 = c.get(order['versions'][0]['download_url']).raise_for_status().content
                require(hashlib.sha256(mp4).hexdigest() == review['video_sha256'], 'Invalid MP4')
                print('OK  production roles, render, QA and download', name, review['checks'])
            wait_for_order(c, 'carousel', account, 'local')
            print('OK  production carousel')
        c.post('/api/logout').raise_for_status()


if __name__ == '__main__':
    main()
