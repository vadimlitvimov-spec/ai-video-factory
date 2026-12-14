#!/usr/bin/env python3
"""Починщик заказов. Владелец 26.11.2026: «сделай какого нибудь агента типо если там в ролике ошибка/нужна помощь чтобы
он чинил и запускал ролик дальше делаться ото это прям геморой какой то».

Раз в 5 минут (order-repair.timer, root) смотрит выпуски сети, которые встали: выпуск failed, его заказ не идёт, не в
очереди, не в корзине, не остановлен владельцем, без вопроса агента, слот впереди. Каждое падение смотрится один раз.
  1. Простое чинит сам, без Claude, и жмёт «Продолжить»: заказ оборвался (перезагрузка ноутбука, убитый процесс), сеть,
     лимит или вход аккаунта (после проверки сторожа аккаунтов), место на диске снова есть, файлы заказа от root (EACCES),
     ролик собран, а копия для выкладки не доделана (27.11: «Продолжить» её доделывает, второй раз — уже агент).
  2. Сломанный аккаунт — дело сторожа аккаунтов (account_failover.py): пока он не посмотрел это падение, починщик ждёт.
  3. Решения владельца не принимает: [held, text] (пока text_hold = "owner"), [held, concepts], [held, staged], выкладка
     правил студии. Такой заказ остаётся владельцу, причина — на странице заказа и в боте.
  4. Остальное разбирает агент-починщик: Claude Code на закреплённом аккаунте заказа (Opus, high), отдельной службой
     order-repair-<slug> от factory, правила agent-repair/REPAIR.md. Он читает журнал, файлы заказа и код цеха, правит
     только файлы этого заказа (сцены и постановку студии, графику скила, свои заметки), может прогнать tsc/spec2/still/
     preview2, но не полный рендер и не платное. Решение — repair/verdict-N.json: «продолжить» или «нужен владелец».
     Проход root проверяет решение (job.json агенту не достаётся, пути «отодвинуть» — только внутри заказа) и жмёт
     «Продолжить».
Пределы: на заказ max_quick простых продолжений (одна и та же ошибка дважды — уже к агенту) и max_agent запусков
агента; запусков агента в сутки — day_agent_cap. Агент на лимите аккаунта не ждёт: попытка откладывается до сброса.
Журнал LOG, состояние STATE, настройки SETTINGS (enabled: false — выключить всё, agent: false — без агента).
DRY=1 — только говорит, что сделал бы.

  order_repair.py                    проход root (таймер)
  order_repair.py diagnose SLUG N    от factory: агент-починщик по заказу (служба order-repair-SLUG)
  order_repair.py status             что сейчас на починке
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

HOME = Path('/var/lib/video-factory/order-repair')
STATE = HOME / 'state.json'
SETTINGS = HOME / 'settings.json'
LOG = HOME / 'repair.log'
BUGS = HOME / 'factory-bugs.md'
SNAP = HOME / 'snap'
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
QUEUE = Path('/srv/video-factory/projects/own-broll-mode/queue')
TRASH = Path('/srv/video-factory/projects/own-broll-mode/trash')
STUDIO = Path('/srv/video-factory/studio-graphics')
SKILL = Path('/srv/video-factory/skill-studio/videos')
NETWORK = '/opt/video-factory-network'
RULES = TOOLS.parent / 'agent-repair' / 'REPAIR.md'
FAILOVER = Path('/var/lib/video-factory/account-failover/state.json')
DRY = os.environ.get('DRY') == '1'
DEFAULTS = {'enabled': True, 'agent': True, 'max_quick': 3, 'max_agent': 2, 'day_agent_cap': 8, 'text_hold': 'owner',
            'slot_margin_min': 15, 'agent_slot_margin_min': 40, 'failover_wait_min': 12, 'agent_timeout_min': 50,
            'min_free_gb': 6, 'model': 'claude-opus-5-5', 'effort': 'high'}
OWN_STEPS = ('order-repair', 'account-failover')      # our own log lines never make a new failure
ACCOUNT_OK = ('аккаунт отвечает', 'аккаунт не закреплён')
FIX_ROUNDS = 3                                        # studio_v2.FIX_ROUNDS
KEEP = ('voice', 'paid', 'source', 'script', 'agent', 'delivery', 'repair', 'job.json', 'log.jsonl')   # never moved aside

TEXT_HOLD = re.compile(r'\[held, text\]')
OWNER_HOLD = re.compile(r'\[held, (?:concepts|staged)\]')
DEPLOY = re.compile(r'\[failed, (?:versions|prepare|agents)\]')
DISK = re.compile(r'мест[аеоу]? на диске|No space left|ENOSPC|на сервере свободно', re.I)
PERM = re.compile(r'EACCES|Permission denied|PermissionError|\[Errno 13\]', re.I)
ACCOUNT = re.compile(r'Аккаунт запуска не соответствует|Закреплённый аккаунт Claude изменился|Квота закреплённого аккаунта|'
                     r'Квота одного аккаунта|not logged in|authentication|unauthorized|\b401\b|verification|'
                     r"hit your (?:\w+[ -])*limit|usage limit|weekly limit|session limit|limit (?:will )?reset", re.I)
TRANSIENT = re.compile(r'overloaded|at capacity|Too Many Requests|\b(?:408|429|500|502|503|504|529)\b|timed? ?out|ECONNRESET|socket|'
                       r'connection (?:reset|refused|error|aborted)|temporarily unavailable|api_error|server error|'
                       r'не дождались|Network is unreachable|Name or service not known|Temporary failure in name resolution|'
                       r'\bEOF\b',   # owner 2026-12-06: agy «Eligibility check failed: Get …: EOF» = VPN dropped
                       re.I)
KIND_TEXT = {'reboot': 'ноутбук перезагрузился, пока шёл заказ', 'killed': 'процесс заказа оборвался без своей ошибки',
             'transient': 'сбой связи или сервиса', 'account': 'аккаунт Claude отвечал с ошибкой или был на лимите',
             'perm': 'файлы заказа были записаны от root', 'disk': 'кончалось место на диске',
             'text': 'Студия остановилась по тексту', 'owner-hold': 'заказ ждёт решения владельца',
             'deploy': 'правила или шаблон студии выложены не так', 'agent': 'брак или сбой, который надо разобрать',
             'copy': 'ролик собран, но копия для выкладки не доделана (оборвалась при сбое)',
             'gift': 'агент подарка не успел или упал — концовку без слова не озвучивали',
             'voice-credits': 'кончились кредиты ElevenLabs — голос не озвучен и не оплачен'}
# owner 2026-12-06 («Да, сделай»): ElevenLabs answered 401 when the credits ran out (Марк 08.12, 12:39). Not a defect for
# the agent: the owner tops up and presses «Продолжить» (launcher → obr voice-retry orders the voice again).
VOICE_CREDITS = re.compile(r'provider_http_401')
# owner 2026-12-01 («Да, чини»): lite.gift_cta_line stops the order instead of voicing Telegram without the gift's word
GIFT = re.compile(r'^Подарок не готов')


# ---------------- small things ----------------

def iso(ts=None):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(ts if ts is not None else time.time()))


def msk(ts):
    return (datetime.fromtimestamp(ts, timezone.utc) + timedelta(hours=3)).strftime('%d.%m %H:%M')


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def load(path, default):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default
    return data if isinstance(data, type(default)) or default is None else default


def settings():
    return {**DEFAULTS, **load(SETTINGS, {})}


def say(text):
    line = f'{time.strftime("%d.%m %H:%M:%S UTC", time.gmtime())} {"DRY " if DRY else ""}{text}'
    print(line, flush=True)
    if not DRY:
        with open(LOG, 'a', encoding='utf-8') as stream:
            stream.write(line + '\n')


def factory_ids():
    import pwd
    pw = pwd.getpwnam('factory')
    return pw.pw_uid, pw.pw_gid


def write_factory(path, text):
    """A file of the order, written by root and handed to factory (the order's own user)."""
    path = Path(path)
    uid, gid = factory_ids()
    if not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        os.chown(path.parent, uid, gid)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}')
    tmp.write_text(text, encoding='utf-8')
    if os.geteuid() == 0:
        os.chown(tmp, uid, gid)
    os.replace(tmp, path)


def event(d, **fields):
    """A line of the order's log.jsonl (the panel's order page). Never the keys «stage» / the word failed: the account
    watchdog marks failures by them."""
    if DRY:
        return
    line = json.dumps({'at': iso().replace('Z', '+00:00'), 'step': 'order-repair', **fields}, ensure_ascii=False)
    with open(d / 'log.jsonl', 'a', encoding='utf-8') as stream:
        stream.write(line + '\n')


def status(d, state, text):
    """repair/status.json — the panel's «Сейчас» of a stopped order reads it (controlroom/own_broll/store.py)."""
    if not DRY:
        write_factory(d / 'repair' / 'status.json',
                      json.dumps({'at': iso(), 'state': state, 'text': text[:1000]}, ensure_ascii=False, indent=1))


def network():
    if NETWORK not in sys.path:
        sys.path.insert(0, NETWORK)
    from network import registry, common
    return registry, common


def notify(c, message, level='info', key=None):
    """An event for the bot and the panel (the network's events table)."""
    if DRY:
        return
    try:
        registry, _ = network()
        kind = 'order_failed' if level == 'error' else 'order_retry'
        registry.emit(kind, f'{label(c)}: {message}'[:900], level=level, account=c.get('account'),
                      release_id=c.get('release'), dedup=key, action='repair', slug=c.get('slug'))
    except Exception as error:  # noqa: BLE001 — a lost notice never stops a repair
        say(f'{c.get("slug")}: событие для бота не записано: {error}')


def label(c):
    try:
        registry, _ = network()
        from network import producer
        return producer._label(registry.get_release(c['release']))
    except Exception:  # noqa: BLE001
        return f'Выпуск {c.get("release")} ({msk(c["slot"])} МСК)' if c.get('slot') else f'Заказ {c.get("slug")}'


def unit_active(name):
    return subprocess.run(['systemctl', 'is-active', '--quiet', name]).returncode == 0


def order_unit(slug):
    return 'own-broll-' + re.sub(r'[^a-z0-9-]', '-', slug.lower())[:80]


def repair_unit(slug):
    return 'order-repair-' + re.sub(r'[^a-z0-9-]', '-', slug.lower())[:70]


def busy(slug):
    return unit_active(order_unit(slug)) or (QUEUE / f'{slug}.json').exists()


def boot_time():
    try:
        for line in open('/proc/stat', encoding='ascii'):
            if line.startswith('btime'):
                return int(line.split()[1])
    except OSError:
        pass
    return 0


def disk_free_gb(path='/srv'):
    return round(shutil.disk_usage(path).free / 2**30, 1)


# ---------------- reading an order ----------------

def events(d, limit=400):
    """The order's log lines, newest last, without the watchdogs' own lines."""
    try:
        with open(d / 'log.jsonl', 'rb') as stream:
            stream.seek(0, 2)
            size = stream.tell()
            stream.seek(max(0, size - 600_000))
            data = stream.read()
    except OSError:
        return []
    out = []
    for raw in data.decode('utf-8', 'replace').splitlines()[-limit:]:
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get('step') not in OWN_STEPS:
            out.append(e)
    return out


def reading(d):
    """What the order's own files say about its stop."""
    ev = events(d)
    last = ev[-1] if ev else {}
    exit_info = load(d / 'agent' / 'last-exit.json', {})
    failed = next((e for e in reversed(ev) if e.get('stage') == 'failed'), None)
    error = str(exit_info.get('error') or (failed or {}).get('error') or '')
    mark = hashlib.sha1(json.dumps([last, exit_info], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
    return {'mark': mark, 'error': error, 'last': last, 'last_at': parse_ts(last.get('at')), 'exit': exit_info,
            'tail': ev[-25:], 'events': ev, 'gap': copy_gap(d)}


def copy_gap(d):
    """27.11 (Лиза video-4): final.mp4 есть, а копии для сети нет — «Продолжить» её доделывает (obr.delivery_gap)."""
    try:
        import obr
        return bool(obr.delivery_gap(d))
    except Exception:  # noqa: BLE001 — a reading never stops the pass
        return False


def killed(r, boot=None):
    """lite.py's main thread logs every stage («stage»: «stage») and ends with «failed» / «done», then writes
    last-exit.json. Background threads (sources, gift, avatar) may still log after that, so only the main thread's
    lines count: a stage with no end and no exit written after it means the process died — 'reboot' when the machine
    started after the order's last line, else 'killed'."""
    if r['exit'].get('stopped_by') == 'owner':
        return None
    main = next((e for e in reversed(r.get('events') or [])
                 if e.get('stage') in ('stage', 'failed', 'done', 'stopped')), None)
    if not main or main.get('stage') != 'stage':
        return None
    at, finished = parse_ts(main.get('at')), parse_ts(r['exit'].get('finished'))
    if finished and at and finished >= at:
        return None
    boot = boot_time() if boot is None else boot
    return 'reboot' if r['last_at'] and r['last_at'] < boot else 'killed'


def classify(r, boot=None):
    how = killed(r, boot)
    if how:
        return how
    if r.get('gap'):
        return 'copy'
    e = r['error']
    if TEXT_HOLD.search(e):
        return 'text'
    if OWNER_HOLD.search(e):
        return 'owner-hold'
    if VOICE_CREDITS.search(e):
        return 'voice-credits'
    if DEPLOY.search(e):
        return 'deploy'
    if DISK.search(e):
        return 'disk'
    if PERM.search(e):
        return 'perm'
    if GIFT.search(e):
        return 'gift'
    if e.startswith('студия v2 ['):   # the studio's own stops are defects of the video, not the weather
        return 'agent'
    if ACCOUNT.search(e):
        return 'account'
    if TRANSIENT.search(e):
        return 'transient'
    return 'agent'


def blocked(d, slug):
    """Why the pass leaves the order alone (None — it may look)."""
    if not (d / 'job.json').is_file():
        return 'нет заказа'
    if busy(slug):
        return 'идёт или в очереди'
    if (TRASH / f'{slug}.json').exists():
        return 'в корзине'
    if load(d / 'agent' / 'last-exit.json', {}).get('stopped_by') == 'owner':
        return 'остановлен владельцем'
    if (d / 'agent' / 'question.md').is_file():
        return 'вопрос владельцу'
    return None


def failover_verdict(d):
    """What the account watchdog said about this very failure (None — it has not looked yet)."""
    try:
        import account_failover
        seen = load(FAILOVER, {}).get(d.name) or {}
        if seen.get('mark') and seen['mark'] == account_failover.failure_mark(d):
            return seen.get('verdict') or ''
    except Exception:  # noqa: BLE001
        pass
    return None


def candidates():
    """Releases of the network that stopped and wait for the owner: failed, an own-broll order, nothing published."""
    registry, common = network()
    out = []
    for r in registry.releases(states='failed', since=common.msk_date(common.now())):
        if r.get('out') or r.get('order_mode') != 'own-broll' or not r.get('order_slug') or r.get('kind') == 'carousel':
            continue
        slot = parse_ts(r.get('slot_at'))
        if slot:
            out.append({'slug': r['order_slug'], 'release': r['id'], 'account': r.get('account'), 'slot': slot,
                        'error': r.get('error') or ''})
    return out


# ---------------- quick fixes ----------------

def order_roots(slug):
    return [JOBS / slug, STUDIO / 'episodes' / slug, STUDIO / 'out' / slug, STUDIO / 'public' / slug, SKILL / slug]


def fix_owner(slug):
    """Files of the order written by root (a build or a check run as root): back to factory. -> how many."""
    uid, gid = factory_ids()
    fixed = 0
    for root in order_roots(slug):
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            for name in [*dirnames, *filenames, '.']:
                p = Path(dirpath) / name if name != '.' else Path(dirpath)
                try:
                    if p.lstat().st_uid == 0:
                        if not DRY:
                            os.lchown(p, uid, gid)
                        fixed += 1
                except OSError:
                    continue
    return fixed


def allowed_aside(slug, path):
    """A path the agent asked to move aside: only inside this order's folders, never the paid or the record."""
    try:
        q = Path(path).resolve()
    except (OSError, RuntimeError):
        return None
    job = (JOBS / slug).resolve()
    if q.is_relative_to(job):
        rel = q.relative_to(job)
        return q if rel.parts and rel.parts[0] not in KEEP else None
    for root in order_roots(slug)[1:]:
        root = root.resolve()
        if q != root and q.is_relative_to(root):
            return q
    out = (STUDIO / 'out').resolve()
    if q.parent == out and q.name.startswith(slug + '.') and not q.name.endswith('.mp4'):
        return q   # out/<slug>.review.json and the like; the rendered out/<slug>.mp4 stays
    return None


def move_aside(slug, paths, n):
    moved = []
    dest = JOBS / slug / 'repair' / f'aside-{n}'
    for raw in list(paths or [])[:60]:
        q = allowed_aside(slug, raw)
        if not q or not q.exists():
            continue
        if DRY:
            moved.append(str(q))
            continue
        if not dest.exists():
            write_factory(dest / '.keep', '')
        target = dest / str(q).strip('/').replace('/', '__')
        shutil.move(str(q), str(target))
        moved.append(str(q))
    return moved


def more_rounds(d):
    """One more round of the studio's check (studio_v2.assemble stops at once after FIX_ROUNDS returns)."""
    path = d / 'broll' / 'studio-v2.json'
    st = load(path, {})
    if st.get('phase') != 'video' or int(st.get('fixes') or 0) < FIX_ROUNDS:
        return False
    before = path.read_text(encoding='utf-8')
    st['fixes'] = FIX_ROUNDS - 1
    if not DRY:
        write_factory(path.with_name(f'studio-v2.before-repair-{int(time.time())}.json'), before)
        write_factory(path, json.dumps(st, ensure_ascii=False, indent=1))
    return True


def text_ok(d):
    """Owner's switch text_hold = "keep": the studio's text stop is answered «оставить как есть» (studio_text_ok)."""
    job = load(d / 'job.json', {})
    job['studio_text_ok'] = True
    if not DRY:
        shutil.copy2(d / 'job.json', SNAP / f'{d.name}.before-textok-{int(time.time())}.job.json')
        write_factory(d / 'job.json', json.dumps(job, ensure_ascii=False, indent=2) + '\n')


# ---------------- what the pass does with an order ----------------

def press_resume(c, d, why, fixed, kind, seen, state, quick):
    """«Продолжить» (as the panel's button does), with a record in the order, the panel and the bot."""
    import launcher
    slug = c['slug']
    message = (f'Починщик цеха: {why}.' + (f' Исправлено: {fixed}.' if fixed else '') +
               ' Продолжи заказ с того места, где он остановился: сделанное не переделывай, платные операции не повторяй.')
    if DRY:
        say(f'{slug}: [{kind}] {why} → нажал бы «Продолжить»')
        return True
    try:
        result = launcher.resume_order(slug, message)
    except Exception as error:  # noqa: BLE001
        say(f'{slug}: «Продолжить» не нажалось: {error}')
        status(d, 'owner', f'Починщик: {why}. «Продолжить» не нажалось: {str(error)[:300]}')
        state[slug] = {**seen, 'verdict': 'не продолжен'}
        return False
    how = 'в очереди' if result.get('queued') else 'запущен'
    say(f'{slug}: [{kind}] {why}' + (f'; исправлено: {fixed}' if fixed else '') + f' → «Продолжить»: {how}')
    event(d, action='resume', kind=kind, why=why[:500], fixed=fixed[:500] if fixed else None, quick=quick)
    status(d, 'resumed', f'Починщик: {why}.' + (f' Исправлено: {fixed}.' if fixed else '') + ' Заказ продолжен.')
    notify(c, f'починщик — {why}' + (f'; исправлено: {fixed}' if fixed else '') + '; заказ продолжен')
    rec = {**seen, 'verdict': f'продолжен ({kind})', 'phase': None}
    if quick:
        rec.update(quick=int(seen.get('quick') or 0) + 1, quick_error=(c.get('reading') or {}).get('error', '')[:300])
    state[slug] = rec
    return True


def leave_owner(c, d, why, question, seen, state, kind):
    slug = c['slug']
    text = f'Починщик: {why}.' + (f' Нужно ваше решение: {question}' if question else ' Нужен владелец.')
    say(f'{slug}: [{kind}] остаётся владельцу — {why}' + (f' | вопрос: {question}' if question else ''))
    if not DRY:
        event(d, action='owner', kind=kind, why=why[:500], question=(question or '')[:500])
        status(d, 'owner', text)
        notify(c, text, level='error', key=f'order_repair_owner:{slug}:{seen.get("mark")}')
    state[slug] = {**seen, 'verdict': f'владельцу ({kind})', 'phase': None}


def write_brief(c, d, r, kind, seen, conf, n):
    brief = {'slug': c['slug'], 'n': n, 'max': conf['max_agent'], 'release': c['release'], 'slot_msk': msk(c['slot']),
             'kind': kind, 'kind_text': KIND_TEXT.get(kind), 'error': r['error'][:4000], 'last_line': r['last'],
             'last_exit': r['exit'], 'tail': r['tail'], 'failover': failover_verdict(d),
             'history': seen.get('history') or [], 'free_gb': disk_free_gb()}
    write_factory(d / 'repair' / f'brief-{n}.json', json.dumps(brief, ensure_ascii=False, indent=1))


def start_agent(c, d, r, kind, seen, state, conf):
    slug = c['slug']
    n = int(seen.get('agent') or 0) + 1
    unit = repair_unit(slug)
    if DRY:
        say(f'{slug}: [{kind}] запустил бы агента-починщика, попытка {n} из {conf["max_agent"]}: {r["error"][:200]}')
        return
    write_brief(c, d, r, kind, seen, conf, n)
    SNAP.mkdir(parents=True, exist_ok=True)
    shutil.copy2(d / 'job.json', SNAP / f'{slug}.{n}.job.json')
    subprocess.run(['systemctl', 'reset-failed', unit], capture_output=True)
    cmd = ['systemd-run', '--quiet', '--collect', f'--unit={unit}', '--uid=factory', '--gid=factory',
           '-p', 'Nice=10', '-p', f'RuntimeMaxSec={(conf["agent_timeout_min"] + 10) * 60}',
           '-p', 'WorkingDirectory=/opt/video-factory-own-broll',
           '--setenv=HOME=/home/factory', '--setenv=LANG=C.UTF-8', '--setenv=PATH=/usr/local/bin:/usr/bin:/bin',
           '/usr/bin/python3', '-B', str(Path(__file__).resolve()), 'diagnose', slug, str(n)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if p.returncode:
        say(f'{slug}: агент-починщик не запустился: {(p.stderr or p.stdout).strip()[-300:]}')
        return
    runs = [t for t in state.get('_agent_runs', []) if time.time() - t < 86400] + [time.time()]
    state['_agent_runs'] = runs
    state[slug] = {**seen, 'phase': 'agent', 'n': n, 'agent': n, 'unit': unit, 'started': time.time(), 'mark': r['mark'],
                   'kind': kind, 'release': c['release'], 'slot': c['slot'], 'account': c.get('account')}
    event(d, action='agent-start', n=n, kind=kind, why=r['error'][:300])
    status(d, 'working', f'Починщик разбирается, почему заказ встал (попытка {n} из {conf["max_agent"]}).')
    say(f'{slug}: [{kind}] агент-починщик запущен, попытка {n} из {conf["max_agent"]} ({unit})')


def guard_job(d, slug, n):
    """job.json is the owner's: whatever the agent did to it goes back."""
    snap = SNAP / f'{slug}.{n}.job.json'
    if snap.is_file() and (d / 'job.json').read_bytes() != snap.read_bytes():
        write_factory(d / 'job.json', snap.read_text(encoding='utf-8'))
        say(f'{slug}: job.json менялся во время починки — возвращён как был')


def follow(slug, seen, state, conf):
    """An agent at work: stop it when the owner went on by hand; take its decision when it is done."""
    d = JOBS / slug
    c = {'slug': slug, 'release': seen.get('release'), 'slot': seen.get('slot'), 'account': seen.get('account')}
    if unit_active(seen['unit']):
        if busy(slug):
            subprocess.run(['systemctl', 'stop', seen['unit']], capture_output=True)
            say(f'{slug}: заказ продолжили, пока работал починщик — починщик остановлен')
            state[slug] = {**seen, 'phase': None, 'verdict': 'продолжен вручную'}
        elif time.time() - seen['started'] > (conf['agent_timeout_min'] + 15) * 60:
            subprocess.run(['systemctl', 'stop', seen['unit']], capture_output=True)
        return
    n = seen['n']
    run = load(d / 'repair' / f'run-{n}.json', {})
    verdict = load(d / 'repair' / f'verdict-{n}.json', {})
    if not run.get('deferred') and verdict.get('decision') not in ('resume', 'owner') and not run.get('turns') \
            and 'время вышло' not in str(run.get('error') or ''):
        run = {**run, 'deferred': f'агент не начал работу: {str(run.get("error") or run.get("failure") or "?")[:200]}'}
    if run.get('deferred'):
        until = float(run.get('retry_at') or time.time() + 1800)
        say(f'{slug}: агент-починщик отложен ({run["deferred"]}) до {msk(until)} МСК')
        state[slug] = {**seen, 'phase': None, 'agent': n - 1, 'mark': None, 'defer_until': until,
                       'defers': int(seen.get('defers') or 0) + 1}
        return
    guard_job(d, slug, n)
    if busy(slug):
        state[slug] = {**seen, 'phase': None, 'verdict': 'продолжен вручную'}
        return
    history = (seen.get('history') or []) + [{'n': n, 'at': iso(), 'decision': verdict.get('decision'),
                                              'cause': str(verdict.get('cause') or '')[:600],
                                              'fixed': verdict.get('fixed'), 'error_before': seen.get('kind')}]
    seen = {**seen, 'history': history[-6:]}
    if verdict.get('factory_bug') and not DRY:
        with open(BUGS, 'a', encoding='utf-8') as stream:
            stream.write(f'\n## {iso()} {slug} (попытка {n})\n{str(verdict["factory_bug"])[:3000]}\n')
    cause = ' '.join(str(verdict.get('cause') or '').split())[:600]
    if verdict.get('decision') not in ('resume', 'owner'):
        why = run.get('error') or 'агент не записал решение'
        leave_owner(c, d, f'починщик не справился ({why})', '', seen, state, 'agent')
        return
    if verdict['decision'] == 'owner':
        leave_owner(c, d, cause or 'починщик не нашёл, как исправить',
                    ' '.join(str(verdict.get('owner_question') or '').split())[:500], seen, state, 'agent')
        return
    fixed = [str(f) for f in (verdict.get('fixed') or []) if f][:8]
    moved = move_aside(slug, verdict.get('move_aside'), n)
    if moved:
        fixed.append(f'отодвинуто в repair/aside-{n}: {len(moved)}')
    if verdict.get('more_rounds') and not seen.get('more_rounds_used') and more_rounds(d):
        fixed.append('студии дан ещё один круг проверки')
        seen['more_rounds_used'] = True
    press_resume(c, d, cause or 'починщик исправил заказ', '; '.join(fixed)[:700], 'agent', seen, state, quick=False)


def handle(c, d, r, kind, seen, state, conf):
    slug = c['slug']
    copy_again = kind == 'copy' and seen.get('kind') == 'copy'   # «Продолжить» уже не доделал копию — к агенту
    gift_again = kind == 'gift' and seen.get('kind') == 'gift'   # подарка нет и после «Продолжить» — владельцу
    seen = {**seen, 'mark': r['mark'], 'kind': kind, 'at': time.time(), 'release': c['release'], 'slot': c['slot'],
            'account': c.get('account')}
    c['reading'] = r
    quick = int(seen.get('quick') or 0)
    if kind in ('owner-hold', 'deploy'):
        return leave_owner(c, d, KIND_TEXT[kind], r['error'][:400], seen, state, kind)
    if kind == 'voice-credits':
        return leave_owner(c, d, KIND_TEXT[kind],
                           'пополните ElevenLabs и нажмите «Продолжить» в панели — голос закажется заново.', seen, state, kind)
    if kind == 'text':
        if conf.get('text_hold') == 'keep':
            text_ok(d)
            return press_resume(c, d, 'Студия остановилась по тексту, владелец велел оставлять текст как есть',
                                'studio_text_ok', kind, seen, state, quick=True)
        return leave_owner(c, d, 'Студия остановилась по тексту', r['error'][:500], seen, state, kind)
    if kind == 'disk':
        free = disk_free_gb()
        if free < conf['min_free_gb']:
            return leave_owner(c, d, f'на диске свободно {free} ГБ', 'освободить место на диске цеха', seen, state, kind)
    if kind == 'perm':
        fixed = fix_owner(slug)
        if fixed:
            return press_resume(c, d, KIND_TEXT[kind], f'файлов возвращено factory: {fixed}', kind, seen, state, quick=True)
        kind = 'agent'
    if kind == 'gift':   # «Продолжить» запускает агента подарка заново (или выкладывает опоздавший подарок)
        if gift_again:
            return leave_owner(c, d, 'агент подарка второй раз подряд не дал подарок', r['error'][:400], seen, state,
                               kind)
        return press_resume(c, d, KIND_TEXT[kind], '', kind, seen, state, quick=True)
    if kind in ('reboot', 'killed', 'transient', 'account', 'disk', 'copy'):
        same = (seen.get('quick_error') and seen['quick_error'] == r['error'][:300] and kind in ('transient', 'account')) \
            or copy_again
        if quick < conf['max_quick'] and not same:
            return press_resume(c, d, KIND_TEXT[kind], '', kind, seen, state, quick=True)
        kind = 'agent'
    # the agent
    if not conf.get('agent'):
        return leave_owner(c, d, KIND_TEXT['agent'], 'агент-починщик выключен (settings.json → agent)', seen, state, kind)
    if int(seen.get('agent') or 0) >= conf['max_agent']:
        last = ((seen.get('history') or [{}])[-1].get('cause') or '')[:300]
        return leave_owner(c, d, f'починщик уже пробовал {seen.get("agent")} раза, заказ снова встал'
                           + (f' (прошлый раз: {last})' if last else ''), r['error'][:400], seen, state, kind)
    if int(seen.get('defers') or 0) >= 4:
        return leave_owner(c, d, 'агент-починщик четыре раза не смог начать работу (лимит или аккаунт)', r['error'][:400],
                           seen, state, kind)
    if c['slot'] - time.time() < conf['agent_slot_margin_min'] * 60:
        return leave_owner(c, d, 'до выхода ролика слишком мало времени на починку', r['error'][:400], seen, state, kind)
    if len([t for t in state.get('_agent_runs', []) if time.time() - t < 86400]) >= conf['day_agent_cap']:
        say(f'{slug}: агент-починщик сегодня уже запускался {conf["day_agent_cap"]} раз — заказ ждёт')
        return  # not marked: looked at again when the day's runs fall below the cap
    start_agent(c, d, r, kind, seen, state, conf)


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    SNAP.mkdir(parents=True, exist_ok=True)
    conf = settings()
    if conf.get('enabled') is False:
        return
    state = load(STATE, {})
    for slug, seen in list(state.items()):
        if not slug.startswith('_') and isinstance(seen, dict) and seen.get('phase') == 'agent':
            try:
                follow(slug, seen, state, conf)
            except Exception as error:  # noqa: BLE001 — one order never stops the pass
                say(f'{slug}: разбор решения починщика не вышел: {error}')
    boot = boot_time()
    for c in candidates():
        slug = c['slug']
        d = JOBS / slug
        seen = state.get(slug) or {}
        try:
            if seen.get('phase') == 'agent' or blocked(d, slug):
                continue
            if c['slot'] - time.time() < conf['slot_margin_min'] * 60:
                continue
            r = reading(d)
            if seen.get('mark') == r['mark'] or float(seen.get('defer_until') or 0) > time.time():
                continue
            kind = classify(r, boot)
            if kind not in ('reboot', 'killed', 'copy', 'gift') and r['exit'].get('exit') not in (None, 0):
                verdict = failover_verdict(d)   # the account watchdog goes first for an order the panel shows failed
                if verdict is None and time.time() - (r['last_at'] or 0) < conf['failover_wait_min'] * 60:
                    continue
                if verdict == 'нет связи с Anthropic у всего цеха':
                    state[slug] = {**seen, 'defer_until': time.time() + 600}
                    continue
                if verdict and verdict not in ACCOUNT_OK:
                    seen = {**seen, 'mark': r['mark']}
                    leave_owner(c, d, f'сторож аккаунтов: {verdict}', '', seen, state, 'account')
                    continue
            handle(c, d, r, kind, seen, state, conf)
        except Exception as error:  # noqa: BLE001
            say(f'{slug}: починка не вышла: {error}')
    if not DRY:
        tmp = STATE.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, STATE)


# ---------------- the agent (as factory) ----------------

def allowed(slug):
    import studio_graphics as S
    reads = S.reads(slug) + [f'Read(/{JOBS}/{slug}/**)', f'Read(/{SKILL}/{slug}/**)', f'Read(/{TOOLS.parent}/**)',
                             f'Read(/{NETWORK}/network/**)', 'Read(//opt/video-factory/app/controlroom/own_broll/**)']
    edits = [f'{t}(/{p})' for t in ('Edit', 'Write') for p in (
        f'{STUDIO}/episodes/{slug}/**', f'{STUDIO}/public/{slug}/**', f'{SKILL}/{slug}/**', f'{JOBS}/{slug}/repair/**')]
    # read-only shell, no network: files are read with Read/Grep (their rules keep the agent inside its order)
    bash = [f'Bash({c}:*)' for c in ('cd', 'ls', 'stat', 'du', 'df', 'file', 'sha256sum', 'date', 'uptime', 'free',
                                     'systemctl status', 'systemctl is-active', 'ffprobe /srv/video-factory/')]
    bash += S._bash(slug, ('tsc', 'spec2', 'still', 'preview2', 'sha'))
    return reads + ['Glob', 'Grep'] + edits + bash


SHELL_NOTE = ('Оболочка (Bash) — только одна простая команда за вызов, без «;», «&&», «|» и перенаправлений, пути полные. '
              'Разрешены: ls, stat, du, df, file, sha256sum, date, ffprobe /srv/video-factory/<путь> [опции] (путь — сразу '
              'после ffprobe) и скрипты студии: bash /srv/video-factory/studio-graphics/scripts/factory/<tsc|spec2|still|'
              'preview2|sha>.sh {slug} [опции]. Остальное отклоняется. Файлы и журналы читай Read, ищи Grep и Glob.')


def prompt(slug, n, brief):
    d = JOBS / slug
    hist = brief.get('history') or []
    lines = [f'Заказ {slug} встал («Нужна помощь»). Ты — починщик цеха, попытка {n} из {brief.get("max")}. '
             f'Выпуск {brief.get("release")}, выход {brief.get("slot_msk")} МСК. Свободно на диске: {brief.get("free_gb")} ГБ.',
             f'Что цех понял сам: {brief.get("kind_text")} ({brief.get("kind")}).',
             'Причина, как её записал цех:', brief.get('error') or '(пусто)',
             'Последняя строка log.jsonl: ' + json.dumps(brief.get('last_line'), ensure_ascii=False)[:1500],
             'agent/last-exit.json: ' + json.dumps(brief.get('last_exit'), ensure_ascii=False)[:1500],
             f'Сторож аккаунтов об этом падении: {brief.get("failover") or "не смотрел"}.',
             'Прошлые попытки починщика: ' + (json.dumps(hist, ensure_ascii=False)[:3000] if hist else 'не было.'),
             '',
             f'Папка заказа: {d}. Полный бриф: {d}/repair/brief-{n}.json. Разберись по своим правилам: найди настоящую причину, '
             f'исправь её в файлах этого заказа, проверь и запиши решение в {d}/repair/verdict-{n}.json. '
             'Закончи ответ строкой РЕШЕНИЕ ЗАПИСАНО.',
             '',
             SHELL_NOTE.format(slug=slug)]
    return '\n'.join(lines)


class LimitWait(Exception):
    pass


def diagnose(slug, n):
    import claude_run
    import codex_run
    conf = settings()
    conf['model'] = os.environ.get('REPAIR_MODEL') or conf['model']      # trials only (a cheaper model)
    conf['effort'] = os.environ.get('REPAIR_EFFORT') or conf['effort']
    d = JOBS / slug
    rd = d / 'repair'
    rd.mkdir(exist_ok=True)
    brief = load(rd / f'brief-{n}.json', {})
    info = {'n': n, 'started': iso()}
    try:
        run_env = claude_run.env(d)
        retry = float(run_env.get('CLAUDE_RUNTIME_RETRY_AT') or 0)
        if retry > time.time():
            info.update(deferred='limit', retry_at=retry)
        else:
            run_env.update(BASH_DEFAULT_TIMEOUT_MS='600000', BASH_MAX_TIMEOUT_MS='1500000',
                           CLAUDE_CODE_DISABLE_AUTO_MEMORY='1')
            cfg = {'tools': ['Read', 'Write', 'Edit', 'Glob', 'Grep', 'Bash'], 'allowed': allowed(slug),
                   'model': conf['model'], 'effort': conf['effort'], 'rules': str(RULES)}
            work = rd / 'work'
            work.mkdir(exist_ok=True)
            cmd = claude_run.command(cfg, work)
            log, err = rd / f'agent-{n}.jsonl', rd / f'agent-{n}.err'

            def no_wait(_seconds):   # a limit is never waited out here: the pass tries again after the reset
                raise LimitWait()

            try:
                with open(log, 'ab') as out, open(err, 'ab') as errors:
                    p = claude_run.run(cmd, sleep=no_wait, input=claude_run.stdin(prompt(slug, n, brief)), env=run_env,
                                       stdout=out, stderr=errors, timeout=conf['agent_timeout_min'] * 60, cwd=str(work))
                summary = claude_run.summarize(codex_run.read_events(str(log)))
                info.update(exit=p.returncode, failure=claude_run.failure_kind(summary, p.returncode),
                            tokens=summary.get('tokens'), turns=summary.get('turns'), account=run_env.get('CLAUDE_RUNTIME_ACCOUNT'))
            except LimitWait:
                info.update(deferred='limit', retry_at=time.time() + 1800)
            except subprocess.TimeoutExpired:
                info.update(error=f'время вышло ({conf["agent_timeout_min"]} мин)')
    except Exception as error:  # noqa: BLE001
        info.update(error=str(error)[:500])
        if 'аккаунт' in str(error).lower() or 'account' in str(error).lower():
            info.update(deferred='account', retry_at=time.time() + 1800)
    info['finished'] = iso()
    (rd / f'run-{n}.json').write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(info, ensure_ascii=False))


def show():
    state = load(STATE, {})
    for slug, seen in state.items():
        if slug.startswith('_'):
            continue
        print(slug, seen.get('phase') or '-', seen.get('kind'), seen.get('verdict'),
              f'быстрых {seen.get("quick") or 0}, агент {seen.get("agent") or 0}')
    print('агент за сутки:', len([t for t in state.get('_agent_runs', []) if time.time() - t < 86400]))


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'diagnose':
        diagnose(sys.argv[2], int(sys.argv[3]))
    elif sys.argv[1:] == ['status']:
        show()
    else:
        main()
