#!/usr/bin/python3
"""Владелец 2026-11-12: «как у Сергея — добавление аккаунтов Claude» из панели («Лимиты и расходы» → «Аккаунты Claude»).

Служба vf-claude-connect (root): панель кладёт заявку panel/claude-connect/<id>.request, служба выполняет её и пишет
ответ <id>.response — без токенов. Перенос части Claude из tools/vf_connect.py копии Сергея. Заявки:
  claude_start   {label} | {name}    вход по ссылке: здесь запускается `claude setup-token`, в ответе ссылка входа;
                                     label — новый аккаунт, name — повторный вход в уже подключённый (токен отозван);
  claude_code    {session, code}     код со страницы входа → токен → проверка ответом Claude → аккаунт;
  claude_token   {label | name, token}  готовый токен (`claude setup-token` на своём компьютере) → проверка → аккаунт;
  claude_cancel  {session}           закрыть начатый вход;
  claude_disable {name}              удалить аккаунт: из списка и из работы, вход — в копию BACKUP (владелец 18.11:
                                     «при отключении аккаунт и удалялся из списка»). Недоделанные ролики аккаунта
                                     переходят свободному аккаунту в новых сессиях, упавшие запускаются снова (владелец
                                     21.11); нельзя, пока ролик этого аккаунта идёт прямо сейчас;
  claude_enable  {name}              вернуть в работу аккаунт, который есть в списке, но не в работе (старое «Отключить»).
  claude_rename  {name, label}       новое название аккаунта в панели (владелец 23.11); name и работа не меняются.
Antigravity (agy-acc-N, 2026-12-02): claude_start {name} и claude_code {session, code} — вход через Google в сам
agy (op_agy_start / op_agy_code ниже); токена у него нет. С 03.12 claude_start {label, engine: 'agy'} — новый
аккаунт Google на свободное место agy-acc-1…10 (владелец: «добавь возможность входить в аккаунты гугл»).
Новые аккаунты — claude-acc-N в /var/lib/video-factory/claude-acc-N (N = 1…10; папки заведены заранее: студия видит
на запись только те, что были при её старте; их пропускает claude_accounts.accounts). Прежние engine.json и
oauth.env — в /srv/video-factory/backups/claude-connect/.
"""
import fcntl
import json
import os
import pty
import pwd
import re
import select
import shutil
import signal
import struct
import subprocess
import tempfile
import termios
import threading
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path

DIR = Path('/srv/video-factory/projects/own-broll-mode/panel/claude-connect')
ENGINE = Path('/opt/video-factory-own-broll/engine.json')
BACKUP = Path('/srv/video-factory/backups/claude-connect')
OWN_BROLL = '/opt/video-factory-own-broll/bin/own-broll'
HOMES = Path('/var/lib/video-factory')
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
ACCOUNTS_TOOL = Path('/opt/video-factory-own-broll/tools/claude_accounts.py')
PLACES = 10
F = pwd.getpwnam('factory')
SESSION_TTL = 900
ANSI = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Z0-9]|\x1b[=>]')
TOKEN = re.compile(r'sk-ant-oat\d*-[A-Za-z0-9_-]{20,}')
TOKEN_DONE = re.compile(r'(sk-ant-oat\d*-[A-Za-z0-9_-]{20,})(?=[^A-Za-z0-9_-])')
REQUEST = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
SESSIONS = {}
WRITE = threading.Lock()   # engine.json меняется по одному


class Fail(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def write(path, text, uid, gid, mode):
    """Атомарная запись с владельцем и правами."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.claude-connect-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        os.chown(tmp, uid, gid)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + '\n'


def respond(rid, **data):
    write(DIR / f'{rid}.response', dump({'at': now(), **data}), F.pw_uid, F.pw_gid, 0o640)


def engine():
    return json.loads(ENGINE.read_text(encoding='utf-8'))


def save_engine(e):
    BACKUP.mkdir(parents=True, mode=0o700, exist_ok=True)
    shutil.copy2(ENGINE, BACKUP / f'engine.json.{stamp()}')
    st = ENGINE.stat()
    write(ENGINE, dump(e), st.st_uid, st.st_gid, st.st_mode & 0o777)


def claude_bin():
    return Path('/opt/video-factory-own-broll-claude') / engine()['claude']['version'] / 'node_modules' / '.bin' / 'claude'


def configured():
    return list((engine().get('claude') or {}).get('accounts') or [])


def label_of(data):
    label = re.sub(r'\s+', ' ', str(data.get('label') or '')).strip()
    if not 1 <= len(label) <= 40 or any(ord(c) < 32 for c in label):
        raise Fail('Название аккаунта — от 1 до 40 знаков, например «Коллега 5».')
    if any((a.get('label') or '').lower() == label.lower() for a in configured()):
        raise Fail(f'Аккаунт с названием «{label}» уже есть — выберите другое название или нажмите у него «Войти заново».')
    return label


def target(data):
    """(имя места, название): повторный вход в подключённый аккаунт (name) или новое место (label)."""
    name = str(data.get('name') or '')
    if name:
        acc = next((a for a in configured() if a.get('name') == name), None)
        if not acc:
            raise Fail('Такого аккаунта нет.')
        if any(s['name'] == name for s in SESSIONS.values()):
            raise Fail('Вход в этот аккаунт уже начат — вставьте код или нажмите «Отмена».')
        return name, acc.get('label') or name
    label = label_of(data)
    used = {a.get('name') for a in configured()} | {s['name'] for s in SESSIONS.values()}
    if data.get('engine') == 'agy':   # 03.12: новый аккаунт Google — первое свободное место agy-acc-N
        for i in range(1, AGY_PLACES + 1):
            if f'agy-acc-{i}' not in used:
                return f'agy-acc-{i}', label
        raise Fail(f'Свободных мест для аккаунтов Google нет (до {AGY_PLACES}).')
    for i in range(1, PLACES + 1):
        name = f'claude-acc-{i}'
        if name not in used and not (HOMES / name / 'oauth.env').exists():
            return name, label
    raise Fail(f'Свободных мест для аккаунтов нет (до {PLACES}).')


def home_of(name):
    """Папка аккаунта: у прежних — из engine.json, у новых — заведённая заранее claude-acc-N."""
    acc = next((a for a in configured() if a.get('name') == name), None)
    home = Path(acc['home']) if acc else HOMES / name
    if home.parent != HOMES or not re.fullmatch(r'claude-[a-z0-9-]{2,30}', home.name):
        raise Fail('Некорректная папка аккаунта.')
    (home / 'config').mkdir(parents=True, exist_ok=True)
    for p in (home, home / 'config'):
        os.chown(p, F.pw_uid, F.pw_gid)
        os.chmod(p, 0o700)
    return home


def demote():
    os.setgroups([])
    os.setgid(F.pw_gid)
    os.setuid(F.pw_uid)


def read_until(sess, find, timeout):
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([sess['fd']], [], [], 0.5)
        if not r:
            continue
        try:
            chunk = os.read(sess['fd'], 65536)
        except OSError:
            break
        if not chunk:
            break
        text = chunk.decode('utf-8', 'replace')
        text = re.sub(r'\x1b\[(\d*)C', lambda m: ' ' * int(m.group(1) or 1), text)   # пробелы — сдвигом курсора
        sess['raw'] = sess.get('raw', '') + text
        sess['buf'] += ANSI.sub('', text)
        found = find(sess)
        if found:
            return found
    return None


def login_url(sess):
    """Ссылка входа: целиком из гиперссылки терминала (OSC 8), иначе — от https:// до пробела; ждём строку «Paste code»."""
    if not re.search(r'Paste\s*code', sess['buf'], re.I):
        return None
    m = re.search(r'\x1b\]8;[^;\x07]*;(https://claude[^\x07\x1b\s]+)', sess.get('raw', ''))
    if m:
        url = m.group(1)
    else:
        m = re.search(r'https://claude\S+', sess['buf'])
        url = m.group(0) if m else None
    return url if url and 'oauth' in url and 'state=' in url else None


def close(sess):
    try:
        if sess.get('engine') == 'agy':   # agy не слушает SIGTERM, пока ждёт вход; его помощники — в той же группе
            os.killpg(sess['pid'], signal.SIGKILL)
        else:
            os.kill(sess['pid'], signal.SIGTERM)
    except OSError:
        pass
    try:
        os.close(sess['fd'])
    except OSError:
        pass
    try:
        os.waitpid(sess['pid'], 0)
    except OSError:
        pass


def op_claude_start(rid, data):
    name, label = target(data)
    if is_agy(name):   # 2026-12-02: Antigravity входит по-своему
        return op_agy_start(rid, name, label)
    home = home_of(name)
    pid, fd = pty.fork()
    if pid == 0:   # потомок: `claude setup-token` от пользователя цеха, широкая строка — ссылка без переносов
        try:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack('HHHH', 60, 4000, 0, 0))
            demote()
            os.chdir('/tmp')
            os.execve(str(claude_bin()), ['claude', 'setup-token'],
                      {'HOME': '/home/factory', 'PATH': '/usr/local/bin:/usr/bin:/bin', 'TERM': 'xterm-256color',
                       'CLAUDE_CONFIG_DIR': str(home / 'config'), 'DISABLE_AUTOUPDATER': '1', 'DISABLE_TELEMETRY': '1',
                       'DISABLE_ERROR_REPORTING': '1'})
        finally:
            os._exit(127)
    sess = {'pid': pid, 'fd': fd, 'buf': '', 'name': name, 'label': label, 'at': time.time()}
    url = read_until(sess, login_url, 45)
    if not url:
        close(sess)
        raise Fail('Claude не выдал ссылку входа — попробуйте ещё раз через минуту.')
    sid = uuid.uuid4().hex
    SESSIONS[sid] = sess
    respond(rid, ok=True, session=sid, url=url, name=name, label=label, expires_in=SESSION_TTL)


def verify(home, token):
    p = subprocess.run([str(claude_bin()), '-p', 'Ответь одним словом: готово', '--model', 'sonnet', '--tools', ''],
                       capture_output=True, text=True, timeout=150, cwd='/tmp',
                       user=F.pw_uid, group=F.pw_gid, extra_groups=[],
                       env={'HOME': '/home/factory', 'PATH': '/usr/local/bin:/usr/bin:/bin', 'CLAUDE_CODE_OAUTH_TOKEN': token,
                            'CLAUDE_CONFIG_DIR': str(home / 'config'), 'DISABLE_AUTOUPDATER': '1',
                            'DISABLE_TELEMETRY': '1', 'DISABLE_ERROR_REPORTING': '1'})
    out = (p.stdout or '') + (p.stderr or '')
    if 'отово' in (p.stdout or ''):
        return None
    if 'verif' in out.lower():
        return ('Вход прошёл, но Anthropic не отвечает этому аккаунту: он ждёт верификации. Пройдите её в браузере '
                'этого аккаунта и подключите ещё раз.')
    return 'Токен не ответил: Claude не принял вход. Проверьте, что у аккаунта есть подписка Pro или Max.'


def finish(rid, name, label, token):
    home = home_of(name)
    problem = verify(home, token)
    if problem:
        raise Fail(problem)
    with WRITE:
        e = engine()
        c = e.setdefault('claude', {})
        again = any(a.get('name') == name for a in c.get('accounts') or [])
        old = home / 'oauth.env'
        if old.exists():   # прежний вход — в копию
            BACKUP.mkdir(parents=True, mode=0o700, exist_ok=True)
            shutil.copy2(old, BACKUP / f'{name}.oauth.env.{stamp()}')
        write(old, f'CLAUDE_CODE_OAUTH_TOKEN={token}\n', F.pw_uid, F.pw_gid, 0o600)
        if not again:
            acc = {'name': name, 'home': str(home), 'label': label, 'plan': 'pro'}
            for key in ('accounts', 'pool_accounts'):
                c[key] = [a for a in c.get(key) or [] if a.get('name') != name] + [acc]
            save_engine(e)
    print(f'{now()} {name} «{label}»: ' + ('вход обновлён' if again else 'аккаунт добавлен'), flush=True)
    respond(rid, ok=True, name=name, label=label, again=again)


def op_claude_code(rid, data):
    sess = SESSIONS.pop(str(data.get('session') or ''), None)
    if not sess:
        raise Fail('Этот вход уже закрыт: код по нему уже отправлялся, прошло 15 минут или служба перезапускалась. '
                   'Нажмите «Получить ссылку входа» ещё раз.')
    code = str(data.get('code') or '').strip()
    if not 10 <= len(code) <= 500 or any(c.isspace() or ord(c) < 33 for c in code):
        close(sess)
        raise Fail('Код вставлен не целиком — получите ссылку ещё раз.')
    if sess.get('engine') == 'agy':
        return op_agy_code(rid, sess, code)
    try:
        sess['buf'] = sess['raw'] = ''
        # код и Enter одним куском поле ввода Claude принимает как текст — Enter отдельно, после паузы
        os.write(sess['fd'], code.encode('utf-8'))
        time.sleep(0.8)
        os.write(sess['fd'], b'\r')

        def found(s):
            m = TOKEN_DONE.search(s['buf'])
            if m:
                return m.group(1)
            return 'ERR' if re.search(r'(?i)oauth error|invalid|failed|expired|error:', s['buf']) else None

        # токен целиком: после него уже пришёл другой знак (вывод может прийти кусками)
        token = read_until(sess, found, 120)
        if token == 'ERR':   # дочитать сообщение об ошибке
            read_until(sess, lambda s: None, 2)
            token = None
        tail = re.sub(r'\s+', ' ', TOKEN.sub('sk-ant-…', sess['buf']).replace(code, '…'))[-240:].strip()
    finally:
        close(sess)
    if not token:
        raise Fail('Claude не принял код' + (f': {tail}' if tail else '') + '. Нажмите «Получить ссылку входа» ещё раз и '
                   'вставьте код с новой страницы входа.')
    finish(rid, sess['name'], sess['label'], token)


def op_claude_cancel(rid, data):
    sess = SESSIONS.pop(str(data.get('session') or ''), None)
    if sess:
        close(sess)
    respond(rid, ok=True)


def op_claude_token(rid, data):
    name, label = target(data)
    if is_agy(name):
        raise Fail('У Antigravity нет токена — нажмите «Войти через Google».')
    token = re.sub(r'\s+', '', str(data.get('token') or ''))
    if not TOKEN.fullmatch(token):
        raise Fail('Это не токен Claude: он начинается с sk-ant-oat.')
    finish(rid, name, label, token)


def running_orders():
    p = subprocess.run([OWN_BROLL, 'list'], capture_output=True, text=True, timeout=120)
    try:
        jobs = json.loads(p.stdout).get('jobs') or []
    except ValueError:
        raise Fail('Не удалось проверить, идут ли заказы — попробуйте ещё раз.')
    return [j['slug'] for j in jobs if j.get('running')]


def op_claude_switch(rid, data, on):
    name = str(data.get('name') or '')
    with WRITE:
        e = engine()
        c = e['claude']
        pool = c.get('pool_accounts') or []
        accounts = c.get('accounts') or []
        if not any(a.get('name') == name for a in accounts):
            raise Fail('Такого аккаунта нет.')
        if on == any(a.get('name') == name for a in pool):
            respond(rid, ok=True, name=name, on=on)
            return
        if not on and len(pool) <= 1:
            raise Fail('Это последний аккаунт в работе — сначала подключите другой.')
        busy = running_orders()
        if busy:
            raise Fail('Сейчас идут заказы (' + ', '.join(busy[:3]) + ') — переключите аккаунты, когда они закончатся.')
        keep = {a.get('name') for a in pool}
        keep = keep | {name} if on else keep - {name}
        c['pool_accounts'] = [a for a in accounts if a.get('name') in keep]   # порядок — как в списке аккаунтов
        save_engine(e)
    print(f'{now()} {name}: ' + ('в работе' if on else 'отключён'), flush=True)
    respond(rid, ok=True, name=name, on=on)


def pinned_orders(name):
    """Недоделанные заказы (не сданы, не в корзине), закреплённые за аккаунтом: без него они упадут
    («Закреплённый аккаунт Claude недоступен»). Ролик в две части между частями не идёт, но закреплён.
    Список {slug, job, running, queued}."""
    p = subprocess.run([OWN_BROLL, 'list'], capture_output=True, text=True, timeout=120)
    try:
        jobs = json.loads(p.stdout).get('jobs') or []
    except ValueError:
        raise Fail('Не удалось проверить, идут ли заказы — попробуйте ещё раз.')
    # пробы (selftest-*) держат аккаунт, только пока идут или стоят в очереди
    open_ = {j['slug']: j for j in jobs if j.get('slug') and (j.get('running') or j.get('queued') or (
        not j.get('delivered') and not j.get('trashed') and not j['slug'].startswith('selftest-')))}
    c = engine().get('claude') or {}
    folder = Path(c.get('assignment_dir') or Path(c.get('home') or '/nonexistent') / 'account-assignments')
    out = []
    for f in folder.glob('*.json') if folder.is_dir() else []:
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        slug = Path(str(d.get('job') or '')).name
        if d.get('account') == name and slug in open_:
            out.append({'slug': slug, 'job': str(d['job']), 'running': bool(open_[slug].get('running')),
                        'queued': bool(open_[slug].get('queued'))})
    return sorted(out, key=lambda o: o['slug'])


def hand_away(name, orders):
    """Владелец 21.11: «пусть ролик переходит другому свободному аккаунту в новой сессии». Закрепления заказов
    переписывает claude_accounts.hand_away от factory (файлы закреплений — его); ответ — по заказу."""
    p = subprocess.run(['/usr/sbin/runuser', '-u', 'factory', '--', '/usr/bin/python3', '-B', str(ACCOUNTS_TOOL),
                        'hand_away', name, *[o['job'] for o in orders]],
                       capture_output=True, text=True, timeout=300,
                       env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/factory', 'LANG': 'C.UTF-8'})
    try:
        answer = json.loads(p.stdout)
    except ValueError:
        answer = None
    if p.returncode or not isinstance(answer, dict):
        raise Fail('Не удалось передать ролики другому аккаунту: ' + (p.stderr or p.stdout or '').strip()[-300:])
    return answer


def failed_order(slug):
    """Заказ упал (последний выход с ошибкой) и не ждёт ответа владельца — его можно запускать снова."""
    agent = JOBS / slug / 'agent'
    if (agent / 'question.md').exists():
        return False
    try:
        return json.loads((agent / 'last-exit.json').read_text(encoding='utf-8')).get('exit') not in (0, None)
    except (OSError, ValueError, AttributeError):
        return False


def op_claude_remove(rid, data):
    name = str(data.get('name') or '')
    restart, notes = [], []
    with WRITE:
        e = engine()
        c = e['claude']
        acc = next((a for a in c.get('accounts') or [] if a.get('name') == name), None)
        if not acc:
            respond(rid, ok=True, name=name, removed=True)   # уже удалён
            return
        labels = {a.get('name'): a.get('label') or a.get('name') for a in c.get('accounts') or []}
        pinned = pinned_orders(name)
        live = [o['slug'] for o in pinned if o['running']]
        if live:
            raise Fail('На этом аккаунте сейчас идёт ролик (' + ', '.join(live[:3])
                       + (f' и ещё {len(live) - 3}' if len(live) > 3 else '')
                       + ') — остановите его или дождитесь конца, потом удаляйте: недоделанные ролики перейдут '
                         'другому свободному аккаунту.')
        handed = hand_away(name, pinned) if pinned else {}
        broken = [f'{slug}: {r["error"]}' for slug, r in handed.items() if isinstance(r, dict) and r.get('error')]
        if broken:
            raise Fail('Не удалось передать ролики другому аккаунту — ' + '; '.join(broken[:3]))
        if any(isinstance(r, dict) and r.get('running') for r in handed.values()):
            raise Fail('Ролик этого аккаунта только что запустился — попробуйте удалить ещё раз, когда он остановится.')
        for o in pinned:
            r = handed.get(o['slug']) or {}
            if r.get('kept'):
                continue
            if r.get('account'):
                notes.append(f'{o["slug"]} → {labels.get(r["account"], r["account"])}')
            else:
                notes.append(f'{o["slug"]} ждёт свободный аккаунт')
            if not o['queued'] and failed_order(o['slug']):
                restart.append(o['slug'])
        for key in ('accounts', 'pool_accounts'):
            c[key] = [a for a in c.get(key) or [] if a.get('name') != name]
        save_engine(e)
        home = Path(acc.get('home') or HOMES / name)
        token = home / 'oauth.env'
        mark = home / 'login-ok.json'
        if is_agy(name) and home.parent == HOMES and mark.is_file():   # Antigravity: отметка входа — в копию
            BACKUP.mkdir(parents=True, mode=0o700, exist_ok=True)
            shutil.move(str(mark), BACKUP / f'{name}.login-ok.json.removed-{stamp()}')
        if is_agy(name) and home.parent == HOMES and (home / 'home').is_dir():   # 03.12: и сам вход Google — место чистое
            BACKUP.mkdir(parents=True, mode=0o700, exist_ok=True)
            shutil.move(str(home / 'home'), BACKUP / f'{name}.home.removed-{stamp()}')
        if home.parent == HOMES and token.is_file():   # вход — в копию (root 700), место освобождается
            BACKUP.mkdir(parents=True, mode=0o700, exist_ok=True)
            shutil.move(str(token), BACKUP / f'{name}.oauth.env.removed-{stamp()}')
    print(f'{now()} {name} «{acc.get("label") or name}»: удалён из списка'
          + (('; ролики: ' + ', '.join(notes)) if notes else ''), flush=True)
    started = []
    for slug in restart:   # упавший ролик снова в работу; нет свободного аккаунта — очередь сама его ждёт
        message = (f'Аккаунт Claude «{acc.get("label") or name}» удалён владельцем; ролик передан другому аккаунту, '
                   'работа продолжается в новых сессиях.')
        try:
            p = subprocess.run([OWN_BROLL, 'resume', slug, '--message-stdin'], input=message, capture_output=True,
                               text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as error:
            print(f'{now()} {slug}: не запустился снова — {error}', flush=True)
            continue
        print(f'{now()} {slug}: снова в работу — ' + (p.stdout or p.stderr or '').strip()[-300:], flush=True)
        if p.returncode == 0:
            started.append(slug)
    respond(rid, ok=True, name=name, label=acc.get('label') or name, removed=True, handed=notes, restarted=started)


def op_claude_rename(rid, data):
    """Владелец 23.11: «добавь возможность редактировать имя аккаунта». Меняется только название в панели
    (label в engine.json); работа, закрепления роликов и вход идут по name (claude-acc-N) и не трогаются."""
    name = str(data.get('name') or '')
    label = re.sub(r'\s+', ' ', str(data.get('label') or '')).strip()
    if not 1 <= len(label) <= 40 or any(ord(ch) < 32 for ch in label):
        raise Fail('Название аккаунта — от 1 до 40 знаков, например «Коллега 5».')
    with WRITE:
        e = engine()
        c = e['claude']
        accounts = c.get('accounts') or []
        acc = next((a for a in accounts if a.get('name') == name), None)
        if not acc:
            raise Fail('Такого аккаунта нет.')
        old = acc.get('label') or name
        if any(a.get('name') != name and (a.get('label') or '').lower() == label.lower() for a in accounts):
            raise Fail(f'Аккаунт с названием «{label}» уже есть — выберите другое название.')
        if old == label:
            respond(rid, ok=True, name=name, label=label, old=old)
            return
        for key in ('accounts', 'pool_accounts'):
            for a in c.get(key) or []:
                if a.get('name') == name:
                    a['label'] = label
        save_engine(e)
    for sess in SESSIONS.values():   # начатый «Войти заново» покажет новое название
        if sess.get('name') == name:
            sess['label'] = label
    print(f'{now()} {name}: переименован «{old}» → «{label}»', flush=True)
    respond(rid, ok=True, name=name, label=label, old=old)

# ---------- 2026-12-02: вход в Antigravity из панели (владелец: «Да, сделай в панели», как у Claude) ----------
# «Войти через Google» у agy-acc-N (tools/agy_run.py): здесь запускается сам agy без аргументов, от factory, с HOME =
# <папка аккаунта>/home. В его меню входа выбирается «1. Google OAuth», панели уходит ссылка Google. Код со страницы
# antigravity.google вставляется в agy, и вход agy хранит у себя в файлах. Вход засчитывается, когда `agy usage --json`
# ответил и модель ответила одним словом. Тогда пишется <папка>/login-ok.json, без него цех agy не запускает. Токенов
# у agy нет. С 03.12 новый аккаунт Google добавляется из панели (владелец: «добавь возможность входить в аккаунты
# гугл»): место agy-acc-N (до AGY_PLACES), папка входа у нового места чистая (прежняя — в копию BACKUP), в engine.json
# аккаунт попадает только после рабочего входа (или когда Google просит принять условия — тогда без отметки входа).
AGY_PLACES = 10
AGY_NAME = re.compile(r'agy-acc-(?:[1-9]|10)')
AGY_URL = re.compile(r'https://accounts\.google\.com/o/oauth2/[^\s\x07\x1b"\'<>]+')
AGY_FAIL = re.compile(r'(?i)invalid|failed|error|expired|denied')
AGY_TERMS = re.compile(r'(?i)terms of service')
AGY_MARK = 'login-ok.json'
# 03.12.2026: agy уже вошёл в Google, но первая настройка (тема, условия Google) не пройдена — ссылки входа не будет
AGY_WIZARD = re.compile(r'(?i)Welcome to Antigravity CLI|Choose your color scheme|Terms of Service & Data Use')
AGY_LOGIN_CMD = 'wsl.exe -d vf -u root -- /opt/video-factory-own-broll/bin/agy-login'


def is_agy(name):
    return bool(AGY_NAME.fullmatch(str(name or '')))


def agy_module():
    import agy_run   # tools/agy_run.py, рядом с этим файлом
    return agy_run


def agy_home_of(name, fresh=False):
    """Папка аккаунта Antigravity. Новое место (нет в engine.json) при fresh начинается с чистой папки: прежний вход
    Google на этом месте уходит в копию, иначе agy молча взял бы чужой вход."""
    acc = next((a for a in configured() if a.get('name') == name), None)
    if acc:
        home = Path(acc['home'])
    elif is_agy(name):
        home = HOMES / name
    else:
        raise Fail('Такого аккаунта нет.')
    if home.parent != HOMES or home.name != name:
        raise Fail('Некорректная папка аккаунта.')
    if fresh and not acc and home.exists():
        BACKUP.mkdir(parents=True, mode=0o700, exist_ok=True)
        shutil.move(str(home), BACKUP / f'{name}.unused-{stamp()}')
    for p in (home, home / 'home'):
        p.mkdir(exist_ok=True)
        os.chown(p, F.pw_uid, F.pw_gid)
        os.chmod(p, 0o700)
    return home


def agy_env(home):
    return {'HOME': str(home / 'home'), 'PATH': '/usr/local/bin:/usr/bin:/bin', 'TERM': 'xterm-256color',
            'LANG': 'C.UTF-8', 'USER': 'factory', 'LOGNAME': 'factory', 'AGY_CLI_DISABLE_AUTO_UPDATE': 'true'}


def agy_login_url(sess):
    """Меню входа → «1. Google OAuth» (Enter), затем ссылка Google и поле для кода авторизации."""
    buf = sess['buf']
    if not sess.get('chose') and AGY_WIZARD.search(buf) and not re.search(r'Select login method', buf, re.I):
        return 'WIZARD'
    if not sess.get('chose') and re.search(r'Select login method', buf, re.I):
        if re.search(r'>\s*1\.\s*Google OAuth', buf):
            os.write(sess['fd'], b'\r')
            sess['chose'] = True
        return None
    if not re.search(r'authorization code', buf, re.I):
        return None
    m = AGY_URL.search(buf)
    url = m.group(0) if m else None
    return url if url and 'client_id=' in url and 'redirect_uri=' in url else None


def agy_tail(sess, code=''):
    text = sess.get('buf') or ''
    if code:
        text = text.replace(code, '…')
    text = AGY_URL.sub('<ссылка>', text)
    return re.sub(r'\s+', ' ', text)[-240:].strip()


def agy_mark(home, note):
    write(home / AGY_MARK, json.dumps({'at': time.time(), 'by': 'panel', 'note': note,
                                       'version': agy_module().binary().parent.name}) + '\n',
          F.pw_uid, F.pw_gid, 0o600)


def agy_unmark(home):
    (home / AGY_MARK).unlink(missing_ok=True)


def agy_verify(home):
    """None — вход рабочий: `agy usage --json` ответил и модель ответила; иначе — что сказать владельцу."""
    module, env, cwd = agy_module(), agy_env(home), str(home / 'home')
    code, out, err = module.call(['usage', '--json'], env, 45, cwd=cwd)
    if code:
        text = re.sub(r'\s+', ' ', (err or out)).strip()[-300:]
        return 'Antigravity не видит входа' + (f': {text}' if text else '') + '.'
    try:
        json.loads(out)
    except ValueError:
        return 'Antigravity ответил на проверку входа не так, как ждали: ' + re.sub(r'\s+', ' ', out).strip()[-200:]
    code, out, err = module.call(['-p', 'Ответь одним словом: готово', '--output-format', 'stream-json',
                                  '--disable-slash-commands'], env, 120, cwd=cwd)
    result = None
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and (event.get('event') or event.get('type')) == 'result' \
                and isinstance(event.get('result'), dict):
            result = event['result']
    if result and result.get('status') == 'SUCCESS' and 'отово' in str(result.get('response') or ''):
        return None
    why = (result or {}).get('error') or (result or {}).get('response') or re.sub(r'\s+', ' ', err or out).strip()[-300:]
    return 'Вход есть, но модель Antigravity не ответила: ' + (str(why)[:300] or f'код выхода {code}') + '.'


def agy_add(name, label):
    """Новый аккаунт Google — в engine.json (accounts и pool_accounts), тариф Pro."""
    with WRITE:
        e = engine()
        c = e.setdefault('claude', {})
        if any(a.get('name') == name for a in c.get('accounts') or []):
            return
        acc = {'name': name, 'home': str(HOMES / name), 'label': label, 'plan': 'pro'}
        for key in ('accounts', 'pool_accounts'):
            c[key] = [a for a in c.get(key) or [] if a.get('name') != name] + [acc]
        save_engine(e)
    print(f'{now()} {name} «{label}»: аккаунт Google добавлен', flush=True)


def op_agy_start(rid, name, label):
    new = not any(a.get('name') == name for a in configured())
    home = agy_home_of(name, fresh=new)
    binary = str(agy_module().binary())
    pid, fd = pty.fork()
    if pid == 0:   # потомок: agy от пользователя цеха, широкая строка — ссылка без переносов
        try:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack('HHHH', 60, 4000, 0, 0))
            demote()
            os.chdir(str(home / 'home'))
            os.execve(binary, ['agy'], agy_env(home))
        finally:
            os._exit(127)
    sess = {'pid': pid, 'fd': fd, 'buf': '', 'name': name, 'label': label, 'at': time.time(), 'engine': 'agy',
            'new': new}
    url = read_until(sess, agy_login_url, 45)
    if url == 'WIZARD':
        close(sess)
        raise Fail('Antigravity уже вошёл в Google, но не пройдена первая настройка (тема и условия Google). '
                   f'Пройдите её один раз в терминале: {AGY_LOGIN_CMD} {name}. Если Google пишет '
                   '«Verify your account» — подтвердите аккаунт по ссылке Google в браузере.')
    if url:
        sid = uuid.uuid4().hex
        SESSIONS[sid] = sess
        respond(rid, ok=True, session=sid, url=url, name=name, label=label, expires_in=SESSION_TTL, engine='agy',
                again=not new)
        return
    tail = agy_tail(sess)
    close(sess)
    if sess['buf'].strip() and not re.search(r'Select login method|not signed in', sess['buf'], re.I):
        # меню входа не показано — agy считает, что вход уже есть: проверяем его и засчитываем
        problem = agy_verify(home)
        if problem:
            agy_unmark(home)
            raise Fail(problem)
        agy_mark(home, 'вход уже был')
        if new:
            agy_add(name, label)
        print(f'{now()} {name} «{label}»: вход Antigravity уже был, проверен', flush=True)
        respond(rid, ok=True, already=True, name=name, label=label, again=not new, engine='agy')
        return
    raise Fail('Antigravity не выдал ссылку входа' + (f' ({tail})' if tail else '') + ' — попробуйте ещё раз через минуту.')


def op_agy_code(rid, sess, code):
    try:
        home = agy_home_of(sess['name'])
    except Fail:
        close(sess)
        raise
    try:
        sess['buf'] = sess['raw'] = ''
        # как у Claude: код и Enter порознь, после паузы
        os.write(sess['fd'], code.encode('utf-8'))
        time.sleep(0.8)
        os.write(sess['fd'], b'\r')

        def found(s):
            if AGY_TERMS.search(s['buf']):
                return 'TERMS'
            return 'ERR' if AGY_FAIL.search(s['buf']) else None

        # agy сам меняет код на вход; ждём его ответа, а решает проверка ниже
        seen = read_until(sess, found, 20)
        if seen == 'ERR':
            read_until(sess, lambda s: None, 2)
        tail = agy_tail(sess, code)
    finally:
        close(sess)
    problem = agy_verify(home)
    if problem:
        agy_unmark(home)
        if seen == 'TERMS':
            if sess.get('new'):   # аккаунт в списке без отметки входа: ролики на него не пойдут, пока не примут условия
                agy_add(sess['name'], sess['label'])
                raise Fail(f'Аккаунт «{sess["label"]}» добавлен, но Google просит принять условия Antigravity. '
                           f'Это делается один раз в терминале: {AGY_LOGIN_CMD} {sess["name"]} — до этого ролики '
                           'на него не пойдут.')
            raise Fail('Google просит принять условия Antigravity — это делается один раз в терминале: '
                       f'{AGY_LOGIN_CMD} {sess["name"]}')
        said = re.search(r'Got an error:\s*(.+?)\s*(?:Press any key|$)', sess['buf'])
        if said:   # agy сам сказал, что Google не принял код (экран целиком не показываем: там вставленный код)
            raise Fail(f'Google не принял код: {said.group(1)[:200]}. Нажмите «Войти через Google» и вставьте код '
                       'с новой страницы.')
        raise Fail(problem + ' Нажмите «Войти через Google» ещё раз.')
    agy_mark(home, 'вход по ссылке из панели')
    if sess.get('new'):
        agy_add(sess['name'], sess['label'])
    print(f'{now()} {sess["name"]} «{sess["label"]}»: вход Antigravity ' + ('добавлен' if sess.get('new') else 'обновлён'),
          flush=True)
    respond(rid, ok=True, name=sess['name'], label=sess['label'], again=not sess.get('new'), engine='agy')


OPS = {'claude_start': op_claude_start, 'claude_code': op_claude_code, 'claude_token': op_claude_token,
       'claude_cancel': op_claude_cancel,
       'claude_disable': op_claude_remove,
       'claude_enable': lambda rid, d: op_claude_switch(rid, d, True),
       'claude_rename': op_claude_rename}


def handle(rid, data):
    try:
        OPS[data['op']](rid, data)
    except Fail as e:
        respond(rid, ok=False, error=str(e))
    except Exception as e:  # noqa: BLE001 — в ответ панели без токенов
        print(f'{now()} {rid} {data.get("op")}: {traceback.format_exc()[-1500:]}', flush=True)
        respond(rid, ok=False, error=f'Сбой службы подключений ({type(e).__name__}) — попробуйте ещё раз.')


def take(path):
    """Заявка панели: обычный файл пользователя factory, имя — uuid, до 16 КБ; читается и сразу удаляется."""
    st = path.lstat()
    rid = path.name[:-len('.request')]
    ok = (REQUEST.fullmatch(rid) and not path.is_symlink() and path.is_file() and st.st_uid == F.pw_uid
          and st.st_size <= 16384)
    try:
        data = json.loads(path.read_text(encoding='utf-8')) if ok else None
    except (OSError, ValueError):
        data = None
    path.unlink(missing_ok=True)
    if not isinstance(data, dict) or data.get('op') not in OPS:
        if REQUEST.fullmatch(rid):
            respond(rid, ok=False, error='Неизвестная заявка.')
        return None
    return rid, data


def tidy():
    for sid, sess in list(SESSIONS.items()):
        if time.time() - sess['at'] > SESSION_TTL:
            SESSIONS.pop(sid, None)
            close(sess)
    for f in DIR.glob('*.response'):
        try:
            if time.time() - f.stat().st_mtime > 86400:
                f.unlink()
        except OSError:
            pass


def main():
    DIR.mkdir(parents=True, exist_ok=True)
    os.chown(DIR, F.pw_uid, F.pw_gid)
    os.chmod(DIR, 0o700)
    print(f'{now()} vf-claude-connect: жду заявки в {DIR}', flush=True)
    last = 0.0
    while True:
        for path in sorted(DIR.glob('*.request')):
            got = take(path)
            if got:
                print(f'{now()} {got[0]} {got[1]["op"]}', flush=True)
                threading.Thread(target=handle, args=got, daemon=True).start()
        if time.time() - last > 30:
            tidy()
            last = time.time()
        time.sleep(1)


if __name__ == '__main__':
    main()
