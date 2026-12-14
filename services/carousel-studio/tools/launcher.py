"""Launcher of the carousel mode (test format, owner 2026-10-05). Run with sudo:
    carousel start <instagram-url> [slug]   donor -> order -> GPT producer in the background (unit carousel-<slug>)
    carousel start <youtube-url> [slug]     the same from a video (owner 2026-10-08): its speech and frames are the donor
    carousel resume <slug>                  continue a stopped order (the same Codex thread)
    carousel stop <slug>
    carousel trash <slug> | restore <slug>  the panel's trash (owner 2026-10-19, as own B-roll's)
    carousel purge <slug> <slug>            delete a trashed order for good (the second slug confirms)
    carousel status [slug]
The panel reaches the same functions through tools/dispatch.py (root, a mailbox like own B-roll's).
Starts the server browser with the trial Instagram login when the donor is not cached yet, and stops it again
if it started it. Owner 2026-10-11: start passes --account ID and --brief-file PATH to crs;
the response includes account. Without the flags, the existing launch flow stays the same. Stdlib only.
"""
import argparse
import contextlib
import datetime
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CODE = Path('/opt/video-factory-carousel')
ROOT = Path('/srv/video-factory/projects/carousel-mode')
JOBS = ROOT / 'jobs'
TRASH = ROOT / 'trash'  # root-owned markers <slug>.json: the panel hides these orders
PURGED = ROOT / 'purged'  # what stays of an order deleted for good
KEEP = ['job.json', 'log.jsonl', 'slides.json', 'caption.md', 'notes/gift.md', 'report.md']
DONORS = Path('/srv/video-factory/projects/carousel-donors')
IG_UNIT = 'video-factory-instagram-access'
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
ACCOUNT = re.compile(r'[a-z0-9][a-z0-9-]{1,31}')
INSTAGRAM = re.compile(r'^https://(www\.)?instagram\.com/(?:[\w.]+/)?(?:p|reel)/([A-Za-z0-9_-]{5,20})/?(\?.*)?$')
YOUTUBE = re.compile(r'^https://(?:(?:www\.|m\.)?youtube\.com/(?:shorts/|live/|watch\?(?:[^#]*&)?v=)|youtu\.be/)'
                     r'([A-Za-z0-9_-]{11})(?:[/?&#].*)?$')  # the same as tools/yt_fetch.py and crs


class _Url:
    """A donor link: an Instagram post (carousel) or a YouTube video (owner 2026-10-08)."""
    @staticmethod
    def match(url):
        return INSTAGRAM.match(url or '') or YOUTUBE.match(url or '')


URL = _Url()
ACTIVE = ('new', 'producing', 'revising', 'preview-ok', 'preview-errors', 'rendering', 'rendered')


class Fail(Exception):
    pass


class Args(argparse.ArgumentParser):
    def error(self, message):
        raise Fail('Неверные аргументы: ' + message)


def parse_start(argv):
    ap = Args(prog='carousel start', add_help=False, allow_abbrev=False)
    ap.add_argument('url')
    ap.add_argument('slug', nargs='?')
    ap.add_argument('--account')
    ap.add_argument('--brief-file')
    return vars(ap.parse_intermixed_args(argv))


def new_command(slug, url, account=None, brief_file=None):
    args = ['sudo', '-u', 'factory']
    if account is not None:
        if not isinstance(account, str) or not ACCOUNT.fullmatch(account):
            raise Fail('Аккаунт: 2–32 знака, строчные латинские буквы, цифры и дефис')
        if 'NET_DATA' in os.environ:
            args.append('--preserve-env=NET_DATA')
    args += [str(CODE / 'bin' / 'crs'), 'new', slug, url]
    if account is not None:
        args += ['--account', account]
    if brief_file is not None:
        if not isinstance(brief_file, (str, Path)) or not Path(brief_file).is_absolute():
            raise Fail('Бриф: нужен абсолютный путь --brief-file')
        args += ['--brief-file', str(brief_file)]
    return args


def sh(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL, **kw)


def unit(slug):
    return f'carousel-{slug}'


def running(slug):
    return sh(['systemctl', 'is-active', unit(slug)]).stdout.strip() in ('active', 'activating')


def job_file(slug):
    if not SLUG.fullmatch(slug or ''):
        raise Fail('Некорректный заказ')
    f = JOBS / slug / 'job.json'
    if not f.is_file():
        raise Fail(f'Нет заказа {slug}')
    return f


def set_state(slug, state, **extra):
    """job.json stays factory's: written beside and handed over before the rename."""
    f = job_file(slug)
    data = json.loads(f.read_text(encoding='utf-8'))
    data.update(state=state, **extra)
    tmp = f.with_name('.job.json.partial')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    factory = pwd.getpwnam('factory')
    os.chown(tmp, factory.pw_uid, factory.pw_gid)
    os.replace(tmp, f)


def ig_browser():
    """The server browser with the trial Instagram login; True if started here."""
    if sh(['systemctl', 'is-active', IG_UNIT]).stdout.strip() == 'active':
        return False
    sh(['systemctl', 'reset-failed', IG_UNIT])
    p = sh(['systemd-run', f'--unit={IG_UNIT}', '--uid=factory', '--gid=factory', '-p', 'RuntimeMaxSec=7200',
            '-p', 'WorkingDirectory=/var/lib/video-factory', '/usr/bin/python3', str(CODE / 'tools' / 'instagram_access_browser.py')])
    if p.returncode:
        raise Fail('Браузер Instagram не запустился')
    for _ in range(45):
        try:
            urllib.request.urlopen('http://127.0.0.1:9230/json/version', timeout=2).read()
            time.sleep(4)  # let the start page settle
            return True
        except OSError:
            time.sleep(1)
    raise Fail('Браузер Instagram не поднялся за 45 с')


def launch(slug):
    sh(['systemctl', 'reset-failed', unit(slug)])
    p = sh(['systemd-run', f'--unit={unit(slug)}', '--uid=factory', '--gid=factory', '-p', 'RuntimeMaxSec=14400',
            '-p', 'WorkingDirectory=/tmp', '/usr/bin/python3', str(CODE / 'tools' / 'run.py'), slug])
    if p.returncode:
        raise Fail('Заказ не запустился: ' + p.stderr.strip()[-300:])
    return unit(slug)


def start_video(url, vid, slug=None, account=None, brief_file=None):
    """A video donor: no Instagram browser. The order is made at once; the download and the speech recognition (minutes
    for a long video) run in the order's own unit (run.py → crs fetch), not here: the panel's mailbox lives 10 minutes."""
    slug = slug or f'yt-{vid}-{datetime.datetime.now():%Y%m%d-%H%M}'  # an id may begin with «-», a slug may not
    if (JOBS / slug).exists():
        raise Fail(f'Заказ {slug} уже есть')
    p = sh(new_command(slug, url, account, brief_file), cwd='/tmp', timeout=120)
    try:
        donor = json.loads(p.stdout)
    except ValueError:
        donor = {'ok': False, 'error': (p.stdout + p.stderr).strip()[-400:]}
    if p.returncode or not donor.get('ok'):
        raise Fail('Заказ по ролику не создан: ' + str(donor.get('error', ''))[:400])
    return {'slug': slug, 'unit': launch(slug), 'donor': donor, 'account': account}


def start_order(url, slug=None, account=None, brief_file=None):
    url = (url or '').strip()
    video = YOUTUBE.match(url)
    if video:
        return start_video(url, video.group(1), slug, account, brief_file)
    m = INSTAGRAM.match(url)
    if not m:
        raise Fail('Нужна ссылка на пост Instagram (https://www.instagram.com/p/…) или на ролик YouTube')
    code = m.group(2)
    slug = slug or f'{code}-{datetime.datetime.now():%Y%m%d-%H%M}'
    if (JOBS / slug).exists():
        raise Fail(f'Заказ {slug} уже есть')
    args = new_command(slug, f'https://www.instagram.com/p/{code}/', account, brief_file)
    started = False if (DONORS / code / 'meta.json').is_file() else ig_browser()
    try:
        p = sh(args, cwd='/tmp', timeout=600)
    finally:
        if started:
            sh(['systemctl', 'stop', IG_UNIT])
    try:
        donor = json.loads(p.stdout)
    except ValueError:
        donor = {'ok': False, 'error': (p.stdout + p.stderr).strip()[-400:]}
    if p.returncode or not donor.get('ok'):
        raise Fail('Донор не скачался: ' + str(donor.get('error', ''))[:400])
    return {'slug': slug, 'unit': launch(slug), 'donor': donor, 'account': account}


def resume_order(slug):
    data = json.loads(job_file(slug).read_text(encoding='utf-8'))
    if trashed(slug):
        raise Fail('Карусель в корзине: сначала восстановите её')
    if running(slug):
        raise Fail('Заказ уже в работе')
    if data.get('state') == 'done':
        raise Fail('Заказ уже готов')
    return {'slug': slug, 'unit': launch(slug)}


def stop_order(slug):
    job_file(slug)
    if running(slug):
        sh(['systemctl', 'stop', unit(slug)])
    set_state(slug, 'stopped', note='остановлен владельцем')
    return {'slug': slug}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')


def control_dir(path):
    """root:factory 0750: the panel and the nightly backup (both run as factory) read it, the agents cannot write it."""
    path.mkdir(parents=True, exist_ok=True)
    os.chown(path, 0, pwd.getpwnam('factory').pw_gid)
    os.chmod(path, 0o750)
    return path


def put_entry(path, data):
    """A root-owned record (trash marker, purge record) the panel (group factory) reads."""
    temp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    os.chown(temp, 0, pwd.getpwnam('factory').pw_gid)
    os.chmod(temp, 0o640)
    os.replace(temp, path)


@contextlib.contextmanager
def trash_lock():
    """One trash change at a time: the dispatcher and the command line may run together."""
    import fcntl
    control_dir(TRASH)
    with open(TRASH / '.lock', 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def trashed(slug):
    return (TRASH / f'{slug}.json').exists()


def trash_order(slug):
    """Owner 2026-10-19: hidden from the panel's list; slides, texts and history stay, so it can be restored."""
    job_file(slug)
    with trash_lock():
        if running(slug):
            raise Fail('Карусель ещё делается: сначала остановите её')
        put_entry(TRASH / f'{slug}.json', {'slug': slug, 'trashed_at': now()})
    return {'trashed': slug}


def restore_order(slug):
    job_file(slug)
    with trash_lock():
        (TRASH / f'{slug}.json').unlink(missing_ok=True)
    return {'restored': slug}


def folder_bytes(d):
    total = 0
    for top, _, names in os.walk(d):  # does not follow links
        for name in names:
            p = Path(top) / name
            if p.is_file() and not p.is_symlink():
                total += p.lstat().st_size
    return total


def purge_order(slug, confirm):
    """Deletes a trashed order's folder for good; a short record (KEEP) stays in purged/<slug>. The folder is first
    renamed to .purging-<slug> (out of every listing), so an interrupted deletion is finished by repeating the request."""
    if not SLUG.fullmatch(slug or ''):
        raise Fail('Некорректный заказ')
    if confirm != slug:
        raise Fail('Подтверждение не совпадает с заказом')
    d, doomed, keep = JOBS / slug, JOBS / f'.purging-{slug}', PURGED / slug
    with trash_lock():
        if not trashed(slug) and not doomed.exists():
            raise Fail('Удалить навсегда можно только карусель из корзины')
        if running(slug):
            raise Fail('Карусель ещё делается: сначала остановите её')
        if d.is_symlink() or doomed.is_symlink():
            raise Fail('Папка заказа — ссылка: удалите вручную')
        if d.exists():
            record = {'slug': slug, 'started_at': now(), 'bytes': folder_bytes(d)}
            control_dir(PURGED)
            control_dir(keep)
            for rel in KEEP:
                src = d / rel
                # the order folder is the agents' (factory): never follow a planted link out of it
                if src.is_file() and not src.is_symlink() and src.resolve().is_relative_to(d.resolve()):
                    shutil.copy2(src, control_dir((keep / rel).parent) / src.name)
            put_entry(keep / 'purge.json', record)
            os.rename(d, doomed)
        if doomed.exists():
            shutil.rmtree(doomed)
        (TRASH / f'{slug}.json').unlink(missing_ok=True)
        record = json.loads((keep / 'purge.json').read_text(encoding='utf-8')) if (keep / 'purge.json').is_file() else {'slug': slug}
        record['purged_at'] = now()
        control_dir(keep)
        put_entry(keep / 'purge.json', record)
    return {'purged': slug, 'freed_mb': round(record.get('bytes', 0) / 1024 ** 2)}


def status(slug=None):
    if not slug:
        rows = []
        for job in sorted(JOBS.glob('*/job.json'), key=lambda f: f.stat().st_mtime, reverse=True)[:20]:
            d = json.loads(job.read_text(encoding='utf-8'))
            rows.append({k: d.get(k) for k in ('slug', 'state', 'author', 'donor_kind', 'donor_slides', 'duration', 'created')})
        return rows
    job = job_file(slug).parent
    d = json.loads((job / 'job.json').read_text(encoding='utf-8'))
    events = (job / 'log.jsonl').read_text(encoding='utf-8').splitlines()[-10:] if (job / 'log.jsonl').is_file() else []
    d['unit'] = sh(['systemctl', 'is-active', unit(slug)]).stdout.strip()
    d['events'] = [json.loads(e) for e in events]
    for name in ('critic.json', 'checks.json'):
        f = job / 'review' / name
        if f.is_file():
            d[name] = json.loads(f.read_text(encoding='utf-8'))
    return d


def say(value, code=0):
    print(json.dumps(value, ensure_ascii=False, indent=1))
    sys.exit(code)


def main():
    a = sys.argv[1:]
    try:
        if a[:1] == ['start']:
            say({'ok': True, **start_order(**parse_start(a[1:]))})
        if a[:1] == ['resume'] and len(a) == 2:
            say({'ok': True, **resume_order(a[1])})
        if a[:1] == ['stop'] and len(a) == 2:
            say({'ok': True, **stop_order(a[1])})
        if a[:1] == ['trash'] and len(a) == 2:
            say({'ok': True, **trash_order(a[1])})
        if a[:1] == ['restore'] and len(a) == 2:
            say({'ok': True, **restore_order(a[1])})
        if a[:1] == ['purge'] and len(a) == 3:
            say({'ok': True, **purge_order(a[1], a[2])})
        if a[:1] == ['status'] and len(a) in (1, 2):
            say(status(a[1] if len(a) == 2 else None))
    except Fail as e:
        say({'ok': False, 'error': str(e)}, 1)
    say({'ok': False, 'error': 'carousel start <instagram-url | youtube-url> [slug] [--account ID] [--brief-file PATH] | '
                               'resume <slug> | stop <slug> | trash <slug> | restore <slug> | purge <slug> <slug> | '
                               'status [slug]'}, 1)


if __name__ == '__main__':
    main()
