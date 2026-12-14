#!/usr/bin/env python3
"""Owner 2026-11-25 («Да, сделай»): a «скил + героиня» video that went out with the factory's spare cover (no account had
window for the Studio cover within 30 minutes, skill_broll.finish) gets its Studio cover later — as soon as an account
has the window for it — while the post is not approved and not out yet.

Every 15 minutes (cover-catchup.timer, root):
  1. releases «ready», not approved (content_plan.approved_at), the slot still ahead, made as «скил + героиня», whose
     delivery/cover.json is not the Studio's (source != studio-graphics);
  2. an account for the cover now, by the stored readings (no extra requests): the order's own account with at least
     skill_heroine.COVER_WINDOW_MIN of its 5-hour window left (or its window has reset since), or another account that
     is not busy with a video and has that much (the same rule as cover_account);
  3. as factory: skill_heroine.cover(force=True) in a new short session (cover_account picks the account again with a
     fresh reading) + cover_out → delivery/cover.jpg; then, as root, media_prep.prepare → the release's media/cover.jpg.
At most MAX_TRIES per order; one order per pass. DRY=1 only says what it would do. Off: settings.json → "enabled": false.

  cover_catchup.py              the root pass (the timer)
  cover_catchup.py ready JOB    as factory: is there an account for the cover now (JSON)
  cover_catchup.py make JOB     as factory: make the Studio cover and put it into delivery (JSON)
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

HOME = Path('/var/lib/video-factory/cover-catchup')
STATE = HOME / 'state.json'
SETTINGS = HOME / 'settings.json'
LOG = HOME / 'catchup.log'
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
MAX_TRIES = 2
SLOT_MARGIN = 3600 * 3 + 600   # the stage-ahead upload starts 3 h before the slot: the cover must be in by then
DRY = os.environ.get('DRY') == '1'


def stamp():
    return time.strftime('%d.%m %H:%M:%S UTC', time.gmtime())


# ---------------- as factory ----------------

def ready(job):
    """An account for the cover now, by the stored readings: {'account': name | None, 'why': …}."""
    import claude_accounts as A
    import claude_run
    import skill_heroine as H
    settings = claude_run.settings()
    configured = A.accounts(settings)
    names = [a['name'] for a in configured]
    root, path = A._assignment_path(settings, job)
    current = A._read_assignment(path, root, names) if path.exists() else None
    if not current:
        return {'account': None, 'why': 'у заказа нет аккаунта'}
    own = current['account']
    readings = A.limit_readings(settings, configured, check=False)
    now = time.time()

    def left(row, kind):
        window = ((row or {}).get('windows') or {}).get(kind)
        if not isinstance(window, dict) or not isinstance(window.get('used'), (int, float)):
            return 100.0
        if isinstance(window.get('resets_at'), (int, float)) and window['resets_at'] <= now:
            return 100.0
        return 100.0 - window['used']

    row = readings.get(own) or {}
    week = min([left(row, k) for k in (row.get('windows') or {}) if str(k).startswith('seven_day')] or [100.0])
    if not row.get('error') and left(row, 'five_hour') >= H.COVER_WINDOW_MIN and week >= 3:
        return {'account': own, 'why': 'у аккаунта заказа хватает окна'}
    others = [a for a in configured if a['name'] != own]
    rules = dict(A.take_rules(settings), window_left_min=H.COVER_WINDOW_MIN, week_left_min=3, agy={})   # the cover numbers for agy too (owner 03.12 agy take rule)
    with A._state(settings) as state:
        choice = {}
        name = A._choose(dict(settings, take_rules=rules), others, state, readings, choice,
                         at_work=A.videos_at_work(settings, A.running_units(), skip=str(root)), waits={})
    return {'account': name, 'why': 'свободный аккаунт' if name else 'свободного аккаунта для обложки нет', 'choice': choice}


def make(job):
    import lite
    import skill_broll as SB
    import skill_heroine as H
    run = lite.Run(Path(job).name)
    run.log('skill-heroine-cover-catchup', note='обложка «Студии» вместо обложки цеха, когда нашлось окно (владелец 25.11)')
    ok = H.cover(run, SB.extra(SB.props_on(run)), force=True)
    sha = H.cover_out(run) if ok else None
    return {'ok': bool(ok and sha), 'sha256': sha}


# ---------------- as root ----------------

def as_factory(*args, timeout=600):
    p = subprocess.run(['/usr/sbin/runuser', '-u', 'factory', '--', '/usr/bin/python3', '-B', str(Path(__file__).resolve()),
                        *args], capture_output=True, text=True, timeout=timeout, cwd=str(TOOLS.parent),
                       env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/factory', 'LANG': 'C.UTF-8'})
    lines = [line for line in p.stdout.strip().splitlines() if line.startswith('{') and '"step"' not in line]
    try:
        return json.loads(lines[-1])
    except (ValueError, IndexError):
        raise RuntimeError((p.stderr or p.stdout or '').strip()[-400:] or f'exit {p.returncode}')


def load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def say(text):
    line = f'{stamp()} {text}'
    print(line)
    if not DRY:
        with open(LOG, 'a', encoding='utf-8') as stream:
            stream.write(line + '\n')


def candidates():
    os.environ.setdefault('NET_DATA', '/srv/video-factory/network')
    sys.path.insert(0, '/opt/video-factory-network')
    from network import content_plan, registry
    now = datetime.now(timezone.utc)
    out = []
    for r in registry.releases():
        if r.get('state') != 'ready' or r.get('kind') != 'video' or r.get('order_mode') != 'own-broll':
            continue
        try:
            slot = datetime.fromisoformat(r['slot_at'])
        except (TypeError, ValueError, KeyError):
            continue
        if (slot - now).total_seconds() < SLOT_MARGIN or content_plan.approved_at(r) is not None:
            continue
        d = JOBS / str(r.get('order_slug') or '')
        if not (load(d / 'job.json', {}) or {}).get('skill_heroine'):
            continue
        cover = load(d / 'delivery' / 'cover.json', None)
        if not isinstance(cover, dict) or cover.get('source') == 'studio-graphics':
            continue
        out.append((r, d))
    return out


def refresh_media(release_id):
    from network import media_prep, registry
    r = registry.get_release(release_id)
    media = media_prep.prepare(r, None)
    return (media.get('instagram:reels') or {}).get('cover')


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    if load(SETTINGS, {}).get('enabled') is False:
        return
    state = load(STATE, {})
    for r, d in candidates():
        slug = d.name
        seen = state.get(slug) or {}
        if int(seen.get('tries') or 0) >= MAX_TRIES:
            continue
        try:
            found = as_factory('ready', str(d), timeout=180)
        except Exception as error:  # noqa: BLE001
            say(f'{slug}: проверка аккаунта не вышла: {error}')
            continue
        if not found.get('account'):
            if seen.get('waiting') != found.get('why'):
                say(f'{slug}: обложка цеха, ждём окно для обложки «Студии»: {found.get("why")}')
            state[slug] = {**seen, 'waiting': found.get('why'), 'checked_at': time.time()}
            continue
        if DRY:
            say(f'DRY {slug}: сделал бы обложку «Студии» на {found["account"]} и обновил бы выпуск {r["id"]}')
            continue
        tries = int(seen.get('tries') or 0) + 1
        state[slug] = {**seen, 'tries': tries, 'started_at': time.time()}
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
        say(f'{slug}: делаю обложку «Студии» (попытка {tries}), аккаунт {found["account"]}')
        try:
            made = as_factory('make', str(d), timeout=3600)
        except Exception as error:  # noqa: BLE001
            say(f'{slug}: обложка не вышла: {error}')
            break
        if not made.get('ok'):
            say(f'{slug}: обложка не вышла, остаётся обложка цеха')
            break
        try:
            cover = refresh_media(r['id'])
            say(f'{slug}: обложка «Студии» на месте, выпуск {r["id"]} обновлён ({cover})')
            state[slug] = {**state[slug], 'done_at': time.time(), 'sha256': made.get('sha256')}
        except Exception as error:  # noqa: BLE001
            say(f'{slug}: обложка в выдаче, но выпуск не обновился: {error}')
        break   # one cover per pass
    if not DRY:
        tmp = STATE.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, STATE)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] in ('ready', 'make'):
        print(json.dumps((ready if sys.argv[1] == 'ready' else make)(sys.argv[2]), ensure_ascii=False))
    else:
        main()
