"""Watch the network's limits, disk and orders, without starting or changing orders.

Owner 2026-10-11: warn at 85% of the weekly ChatGPT allowance and count usage.
The five-minute monitor reads the carousel account at most every ten minutes, as
factory even when invoked by root; a second warning is sent at 95%. Stdlib only.
"""
import datetime as dt
import importlib
import json
import math
import os
import re
import subprocess
import sys

from network import common, registry

SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
WEEK_MINUTES = 10080


def rate_limits():
    """Read account metadata only, in a factory process; never make a model turn."""
    script = (
        "import json,sys; sys.path.insert(0,sys.argv[1]); "
        "import codex_run; print(json.dumps(codex_run.rate_limits()))"
    )
    cmd = [sys.executable, '-c', script, str(common.CAROUSEL_CODE / 'tools')]
    if os.geteuid() == 0:
        cmd = ['/usr/sbin/runuser', '-u', 'factory', '--', *cmd]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=25, cwd='/tmp',
            env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/factory',
                 'USER': 'factory', 'LOGNAME': 'factory', 'LANG': 'C.UTF-8'},
        )
        return json.loads(result.stdout) if result.returncode == 0 else []
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []


def systemctl():
    """Active order units, with the same states as own-broll's launcher."""
    result = subprocess.run(
        ['systemctl', 'list-units', '--type=service',
         '--state=active,activating,reloading', '--no-legend', '--plain',
         'carousel-*', 'own-broll-*'],
        capture_output=True, text=True, timeout=30, check=True,
    )
    return result.stdout


def df():
    """Bytes and used percentage on the /srv filesystem (GNU df)."""
    result = subprocess.run(
        ['df', '-B1', '--output=size,avail,pcent', '/srv'],
        capture_output=True, text=True, timeout=15, check=True,
        env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'LC_ALL': 'C'},
    )
    return result.stdout


def emit_once(kind, message, dedup, **data):
    """Persist deduplication: registry.emit itself always inserts an event."""
    with registry.tx() as conn:
        key = 'monitors:event:' + dedup
        if registry.kv_get(key, conn=conn):
            return
        registry.emit(kind, message, level='warn', dedup=dedup, conn=conn, **data)
        registry.kv_set(key, True, conn=conn)


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _weekly(buckets):
    readings = []
    for bucket in buckets if isinstance(buckets, list) else []:
        if not isinstance(bucket, dict):
            continue
        used = bucket.get('used_percent')
        if not _number(used) or not 0 <= used <= 100 or bucket.get('window_minutes') != WEEK_MINUTES:
            continue
        resets = bucket.get('resets_at')
        try:
            if _number(resets):
                resets = common.iso(dt.datetime.fromtimestamp(resets, dt.timezone.utc))
            elif resets is not None:
                resets = common.iso(common.parse(resets))
        except (ValueError, TypeError, OverflowError, OSError):
            resets = None
        readings.append({'used_percent': used, 'window_minutes': WEEK_MINUTES,
                         'resets_at': resets, 'ok': True})
    return max(readings, key=lambda item: item['used_percent']) if readings else None


def _codex(stamp, previous, config):
    meta = registry.kv_get('monitors:codex', {}) or {}
    try:
        age = (stamp - common.parse(meta.get('attempted_at'))).total_seconds()
    except (TypeError, ValueError):
        age = None
    if age is not None and age < 600:
        reading = dict(previous or {})
    else:
        # Save the attempt before starting the child, including failed polls.
        meta['attempted_at'] = common.iso(stamp)
        registry.kv_set('monitors:codex', meta)
        try:
            reading = _weekly(rate_limits())
        except Exception:  # Do not expose provider errors or account context.
            reading = None
        if reading:
            meta.update(failures=0, first_failed_at=None)
        else:
            meta['failures'] = meta.get('failures', 0) + 1
            meta['first_failed_at'] = meta.get('first_failed_at') or common.iso(stamp)
            reading = dict(previous or {})
            reading['ok'] = False
            if meta['failures'] >= 3:
                emit_once('limit_unavailable', 'Не удалось прочитать лимит ChatGPT: 3 попытки подряд',
                          'limit_unavailable:' + meta['first_failed_at'])
        registry.kv_set('monitors:codex', meta)
    reading = {'used_percent': None, 'window_minutes': WEEK_MINUTES,
               'resets_at': None, 'ok': False, **reading}
    if reading['ok'] and _number(reading['used_percent']):
        reset = reading['resets_at']
        when = common.msk(reset).replace(' ', ' в ') if reset else 'время неизвестно'
        message = f"Недельный лимит ChatGPT: {reading['used_percent']:g} %, сброс {when}"
        if reading['used_percent'] >= config['limit_warn_percent']:
            emit_once('limit_high', message, 'limit_high:' + str(reset),
                      used_percent=reading['used_percent'], resets_at=reset)
        if reading['used_percent'] >= 95:
            emit_once('limit_high', message, 'limit_high:' + str(reset) + ':95',
                      used_percent=reading['used_percent'], resets_at=reset, threshold=95)
    return reading


def _disk(stamp, config):
    try:
        fields = df().splitlines()[-1].split()
        size, free, percent = int(fields[0]), int(fields[1]), float(fields[2].rstrip('%'))
        if size <= 0 or free < 0 or not math.isfinite(percent):
            raise ValueError
        disk = {'free_gb': round(free / 1024 ** 3, 2), 'used_percent': percent}
        if free / 1024 ** 3 < config['disk_warn_gb']:
            emit_once('disk_low', f"Мало места на /srv: {disk['free_gb']:g} ГБ",
                      'disk_low:' + common.msk_date(stamp), free_gb=disk['free_gb'])
        return disk
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return {'free_gb': None, 'used_percent': None, 'ok': False}


def waiting_voice(folder):
    """The actual obr ledger records a bridge id before awaiting the Windows worker."""
    if (folder / 'voice' / 'narration.mp3').is_file():
        return False
    job = common.read_json(folder / 'job.json', {}) or {}
    if job.get('state') in ('waiting_voice', 'voice_waiting'):
        return True
    ledger = common.read_json(folder / 'paid' / 'voice.json', {}) or {}
    takes = ledger.get('takes', [])
    if not takes or not isinstance(takes, list) or not isinstance(takes[-1], dict):
        return False
    take = takes[-1]
    state = take.get('state') or take.get('bridge_state_at_submit')
    return bool(take.get('bridge_id') and not take.get('completed_at')
                and state not in ('succeeded', 'failed', 'needs_review', 'cancelled'))


def _orders(stamp):
    try:
        names = {line.split()[0].removesuffix('.service')
                 for line in systemctl().splitlines() if line.strip()}
        names.discard('own-broll-dispatch')
        counts = {'carousel_running': sum(name.startswith('carousel-') for name in names),
                  'video_running': sum(name.startswith('own-broll-') for name in names)}
    except (OSError, subprocess.SubprocessError):
        names = set()
        counts = {'carousel_running': None, 'video_running': None, 'ok': False}
    queued = 0
    for path in common.OBR_QUEUE.glob('*.json'):
        if not path.is_file() or not SLUG.fullmatch(path.stem):
            continue
        entry = common.read_json(path, {})
        if isinstance(entry, dict) and entry.get('slug') == path.stem:
            queued += 1
    stuck = []
    for mode, root, prefix in (('carousel', common.CAROUSEL_JOBS, 'carousel-'),
                               ('own-broll', common.OBR_JOBS, 'own-broll-')):
        for folder in sorted(root.glob('net-*')):
            slug = folder.name
            if not folder.is_dir() or folder.is_symlink() or not SLUG.fullmatch(slug):
                continue
            unit_slug = re.sub(r'[^a-z0-9-]', '-', slug.lower())[:80] if mode == 'own-broll' else slug
            if prefix + unit_slug not in names:
                continue
            if mode == 'own-broll' and waiting_voice(folder):
                continue
            log = folder / 'log.jsonl'
            try:
                # An order that never wrote a log is measured from its job file.
                modified = (log if log.exists() else folder / 'job.json').stat().st_mtime
            except OSError:
                continue
            minutes = (stamp.timestamp() - modified) / 60
            if minutes <= 40:
                continue
            item = {'mode': mode, 'slug': slug, 'minutes': round(minutes, 1)}
            stuck.append(item)
            emit_once('order_stuck', f"Заказ {slug} без движения {minutes:.0f} мин",
                      f'order_stuck:{mode}:{slug}', **item)
    return {**counts, 'video_queued': queued, 'stuck': stuck}


def run(now=None):
    """One snapshot; the systemd timer calls it every five minutes."""
    stamp = common.parse(now) if now is not None else common.now()
    with common.lock('monitor', wait=True):
        previous = common.read_json(common.STATE / 'limits.json', {}) or {}
        config = common.config()
        result = {'at': common.iso(stamp),
                  'codex': _codex(stamp, previous.get('codex'), config),
                  'disk': _disk(stamp, config), 'orders': _orders(stamp)}
        common.write_json(common.STATE / 'limits.json', result)
        return result


def main(argv=None):
    result = {'monitors': run()}
    try:
        providers = importlib.import_module('network.provider_credits')
    except ModuleNotFoundError as error:
        if error.name != 'network.provider_credits':
            raise
        result['provider_credits'] = {'ok': False, 'available': False}
    else:
        result['provider_credits'] = providers.run()
    return common.say(result)
