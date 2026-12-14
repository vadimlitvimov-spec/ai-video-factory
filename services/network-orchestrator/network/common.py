"""Common ground of the account network (owner 2026-10-11/12: up to 10 accounts on AI tools, a carousel at 12:00
and a video at 18:00 Moscow time each, donors picked, published and watched by the system itself; the pilot is one
account). Paths, settings, time, atomic files and the run lock shared by every module. Stdlib only.

Every path can be moved by an environment variable, so tests and the dry run work in a temporary folder.
"""
import contextlib
import copy
import datetime as dt
import json
import os
import re
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]


PATHS = {  # name -> (environment variable, default)
    'DATA': ('NET_DATA', '/srv/video-factory/network'),
    'SECRETS': ('NET_SECRETS', '/var/lib/video-factory/network-secrets'),
    'TELEGRAM_TOKEN': ('NET_TELEGRAM_TOKEN', '/var/lib/video-factory/telegram-bot.token'),
    'CAROUSEL_CODE': ('NET_CAROUSEL_CODE', '/opt/video-factory-carousel'),
    'CAROUSEL_BIN': ('NET_CAROUSEL_BIN', '/opt/video-factory-carousel/bin/carousel'),
    'CAROUSEL_JOBS': ('NET_CAROUSEL_JOBS', '/srv/video-factory/projects/carousel-mode/jobs'),
    'PHOTO_PACKS': ('NET_PHOTO_PACKS', '/srv/video-factory/projects/carousel-mode/photo-packs'),
    'OBR_CODE': ('NET_OBR_CODE', '/opt/video-factory-own-broll'),
    'OBR_BIN': ('NET_OBR_BIN', '/usr/local/bin/own-broll'),
    'OBR_JOBS': ('NET_OBR_JOBS', '/srv/video-factory/projects/own-broll-mode/jobs'),
    'OBR_QUEUE': ('NET_OBR_QUEUE', '/srv/video-factory/projects/own-broll-mode/queue'),
    'VOICE_BRIDGE': ('NET_VOICE_BRIDGE', '/srv/video-factory/projects/voice-bridge'),
    'YTDLP': ('NET_YTDLP', '/srv/video-factory/projects/stage5/venv/bin/yt-dlp'),
    'YT_COOKIES': ('NET_YT_COOKIES', '/var/lib/video-factory/youtube-session/cookies.txt'),
    'FACTORY_PY': ('NET_FACTORY_PY', '/opt/video-factory/venv/bin/python'),  # Playwright, faster-whisper helpers
    # owner 2026-10-23: the donor feed (picture check, admission, points) is the network's donor source
    'FEED_DB': ('NET_FEED_DB', '/srv/video-factory/projects/donor-scout/feed/feed.sqlite'),
    'FEED_TOOLS': ('NET_FEED_TOOLS', '/opt/video-factory-scout/tools'),
}


def reload():
    """(Re)read the paths from the environment: tests set NET_* and call this. Read them as common.DATA etc. at
    call time, never copy them at import (from network.common import DATA would keep the old value)."""
    g = globals()
    for name, (env, default) in PATHS.items():
        g[name] = Path(os.environ.get(env, default))
    g['ACCOUNTS_FILE'] = g['DATA'] / 'accounts.json'
    g['CONFIG_FILE'] = g['DATA'] / 'config.json'
    g['REGISTRY_DB'] = g['DATA'] / 'registry.sqlite'
    g['STATE'] = g['DATA'] / 'state'
    g['PLANS'] = g['DATA'] / 'plans'
    g['RELEASES'] = g['DATA'] / 'releases'
    g['LOGS'] = g['DATA'] / 'logs'
    g['CONTROL'] = g['DATA'] / 'control'  # root:factory 2770 — the panel (factory) writes the start/stop switch here


reload()

MSK = dt.timezone(dt.timedelta(hours=3))  # Europe/Moscow has no DST since 2014
ID = re.compile(r'[a-z0-9][a-z0-9-]{1,31}')
KINDS = ('carousel', 'video')

# Default donor channels (override in config.json with your own tracked YouTube/Instagram sources)
DEFAULT_CONFIG = {
    'donor_channels': [
        {'url': 'https://www.youtube.com/@example_donor_ru', 'lang': 'ru', 'kind': 'carousel'},
        {'url': 'https://www.youtube.com/@example_donor_en', 'lang': 'en', 'kind': 'video'},
    ],
    'donor_max_age_days': 14,
    # 'own' — the channels above, collected and screened here; 'feed' (owner 2026-10-23, set in config.json) — the
    # donor feed's screened donors (donor_feed.py), the day's quota from the active accounts
    'donor_source': 'own',
    'variants': True,  # owner 2026-10-24 «донор не на 2 аккаунта, а на один»: config.json false — no #v2 rows at all
    'variant_min_total': 11,  # owner 2026-10-23: a feed donor this strong (of 14) also goes to a second account
    'alternate': False,  # owner 2026-10-24 «один день карусель, один день видео»: config.json true — accounts.day_kinds
    # owner 2026-10-29 «пока подписчиков нет — рилсы каждый день, карусели потом»: config.json {kind: first Moscow
    # date} — the kind is not made from that date (accounts.kinds), the account's other format goes every day
    'paused': {},
    'plan_days': 1,  # owner 2026-10-23 «база на неделю»: config.json 7 — donor_feed.week lays the donors out ahead
    'daily': {'carousel': 4, 'video': 4, 'reserve': 2},  # owner 11.10: 4 + 4 donors a day, reserves on top
    'lead_minutes': {'carousel': 180, 'video': 420},
    'parallel': {'carousel': 3, 'video': 2},
    'retries': {'resume': 1, 'fallback_donors': 2, 'publish': 3},
    'late_publish_hours': 6,
    'limit_warn_percent': 85,  # owner 11.10
    'disk_warn_gb': 15,
    'cleanup_after_days': 2,  # owner 11.10: «раз в 2 дня»
    'notify_dedup_hours': 6,
}

_now = None


def set_now(value):
    """Tests and the dry run: a fixed clock (aware datetime, ISO string or None for the real one)."""
    global _now
    _now = parse(value) if isinstance(value, str) else value


def now():
    if _now is not None:
        return _now
    env = os.environ.get('NET_NOW')
    return parse(env) if env else dt.datetime.now(dt.timezone.utc)


def parse(value):
    if value is None or isinstance(value, dt.datetime):
        return value
    t = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def iso(t=None):
    return (t or now()).astimezone(dt.timezone.utc).isoformat(timespec='seconds')


def msk(t=None):
    """For the owner: «13.10 12:00»."""
    return parse(t or now()).astimezone(MSK).strftime('%d.%m %H:%M')


def msk_date(t=None):
    return parse(t or now()).astimezone(MSK).date().isoformat()


def at_msk(date, hhmm):
    """A Moscow wall time of a date as an aware UTC datetime."""
    h, m = (int(x) for x in hhmm.split(':'))
    local = dt.datetime.combine(dt.date.fromisoformat(date), dt.time(h, m), tzinfo=MSK)
    return local.astimezone(dt.timezone.utc)


SLOT_SUFFIX = re.compile(r'-(carousel|video)(?:-([2-9]))?$')


def release_id(date, account, kind, index=0):
    """A slot's release id. Owner 2026-11-20 «три ролика… в 16 18 и 20»: an account may have several videos a day —
    the day's first slot keeps the old id <date>-<account>-<kind>, the n-th (n ≥ 2) gets -<n>."""
    base = f'{date.replace("-", "")}-{account}-{kind}'
    return base if not index else f'{base}-{index + 1}'


def slot_index(rid):
    """The slot's place in its account's day (0 = the first) from a release id; 0 for an id without a number."""
    m = SLOT_SUFFIX.search(str(rid or ''))
    return int(m.group(2)) - 1 if m and m.group(2) else 0


def dry_run():
    """NET_DRY_RUN=1: publishers and the bot make no network call."""
    return os.environ.get('NET_DRY_RUN') == '1'


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f'.{path.name}.{os.getpid()}.partial')
    temp.write_text(text, encoding='utf-8')
    os.replace(temp, path)
    return path


def write_json(path, data):
    return write_text(path, json.dumps(data, ensure_ascii=False, indent=1, default=str) + '\n')


def config():
    """DEFAULT_CONFIG with config.json on top (one level deep for dict values)."""
    merged = copy.deepcopy(DEFAULT_CONFIG)
    for key, value in (read_json(CONFIG_FILE, {}) or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value
    return merged


def system_state():
    """Owner 2026-10-14: «кнопку система запущена/остановлена». Stopped: no new orders, retries, publications, donors,
    plans or comment replies; orders already running finish, the bot, limits, stats and cleanup go on. No file = running."""
    data = read_json(CONTROL / 'system.json', {}) or {}
    return {'running': data.get('running', True) is not False, 'changed_at': data.get('changed_at'),
            'by': data.get('by')}


def running():
    return system_state()['running']


def set_running(value, by):
    return write_json(CONTROL / 'system.json', {'running': bool(value), 'changed_at': iso(), 'by': str(by)[:40]})


VIDEO_ENGINES = ('gpt', 'skill-claude', 'studio-claude')   # 2026-11-14: графика студии


def video_engine():
    """Owner 2026-11-01: how the plan's videos are made — GPT, or GPT + Claude (tools/skill_broll.py). No file = GPT."""
    data = read_json(CONTROL / 'video-engine.json', {}) or {}
    return data['engine'] if data.get('engine') in VIDEO_ENGINES else 'gpt'


def set_video_engine(value, by):
    if value not in VIDEO_ENGINES:
        raise ValueError('неизвестный режим видео')
    return write_json(CONTROL / 'video-engine.json', {'engine': value, 'changed_at': iso(), 'by': str(by)[:40]})


@contextlib.contextmanager
def lock(name, wait=False):
    """One run of a periodic job at a time; yields False (and skips) if another holds it and wait is False."""
    import fcntl
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / f'{name}.lock', 'a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def say(value, code=0):
    """CLI answer: JSON on stdout, the exit code back to the caller."""
    print(json.dumps(value, ensure_ascii=False, indent=1, default=str))
    return code
