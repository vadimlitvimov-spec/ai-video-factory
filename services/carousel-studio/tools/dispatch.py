"""Root dispatcher of panel requests for the carousel mode (same mailbox as own B-roll's dispatcher).

The panel runs as factory with NoNewPrivileges and may only drop a JSON request into inbox/new (written in
inbox/tmp, then renamed). The path unit carousel-dispatch.path starts this oneshot as root. Each request is
validated strictly, executed through the launcher functions and answered in responses/<request_key>.json; every
request file leaves the inbox (processed/ or rejected/), so the path unit never loops.
Owner 2026-10-11: an optional account id on start selects the order's heroine and branding.
"""
import json
import os
import pwd
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import launcher  # noqa: E402

ROOT = launcher.ROOT
INBOX = ROOT / 'inbox' / 'new'
RESPONSES = ROOT / 'responses'
PROCESSED = ROOT / 'processed'
REJECTED = ROOT / 'rejected'
MAX_BYTES = 8 * 1024
FIELDS = {'start': {'url', 'account'}, 'resume': {'slug'}, 'stop': {'slug'},
          'trash': {'slug'}, 'restore': {'slug'}, 'purge': {'slug', 'confirm'}}  # the trash: owner 2026-10-19


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def control_dir(path):
    """root:factory 0750, readable by the panel and the nightly backup (both run as factory)."""
    path.mkdir(parents=True, exist_ok=True)
    os.chown(path, 0, pwd.getpwnam('factory').pw_gid)
    os.chmod(path, 0o750)
    return path


def answer(key, result):
    control_dir(RESPONSES)
    target = RESPONSES / f'{key}.json'
    temp = RESPONSES / f'.{key}.{uuid.uuid4().hex}.tmp'
    temp.write_text(json.dumps(result, ensure_ascii=False, default=str), encoding='utf-8')
    os.chown(temp, 0, pwd.getpwnam('factory').pw_gid)
    os.chmod(temp, 0o640)
    os.replace(temp, target)


def validate(path):
    info = path.lstat()
    if not path.is_file() or path.is_symlink() or info.st_size > MAX_BYTES:
        raise ValueError('Заявка должна быть обычным файлом до 8 КБ')
    if info.st_uid != pwd.getpwnam('factory').pw_uid:
        raise ValueError('Заявка не от панели')
    key = path.stem
    uuid.UUID(key)
    data = json.loads(path.read_text(encoding='utf-8'))
    op = data.get('op')
    if op not in FIELDS or set(data) - FIELDS[op] - {'op', 'request_key'} or data.get('request_key') != key:
        raise ValueError('Неизвестная операция или лишние поля')
    if 'url' in data and (not isinstance(data['url'], str) or not launcher.URL.match(data['url'])):
        raise ValueError('Нужна ссылка на пост Instagram или на ролик YouTube')
    if 'slug' in data and (not isinstance(data['slug'], str) or not launcher.SLUG.fullmatch(data['slug'])):
        raise ValueError('Некорректный заказ')
    if 'confirm' in data and (not isinstance(data['confirm'], str) or len(data['confirm']) > 90):
        raise ValueError('Некорректное подтверждение')
    if 'account' in data and (not isinstance(data['account'], str) or not launcher.ACCOUNT.fullmatch(data['account'])):
        raise ValueError('Аккаунт: 2–32 знака, строчные латинские буквы, цифры и дефис')
    return key, op, data


def handle(path):
    key = path.stem
    try:
        key, op, data = validate(path)
    except (ValueError, OSError) as error:
        try:
            uuid.UUID(key)
            answer(key, {'ok': False, 'request_key': key, 'error': str(error), 'at': now()})
        except ValueError:
            pass
        control_dir(REJECTED)
        os.replace(path, REJECTED / f'{path.name}.{uuid.uuid4().hex[:8]}')
        return
    if (RESPONSES / f'{key}.json').exists():
        os.replace(path, PROCESSED / path.name)
        return
    try:
        if op == 'start':
            result = launcher.start_order(data['url'], account=data['account']) if 'account' in data else launcher.start_order(data['url'])
        elif op == 'resume':
            result = launcher.resume_order(data['slug'])
        elif op == 'trash':
            result = launcher.trash_order(data['slug'])
        elif op == 'restore':
            result = launcher.restore_order(data['slug'])
        elif op == 'purge':
            result = launcher.purge_order(data['slug'], data.get('confirm'))
        else:
            result = launcher.stop_order(data['slug'])
        result = {'ok': True, **result}
    except launcher.Fail as error:
        result = {'ok': False, 'error': str(error)}
    except Exception as error:  # keep raw details out of the panel
        result = {'ok': False, 'error': 'Сервер не смог выполнить заявку (' + type(error).__name__ + '). Повторите позже.'}
    result.update(request_key=key, op=op, at=now())
    answer(key, result)
    os.replace(path, PROCESSED / path.name)


def main():
    if os.geteuid() != 0:
        raise SystemExit('run as root')
    control_dir(PROCESSED)
    for path in sorted(INBOX.glob('*')):
        try:
            handle(path)
        except Exception:
            control_dir(REJECTED)
            if path.exists():
                os.replace(path, REJECTED / f'{path.name}.{uuid.uuid4().hex[:8]}')


if __name__ == '__main__':
    main()
