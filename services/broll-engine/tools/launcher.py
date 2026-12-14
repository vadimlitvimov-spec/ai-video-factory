"""own-broll: start and follow own B-roll orders on video-factory-os.

The producer is GPT through the mode's own Codex and ChatGPT sign-in only (owner 2026-10-04: no Claude).
Orders made from 2026-10-07 begin with the scriptwriter in the same unit (tools/run_gpt.py), then the producer.
Run as root (sudo). Each agent turn is a transient systemd unit running as factory, so it survives SSH
disconnects. The sign-in stays in a factory-only folder and is never read here or printed (only its
existence is checked). At most PARALLEL orders run at once; the others wait in queue/
(root-owned, the panel reads it) and start by `pump`: after every request and every minute
(own-broll-dispatch.timer). The owner's answers and «Продолжить» go before new orders.
Orders can go to the trash (hidden, files kept) and, from there, be deleted for good; a small record
(job, payments, delivery receipt, report) stays in purged/. Trash, queue and the HeyGen look catalog
are root-owned: agents cannot plant entries, the panel reads them.
Owner 2026-10-11: each network account has its own HeyGen look; the ElevenLabs voice is shared.
--account reads the card from NET_DATA/accounts.json and fills presenter flags that were not given explicitly.
    own-broll start --url URL [--slug S] [--account ID] [--cta TEXT] [--look-id ID] [--voice-id ID] [--notes-stdin]
    own-broll resume SLUG --message-stdin
    own-broll status SLUG | list | log SLUG [--lines N] | stop SLUG | pump
    own-broll trash SLUG | restore SLUG | purge SLUG --confirm SLUG | avatars
"""
import argparse
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

CODE = Path('/opt/video-factory-own-broll')
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
QUEUE = Path('/srv/video-factory/projects/own-broll-mode/queue')
TRASH = Path('/srv/video-factory/projects/own-broll-mode/trash')
PURGED = Path('/srv/video-factory/projects/own-broll-mode/purged')
WORK = Path('/srv/video-factory/projects/own-broll-mode/lite-work')  # tools/lite.py: the light mode's working copy
AVATARS = Path('/srv/video-factory/projects/own-broll-mode/catalog/avatars.json')
# What stays of an order deleted for good: what was ordered, what was paid, what was delivered.
KEEP = ['job.json', 'log.jsonl', 'paid/voice.json', 'paid/avatar.json', 'delivery/review.json', 'delivery/report.md',
        'agent/last-exit.json']
ENGINE = CODE / 'engine.json'
OBR = str(CODE / 'bin' / 'obr')
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
ACCOUNT = re.compile(r'[a-z0-9][a-z0-9-]{1,31}')
# owner 2026-10-19: the panel's engine choice (tools/claude_run.py); owner 2026-10-30: Claude only as the director
ENGINES = ('gpt', 'director-claude', 'skill-claude', 'studio-claude')   # 2026-11-14: studio-claude — графика студии   # owner 2026-11-01: skill-claude — режим GPT + Claude
PARALLEL = 4  # owner 2026-11-30 «подними до 4 роликов пусть ника тоже делается»;  # owner 2026-11-27 «Да, три разом»: the laptop crashed with WSL memory full at 4 orders at once;  # owner 2026-11-25 «Да, до 7»: seven accounts acc-1..7;  # owner 2026-11-20 «можешь запускать 6 роликов»: six accounts acc-1..6;  # owner 2026-11-18: five avatars on five accounts (acc-2..6); 2026-11-17: four avatars on four Claude accounts at once (was 2, 2026-10-02)
# owner 2026-10-02: at most two orders' agents at once (one subscription account, 8 vCPU)
INFRA = {'own-broll-dispatch'}  # the mode's own units, not orders


class Fail(Exception):
    pass


def as_factory(args, stdin=None, timeout=900):
    p = subprocess.run(['/usr/sbin/runuser', '-u', 'factory', '--', *args], input=stdin, capture_output=True, text=True,
                       timeout=timeout, env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/factory',
                                             'LANG': 'C.UTF-8'})
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise Fail('obr: ' + (p.stdout + p.stderr)[-1500:])


def unit(slug):
    return 'own-broll-' + re.sub(r'[^a-z0-9-]', '-', slug.lower())[:80]


def active(slug):
    return subprocess.run(['systemctl', 'is-active', '--quiet', unit(slug)]).returncode == 0


def control_dir(path):
    """A root-owned control folder that the nightly backup (it runs as factory) can read: root:factory 0750.
    processed/, rejected/ and purged/ were 0700 root:root, and every backup from 2026-10-02 failed on them."""
    path.mkdir(parents=True, exist_ok=True)
    if hasattr(os, 'chown'):
        os.chown(path, 0, pwd.getpwnam('factory').pw_gid)
        os.chmod(path, 0o750)
    return path


def write_factory(path, text):
    path.write_text(text, encoding='utf-8')
    user = pwd.getpwnam('factory')
    os.chown(path, user.pw_uid, user.pw_gid)


def engine():
    return json.loads(ENGINE.read_text(encoding='utf-8'))


def require_token():
    """The mode's ChatGPT sign-in for Codex exists (existence only; it is never read here)."""
    settings = engine()
    if any(settings[role].get('engine') != 'gpt' for role in ('scriptwriter', 'producer', 'critic') if role in settings):
        raise Fail('engine.json: режим работает только на GPT через Codex')
    if not (Path(settings['codex']['home']) / 'auth.json').is_file():
        raise Fail('ChatGPT для режима на сервере не авторизован: нужен вход codex login --device-auth '
                   '(CODEX_HOME ' + settings['codex']['home'] + ')')


def agent_started(d):
    """True once the producer really ran: Codex saved its thread or a run log exists."""
    if (d / 'agent' / 'codex-thread.json').is_file():
        return True
    return any(p.stat().st_size > 0 for p in (d / 'agent').glob('run-*.jsonl'))


def order_prompt(slug):
    job = json.loads((JOBS / slug / 'job.json').read_text())
    return (f'Новый заказ режима «Собственный B-roll».\nslug: {slug}\nКаталог заказа: {JOBS / slug}\n'
            f'Ссылка на исходный ролик: {job["url"]}\nCTA: {job["own_cta"]}\n'
            f'Пожелания владельца: {job["notes"] or "нет"}\n'
            + ('Ведущая — девушка: подписи и надписи от её лица — в женском роде.\n'
               if ((job.get('profile') or {}).get('avatar') or {}).get('gender') == 'f' else '') +
            'Выполни заказ по своим инструкциям (AGENTS.md) до готового проверенного MP4 (obr deliver) и закончи коротким '
            'отчётом. Вопросов владельцу нет: всё решай сам по правилу 7, ход заканчивается выдачей.')


def mark_failed(slug, error):
    """The agent never ran: the panel offers «Продолжить» instead of «Запускается» forever."""
    write_factory(JOBS / slug / 'agent' / 'last-exit.json', json.dumps(
        {'finished': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'exit': 1,
         'error': 'Агент не запущен: ' + str(error)[:500]}, ensure_ascii=False) + '\n')


def running_units():
    """Order units holding a slot. A unit that is already stopping (deactivating) frees its slot."""
    p = subprocess.run(['systemctl', 'list-units', '--type=service', '--state=active,activating,reloading',
                        '--no-legend', '--plain', 'own-broll-*'], capture_output=True, text=True, timeout=30)
    names = {line.split()[0].removesuffix('.service') for line in p.stdout.splitlines() if line.strip()}
    return names - INFRA


@contextmanager
def queue_lock():
    """One count-and-start at a time: dispatcher, timer and the command line may run together."""
    QUEUE.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:  # Windows tests: a single process
        yield
        return
    with open(QUEUE / '.lock', 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def put_queue(path, data):
    """Root-owned entry (queue, trash, catalog): the agents (factory) cannot plant one, the panel (group factory) reads it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    if hasattr(os, 'chown'):
        os.chown(temp, 0, pwd.getpwnam('factory').pw_gid)
        os.chmod(temp, 0o640)
    os.replace(temp, path)


def waiting():
    """Queued entries in start order: the owner's answers and «Продолжить» first, then new orders, oldest first."""
    rows = []
    for path in QUEUE.glob('*.json'):
        try:
            entry = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if SLUG.fullmatch(path.stem) and entry.get('slug') == path.stem:
            rows.append(entry)
    return sorted(rows, key=lambda e: (e.get('kind') != 'resume', e.get('queued_at', '')))


def clear_owner_stop(slug):
    """Owner 2026-12-01 «Да, почини»: a start or «Продолжить» ends the owner's stop. Its mark (agent/last-exit.json with
    stopped_by: owner) used to stay while the order ran again: at 02:43 МСК the laptop fell during two such orders, and
    the order repairer (blocked, killed) took them for orders the owner had stopped and left them lying. The mark is kept
    beside the order's files as agent/last-exit.owner-stop-<time>.json. -> that path, or None when there is no mark."""
    path = JOBS / slug / 'agent' / 'last-exit.json'
    try:
        info = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or info.get('stopped_by') != 'owner':
        return None
    stamp = (re.sub(r'[^0-9TZ]', '', str(info.get('finished') or ''))[:16]
             or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    aside = path.with_name(f'last-exit.owner-stop-{stamp}.json')
    if aside.exists():
        aside = path.with_name(f'last-exit.owner-stop-{stamp}-{os.getpid()}-{time.time_ns()}.json')
    os.replace(path, aside)
    return aside


def start_unit(slug, kind, text):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    prompt = JOBS / slug / 'agent' / f'prompt-{stamp}.txt'
    write_factory(prompt, text)
    clear_owner_stop(slug)
    profile = json.loads((JOBS / slug / 'job.json').read_text(encoding='utf-8')).get('engine_profile')
    # A weekly quota wait must not be killed by the old 24-hour wall-clock limit.
    # Individual model calls still have their execution timeouts in claude_run.
    runtime = 'infinity' if profile in {'claude-light', 'claude-strong', 'director-claude', 'skill-claude', 'studio-claude'} else '86400'
    # owner 2026-11-17: every order in vf-orders.slice — all orders together at most 12 of the laptop's 14 cores
    subprocess.run(['systemd-run', '--unit', unit(slug), '--slice', 'vf-orders.slice', '--uid', 'factory', '--gid', 'factory',
                    '--collect', '--quiet',
                    '-p', 'WorkingDirectory=' + str(CODE), '-p', 'RuntimeMaxSec=' + runtime, '-p', 'Nice=5',
                    '--setenv=HOME=/home/factory', '--setenv=USER=factory', '--setenv=LOGNAME=factory',
                    '--setenv=LANG=C.UTF-8', '--setenv=PATH=' + str(CODE / 'bin') + ':/usr/local/bin:/usr/bin:/bin',
                    str(CODE / 'bin' / 'run-producer'), slug, kind, str(prompt)], check=True)
    return stamp


CLAUDE_PROFILES = {'claude-light', 'claude-strong', 'director-claude', 'skill-claude', 'studio-claude'}
ACCOUNT_RECHECK = 3600  # a waiting video looks at the accounts again at the nearest limit reset, at least hourly


def account_hold(entry, busy):
    """Owner 2026-11-12: a video that needs Claude starts only when an account takes it — at least 5 % of the week
    and 80 % of the 5-hour window left, and no other video at work on a Pro account (tools/claude_accounts.py →
    reserve, numbers in engine.json → claude.take_rules). Otherwise the entry stays in the queue with the reason;
    it is looked at again when a limit resets or another order starts or ends. True = keep waiting."""
    slug = entry['slug']
    try:
        profile = json.loads((JOBS / slug / 'job.json').read_text(encoding='utf-8')).get('engine_profile')
        settings = engine()
    except (OSError, ValueError, AttributeError):
        return False
    if profile in (None, 'gpt'):
        profile = settings.get('default_profile')
    claude = settings.get('claude') if isinstance(settings.get('claude'), dict) else {}
    rules = claude.get('take_rules') if isinstance(claude.get('take_rules'), dict) else {}
    if profile not in CLAUDE_PROFILES or claude.get('enabled') is False or rules.get('enabled') is False:
        return False
    running, now = sorted(busy), time.time()
    wait = entry.get('account_wait') if isinstance(entry.get('account_wait'), dict) else {}
    until = wait.get('until')
    if wait.get('running') == running and isinstance(until, (int, float)) and now < until:
        return True
    try:
        answer = as_factory(['/usr/bin/python3', '-B', str(CODE / 'tools' / 'claude_accounts.py'), 'reserve',
                             str(JOBS / slug), '--running', ','.join(running)], timeout=170)
    except (Fail, OSError, subprocess.SubprocessError) as error:
        # The check itself failed: start as before, the account is chosen at the order's first Claude call.
        print('account_hold:', slug, str(error)[-300:], file=sys.stderr)
        return False
    if not isinstance(answer, dict) or answer.get('wait') is not True:
        return False
    labels = {a.get('name'): a.get('label') or a.get('name')
              for a in (claude.get('pool_accounts') or claude.get('accounts') or []) if isinstance(a, dict)}
    choice = answer.get('choice') if isinstance(answer.get('choice'), dict) else {}
    reason = 'Ждёт свободный аккаунт Claude: ' + '; '.join(
        f'{labels.get(name, name)} — {why}' for name, why in choice.items())
    retry = answer.get('retry_at')
    until = min(retry, now + ACCOUNT_RECHECK) if isinstance(retry, (int, float)) and retry > now else now + ACCOUNT_RECHECK
    put_queue(QUEUE / f'{slug}.json', dict(entry, account_wait={
        'reason': reason[:600], 'until': until, 'running': running, 'checked_at': now, 'choice': choice}))
    return True


def pump_locked():
    """Start queued entries while slots are free. Each entry leaves the queue before its start: a crash
    between the two can lose a start (the order shows «Продолжить»), never run an order twice."""
    started, failed = {}, {}
    try:
        require_token()
    except Fail:
        return started, failed  # entries wait; the start request already reported the missing sign-in
    busy = running_units()
    for entry in waiting():
        if len(busy) >= PARALLEL:
            break
        slug = entry['slug']
        if unit(slug) in busy or not (JOBS / slug / 'job.json').is_file():
            continue
        if account_hold(entry, busy):
            continue  # owner 2026-11-12: no Claude account takes this video now; it waits here
        (QUEUE / f'{slug}.json').unlink()
        try:
            started[slug] = start_unit(slug, entry['kind'], entry['text'])
        except (subprocess.CalledProcessError, OSError) as error:
            mark_failed(slug, error)
            failed[slug] = error
            continue
        busy.add(unit(slug))
    return started, failed


def pump():
    with queue_lock():
        started, failed = pump_locked()
    return {'started': sorted(started), 'failed': sorted(failed), 'queued': [e['slug'] for e in waiting()]}


def launch(slug, kind, text):
    """Queue the agent turn and start it at once if a slot is free (the queue goes first)."""
    if active(slug):
        raise Fail('Заказ уже выполняется: ' + slug)
    if (QUEUE / f'{slug}.json').exists():
        raise Fail('Заказ уже в очереди: ' + slug)
    if (TRASH / f'{slug}.json').exists():
        raise Fail('Заказ в корзине: сначала восстановите его')
    require_token()
    with queue_lock():
        put_queue(QUEUE / f'{slug}.json', {'slug': slug, 'kind': kind, 'text': text,
                                           'queued_at': datetime.now(timezone.utc).isoformat(timespec='microseconds')})
        started, failed = pump_locked()
        rows = waiting()
        order = [e['slug'] for e in rows]
    if slug in failed:
        raise failed[slug]
    if slug in started:
        return {'slug': slug, 'unit': unit(slug), 'started': started[slug]}
    result = {'slug': slug, 'queued': True, 'position': order.index(slug) + 1}
    hold = next((e.get('account_wait') for e in rows if e['slug'] == slug), None)
    if isinstance(hold, dict) and hold.get('reason'):
        result['note'] = hold['reason']  # owner 2026-11-12: why the video waits for a Claude account
    return result


def last_run(d):
    runs = sorted((d / 'agent').glob('run-*.jsonl'))
    if not runs:
        return None, []
    final, texts = None, []
    for line in runs[-1].read_text(errors='replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind, item = event.get('type'), event.get('item') if isinstance(event.get('item'), dict) else {}
        if kind == 'result':  # logs of orders made before 2026-10-04 (history only)
            final = {k: event.get(k) for k in ('subtype', 'is_error', 'result', 'num_turns', 'duration_ms', 'total_cost_usd')}
        elif kind == 'assistant':
            for block in event.get('message', {}).get('content', []):
                if block.get('type') == 'text' and block.get('text', '').strip():
                    texts.append(block['text'].strip())
        elif kind == 'item.completed' and item.get('type') == 'agent_message' and str(item.get('text', '')).strip():
            texts.append(str(item['text']).strip())  # Codex
        elif kind == 'turn.completed':
            final = {'subtype': 'success', 'is_error': False, 'result': texts[-1] if texts else '', 'usage': event.get('usage')}
        elif kind in ('turn.failed', 'error'):
            message = (event.get('error') or {}).get('message') if kind == 'turn.failed' else event.get('message')
            final = {'subtype': 'error', 'is_error': True, 'result': str(message or '')[:2000]}
    return final, texts


def account_card(account):
    """Read only the public card; the standalone mode does not import the network package."""
    if not isinstance(account, str) or not ACCOUNT.fullmatch(account):
        raise Fail('Некорректный ID аккаунта: нужны 2–32 знака, латиница в нижнем регистре, цифры и дефис')
    path = Path(os.environ.get('NET_DATA', '/srv/video-factory/network')) / 'accounts.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise Fail('Не удалось прочитать карточки аккаунтов: ' + str(path)) from None
    cards = data.get('accounts') if isinstance(data, dict) else None
    if not isinstance(cards, list) or any(not isinstance(card, dict) for card in cards):
        raise Fail('Некорректный accounts.json: нужен список accounts')
    card = next((card for card in cards if card.get('id') == account), None)
    if card is None:
        raise Fail('Аккаунт не найден: ' + account)
    if card.get('status') == 'paused':
        raise Fail('Аккаунт на паузе: ' + account)
    if card.get('status') not in ('pilot', 'live'):
        raise Fail('Некорректный статус аккаунта: ' + account)
    return card


def start_order(url, slug=None, cta=None, notes='', look_id=None, voice_id=None, account=None, engine=None):
    notes = (notes or '')[:3000]
    engine = engine or 'gpt'
    if engine not in ENGINES:
        raise Fail('Claude в цехе подключён только на режиссёра: заказ на Claude целиком не запускается. Движок: ' + str(engine))
    if engine != 'gpt':  # owner 2026-10-19: Claude orders run on the owner's sign-in (bin/claude-login)
        import claude_run
        if claude_run.settings().get('enabled') is False:
            raise Fail('Claude отключён: аккаунты удалены из проекта')
        if not claude_run.signed_in():
            raise Fail('Claude для режима не авторизован: нужен вход владельца — '
                       'ssh -t deploy@<сервер> /opt/video-factory-own-broll/bin/claude-login')
    if account is not None:
        card = account_card(account)
        if look_id is None:
            look_id = card.get('heygen_look_id')
        if voice_id is None:
            voice_id = card.get('voice_id')
    for value in (look_id, voice_id):
        if value is not None and (not isinstance(value, str) or (value and not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value))):
            raise Fail('Некорректный ID ведущего или голоса')
    require_token()  # before init: a refused launch must not leave an order folder behind
    probe = as_factory([OBR, 'selftest'])
    if probe.get('free_gb', 0) < 2:
        raise Fail(f'На сервере свободно {probe.get("free_gb")} ГБ (< 2 ГБ): заказ не запущен, нужно освободить место')
    if slug is None:
        import urllib.parse
        query = urllib.parse.urlparse(url)
        vid = (urllib.parse.parse_qs(query.query).get('v') or [query.path.rstrip('/').split('/')[-1]])[0]
        slug = re.sub(r'[^A-Za-z0-9_-]', '', vid)[:20] + '-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    if not SLUG.fullmatch(slug):
        raise Fail('Некорректный slug')
    notes_file = Path('/tmp') / f'own-broll-notes-{os.getpid()}.txt'
    write_factory(notes_file, notes)
    try:
        args = [OBR, 'init', slug, '--url', url, '--notes-file', str(notes_file)] + (['--cta', cta] if cta else [])
        args += (['--look-id', look_id] if look_id else []) + (['--voice-id', voice_id] if voice_id else [])
        if account is not None:
            args += ['--account', account]
        args += ['--engine', engine]
        init = as_factory(args)
    finally:
        notes_file.unlink(missing_ok=True)
    if not init.get('ok'):
        raise Fail(init.get('error', 'init failed'))
    try:
        result = launch(slug, 'new', order_prompt(slug))
    except (Fail, subprocess.CalledProcessError, OSError) as error:
        # The folder exists but the agent never ran: resume_order then starts the order from the beginning.
        mark_failed(slug, error)
        raise
    result.update(free_gb=probe.get('free_gb'), job_dir=str(JOBS / slug))
    return result


def cmd_start(a):
    return start_order(a.url, a.slug or None, a.cta, sys.stdin.read() if a.notes_stdin else '', a.look_id, a.voice_id,
                       account=a.account, engine=a.engine)


def retry_refused_voice(slug):
    """owner 2026-12-06 («Да, сделай»): «Продолжить» after ElevenLabs refused the voice (HTTP 401 — the credits ran out,
    nothing voiced or charged) orders the same text again (obr voice-retry). A failure here only keeps the old refusal:
    the order then stops with the same message."""
    try:
        return as_factory([OBR, 'voice-retry', slug], timeout=60)
    except Exception:  # noqa: BLE001
        return None


def resume_order(slug, message):
    d = JOBS / slug
    if not SLUG.fullmatch(slug or '') or not (d / 'job.json').is_file():
        raise Fail('Заказ не найден')
    message = (message or '')[:4000].strip()
    if not message:
        raise Fail('Нужно сообщение владельца')
    retry_refused_voice(slug)
    question = d / 'agent' / 'question.md'
    answered = None
    if question.is_file():
        answered = d / 'agent' / f'question-answered-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.md'
        question.rename(answered)
    try:
        if not agent_started(d):
            # A failed first launch left no session to resume: start the order in its own session.
            return launch(slug, 'new', order_prompt(slug) + f'\n\nСообщение владельца: {message}')
        text = (f'Сообщение владельца по заказу {slug}:\n{message}\n\nПродолжи с сохранённого состояния: сначала obr status {slug}. '
                'Его notes и поля for_current_text / for_current_mp4 у проверок показывают, что изменилось за паузу.')
        return launch(slug, 'resume', text)
    except Exception:
        if answered and not question.exists():
            answered.rename(question)  # the agent did not get the answer: keep the question open in the panel
        raise


def cmd_resume(a):
    return resume_order(a.slug, sys.stdin.read() if a.message_stdin else '')


def cmd_status(a):
    d = JOBS / a.slug
    if not SLUG.fullmatch(a.slug) or not (d / 'job.json').is_file():
        raise Fail('Заказ не найден')
    final, texts = last_run(d)
    question = d / 'agent' / 'question.md'
    report = d / 'delivery' / 'report.md'
    rows = waiting()
    order = [e['slug'] for e in rows]
    hold = next((e.get('account_wait') for e in rows if e['slug'] == a.slug), None)
    return {'slug': a.slug, 'running': active(a.slug), 'state': as_factory([OBR, 'status', a.slug]),
            'queue_position': order.index(a.slug) + 1 if a.slug in order else None,
            'queue_note': hold.get('reason') if isinstance(hold, dict) else None,
            'last_result': final, 'last_message': texts[-1] if texts else None,
            'question': question.read_text(encoding='utf-8') if question.is_file() else None,
            'report': report.read_text(encoding='utf-8') if report.is_file() else None}


def cmd_list(a):
    rows = []
    queued = {e['slug'] for e in waiting()}
    for d in sorted(JOBS.glob('*/job.json')):
        slug = d.parent.name
        if not SLUG.fullmatch(slug):  # .purging-<slug> while an order is being deleted
            continue
        try:   # 23.11: проба без url (trial-*) роняла весь список, и «Отключить» аккаунт в панели не работало
            job = json.loads(d.read_text())
        except (OSError, ValueError):
            job = {}
        if not isinstance(job, dict):
            job = {}
        rows.append({'slug': slug, 'url': job.get('url'), 'created_at': job.get('created_at'), 'running': active(slug),
                     'queued': slug in queued, 'trashed': (TRASH / f'{slug}.json').exists(),
                     'delivered': (d.parent / 'delivery' / 'final.mp4').is_file(),
                     'question': (d.parent / 'agent' / 'question.md').is_file()})
    return {'jobs': rows, 'parallel': PARALLEL}


def cmd_log(a):
    d = JOBS / a.slug
    if not SLUG.fullmatch(a.slug) or not (d / 'job.json').is_file():
        raise Fail('Заказ не найден')
    final, texts = last_run(d)
    return {'running': active(a.slug), 'messages': texts[-a.lines:], 'result': final}


def stopped_by_owner(slug):
    write_factory(JOBS / slug / 'agent' / 'last-exit.json', json.dumps(
        {'finished': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'exit': None,
         'stopped_by': 'owner'}, ensure_ascii=False) + '\n')


def stop_order(slug):
    if not SLUG.fullmatch(slug or '') or not (JOBS / slug / 'job.json').is_file():
        raise Fail('Заказ не найден')
    with queue_lock():
        entry = QUEUE / f'{slug}.json'
        if entry.exists():
            entry.unlink()
            stopped_by_owner(slug)
            return {'stopped': unit(slug), 'dequeued': True, 'note': 'Заказ убран из очереди; продолжение — own-broll resume.'}
        was_running = active(slug)
        subprocess.run(['systemctl', 'stop', unit(slug)])
        if was_running:
            # run-producer is killed before it records its exit; without this a stop during the first run
            # left the order as «Запускается» with no «Продолжить» in the panel.
            stopped_by_owner(slug)
        pump_locked()  # the freed slot goes to the next order in the queue
    return {'stopped': unit(slug), 'note': 'Оплаченные результаты и checkpoint сохранены; продолжение — own-broll resume.'}


def cmd_stop(a):
    return stop_order(a.slug)


def cmd_pump(a):
    return pump()


def order_dir(slug):
    if not SLUG.fullmatch(slug or '') or not (JOBS / slug / 'job.json').is_file():
        raise Fail('Заказ не найден')
    return JOBS / slug


def busy_order(slug):
    return active(slug) or (QUEUE / f'{slug}.json').exists()


def trash_order(slug):
    """Hidden from the order list; files, payments and history stay. Running or queued orders are stopped first."""
    order_dir(slug)
    with queue_lock():
        if busy_order(slug):
            raise Fail('Заказ идёт или ждёт в очереди: сначала остановите его')
        put_queue(TRASH / f'{slug}.json', {'slug': slug, 'trashed_at': datetime.now(timezone.utc).isoformat(timespec='seconds')})
    return {'trashed': slug}


def restore_order(slug):
    order_dir(slug)
    (TRASH / f'{slug}.json').unlink(missing_ok=True)
    return {'restored': slug}


def purge_order(slug, confirm):
    """Deletes a trashed order's folder for good; its record stays in purged/<slug>. The folder is first renamed
    to .purging-<slug> (out of every listing), so an interrupted deletion is finished by repeating the request."""
    if not SLUG.fullmatch(slug or ''):
        raise Fail('Заказ не найден')
    if confirm != slug:
        raise Fail('Подтверждение не совпадает с заказом')
    d, doomed, keep = JOBS / slug, JOBS / f'.purging-{slug}', PURGED / slug
    with queue_lock():
        if not (TRASH / f'{slug}.json').exists() and not doomed.exists():
            raise Fail('Удалить навсегда можно только заказ из корзины')
        if busy_order(slug):
            raise Fail('Заказ идёт или ждёт в очереди: сначала остановите его')
        if d.exists():
            record = {'slug': slug, 'started_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                      'bytes': sum(p.stat().st_size for p in d.rglob('*') if p.is_file() and not p.is_symlink())}
            control_dir(PURGED)
            for rel in KEEP + [str(p.relative_to(d)) for p in d.glob('delivery/editions/*/review.json')]:
                if (d / rel).is_file():
                    for folder in reversed((keep / rel).relative_to(PURGED).parents[:-1]):
                        control_dir(PURGED / folder)
                    shutil.copy2(d / rel, keep / rel)
            put_queue(keep / 'purge.json', record)
            os.rename(d, doomed)
        if doomed.exists():
            shutil.rmtree(doomed)
        # owner 2026-10-17: the order's lite-work folder (renders, graphics) goes from the server too
        work, work_bytes = WORK / slug, 0
        if work.is_dir() and not work.is_symlink():
            work_bytes = sum(p.stat().st_size for p in work.rglob('*') if p.is_file() and not p.is_symlink())
            shutil.rmtree(work)
        (TRASH / f'{slug}.json').unlink(missing_ok=True)
        record = json.loads((keep / 'purge.json').read_text(encoding='utf-8')) if (keep / 'purge.json').is_file() else {'slug': slug}
        record['purged_at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
        if work_bytes:
            record['work_bytes'] = record.get('work_bytes', 0) + work_bytes
        put_queue(keep / 'purge.json', record)
    return {'purged': slug, 'freed_mb': round((record.get('bytes', 0) + record.get('work_bytes', 0)) / 1024 ** 2)}


def presenter_items(items):
    """Owner 2026-10-13: our presenters (presenters.json) first under their names; the heroine's test looks hidden."""
    try:
        cat = json.loads((CODE / 'presenters.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return items
    known, hidden = cat.get('presenters') or {}, set(cat.get('hidden_looks') or [])
    order = list(known)
    items = [dict(i, name=known[i['id']]['name']) if i.get('id') in known else i for i in items if i.get('id') not in hidden]
    return sorted(items, key=lambda i: order.index(i['id']) if i.get('id') in order else len(order))


def refresh_avatars(max_age=300):
    """The owner's HeyGen looks for the order form (direct MCP, read only), at most once in max_age seconds."""
    try:
        saved = json.loads(AVATARS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        saved = None
    if saved and time.time() - saved.get('checked_unix', 0) < max_age:
        return saved
    try:
        data = as_factory([str(CODE / 'bin' / 'heygen'), 'avatars'], timeout=120)
    except (Fail, subprocess.TimeoutExpired):
        data = {'ok': False}
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    if data.get('ok'):
        result = {'status': 'ok', 'items': presenter_items(data.get('items', [])), 'observed_at': now, 'checked_unix': time.time()}
    else:
        result = {'status': 'stale' if saved and saved.get('items') else 'unavailable', 'items': (saved or {}).get('items', []),
                  'observed_at': (saved or {}).get('observed_at'), 'checked_unix': time.time(),
                  'message': 'HeyGen сейчас не вернул список образов.'}
    put_queue(AVATARS, result)
    return result


def cmd_trash(a):
    return trash_order(a.slug)


def cmd_restore(a):
    return restore_order(a.slug)


def cmd_purge(a):
    return purge_order(a.slug, a.confirm)


def cmd_avatars(a):
    return refresh_avatars(0)


def main():
    if os.geteuid() != 0:
        print(json.dumps({'ok': False, 'error': 'run with sudo'}, ensure_ascii=False))
        return 1
    ap = argparse.ArgumentParser(prog='own-broll')
    sub = ap.add_subparsers(dest='op', required=True)
    p = sub.add_parser('start'); p.add_argument('--url', required=True); p.add_argument('--slug'); p.add_argument('--cta')
    p.add_argument('--account'); p.add_argument('--look-id'); p.add_argument('--voice-id')
    p.add_argument('--engine', choices=ENGINES, default='gpt')
    p.add_argument('--notes-stdin', action='store_true'); p.set_defaults(fn=cmd_start)
    p = sub.add_parser('resume'); p.add_argument('slug'); p.add_argument('--message-stdin', action='store_true'); p.set_defaults(fn=cmd_resume)
    p = sub.add_parser('status'); p.add_argument('slug'); p.set_defaults(fn=cmd_status)
    p = sub.add_parser('list'); p.set_defaults(fn=cmd_list)
    p = sub.add_parser('log'); p.add_argument('slug'); p.add_argument('--lines', type=int, default=8); p.set_defaults(fn=cmd_log)
    p = sub.add_parser('stop'); p.add_argument('slug'); p.set_defaults(fn=cmd_stop)
    p = sub.add_parser('pump'); p.set_defaults(fn=cmd_pump)
    p = sub.add_parser('trash'); p.add_argument('slug'); p.set_defaults(fn=cmd_trash)
    p = sub.add_parser('restore'); p.add_argument('slug'); p.set_defaults(fn=cmd_restore)
    p = sub.add_parser('purge'); p.add_argument('slug'); p.add_argument('--confirm', required=True); p.set_defaults(fn=cmd_purge)
    p = sub.add_parser('avatars'); p.set_defaults(fn=cmd_avatars)
    a = ap.parse_args()
    try:
        result, code = {'ok': True, **a.fn(a)}, 0
    except Fail as e:
        result, code = {'ok': False, 'error': str(e)}, 1
    except subprocess.CalledProcessError as e:
        result, code = {'ok': False, 'error': 'systemd-run: ' + str(e)}, 1
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    return code


if __name__ == '__main__':
    sys.exit(main())
