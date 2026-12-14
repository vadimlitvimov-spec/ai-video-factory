#!/usr/bin/python3
"""Telegram side of the donor feed (owner 2026-10-18): sends the night's cards (feed.py) to the owner and runs the
buttons. «🎬 В работу» starts an own-broll order, «🖼 Карусель» a carousel order — the same launchers the panel and
the account network use; the donor is then marked used in the network registry, so the network never takes it again.
One long-polling process: the bot (@your_factory_bot, the network's notifications) has no webhook, and the network
only sends. Only the owner's chat is served. Root (the launchers need it), group factory.

  feed_bot.py            run (systemd donor-feed-bot.service)
  feed_bot.py send DAY   send a day's cards now (tests)
  feed_bot.py on-stop    ExecStopPost of the service: tells the owner the watchdog restarted the bot
"""
import concurrent.futures as cf
import faulthandler
import grp
import json
import os
import pwd
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import feed as F  # noqa: E402

TOKEN_FILE = Path('/var/lib/video-factory/telegram-bot.token')
CHAT_FILE = Path('/var/lib/video-factory/network-secrets/telegram.json')
OBR = '/usr/local/bin/own-broll'
CAROUSEL = '/opt/video-factory-carousel/bin/carousel'
DONORS = Path('/srv/video-factory/projects/carousel-donors')
REELS = Path('/srv/video-factory/projects/own-broll-mode/ig-donors')   # obr.IG_DONORS: reels for own-broll
STATE = F.ROOT / 'bot-state.json'
LOGF = F.ROOT / 'bot.log'
INBOX = F.ROOT / 'inbox.jsonl'
LATE_ALERT = (7, 10)            # МСК: no cards for today by then -> one warning
POOL = cf.ThreadPoolExecutor(2)
NET_ACCOUNTS = Path('/srv/video-factory/network/accounts.json')
NET_MARKS_EVERY = 600           # s: cards the network took get «🤖 Взяла сеть»
_net_marks_at = 0.0
WATCHDOG_ALERT_EVERY = 6 * 3600   # s: a bot that hangs again after each restart writes once in this time
# owner 20.11: his own link to a video (not a forward) goes to the panel's «База доноров» as passed (on_links). One
# worker, off the main loop: reading a link's length (yt-dlp, Apify) takes up to minutes, the watchdog wants the loop
NETWORK_CODE = '/opt/video-factory-network'
PANEL_CODE = '/opt/video-factory/app'
LINKS = cf.ThreadPoolExecutor(1)
LINK = re.compile(r'(?:https?://)?(?:www\.|m\.)?(?:youtube\.com|youtu\.be|instagram\.com)/[^\s<>"\'«»]+', re.I)

# 18.10: from the server an IPv6 connect to api.telegram.org can hang in SYN-SENT until the timeout (a minute per
# request, a card batch stalled) — Telegram over IPv4 only
_getaddrinfo = socket.getaddrinfo


def _ipv4_first(host, *args, **kwargs):
    res = _getaddrinfo(host, *args, **kwargs)
    return [r for r in res if r[0] == socket.AF_INET] or res


socket.getaddrinfo = _ipv4_first


def log(msg):
    line = f'{F.utc()} {msg}'
    print(line, flush=True)
    with LOGF.open('a', encoding='utf-8') as f:
        f.write(line + '\n')


def heartbeat():
    """The main loop is alive (WatchdogSec, donor-feed-bot.service.d/watchdog.conf; owner 2026-11-01: a hang in
    card_text ate a core for 54 hours and nobody saw it — a hang is no crash, Restart= does not react). Called from
    the main thread only: every step between two calls must stay well under WatchdogSec."""
    addr = os.environ.get('NOTIFY_SOCKET')
    if not addr:   # by hand: `feed_bot.py send DAY`
        return
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(b'WATCHDOG=1', addr)
    except OSError as e:
        log(f'watchdog: {type(e).__name__}')


def token():
    return TOKEN_FILE.read_text(encoding='utf-8').strip()


def chat_id():
    return int(json.loads(CHAT_FILE.read_text(encoding='utf-8'))['chat_id'])


def api(method, payload=None, files=None, timeout=60):
    """The only HTTP boundary. Never put its URL or exception text with the URL into a log."""
    url = f'https://api.telegram.org/bot{token()}/{method}'
    if files:
        boundary = uuid.uuid4().hex
        body = b''
        for k, v in (payload or {}).items():
            v = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
            body += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, path in files.items():
            body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{Path(path).name}"\r\n'
                     'Content-Type: image/jpeg\r\n\r\n').encode() + Path(path).read_bytes() + b'\r\n'
        body += f'--{boundary}--\r\n'.encode()
        req = urllib.request.Request(url, data=body, headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
    else:
        req = urllib.request.Request(url, data=json.dumps(payload or {}, ensure_ascii=False).encode(),
                                     headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read())
        except ValueError:
            data = {'ok': False, 'description': f'HTTP {e.code}'}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        data = {'ok': False, 'description': type(e).__name__}
    if not data.get('ok'):
        raise RuntimeError(f"Telegram {method}: {str(data.get('description'))[:200]}")
    return data['result']


def load_state():
    return F.S.load(STATE, {}) or {}


def save_state(st):
    F.S.dump(STATE, st)


# ---------- cards ----------

def num(x):
    return f'{int(x or 0):,}'.replace(',', ' ')


def age_text(ts):
    d = (time.time() - (ts or time.time())) / 86400
    return 'сегодня' if d < 1 else f'{int(d)} дн. назад'


def card_text(it):
    card = json.loads(it['card'] or '{}')
    extra = json.loads(it['extra'] or '{}')
    video = it['kind'] == 'video'
    plat = 'YouTube' if it['platform'] == 'yt' else 'Instagram'
    flags = (' · рус.' if it['lang'] == 'ru' else '') + (' · возможно' if card.get('verdict') == 'maybe' else '')
    outside = it['origin'] in ('discover', 'hashtag')
    head = f"{'🎬' if video else '🖼'} {it['rank']}. {'Ролик' if video else 'Карусель'} · {plat} · {it['author']}{flags}"
    # 25.11: a card from a trusted channel has no ratio (None) — the norm piece is left out, the card still goes
    norm = ('' if it['ratio'] is None else f" · ×{it['ratio']:.1f} к норме автора"
            if not outside or it['median_views'] or it['median_likes'] else ' · автор вне списка')
    if video:
        nums = f"👁 {num(it['views'])} · ❤ {num(it['likes'])}{norm} · {age_text(it['published'])}"
        if it['duration']:
            nums += f" · {int(it['duration'])} с"
    else:
        slides = len(extra.get('slides') or []) or 1
        nums = f"❤ {num(it['likes'])} · 💬 {num(it['comments'])} · {slides} сл.{norm} · {age_text(it['published'])}"
    lines = [head, f"<b>{esc(card.get('topic'))}</b>", nums]
    if F.pain(card):   # owner 05.11: the mass pain first — seen at a glance
        kind = F.PAIN_KINDS.get(card.get('pain_kind') or '', '')
        lines.append(f"🔥 Боль {F.pain(card)}/2" + (f" · {esc(kind)}" if kind and kind != 'нет' else '')
                     + (f": {esc(card['pain_line'])}" if (card.get('pain_line') or '').strip() else ''))
    elif 'pain' in (card.get('points') or {}):
        lines.append('Без массовой боли')
    if (card.get('solution_line') or '').strip():   # owner 05.11: «какая боль и какое решение»
        lines.append(f"💡 Решение: {esc(card['solution_line'])}")
    if card.get('angle'):   # owner 26.11 «Да, размечай»: the topic's angle, who gets the first phrase, the core
        lines.append(f"🧭 Угол: {esc(F.ANGLE_NAMES.get(card['angle'], card['angle']))}"
                     + (' — слабый угол' if card['angle'] in getattr(F, 'ANGLE_WEAK', ()) else '')
                     + (f" · вход {card['entry']}/2" if isinstance(card.get('entry'), int) else '')
                     + (f" · ядро: {esc(card['core'])}" if (card.get('core') or '').strip() else ''))
    # the picture check (owner 2026-10-21), off since 05.11 (feed.PICTURE_CHECK): no line for an unchecked picture
    if video and card.get('visual') and card['visual'].get('verdict') not in ('off', None):
        lines.append(esc(F.V.line(card['visual'])))
        if card['visual'].get('summary'):
            lines.append(f"На экране: {esc(card['visual']['summary'])}")
    if card.get('points'):   # admission + points (owner 2026-10-23); pain counts twice since 05.11
        p = card['points']
        ts = card.get('text_score') or 0
        script = 2 if ts >= 4 else 1 if ts == 3 else 0
        # owner 19.11: + «сохранят» and «интерес» — of 22 (cards screened before keep their 18)
        new = 'save' in p
        lines.append(f"📊 {card.get('total', 0)}/{22 if new else 18}: боль {p.get('pain', 0)}×2 · задача {p.get('task', 0)} · "
                     f"якорь {p.get('anchor', 0)} · подача {p.get('format', 0)} · довод {p.get('proof', 0)} · "
                     f"подарок {p.get('gift', 0)} · "
                     + (f"сохранят {p.get('save', 0)} · интерес {p.get('interest', 0)} · " if new else '')
                     + f"сценарий {script} · волна {card.get('wave', 0)}")
    lines += [f"Крючок: {esc(card.get('hook'))}", f"Почему: {esc(card.get('why'))}"]
    why = len(lines) - 1
    if (card.get('gift_idea') or '').strip():
        lines.append(f"🎁 Подарок: {esc(card['gift_idea'])}")
    # no «Риски» line (owner 2026-10-18: «зачем он мне»): serious minuses are already in the verdict, small gaps
    # are the scriptwriter's job
    if (card.get('duplicate_of') or '').strip():   # owner 06.11: no longer a skip, the owner sees it
        lines.append(f"⚠️ Уже было в сети: {esc(card['duplicate_of'])}")
    if (card.get('ru_copy') or '').strip():
        lines.append(f"⚠️ Уже на русском: {esc(card['ru_copy'])}")
    copies = json.loads(it['copies'] or '[]')
    if copies:
        lines.append(f'Тот же сценарий ещё у {len(copies)} авторов')
    if it['platform'] == 'ig' and video:
        lines.append(f"YouTube-копия: {it['yt_copy']}" if it['yt_copy'] else
                     'Только в Instagram: ролик соберём из видео рилса')
    if outside:
        lines.append('Найден поиском вне нашего списка')
    lines.append(it['url'])
    text = '\n'.join(lines)
    while len(text) > 1000:   # a photo caption holds 1024; the longest line goes first, the last one (the link) stays
        room = [i for i in range(why, len(lines) - 1) if len(lines[i]) > 61]
        if not room:
            break
        i = max(room, key=lambda i: len(lines[i]))
        lines[i] = lines[i][:max(60, len(lines[i]) - (len(text) - 990))].rstrip() + '…'
        text = '\n'.join(lines)
    return text[:1020]


def esc(s):
    return (s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def keyboard(it):
    n = it['n']
    if it['kind'] == 'carousel':
        row = [{'text': '🖼 В работу', 'callback_data': f'f:c:{n}'}]
    elif it['platform'] == 'yt':
        row = [{'text': '🎬 В работу', 'callback_data': f'f:v:{n}'}, {'text': '🖼 Карусель', 'callback_data': f'f:c:{n}'}]
    else:   # a reel: from its YouTube copy if there is one, else (since 18.10) from the reel itself — reel_donor
        row = [{'text': '🎬 В работу', 'callback_data': f'f:v:{n}'}]
    return {'inline_keyboard': [row, [{'text': '✖ Пропустить', 'callback_data': f'f:s:{n}'}]] if row else
            [[{'text': '✖ Пропустить', 'callback_data': f'f:s:{n}'}]]}


def cover(it):
    p = F.ROOT / 'days' / (it['day'] or '') / 'material' / it['pid'] / 'cover.jpg'
    return p if p.is_file() and p.stat().st_size > 2000 else None


def header(conn, day):
    d = conn.execute('SELECT * FROM days WHERE day=?', (day,)).fetchone()
    s = json.loads(d['summary'] or '{}')
    dt = datetime.strptime(day, '%Y-%m-%d')
    lines = [f"<b>Доноры на {dt.day} {['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'][dt.month - 1]}</b>: "
             f"{s.get('picked', 0)} карточек — роликов {s.get('picked_video', 0)}, каруселей {s.get('picked_carousel', 0)}."]
    lines.append(f"Отсмотрено агентами {s.get('screened', 0)} из {s.get('candidates', 0)} выше нормы автора; "
                 f"YouTube {s.get('yt_channels', 0)} каналов + поиск, Instagram {s.get('ig_accounts', 0)} аккаунтов.")
    v = s.get('visual') or {}
    if sum(v.values()):
        lines.append(f"Картинка роликов: 🟢 {v.get('green', 0)} · 🟡 {v.get('yellow', 0)} · 🔴 {v.get('red', 0)} — "
                     'красных не присылаю.')
    # this run's funnel (owner 2026-10-23): why the rest did not come
    f = dict(s.get('funnel') or {})
    f.pop('red', None)
    robots = (s.get('select') or {}).get('роботы', 0)
    names = {'news': 'новости', 'narrow': 'узкое', 'lifestyle': 'лайфстайл', 'not_doable': 'не повторить',
             'ad': 'реклама', 'personal': 'про автора', 'robot': 'роботы', 'other': 'другое', 'copy': 'копии',
             'done': 'уже делали', 'low': 'мало баллов'}
    drop = [f'{names.get(k, k)} {n}' for k, n in sorted(f.items(), key=lambda x: -x[1])]
    if s.get('dup'):
        drop.append(f"повтор темы {s['dup']}")
    if robots:
        drop.append(f'роботы до проверки {robots}')
    if drop:
        lines.append('Не прислал: ' + ', '.join(drop) + '.')
    if s.get('joined'):
        lines.append('В список вошли новые авторы: ' + ', '.join(s['joined'][:10]))
    if s.get('ig_skipped'):
        lines.append('Instagram: ' + '; '.join(s['ig_skipped'])[:300])
    if s.get('errors'):
        lines.append('Не сработали шаги: ' + ', '.join(s['errors']))
    if s.get('apify_used') is not None:
        lines.append(f"Apify за месяц: ${s['apify_used']:.2f} из ${F.APIFY_LIMIT:.0f}.")
    if s.get('picked', 0) < F.PICK_MIN:
        lines.append('Сильных находок сегодня меньше 20 — мусор не добавлял.')
    return '\n'.join(lines)


def send_day(conn, day):
    chat = chat_id()
    d = conn.execute('SELECT * FROM days WHERE day=?', (day,)).fetchone()
    if not d['header_msg']:
        m = api('sendMessage', {'chat_id': chat, 'text': header(conn, day), 'parse_mode': 'HTML',
                                'disable_notification': True, 'disable_web_page_preview': True})
        conn.execute('UPDATE days SET header_msg=? WHERE day=?', (m['message_id'], day))
    items = conn.execute("SELECT * FROM items WHERE state='ready' AND day=? AND msg_id IS NULL ORDER BY rank",
                         (day,)).fetchall()
    for it in items:
        heartbeat()
        text, kb, pic = card_text(it), keyboard(it), cover(it)
        try:
            if pic:
                m = api('sendPhoto', {'chat_id': chat, 'caption': text, 'parse_mode': 'HTML', 'reply_markup': kb,
                                      'disable_notification': True}, files={'photo': pic})
            else:
                m = api('sendMessage', {'chat_id': chat, 'text': text, 'parse_mode': 'HTML', 'reply_markup': kb,
                                        'disable_notification': True})
        except RuntimeError as e:
            log(f"{it['key']}: не отправилась ({e})")
            continue
        conn.execute("UPDATE items SET state='sent', msg_id=?, msg_photo=?, msg_text=? WHERE key=?",
                     (m['message_id'], 1 if pic else 0, text, it['key']))
        time.sleep(1.2)
    conn.execute("UPDATE days SET state='sent' WHERE day=? AND NOT EXISTS (SELECT 1 FROM items WHERE day=? AND "
                 "state='ready' AND msg_id IS NULL)", (day, day))
    log(f'{day}: отправлено {len(items)} карточек')


def outbox(conn):
    for d in conn.execute("SELECT day FROM days WHERE state='ready' ORDER BY day").fetchall():
        send_day(conn, d['day'])
    for d in conn.execute("SELECT day, error FROM days WHERE state='failed' AND notified=0").fetchall():
        api('sendMessage', {'chat_id': chat_id(), 'text': f"⚠️ Подбор доноров на {d['day']} не сработал. "
                            'Посмотрю журнал: /srv/video-factory/projects/donor-scout/feed/days/' + d['day']})
        conn.execute('UPDATE days SET notified=1 WHERE day=?', (d['day'],))
    global _net_marks_at
    if time.time() - _net_marks_at > NET_MARKS_EVERY:
        _net_marks_at = time.time()
        net_marks(conn)
    now = datetime.now(F.MSK)
    day = now.strftime('%Y-%m-%d')
    st = load_state()
    if (now.hour, now.minute) >= LATE_ALERT and st.get('late_alert') != day and F.due(day):   # every other day
        d = conn.execute('SELECT state FROM days WHERE day=?', (day,)).fetchone()
        if not d or d['state'] == 'running':
            api('sendMessage', {'chat_id': chat_id(), 'text': '⚠️ Карточки доноров на сегодня ещё не готовы: '
                                + ('подбор идёт дольше обычного.' if d else 'ночной подбор не запускался.')})
        st['late_alert'] = day
        save_state(st)


# ---------- the account network (owner 2026-10-23: it takes its donors from this feed) ----------

def network_release(key):
    """The network's live release of this donor (its variant included) or None."""
    try:
        c = sqlite3.connect(f'file:{F.NET_DB}?mode=ro', uri=True, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            row = c.execute("SELECT account, date, kind FROM releases WHERE donor_id IN (?, ?) AND state NOT IN "
                            "('skipped','failed') ORDER BY date LIMIT 1", (key, key + '#v2')).fetchone()
        finally:
            c.close()
    except sqlite3.Error:
        return None
    if not row:
        return None
    try:
        cards = json.loads(NET_ACCOUNTS.read_text(encoding='utf-8')).get('accounts') or []
    except (OSError, ValueError):
        cards = []
    nick = next((c.get('nick') for c in cards if c.get('id') == row['account']), None) or row['account']
    return {**dict(row), 'nick': nick.lstrip('@')}


def net_line(rel):
    when = datetime.strptime(rel['date'], '%Y-%m-%d').strftime('%d.%m')
    return f"🤖 Взяла сеть: @{rel['nick']} · {'карусель' if rel['kind'] == 'carousel' else 'ролик'} {when}"


def net_marks(conn):
    """Cards the network planned get its line and lose the buttons (a second order would repeat the donor)."""
    since = (datetime.now(F.MSK) - timedelta(days=14)).strftime('%Y-%m-%d')
    for it in conn.execute("SELECT * FROM items WHERE state='sent' AND msg_id IS NOT NULL AND day>=?", (since,)).fetchall():
        heartbeat()
        rel = network_release(it['key'])
        if not rel:
            continue
        conn.execute("UPDATE items SET state='net', acted=? WHERE key=? AND state='sent'", (F.utc(), it['key']))
        try:
            edit(it, net_line(rel))
        except RuntimeError as e:
            log(f"{it['key']}: пометка «взяла сеть» не вышла: {e}")
        log(f"{it['key']}: взяла сеть ({rel['account']}, {rel['date']})")


# ---------- buttons ----------

def edit(it, status, keep_keyboard=False):
    chat = chat_id()
    text = (it['msg_text'] or card_text(it))
    text = (text if len(text) + len(status) < 1020 else text[:1015 - len(status)] + '…') + '\n\n' + status
    payload = {'chat_id': chat, 'message_id': it['msg_id'], 'parse_mode': 'HTML',
               'reply_markup': keyboard(it) if keep_keyboard else {'inline_keyboard': []}}
    if it['msg_photo']:
        api('editMessageCaption', {**payload, 'caption': text})
    else:
        api('editMessageText', {**payload, 'text': text})


def launcher(args, timeout):
    p = subprocess.run(args, input='', capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    try:
        answer = json.loads(p.stdout)
    except ValueError:
        tail = [l for l in (p.stdout + p.stderr).splitlines() if l.strip()]
        raise RuntimeError((tail[-1] if tail else f'код {p.returncode}')[:300]) from None
    if p.returncode or answer.get('ok') is False or not answer.get('slug'):
        raise RuntimeError(str(answer.get('error') or f'код {p.returncode}')[:300])
    return answer['slug']


def chown_factory(path):
    uid, gid = pwd.getpwnam('factory').pw_uid, grp.getgrnam('factory').gr_gid
    for p in [path, *path.rglob('*')]:
        os.chown(p, uid, gid)


def carousel_donor(it):
    """The carousel mode reuses carousel-donors/<code>/ (meta.json + slide-NN.jpg, ig_fetch.py's layout): fill it
    from the slides the screening downloaded, so the order needs no Instagram login."""
    code = it['pid']
    dest = DONORS / code
    if (dest / 'meta.json').is_file():
        return
    extra = json.loads(it['extra'] or '{}')
    src = F.ROOT / 'days' / (it['day'] or '') / 'material' / code
    slides = extra.get('slides') or [{'url': extra.get('cover_url'), 'video': False}]
    tmp = DONORS / f'.{code}.tmp'
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    files = []
    for i, s in enumerate(slides, 1):
        name = f'slide-{i:02d}.jpg'
        if (src / name).is_file():
            shutil.copy(src / name, tmp / name)
        elif s.get('url'):
            req = urllib.request.Request(s['url'], headers={'User-Agent': 'Mozilla/5.0'})
            (tmp / name).write_bytes(urllib.request.urlopen(req, timeout=60).read())
        else:
            continue
        files.append({'file': name, 'w': s.get('w'), 'h': s.get('h'), 'video': bool(s.get('video'))})
    if not files:
        shutil.rmtree(tmp, ignore_errors=True)
        raise RuntimeError('слайды карусели не скачались')
    meta = {'code': code, 'url': f'https://www.instagram.com/p/{code}/', 'author': it['author'],
            'taken_at': int(it['published'] or 0), 'likes': it['likes'], 'comments': it['comments'],
            'caption': it['caption'] or '', 'slides': files, 'source': 'apify (бот доноров)'}
    (tmp / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    chown_factory(tmp)
    os.chmod(tmp, 0o755)
    tmp.rename(dest)


def reel_donor(it):
    """own-broll takes a reel from REELS/<code>/ (obr init/acquire): the video the screening downloaded — Apify's link
    expires within days — and the card's data. Root-owned, read-only for the agents (group factory)."""
    code = it['pid']
    dest = REELS / code
    if (dest / 'reel.mp4').is_file() and (dest / 'meta.json').is_file():
        return
    gid = grp.getgrnam('factory').gr_gid
    REELS.mkdir(parents=True, exist_ok=True)
    os.chown(REELS, 0, gid)
    os.chmod(REELS, 0o750)
    tmp = REELS / f'.{code}.tmp'
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        found = sorted((F.ROOT / 'days').glob(f'*/material/{code}/reel.mp4'), key=lambda p: p.stat().st_mtime)
        if found and found[-1].stat().st_size > 10000:
            shutil.copyfile(found[-1], tmp / 'reel.mp4')
        else:
            link = json.loads(it['extra'] or '{}').get('video_url')
            if not link:
                raise RuntimeError('видео рилса не найдено')
            try:
                req = urllib.request.Request(link, headers={'User-Agent': 'Mozilla/5.0'})
                (tmp / 'reel.mp4').write_bytes(urllib.request.urlopen(req, timeout=120).read())
            except (urllib.error.URLError, OSError):
                raise RuntimeError('видео рилса не скачалось: ссылка Apify устарела') from None
        # 25.11: Apify's link is sometimes the video-only stream — 3 donors went to orders silent, the script review
        # stopped without a transcript. The same fix as the screening (feed.reel_audio): fetch the audio and mux it in.
        F.reel_audio(tmp / 'reel.mp4', f'https://www.instagram.com/reel/{code}/')
        meta = {'code': code, 'url': f'https://www.instagram.com/reel/{code}/', 'author': it['author'],
                'taken_at': int(it['published'] or 0), 'views': it['views'], 'likes': it['likes'],
                'comments': it['comments'], 'duration': it['duration'], 'lang': it['lang'],
                'caption': it['caption'] or '', 'source': 'apify (бот доноров)'}
        (tmp / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
        for p in (tmp, tmp / 'reel.mp4', tmp / 'meta.json'):
            os.chown(p, 0, gid)
            os.chmod(p, 0o750 if p == tmp else 0o640)
        shutil.rmtree(dest, ignore_errors=True)
        tmp.rename(dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def mark_network(it, kind, slug, url):
    try:
        sys.path.insert(0, '/opt/video-factory-network')
        from network import registry
        registry.upsert_donor({'id': it['key'], 'url': url, 'platform': 'youtube' if it['platform'] == 'yt' else 'instagram',
                               'kind': kind, 'channel': it['author'], 'lang': it['lang'], 'title': it['title'],
                               'published_at': datetime.fromtimestamp(it['published'] or 0, timezone.utc)
                               .strftime('%Y-%m-%dT%H:%M:%SZ')})
        registry.set_donor(it['key'], status='used', used_by=f'feed:{slug}', note='владелец взял из бота доноров')
    except Exception as e:  # noqa: BLE001 — the order is running; the network mark is a courtesy
        log(f"{it['key']}: пометка в сети не вышла: {str(e)[:200]}")


def start(it, action):
    if action == 'v':
        url = it['url'] if it['platform'] == 'yt' else it['yt_copy']   # a reel's YouTube copy is 1080p
        if not url:
            if it['kind'] != 'video':
                raise RuntimeError('ролик из карусели не делается')
            reel_donor(it)
            url = f"https://www.instagram.com/reel/{it['pid']}/"
        return 'video', launcher([OBR, 'start', '--url', url], 300), url
    if it['platform'] == 'ig':
        if it['kind'] != 'carousel':
            raise RuntimeError('карусель из рилса не делается')
        carousel_donor(it)
        url = f"https://www.instagram.com/p/{it['pid']}/"
    else:
        url = it['url']
    return 'carousel', launcher([CAROUSEL, 'start', url], 900), url


HOT_VOTE = re.compile(r'h:([yni]):(\d{8}-\d{4})')


def hot_keyboard(pid, vote=None, when=None):
    """The «Форсится» preview's buttons (owner 01.12: «палец вверх, палец вниз — прошёл, не прошёл»)."""
    if vote == 'yes':
        label = f'✅ В пуле — выйдет {when}' if str(when or '').startswith('~') else '✅ В пуле (12 / 16 / 20)'
        return {'inline_keyboard': [[{'text': label, 'callback_data': f'h:i:{pid}'}],
                                    [{'text': '👎 Передумал', 'callback_data': f'h:n:{pid}'}]]}
    if vote == 'no':
        return {'inline_keyboard': [[{'text': '❌ Не прошёл', 'callback_data': f'h:i:{pid}'}],
                                    [{'text': '👍 Всё-таки прошёл', 'callback_data': f'h:y:{pid}'}]]}
    return {'inline_keyboard': [[{'text': '👍 Прошёл', 'callback_data': f'h:y:{pid}'},
                                 {'text': '👎 Не прошёл', 'callback_data': f'h:n:{pid}'}]]}


def on_hot_vote(cb, action, pid):
    """👍: approved, into the next free channel time; 👎: off the choice (`net channel hot-vote`)."""
    msg = cb.get('message') or {}
    if action == 'i':
        api('answerCallbackQuery', {'callback_query_id': cb['id']})
        return
    try:  # a click that waited (the bot restarting) is too old to answer — the vote still counts
        api('answerCallbackQuery', {'callback_query_id': cb['id'], 'text': 'Записываю…'})
    except RuntimeError as e:
        log(f'канал {pid}: ответ на нажатие не ушёл: {e}')
    r = subprocess.run(['/usr/local/sbin/net', 'channel', 'hot-vote', pid, 'yes' if action == 'y' else 'no'],
                       capture_output=True, text=True, timeout=180)
    try:
        d = json.loads(r.stdout or '{}')
    except ValueError:
        d = {'ok': False, 'error': (r.stderr or r.stdout or '')[-200:]}
    log(f"канал {pid}: {'👍' if action == 'y' else '👎'} → {d.get('when') or d.get('error') or d.get('vote')}")
    if not d.get('ok'):
        api('sendMessage', {'chat_id': chat_id(), 'text': f"Не записала: {d.get('error') or 'ошибка'}",
                            'reply_parameters': {'message_id': msg.get('message_id')}})
        return
    if d.get('vote') == 'no':
        ids = list(dict.fromkeys([i for i in [*(d.get('delete_ids') or []), msg.get('message_id')] if isinstance(i, int)]))
        deleted = 0
        if ids:
            try:
                api('deleteMessages', {'chat_id': chat_id(), 'message_ids': ids})
                deleted = len(ids)
            except RuntimeError:
                for mid in ids:
                    try:
                        api('deleteMessage', {'chat_id': chat_id(), 'message_id': mid})
                        deleted += 1
                    except RuntimeError:
                        pass
        if deleted:
            return
    api('editMessageReplyMarkup', {'chat_id': chat_id(), 'message_id': msg.get('message_id'),
                                   'reply_markup': hot_keyboard(pid, d.get('vote'), d.get('when'))})


def on_button(cb):
    hv = HOT_VOTE.fullmatch(cb.get('data') or '')
    if hv:
        msg = cb.get('message') or {}
        if (msg.get('chat') or {}).get('id') != chat_id() or (cb.get('from') or {}).get('id') != chat_id():
            api('answerCallbackQuery', {'callback_query_id': cb['id']})
            return
        try:
            on_hot_vote(cb, hv.group(1), hv.group(2))
        except Exception:  # noqa: BLE001
            log('кнопка канала: ' + traceback.format_exc()[-800:])
        return
    conn = F.connect()
    try:
        m = re.fullmatch(r'f:([vcs]):(\d{1,7})', cb.get('data') or '')
        msg = cb.get('message') or {}
        if not m or (msg.get('chat') or {}).get('id') != chat_id() or (cb.get('from') or {}).get('id') != chat_id():
            api('answerCallbackQuery', {'callback_query_id': cb['id']})
            return
        action, n = m.group(1), int(m.group(2))
        it = conn.execute('SELECT * FROM items WHERE n=?', (n,)).fetchone()
        if not it or it['msg_id'] != msg.get('message_id'):
            api('answerCallbackQuery', {'callback_query_id': cb['id'], 'text': 'Карточка устарела'})
            return
        if it['state'] in ('taken', 'starting'):
            api('answerCallbackQuery', {'callback_query_id': cb['id'],
                                        'text': f"Уже в работе: {it['order_slug'] or 'запускается'}"})
            return
        rel = network_release(it['key']) if action != 's' else None
        if rel or it['state'] == 'net':
            api('answerCallbackQuery', {'callback_query_id': cb['id'], 'text': 'Этого донора уже взяла сеть'})
            if rel and it['state'] != 'net':
                conn.execute("UPDATE items SET state='net', acted=? WHERE key=?", (F.utc(), it['key']))
                edit(it, net_line(rel))
            return
        if action == 's':
            conn.execute("UPDATE items SET state='skipped', acted=? WHERE key=?", (F.utc(), it['key']))
            api('answerCallbackQuery', {'callback_query_id': cb['id'], 'text': 'Пропущено'})
            edit(it, '✖ Пропущено')
            return
        conn.execute("UPDATE items SET state='starting', acted=? WHERE key=? AND state IN ('sent','skipped')",
                     (F.utc(), it['key']))
        if conn.execute('SELECT changes()').fetchone()[0] != 1:
            api('answerCallbackQuery', {'callback_query_id': cb['id'], 'text': 'Уже запускается'})
            return
        api('answerCallbackQuery', {'callback_query_id': cb['id'], 'text': 'Запускаю…'})
        edit(it, '⏳ Запускаю ' + ('ролик…' if action == 'v' else 'карусель…'))
        try:
            kind, slug, url = start(it, action)
        except Exception as e:  # noqa: BLE001
            err = str(e)[:300]
            conn.execute("UPDATE items SET state='sent', order_error=? WHERE key=?", (err, it['key']))
            log(f"{it['key']}: запуск {action} не вышел: {err}")
            edit(conn.execute('SELECT * FROM items WHERE key=?', (it['key'],)).fetchone(),
                 f'❌ Не запустилось: {esc(err)}', keep_keyboard=True)
            return
        conn.execute("UPDATE items SET state='taken', order_slug=?, order_kind=?, order_error=NULL WHERE key=?",
                     (slug, kind, it['key']))
        log(f"{it['key']}: {kind} → заказ {slug}")
        mark_network(it, kind, slug, url)
        edit(it, f"✅ В работе: {'ролик' if kind == 'video' else 'карусель'} · заказ {slug}")
    except Exception:  # noqa: BLE001
        log('кнопка: ' + traceback.format_exc()[-800:])
    finally:
        conn.close()


# ---------- the owner's links to «База доноров» (owner 2026-11-20: «отправлять ссылки на ролики боту, чтобы они сразу
# попадали в базу доноров как прошедшие проверку») ----------

def _code_paths():
    for path in (NETWORK_CODE, PANEL_CODE):
        if path not in sys.path:
            sys.path.append(path)


def _base():
    """The panel's «База доноров» (controlroom.network.donors_view): the same add / «Прошёл» / «Вернуть» as its
    buttons; donors.json changes, net-week.path lays the week out at once (planning only — it starts nothing)."""
    _code_paths()
    from controlroom.network import donors_view
    from network import common, donor_feed, manual
    return donors_view, common, donor_feed, manual


def forwarded(msg):
    return any(msg.get(k) for k in ('forward_origin', 'forward_from', 'forward_from_chat', 'forward_sender_name',
                                    'forward_date'))


def video_links(msg):
    """The owner's own message -> ([(link, entry)], other YouTube / Instagram links, its text without the links).
    A forward (Leila's posts, Zhilnikov's gifts) stays for review as before, links or not; entry is manual.parse —
    the base's id scheme; a channel or a profile link is no video."""
    if (msg.get('from') or {}).get('id') != chat_id() or forwarded(msg):
        return [], [], ''
    text = msg.get('text') or msg.get('caption') or ''
    found = LINK.findall(text) + [e['url'] for e in (msg.get('entities') or msg.get('caption_entities') or [])
                                  if e.get('type') == 'text_link' and LINK.match(e.get('url') or '')]
    if not found:
        return [], [], ''
    _code_paths()
    from network import manual
    videos, other, seen = [], [], set()
    for link in found:
        link = link.rstrip('.,;:!?)»')
        try:
            entry = manual.parse(link)
        except ValueError:
            other.append(link)
            continue
        if entry['id'] not in seen:
            seen.add(entry['id'])
            videos.append((link, entry))
    return videos, other, ' '.join(LINK.sub(' ', text).split())


def _panel_file(manual):
    """donors.json is the panel's (user factory, UMask 0077); written by the bot (root) it would stay root's."""
    try:
        pw = pwd.getpwnam('factory')
        os.chown(manual.path(), pw.pw_uid, pw.pw_gid)
        os.chmod(manual.path(), 0o600)
    except OSError as e:
        log(f'donors.json: права панели не вернулись: {type(e).__name__}')


def _feed_row(key):
    conn = F.connect()
    try:
        return conn.execute('SELECT state, duration FROM items WHERE key=?', (key,)).fetchone()
    finally:
        conn.close()


def _secs(value):
    try:
        return float(value) if value and float(value) > 0 else None
    except (TypeError, ValueError):
        return None


def _too_long(length):
    """Owner 26.11: a link over 15 min (the network's donor_feed.MAX_DURATION) is refused — obr takes ≤ 15 min."""
    return (f'✖ Не добавила: ролик {int(length) // 60}:{int(length) % 60:02d} — длиннее 15 минут, цех таких не берёт. '
            'Если это на разбор — кидай ссылку Claude в чат.')


def _about(item):
    """A base card's topic for the reply, and its pain (owner 05.11)."""
    title = item.get('title') or item.get('note')
    pain = f" · 🔥 боль {item['pain']}/2" if item.get('pain') else ''
    return (f'<b>{esc(str(title)[:160])}</b>' if title else '') + pain


def add_link(base, items, link, entry):
    """One link -> its line of the reply. The panel's own paths: a feed card waiting for the check gets «Прошёл»
    (donors_view.approve, a deleted one comes back with it), a skipped or failed one «Вернуть в очередь» (restore,
    passed as well); anything else becomes his own link (donors_view.add) with the «Прошёл» mark. Not a video, a
    video shorter than feed.MIN_DURATION, one the network or the owner already took: refused with the reason."""
    dv, _, donor_feed, manual = base
    key = entry['id']
    item = items.get(key)
    if item and item['status'] == 'network':
        return '↩️ Уже у сети: ' + esc(item['status_text'].removeprefix('Взяла сеть: '))
    row = _feed_row(key)
    if (item and item['status'] == 'owner') or (row and row['state'] == 'taken'):
        return '↩️ Уже в работе: ты взял его из бота кнопкой «В работу».'
    length = _secs((item or {}).get('duration')) or _secs(row['duration'] if row else None)
    if length and length < F.MIN_DURATION:
        return f'✖ Не добавила: ролик {length:.0f} с — короче {F.MIN_DURATION} с, цех таких не берёт.'
    if length and length > donor_feed.MAX_DURATION:
        return _too_long(length)
    if item and item['status'] != 'deleted':
        if item.get('restorable'):
            dv.restore([key])
            _panel_file(manual)
            return '✅ Вернула в очередь сети как «Прошёл»: ' + _about(item)
        if item['source'] == 'manual':
            if key not in manual.approved():
                dv.approve([key])
                _panel_file(manual)
            about = _about(item)
            return f"↩️ Уже в базе — твоя ссылка ({esc(item['status_text'])})" + (f': {about}' if about else '.')
        if item.get('approved'):
            return '↩️ Уже прошёл проверку: ' + _about(item)
        if item.get('approvable'):
            dv.approve([key])
            _panel_file(manual)
            return '✅ Прошёл — карточка ленты: ' + _about(item)
    if item and item['status'] == 'deleted' and item['source'] == 'feed':
        dv.approve([key])
        _panel_file(manual)
        return '✅ Вернула из «Не прошли» как «Прошёл»: ' + _about(item)
    # his own link: the title and length read once here (the network reads them again in donor_feed.sync)
    youtube = entry['platform'] == 'youtube'
    meta = (donor_feed._youtube_meta if youtube else donor_feed._instagram_meta)(entry['url'])
    kind = ((meta.get('ig') or {}).get('type') or '') if not youtube else 'Video'
    if kind and kind != 'Video':
        return '✖ Не добавила: это ' + ('карусель' if kind == 'Sidecar' else 'фото') + ', а не ролик.'
    if not meta and entry['kind'] != 'video':
        return '✖ Не добавила: Instagram не отдал пост — не поняла, ролик ли это. Пришли ссылку вида /reel/….'
    length = _secs(meta.get('duration'))
    if length and length < F.MIN_DURATION:
        return f'✖ Не добавила: ролик {length:.0f} с — короче {F.MIN_DURATION} с, цех таких не берёт.'
    if length and length > donor_feed.MAX_DURATION:
        return _too_long(length)
    added = dv.add({'url': link, 'kind': 'video'})
    dv.approve([added['id']])
    _panel_file(manual)
    bits = (['YouTube' if youtube else 'Instagram'] + ([str(meta['channel'])[:60]] if meta.get('channel') else [])
            + ([f'{length:.0f} с'] if length else []))
    line = '✅ В базе доноров как «Прошёл»' + (f": <b>{esc(str(meta['title'])[:160])}</b>" if meta.get('title') else '')
    line += '\n' + ' · '.join(esc(b) for b in bits)
    if not meta:
        line += '\nДанные ролика не прочитались — длину не проверила.'
    return line


def on_links(msg, videos, reply_id, kept):
    """LINKS' worker (never the main loop: yt-dlp up to 2 min, Apify up to ~5): the links into the base, then the
    «⏳» reply becomes the answer."""
    lines = []
    try:
        base = _base()
        items = {i['id']: i for i in base[0].listing()['items']}
        for n, (link, entry) in enumerate(videos, 1):
            try:
                line = add_link(base, items, link, entry)
            except ValueError as e:   # the panel's own refusals (already taken, the base is full…)
                line = f'✖ Не добавила: {esc(str(e))}'
            except Exception as e:  # noqa: BLE001
                log(f"ссылка {entry['id']}: " + traceback.format_exc()[-800:])
                line = f'❌ Не вышло: {esc(str(e)[:200])}'
            log(f"ссылка владельца {entry['id']}: " + re.sub(r'<[^>]+>', '', line).replace('\n', ' · ')[:200])
            lines.append((f'{n}. ' if len(videos) > 1 else '') + line)
        done = sum(1 for line in lines if '✅' in line)
        if done:
            lines.append(f"Раскладка недели поставит {'их' if done > 1 else 'его'} на свободное место" + (
                '.' if base[1].running() else ' — сеть остановлена, делать не начнёт, пока не включишь.'))
    except Exception as e:  # noqa: BLE001
        log('ссылки: ' + traceback.format_exc()[-800:])
        lines = [f'❌ База доноров не открылась: {esc(str(e)[:200])}. Добавь ссылку в панели.']
    if kept:
        lines.append('Текст сообщения сохранила для разбора.')
    payload = {'chat_id': chat_id(), 'text': '\n\n'.join(lines)[:4000], 'parse_mode': 'HTML',
               'disable_web_page_preview': True}
    try:
        if reply_id is None:
            raise RuntimeError('нет сообщения «⏳»')
        api('editMessageText', {**payload, 'message_id': reply_id})
    except RuntimeError:
        try:
            api('sendMessage', {**payload, 'reply_parameters': {'message_id': msg['message_id']}})
        except RuntimeError as e:
            log(f'ответ на ссылку не ушёл: {e}')


def on_message(msg):
    if (msg.get('chat') or {}).get('id') != chat_id():
        return
    if (msg.get('text') or '').startswith('/start'):
        api('sendMessage', {'chat_id': chat_id(), 'text': 'Через день до 07:00 здесь будут доноры: 15–20 карточек, '
                            'кнопка «В работу» запускает заказ.\nПришли ссылку на ролик YouTube или рилс Instagram — '
                            'добавлю в «Базу доноров» как прошедший проверку.'})
        return
    try:
        videos, other, text = video_links(msg)
    except Exception:  # noqa: BLE001 — kept for review as before
        log('ссылки: ' + traceback.format_exc()[-600:])
        videos, other, text = [], [], ''
    if videos:   # owner 20.11: his own links to the base, not to the inbox
        try:
            reply = api('sendMessage', {'chat_id': chat_id(), 'text': '⏳ Добавляю в базу доноров…',
                                        'reply_parameters': {'message_id': msg['message_id']}})['message_id']
        except RuntimeError as e:
            log(f'ссылка: «⏳» не ушло: {e}')
            reply = None
        kept = len(text.split()) >= 3   # «глянь», «вот», «и» next to a link are no message
        LINKS.submit(on_links, msg, videos, reply, kept)
        if not kept:
            return
    # owner 2026-10-23: forwarded examples (Zhilnikov's gifts) are kept whole — text, links (entities), buttons,
    # photos' file_id — for review; not a command
    with open(INBOX, 'a', encoding='utf-8') as f:
        f.write(json.dumps(msg, ensure_ascii=False) + '\n')
    os.chmod(INBOX, 0o640)
    log(f"входящее сохранено: message {msg.get('message_id')}")
    if videos:   # the words next to his links: kept, on_links says so
        return
    api('sendMessage', {'chat_id': chat_id(), 'text': 'Сохранила для разбора ✅' + (
        '\nЭто ссылка не на ролик — в «Базу доноров» не добавляла.' if other else ''),
                        'reply_parameters': {'message_id': msg['message_id']}})


def run():
    st = load_state()
    log('бот доноров запущен')
    last_outbox = 0
    while True:
        heartbeat()
        try:
            updates = api('getUpdates', {'offset': st.get('offset', 0), 'timeout': 25,
                                         'allowed_updates': ['callback_query', 'message']}, timeout=40)
        except RuntimeError as e:
            log(f'getUpdates: {e}')
            time.sleep(15)
            updates = []
        for u in updates:
            heartbeat()
            st['offset'] = u['update_id'] + 1
            if u.get('callback_query'):
                POOL.submit(on_button, u['callback_query'])
            elif u.get('message'):
                try:
                    on_message(u['message'])
                except RuntimeError as e:
                    log(f'сообщение: {e}')
        if updates:
            st2 = load_state()
            st2['offset'] = st['offset']
            save_state(st2)
            st = st2
        if time.time() - last_outbox > 20:
            last_outbox = time.time()
            conn = F.connect()
            try:
                outbox(conn)
            except Exception:  # noqa: BLE001
                log('отправка: ' + traceback.format_exc()[-800:])
            finally:
                conn.close()
            st = load_state() | {'offset': st.get('offset', 0)}


def on_stop():
    """systemd restarts a hung bot by itself, the owner still has to hear about it: the alert inside the bot would
    hang together with it."""
    if os.environ.get('SERVICE_RESULT') != 'watchdog':
        return
    st = load_state()
    if time.time() - st.get('watchdog_alert', 0) < WATCHDOG_ALERT_EVERY:
        return
    api('sendMessage', {'chat_id': chat_id(), 'text': '⚠️ Бот доноров завис, сторож его перезапустил. Место '
                        'зависания в журнале: journalctl -u donor-feed-bot.service'}, timeout=20)
    st['watchdog_alert'] = time.time()
    save_state(st)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == 'send':
        conn = F.connect()
        send_day(conn, sys.argv[2])
        return
    if sys.argv[1:] == ['on-stop']:
        on_stop()
        return
    # the watchdog's signal (WatchdogSignal): the stack of the hang goes to the journal. Not SIGABRT: apport would
    # leave the bot's memory with the Telegram token in /var/crash, LimitCORE=0 does not stop it
    faulthandler.register(signal.SIGUSR1, chain=True)
    run()


if __name__ == '__main__':
    main()
