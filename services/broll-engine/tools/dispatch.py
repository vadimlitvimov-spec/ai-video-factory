"""Root dispatcher of panel requests for the own B-roll mode.

The panel runs as factory with NoNewPrivileges and may only drop a JSON request into
inbox/new (written in inbox/tmp, then renamed). A systemd path unit starts this
oneshot as root. Each request is validated strictly, executed through the launcher
functions and answered in responses/<request_key>.json. Every request file leaves the
inbox (processed/ or rejected/), so the path unit never loops. Each run then starts queued
orders while slots are free; own-broll-dispatch.timer runs it every minute for that alone.
Owner 2026-10-11: start requests may name a network account to choose its HeyGen look and shared voice.
"""
import json
import os
import pwd
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import launcher  # noqa: E402

ROOT = Path('/srv/video-factory/projects/own-broll-mode')
INBOX = ROOT / 'inbox' / 'new'
RESPONSES = ROOT / 'responses'
PROCESSED = ROOT / 'processed'
REJECTED = ROOT / 'rejected'
MAX_BYTES = 16 * 1024
FIELDS = {'start': {'url', 'cta', 'notes', 'look_id', 'voice_id', 'account', 'engine'}, 'resume': {'slug', 'message'}, 'stop': {'slug'},
          'trash': {'slug'}, 'restore': {'slug'}, 'purge': {'slug', 'confirm'}, 'avatars': set()}
PRESENTER_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def answer(key, result):
    factory = pwd.getpwnam('factory')
    RESPONSES.mkdir(parents=True, exist_ok=True)
    target = RESPONSES / f'{key}.json'
    temp = RESPONSES / f'.{key}.{uuid.uuid4().hex}.tmp'
    temp.write_text(json.dumps(result, ensure_ascii=False, default=str), encoding='utf-8')
    os.chown(temp, 0, factory.pw_gid)
    os.chmod(temp, 0o640)
    os.replace(temp, target)


def validate(path):
    info = path.lstat()
    if not path.is_file() or path.is_symlink() or info.st_size > MAX_BYTES:
        raise ValueError('Заявка должна быть обычным файлом до 16 КБ')
    if info.st_uid != pwd.getpwnam('factory').pw_uid:
        raise ValueError('Заявка не от панели')
    key = path.stem
    uuid.UUID(key)
    data = json.loads(path.read_text(encoding='utf-8'))
    op = data.get('op')
    if op not in FIELDS or set(data) - FIELDS[op] - {'op', 'request_key'} or data.get('request_key') != key:
        raise ValueError('Неизвестная операция или лишние поля')
    for name, limit in (('url', 500), ('cta', 500), ('notes', 3000), ('message', 4000), ('slug', 90), ('confirm', 90),
                        ('look_id', 128), ('voice_id', 128), ('account', 32)):
        if name in data and (not isinstance(data[name], str) or len(data[name]) > limit):
            raise ValueError('Поле ' + name + ' некорректно')
    if 'slug' in data and not launcher.SLUG.fullmatch(data['slug']):
        raise ValueError('Некорректный slug')
    if 'account' in data and not launcher.ACCOUNT.fullmatch(data['account']):
        raise ValueError('Некорректный ID аккаунта')
    for name in ('look_id', 'voice_id'):
        if data.get(name) and not PRESENTER_ID.fullmatch(data[name]):
            raise ValueError('Некорректный ID ведущего или голоса')
    if 'engine' in data and data['engine'] not in launcher.ENGINES:
        raise ValueError('Неизвестный движок агентов')
    return key, op, data


def handle(path):
    key = path.stem
    try:
        key, op, data = validate(path)
    except (ValueError, OSError) as error:
        if re.fullmatch(r'[0-9a-f-]{36}', key):
            answer(key, {'ok': False, 'request_key': key, 'error': str(error), 'at': now()})
        launcher.control_dir(REJECTED)
        os.replace(path, REJECTED / f'{path.name}.{uuid.uuid4().hex[:8]}')
        return
    if (RESPONSES / f'{key}.json').exists():
        os.replace(path, PROCESSED / path.name)  # the same request was already answered
        return
    try:
        if op == 'start':
            result = launcher.start_order(data['url'], None, data.get('cta') or None, data.get('notes', ''),
                                          data.get('look_id') or None, data.get('voice_id') or None,
                                          account=data.get('account'), engine=data.get('engine') or 'gpt')
        elif op == 'resume':
            result = launcher.resume_order(data['slug'], data['message'])
        elif op == 'stop':
            result = launcher.stop_order(data['slug'])
        elif op == 'trash':
            result = launcher.trash_order(data['slug'])
        elif op == 'restore':
            result = launcher.restore_order(data['slug'])
        elif op == 'purge':
            result = launcher.purge_order(data['slug'], data.get('confirm'))
        else:
            result = launcher.refresh_avatars()
        result = {'ok': True, **result}
    except launcher.Fail as error:
        result = {'ok': False, 'error': str(error)}
    except Exception as error:  # keep raw details out of the panel
        result = {'ok': False, 'error': 'Сервер не смог выполнить заявку (' + type(error).__name__ + '). Повторите позже.'}
    result.update(request_key=key, op=op, at=now())
    answer(key, result)
    os.replace(path, PROCESSED / path.name)


def heal_watcher(path_unit='own-broll-dispatch.path', service='own-broll-dispatch.service'):
    """Switch the inbox watcher back on if systemd turned it off (start limit hit, as on 2026-10-17 after
    «Очистить всё»): requests would then wait for the timer and the panel shows «Сервис запуска недоступен»."""
    try:
        if subprocess.run(['systemctl', 'is-failed', '--quiet', path_unit], timeout=10).returncode == 0:
            subprocess.run(['systemctl', 'reset-failed', path_unit, service], timeout=10)
            subprocess.run(['systemctl', 'start', '--no-block', path_unit], timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def main():
    if os.geteuid() != 0:
        raise SystemExit('run as root')
    launcher.control_dir(PROCESSED)
    for path in sorted(INBOX.glob('*')):
        try:
            handle(path)
        except Exception:
            # Never leave a request in the inbox: the path unit would retrigger forever.
            launcher.control_dir(REJECTED)
            if path.exists():
                os.replace(path, REJECTED / f'{path.name}.{uuid.uuid4().hex[:8]}')
    launcher.pump()  # a finished or stopped order freed its slot
    heal_watcher()  # the timer runs us every minute even when the path unit is off


if __name__ == '__main__':
    main()
