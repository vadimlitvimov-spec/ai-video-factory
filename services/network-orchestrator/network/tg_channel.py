"""The Telegram channel «AI Factory Channel» (owner 2026-10-28: «сделай в панели публикации отдельный режим для канала:
связка агентов и контент-план»; the voice is only the crab, 2 posts a day, out only after «Одобрить», the battle is run
by the agents themselves; «тексты живые и интересные, не пересказ ролика», the crab may tell about the factory).

The week of slots (channel.schedule) lives in DATA/channel/posts/<YYYYMMDD-HHMM>/post.json (Moscow time). A post is made
lead_hours before its slot by a chain of Codex roles: the topic scout (the radar of the reference channels' fresh posts on
t.me/s, the factory journal, the week's network releases, the recent posts), the real runs (a prompt through GPT, the
battle through GPT and Claude), the author by channel_role/AGENTS.md, program checks and one critic round; the crab cover
is rendered by the crab rig (channel_cover.py in FACTORY_PY). It goes out at its slot through the bot only after
«Одобрить» in the panel («Публикация → Канал»); there the owner also asks for a rewrite with a wish, another topic, a
preview in his Telegram, or adds a story to the factory journal (CONTROL/channel.json — the panel writes only control/).
Stdlib only; Claude runs as factory through the own-broll engine (tg_channel_claude.py).
"""
import contextlib
import datetime as dt
import fcntl
import hashlib
import html
import json
import os
import re
import shutil
import statistics
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from network import ai, common, registry

ROLE = Path(__file__).with_name('channel_role')
POST_ID = re.compile(r'\d{8}-\d{4}')
WEEK = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
KEEP_REQUESTS_DAYS = 14

DEFAULTS = {
    'enabled': True,
    'chat_id': -1000000000000,
    'bot': 'demo_channel_bot',  # an admin of the channel with the right to post (checked 28.10)
    'bot_secrets': '/etc/instagram-comment-dm/secrets.json',
    'plan_days': 7,
    'lead_hours': 36,       # made a day and a half ahead: fresh, and the owner has time to approve
    'late_hours': 6,        # approved after its slot: goes out at once, at most this late
    'require_approval': True,
    'critic': True,
    # None — as the channel has it (tick reads getChat): 28.10 morning neither, 28.10 13:50 the owner opened comments
    # and 7 reactions; true/false in config.json overrides
    'comments': None,
    'reactions': None,
    'battle_labels': {'a': 'GPT-6.1 Sol', 'b': 'Claude Opus 5.5'},
    'claude': ['claude-opus-5-5', 'medium'],
    # owner 2026-12-01: the week of rubrics «хуйня вышла, надо переделать полностью» — no week grid any more; the posts
    # are «Форсится» (tg_hot: what the AI channels, GitHub and HN push now, channel.hot sets its rhythm). The old grid
    # comes back only if config.json sets a schedule, e.g. {"mon": [["10:00", "find"]], …}
    'schedule': {},
    # the reference channels of the owner's archives with a public t.me/s page
    'references': ['serge_ai', 'romarayt', 'neurobussines', 'andrienkoegord', 'codeonvibes', 'maysoulme', 'ai_prs'],
    # owner 2026-11-18 «кидаю ссылку на пост или переношу из радара — ничего не происходит»: a post by a link is made at
    # once, outside the week; it waits for «Одобрить» this long and goes out right after it
    'link_wait_hours': 72,
}

# kind: long (cover + 700–1300 chars), short (no cover), poll (a native poll), battle (cover + a poll), auto (program)
RUBRICS = {
    'find': {'name': 'Находка', 'tag': 'НАХОДКА', 'kind': 'long', 'face': 'surprise', 'prop': 'magnifier',
             'about': 'Один конкретный инструмент, сервис или новая функция (ChatGPT, Claude, Gemini, бесплатные сервисы), '
                      'о которой сейчас говорят (радар) или которой пользуется цех. Что это, кому пригодится, сколько стоит, '
                      'где подвох, как попробовать за 5 минут. Сами не запускали — пиши «изучил», а не «проверил». Не '
                      'пересказывай README и чужой пост. Истории из журнала цеха — не сюда, они для «Из цеха».'},
    'trick': {'name': 'А что, так можно было?', 'tag': '', 'kind': 'short',
              'about': 'Один короткий приём для ChatGPT, Claude или Gemini, который читатель применит через минуту. '
                       'Заголовок — «💡 А что, так можно было?», дальше 2–4 коротких абзаца. Без картинки.'},
    'prompt': {'name': 'Промпт дня', 'tag': 'ПРОМПТ ДНЯ', 'kind': 'long', 'face': 'happy', 'prop': 'pencil',
               'about': 'Готовый промпт для бытовой или рабочей задачи обычного человека — короткий, до 5 строк, понятный '
                        'новичку, с [полями]. Краб сам прогнал его — настоящий ответ модели в материалах: покажи самый '
                        'яркий кусок ответа цитатой и свой вывод.'},
    'poll': {'name': 'Опрос', 'tag': '', 'kind': 'poll',
             'about': 'Опрос читателей про их опыт с ИИ: чем пользуются, на что уходят лимиты, что доверили бы агенту, '
                      'что бесит. Подводка 1–2 строки + вопрос и 3–6 вариантов.'},
    'lab': {'name': 'Из цеха', 'tag': 'ИЗ ЦЕХА', 'kind': 'long', 'face': 'angry', 'prop': 'hammer', 'journal': True,
            'about': 'Настоящая история из нашего цеха ИИ-агентов — только из журнала цеха: что случилось, цифры, как '
                     'починили, что вынес краб и что это значит для читателя, который сам работает с ИИ.'},
    'free': {'name': 'Бесплатно', 'tag': 'БЕСПЛАТНО', 'kind': 'long', 'face': 'happy', 'prop': 'key',
             'about': 'Как получить пользу от ИИ бесплатно или дешевле: бесплатные тарифы, открытые модели, лимиты — '
                      'с условиями, подвохом и ссылкой на источник.'},
    'counted': {'name': 'Посчитали', 'tag': 'ПОСЧИТАЛИ', 'kind': 'long', 'face': 'tired', 'prop': 'book',
                'about': 'Цифры из нашего цеха (журнал, цифры цеха): сколько стоит, сколько времени, сколько лимита; '
                         'вывод краба и что сделать читателю.'},
    'battle': {'name': 'Битва', 'tag': 'БИТВА', 'kind': 'battle',
               'about': 'Одна бытовая или рабочая задача читателя и два настоящих ответа, прогнанных сейчас: ChatGPT и '
                        'Claude (в материалах, дословно). Подводка, оба ответа цитатами, короткий комментарий краба без '
                        'выбора победителя. Голосование — опросом под постом, итоги — в 19:00.'},
    'battle_result': {'name': 'Итоги битвы', 'tag': '', 'kind': 'auto',
                      'about': 'Собирается программой в 19:00 по опросу утренней битвы.'},
    'week': {'name': 'Итоги недели', 'tag': 'ИТОГИ НЕДЕЛИ', 'kind': 'long', 'face': 'normal', 'prop': 'book',
             'about': '3–4 главных события недели в ИИ по радару: что случилось и что это значит для обычного человека, '
                      'мнение краба. Не лента новостей — отбор и вывод.'},
    'next_week': {'name': 'Что проверяем дальше', 'tag': '', 'kind': 'poll',
                  'about': 'Краб выбирает задачу для следующей субботней битвы: подводка + опрос с 3–4 задачами на выбор.'},
    # 18.11 the owner's link (a Telegram post, an article, a radar item), not in the schedule: made at once
    'link': {'name': 'По ссылке', 'tag': 'НАХОДКА', 'kind': 'long', 'face': 'surprise', 'prop': 'magnifier',
             'about': 'Пост по материалу, который принёс владелец (ссылка и её текст — в материалах). Возьми из него '
                      'главное и подай голосом краба: что это, кому и зачем, где подвох, что сделать читателю сегодня. '
                      'Своя добавка обязательна — вывод, подвох, сравнение, простое объяснение; не пересказывай абзацы '
                      'подряд и не копируй чужие фразы. Цифры и факты — только из материала по ссылке или проверенные '
                      'поиском. Советы по обходу блокировок и ограничений сервисов выкинь, даже если они есть в источнике.'},
    # 28.10 the owner's first post («ну этот можно выложить»), not in the schedule
    'intro': {'name': 'Знакомство', 'tag': 'ЗНАКОМСТВО', 'kind': 'long', 'face': 'happy', 'prop': 'coffee',
              'about': 'Первый пост канала: кто такой краб и что здесь будет.'},
    'simple': {'name': 'Простыми словами', 'tag': 'ПРОСТЫМИ СЛОВАМИ', 'kind': 'long', 'face': 'happy', 'prop': 'pointer',
               'about': 'Одна тема недели из радара, объяснённая как для второклассника: что случилось, почему важно, что '
                        'это значит для читателя, мнение краба.'},
    # 01.12 «пост в формате нейродвижа / рофлы с волк стрит» about what is pushed now — made by tg_hot, outside the grid
    'hot': {'name': 'Форсится', 'tag': '', 'kind': 'hot',
            'about': 'Короткий живой пост про то, что сейчас форсится в ИИ-каналах, на GitHub и Hacker News — с видео, '
                     'скрином-пруфом или скрином GitHub.'},
}
FACES = ('normal', 'happy', 'surprise', 'angry', 'tired', 'hearts')
PROPS = ('', 'magnifier', 'pencil', 'laptop', 'keyboard', 'coffee', 'book', 'hammer', 'trophy', 'wrench', 'rocket', 'key',
         'envelope', 'box', 'pointer', 'brush', 'flag', 'crown', 'shield', 'sword')
# owner 2026-11-18: «обложка с нашими нарисованными девушками (рисовка, что в роликах) — канал всё же девушки ведут — и
# оригинальные скриншоты материалов: репозиторий, страница, типа новый Fable 5.2; и чтобы можно было с обложкой и без».
# The studio's anime heroines (transparent cut-outs, 31 poses each) replace the crab on the cover.
HEROINES = ('vera', 'nika', 'dasha', 'alisa', 'liza')
HEROINES_DIR = Path('/srv/video-factory/studio-graphics/public/heroines')
POSES = ('point-left', 'present', 'surprise', 'shock', 'thinking', 'laptop', 'phone', 'thumbs-up', 'laugh', 'arms-crossed',
         'confused', 'facepalm', 'secret', 'cheer', 'shrug', 'wave', 'oops', 'point-viewer', 'neutral')
FACE_POSE = {'normal': 'neutral', 'happy': 'present', 'surprise': 'surprise', 'angry': 'arms-crossed', 'tired': 'facepalm',
             'hearts': 'cheer'}
POINTING = ('neutral', 'present', 'wave', 'point-viewer', 'point', 'point-right')  # next to a screenshot: point at it
# 28.10 «почему зелёная полоска»: a post with a cover goes as a photo with its caption, and a bot's caption is at most
# 1024 characters — so a long post is ≤1000 (a longer one goes as the photo and the text after it)
CAPTION_MAX = 1024
LENGTH = {'long': (500, 1000), 'short': (120, 520), 'poll': (0, 300), 'battle': (400, 1000)}
STATE_TEXT = {'planned': 'в очереди', 'making': 'пишется', 'ready': 'готов', 'publishing': 'выкладывается',
              'published': 'вышел', 'failed': 'не получился', 'skipped': 'не вышел'}
AUTHOR = ('gpt-6.1-sol', 'xhigh')  # 28.10 «тексты живые» — the writing is what the owner judges
PLAIN = ('Ответь только текстом ответа — так, как ответил бы человеку в обычном чате, без вопросов ко мне и без '
         'пояснений о себе.\n\n')


# ---------- settings, files ----------

def settings():
    merged = json.loads(json.dumps(DEFAULTS))
    target = os.environ.get('NET_TG_CHANNEL_ID', '').strip()
    if target and target != '-1000000000000':
        if not re.fullmatch(r'-100[0-9]{6,16}|@[A-Za-z][A-Za-z0-9_]{3,31}', target):
            raise ValueError('NET_TG_CHANNEL_ID должен быть ID канала -100… или @именем.')
        merged['chat_id'] = target if target.startswith('@') else int(target)
    for key, value in (common.config().get('channel') or {}).items():
        merged[key] = value
    chat = _state().get('chat') or {}
    if merged['comments'] is None:
        merged['comments'] = bool(chat.get('comments'))
    if merged['reactions'] is None:
        merged['reactions'] = bool(chat.get('reactions'))
    merged['reaction_emoji'] = list(chat.get('reactions') or [])
    return merged


def chat_refresh(force=False):
    """Every 6 hours: does the channel have comments, which reactions it allows (the crab calls only to what exists)."""
    chat = _state().get('chat') or {}
    try:
        if not force and common.now() - common.parse(chat.get('at')) < dt.timedelta(hours=6):
            return chat
    except (TypeError, ValueError):
        pass
    r = _api(channel_token(), 'getChat', {'chat_id': settings()['chat_id']})
    if not r.get('ok') or not isinstance(r.get('result'), dict):
        return chat
    info = r['result']
    chat = {'at': common.iso(), 'comments': bool(info.get('linked_chat_id')),
            'reactions': [x.get('emoji') for x in info.get('available_reactions') or [] if x.get('type') == 'emoji']}
    _set_state(chat=chat)
    return chat


def root():
    return common.DATA / 'channel'


def post_dir(pid):
    if not POST_ID.fullmatch(pid or ''):
        raise ValueError('Нет такого поста.')
    return root() / 'posts' / pid


def load(pid):
    return common.read_json(post_dir(pid) / 'post.json')


def save(post):
    post['updated_at'] = common.iso()
    common.write_json(post_dir(post['id']) / 'post.json', post)
    return post


def posts():
    folder = root() / 'posts'
    out = []
    for d in sorted(folder.iterdir()) if folder.is_dir() else []:
        p = common.read_json(d / 'post.json')
        if isinstance(p, dict) and p.get('id') == d.name:
            out.append(p)
    return out


def rubric(post):
    return RUBRICS.get(post.get('rubric_used') or post['rubric']) or RUBRICS['simple']


def _log(post, event):
    post.setdefault('history', []).append({'at': common.iso(), 'event': event})
    post['history'] = post['history'][-30:]


def _state():
    return common.read_json(root() / 'state.json', {}) or {}


def _set_state(**changes):
    data = _state()
    data.update(changes)
    common.write_json(root() / 'state.json', data)


# ---------- the panel's requests (CONTROL/channel.json; the panel runs as factory) ----------

def control_path():
    return common.CONTROL / 'channel.json'


@contextlib.contextmanager
def _control_locked():
    common.CONTROL.mkdir(parents=True, exist_ok=True)
    with open(common.CONTROL / '.channel.lock', 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def control():
    data = common.read_json(control_path(), {}) or {}
    return data if isinstance(data, dict) else {}


def _fresh(items):
    since = common.now() - dt.timedelta(days=KEEP_REQUESTS_DAYS)
    out = []
    for x in items if isinstance(items, list) else []:
        try:
            if isinstance(x, dict) and common.parse(x.get('at')) >= since:
                out.append(x)
        except (TypeError, ValueError):
            pass
    return out


def _request(kind, item, replace=None):
    item = {**item, 'at': common.iso()}
    with _control_locked():
        data = control()
        items = [x for x in _fresh(data.get(kind)) if not (replace and replace(x))]
        data[kind] = items + [item]
        common.write_json(control_path(), data)
    return item


def _checked(pid, version, states):
    post = load(pid) if POST_ID.fullmatch(pid or '') else None
    if not isinstance(post, dict):
        raise ValueError('Нет такого поста.')
    if version is not None and post.get('version') != version:
        raise ValueError('Пост уже поменялся — обновите страницу.')
    if post['state'] not in states:
        raise ValueError('Сейчас с этим постом так нельзя: он ' + STATE_TEXT.get(post['state'], post['state']) + '.')
    return post


def approve(pid, version, on=True):
    """«Одобрить»: this version of the post may go out at its slot (a rewrite needs its own approval)."""
    post = _checked(pid, version, ('ready',) if on else ('ready', 'failed', 'planned', 'making'))
    with _control_locked():
        data = control()
        items = [x for x in _fresh(data.get('approve')) if x.get('id') != pid]
        if on:
            items.append({'id': pid, 'version': post['version'], 'at': common.iso()})
        data['approve'] = items
        common.write_json(control_path(), data)
    return True


def rewrite(pid, version, wish):
    wish = str(wish or '').strip()
    if not wish:
        raise ValueError('Напиши, что поменять.')
    _checked(pid, version, ('ready', 'failed'))
    return _request('rewrite', {'id': pid, 'version': version, 'wish': wish[:800]})


def reroll(pid, version):
    post = _checked(pid, version, ('ready', 'failed', 'planned'))
    if post.get('extra'):
        raise ValueError('У поста по ссылке тема — сама ссылка. Нажми «Переписать» и скажи, что поменять.')
    return _request('reroll', {'id': pid, 'version': version})


def add_story(text):
    text = str(text or '').strip()
    # 18.11: a bare link pasted here waited 6 days for «Из цеха», nobody opened it, and the crab wrote a post about
    # «four journal entries with one link» (20261111-1000) — a link goes to «Пост по ссылке» now
    if _BARE_LINK.fullmatch(text):
        raise ValueError('Это ссылка, а не история. Вставь её в «Пост по ссылке» выше — краб сразу напишет по ней пост.')
    if len(text) < 20:
        raise ValueError('Опиши историю хотя бы одним-двумя предложениями: что случилось, цифры, чем кончилось.')
    if any(_norm(x['text']) == _norm(text) for x in journal()) or any(
            _norm(x.get('text')) == _norm(text) for x in _fresh(control().get('story'))):
        raise ValueError('Эта история уже в журнале.')
    return _request('story', {'text': text[:3000]})


_BARE_LINK = re.compile(r'(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?', re.I)
LINK_PENDING = ('planned', 'making', 'ready', 'failed')


def clean_url(url):
    """The owner's link as https://…: «t.me/x/1» works too; only http(s), no spaces, no private hosts (checked on fetch)."""
    url = str(url or '').strip().strip('<>«»"\'')
    if url and not re.match(r'https?://', url, re.I):
        url = 'https://' + url
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        parts = None
    if (not parts or parts.scheme.lower() not in ('http', 'https') or not parts.hostname or '.' not in parts.hostname
            or re.search(r'\s', url) or len(url) > 600):
        raise ValueError('Нужна ссылка вида https://t.me/канал/123 или адрес статьи.')
    return url


def _same_url(a, b):
    return re.sub(r'^https?://(www\.)?|[/?#]+$', '', a or '', flags=re.I).lower() == \
        re.sub(r'^https?://(www\.)?|[/?#]+$', '', b or '', flags=re.I).lower()


def add_link(url, wish=None):
    """«Пост по ссылке»: the panel asks for a post by a link now (root's tick makes it a post outside the week)."""
    url = clean_url(url)
    wish = str(wish or '').strip()[:3000]
    for p in posts():
        if p.get('extra') and _same_url(p.get('source_url'), url) and p['state'] in LINK_PENDING:
            raise ValueError('По этой ссылке пост уже ' + ('готов — он ниже, ждёт одобрения.' if p['state'] == 'ready'
                                                         else 'пишется — он ниже.'))
    applied = set(_state().get('applied') or [])
    for x in _fresh(control().get('link')):
        if _same_url(x.get('url'), url) and f"link:{x.get('id', '')}:{x.get('at')}" not in applied:
            raise ValueError('Эту ссылку я уже взял — пост сейчас появится ниже.')
    lid = 'L' + hashlib.sha1(f'{url}{time.time()}'.encode()).hexdigest()[:8]
    return _request('link', {'id': lid, 'url': url, 'wish': wish})


def send_me(pid):
    _checked(pid, None, ('ready', 'published'))
    return _request('send_me', {'id': pid})


def set_cover(pid, on):
    """18.11 «чтобы можно было выставлять как с обложкой, так и без»: without it the post goes as plain text."""
    post = _checked(pid, None, ('ready', 'failed', 'planned', 'making'))
    if on and not post.get('has_cover'):
        raise ValueError('У этого поста нет обложки — её рисуют вместе с постом.')
    return _request('cover', {'id': pid, 'on': bool(on)})


def approved_at(post):
    if rubric(post)['kind'] == 'auto':
        return common.now()  # made by the program from an approved battle
    if post.get('rubric') == 'hot' and (settings().get('hot') or {}).get('auto'):
        return common.parse(post['slot_at'])  # channel.hot.auto: a made «Форсится» goes out without «Одобрить»
    for x in control().get('approve') or []:
        if isinstance(x, dict) and x.get('id') == post['id'] and x.get('version') == post.get('version'):
            try:
                return common.parse(x.get('at'))
            except (TypeError, ValueError):
                return common.now()
    return None


def apply_requests():
    """Root: the panel's rewrites, new topics, stories and previews, each applied once."""
    state = _state()
    applied = list(state.get('applied') or [])
    done = set(applied)
    data = control()
    counts = {'rewrite': 0, 'reroll': 0, 'story': 0, 'cover': 0, 'send_me': 0, 'link': 0}
    for kind in counts:
        for req in _fresh(data.get(kind)):
            key = f"{kind}:{req.get('id', '')}:{req.get('at')}"
            if key in done:
                continue
            applied.append(key)
            done.add(key)
            try:
                if kind == 'story':
                    journal_add(req['text'], 'owner')
                elif kind == 'link':
                    link_post(req['url'], req.get('wish'), req.get('at'))
                elif kind == 'cover':
                    post = load(req['id'])
                    if not post or post['state'] in ('publishing', 'published', 'skipped'):
                        continue
                    post['cover_off'] = not req.get('on')
                    _log(post, 'выйдет без обложки' if post['cover_off'] else 'выйдет с обложкой')
                    save(post)
                elif kind == 'send_me':
                    post = load(req['id'])
                    if post and post['state'] in ('ready', 'published'):
                        preview(post)
                else:
                    post = load(req['id'])
                    if not post or post.get('version') != req.get('version') or post['state'] not in ('ready', 'failed', 'planned'):
                        continue
                    if kind == 'rewrite':
                        post.update(state='planned', wish=req['wish'], error=None, attempts=0)
                        _log(post, 'владелец попросил переписать: ' + req['wish'][:200])
                    else:
                        avoid = post.setdefault('avoid', [])
                        if post.get('topic'):
                            avoid.append(post['topic'])
                        post.update(state='planned', wish=None, topic=None, error=None, attempts=0, rubric_used=None)
                        _log(post, 'владелец попросил другую тему')
                    save(post)
                counts[kind] += 1
            except Exception as exc:  # one broken request never blocks the rest
                registry.emit('channel_failed', f'Канал: не выполнил просьбу из панели ({kind}): {exc}', level='warn',
                              dedup=f'channel:req:{key}')
    _set_state(applied=applied[-500:])
    if counts['link'] or counts['rewrite']:
        kick_maker()  # the maker skips what isn't due yet, so a rewrite of a week post still waits for its time
    return counts


# ---------- «Пост по ссылке»: the owner's link becomes a post now, outside the week ----------

def link_post(url, note=None, at=None):
    """A planned post with the moment of the request as its slot (so «Одобрить» sends it at once)."""
    url = clean_url(url)
    for p in posts():
        if p.get('extra') and _same_url(p.get('source_url'), url) and p['state'] in LINK_PENDING:
            return p
    when = common.now()
    for _ in range(120):  # a free minute: the week's 10:00 and another link of the same minute keep theirs
        date, hhmm = common.msk_date(when), common.parse(when).astimezone(common.MSK).strftime('%H:%M')
        pid = f"{date.replace('-', '')}-{hhmm.replace(':', '')}"
        if not (post_dir(pid) / 'post.json').exists():
            break
        when += dt.timedelta(minutes=1)
    else:
        raise RuntimeError('Нет свободной минуты для поста по ссылке')
    post = {'id': pid, 'date': date, 'time': hhmm, 'slot_at': common.iso(common.now()), 'rubric': 'link',
            'rubric_used': None, 'state': 'planned', 'version': 0, 'attempts': 0, 'created_at': common.iso(),
            'extra': True, 'source_url': url, 'link_note': str(note or '').strip()[:3000] or None,
            'asked_at': at or common.iso()}
    _log(post, 'владелец прислал ссылку: ' + url[:200])
    return save(post)


def kick_maker():
    """Start the writer now instead of at its next 10-minute tick (a running one takes the link right after its post)."""
    if common.dry_run() or os.environ.get('NET_CHANNEL_NO_KICK'):
        return
    try:
        subprocess.run(['systemctl', 'start', '--no-block', 'net-channel-make.service'], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _public_host(host):
    """The fetch runs as root on the factory machine: never to loopback, private or link-local addresses."""
    import ipaddress
    import socket
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise RuntimeError(f'Не нашёл сайт {host}') from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split('%')[0])
        if not ip.is_global:
            raise LinkError(f'Ссылка ведёт во внутреннюю сеть ({host}) — такие не открываю')


def _ascii_url(url):
    """«ru.wikipedia.org/wiki/Claude_(языковая_модель)», «кц.рф» → what urllib can send (punycode host, %-escapes)."""
    p = urllib.parse.urlsplit(url)
    host = (p.hostname or '').encode('idna').decode('ascii')
    netloc = host + (f':{p.port}' if p.port else '')
    keep = "/:@!$&'()*+,;=%~-._"
    return urllib.parse.urlunsplit((p.scheme, netloc, urllib.parse.quote(p.path, safe=keep),
                                    urllib.parse.quote(p.query, safe=keep + '?'), ''))


def _fetch_page(url, limit=3_000_000):
    """The page's HTML (text types only, at most `limit` bytes; redirects re-checked by the same rule)."""
    url = _ascii_url(url)
    class Check(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            target = urllib.parse.urlsplit(newurl)
            if target.scheme not in ('http', 'https') or not target.hostname:
                raise RuntimeError('Ссылка перенаправила не на сайт')
            _public_host(target.hostname)
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    _public_host(urllib.parse.urlsplit(url).hostname)
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/130 Safari/537.36',
                                                   'Accept-Language': 'ru,en;q=0.8'})
    with urllib.request.build_opener(Check).open(request, timeout=25) as response:
        kind = response.headers.get_content_type() or ''
        if not (kind.startswith('text/') or kind in ('application/xhtml+xml', 'application/xml', 'application/json')):
            raise RuntimeError(f'По ссылке не страница, а {kind}')
        data = response.read(limit + 1)[:limit]
        return data.decode(response.headers.get_content_charset() or 'utf-8', errors='replace')


class _Article(HTMLParser):
    """A web page's title, description and readable text (paragraphs, headings, lists, quotes, code)."""
    SKIP = {'script', 'style', 'noscript', 'nav', 'footer', 'header', 'aside', 'form', 'svg', 'button', 'select', 'iframe'}
    BLOCK = {'p', 'h1', 'h2', 'h3', 'h4', 'li', 'blockquote', 'pre', 'td', 'figcaption', 'dd', 'dt'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.meta, self.parts, self.skip, self.block, self.buf, self.in_title = '', {}, [], 0, 0, [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta' and (a.get('property') or a.get('name')) and a.get('content'):
            self.meta[(a.get('property') or a.get('name')).lower()] = a['content'].strip()
        elif tag == 'title':
            self.in_title = True
        elif tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.block += 1
        elif tag == 'br' and self.block:
            self.buf.append('\n')

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False
        elif tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK and self.block:
            self.block -= 1
            if not self.block:
                text = re.sub(r'[ \t\r\f\v]+', ' ', ''.join(self.buf)).strip()
                if len(text) > 1:
                    self.parts.append(('- ' if tag == 'li' else '') + text)
                self.buf = []

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif self.block and not self.skip:
            self.buf.append(data)


def _tg_post(url):
    """t.me/<channel>/<n> (also t.me/s/…): the post's text from Telegram's public embed; a private t.me/c/… can't."""
    parts = urllib.parse.urlsplit(url)
    path = [x for x in parts.path.split('/') if x]
    if path[:1] == ['s']:
        path = path[1:]
    if path[:1] == ['c']:
        raise LinkError('Это закрытый канал (t.me/c/…) — его пост снаружи не прочитать. Вставь текст поста в поле '
                        '«Что взять» и пришли ещё раз.')
    if len(path) < 2 or not path[1].isdigit():
        return None
    name, number = path[0], path[1]
    page = _Page()
    page.feed(_fetch_page(f'https://t.me/{urllib.parse.quote(name)}/{number}?embed=1&mode=tme'))
    for x in page.items:
        if x['post'].lower() == f'{name}/{number}'.lower():
            text = re.sub(r'\n{3,}', '\n\n', x['text']).strip()
            return {'title': f'Пост @{name} в Телеграме' + (f" от {x['date'][:10]}" if x.get('date') else ''),
                    'text': text, 'views': x.get('views') or ''}
    return {'title': f'Пост @{name}', 'text': '', 'views': ''}


def read_link(url, limit=8000):
    """What the link says: {'title', 'text'}; a page that can't be read gives an empty text (the scout then searches)."""
    host = (urllib.parse.urlsplit(url).hostname or '').lower()
    if host in ('t.me', 'telegram.me', 'www.t.me'):
        found = _tg_post(url)
        if found is not None:
            return {'title': found['title'], 'text': found['text'][:limit]}
    page = _Article()
    page.feed(_fetch_page(url))
    title = (page.meta.get('og:title') or page.title or '').strip()
    desc = (page.meta.get('og:description') or page.meta.get('description') or '').strip()
    seen, lines = set(), []
    for line in ([desc] if desc else []) + page.parts:
        key = _norm(line)
        if key and key not in seen:
            seen.add(key)
            lines.append(line)
    return {'title': re.sub(r'\s+', ' ', title)[:200], 'text': '\n'.join(lines)[:limit]}


# ---------- the factory journal: real stories and numbers for the crab ----------

def journal():
    data = common.read_json(root() / 'journal.json', []) or []
    return [x for x in data if isinstance(x, dict) and x.get('id') and x.get('text')]


def journal_add(text, source):
    items = journal()
    jid = 'j-' + hashlib.sha1(f'{text}{common.iso()}'.encode()).hexdigest()[:8]
    items.append({'id': jid, 'at': common.iso(), 'text': str(text).strip(), 'source': source, 'used_by': None})
    common.write_json(root() / 'journal.json', items)
    return jid


def _journal_use(ids, pid):
    items = journal()
    for x in items:
        if x['id'] in ids and not x.get('used_by'):
            x['used_by'] = pid
    common.write_json(root() / 'journal.json', items)


# ---------- the radar: what the reference channels push now ----------

class _Page(HTMLParser):
    """t.me/s/<name>: messages with their text, views and date."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.cur, self.depth, self.text_depth, self.cap = [], None, 0, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get('class') or ''
        if tag == 'div':
            self.depth += 1
            if 'tgme_widget_message ' in cls + ' ' and a.get('data-post'):
                self.cur = {'post': a['data-post'], 'text': '', 'views': '', 'date': None}
                self.items.append(self.cur)
            elif self.cur is not None and 'tgme_widget_message_text' in cls and self.text_depth is None:
                self.text_depth = self.depth
        elif self.cur is not None and tag == 'span' and 'tgme_widget_message_views' in cls:
            self.cap = 'views'
        elif self.cur is not None and tag == 'time' and a.get('datetime'):
            self.cur['date'] = a['datetime']
        elif self.cur is not None and tag == 'br' and self.text_depth:
            self.cur['text'] += '\n'

    def handle_endtag(self, tag):
        if tag == 'div':
            if self.text_depth == self.depth:
                self.text_depth = None
            self.depth -= 1
        elif tag == 'span':
            self.cap = None

    def handle_data(self, data):
        if self.cur is None:
            return
        if self.cap == 'views':
            self.cur['views'] += data.strip()
        elif self.text_depth:
            self.cur['text'] += data


def _views(text):
    m = re.fullmatch(r'([\d.]+)\s*([KM]?)', (text or '').strip(), re.I)
    if not m:
        return 0
    return int(float(m.group(1)) * {'': 1, 'K': 1000, 'M': 1000000}[m.group(2).upper()])


def _fetch(url, timeout=20):
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/130 Safari/537.36',
                                                   'Accept-Language': 'ru,en;q=0.8'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode('utf-8', errors='replace')


def radar_refresh(force=False):
    """Once a day: each reference channel's last posts on t.me/s, a post's lift = its views / the channel's median."""
    state = _state()
    try:
        if not force and common.now() - common.parse(state.get('radar_at')) < dt.timedelta(hours=20):
            return None
    except (TypeError, ValueError):
        pass
    now, items, errors = common.now(), [], []
    for name in settings()['references']:
        try:
            page = _Page()
            page.feed(_fetch(f'https://t.me/s/{urllib.parse.quote(name)}'))
        except Exception as exc:  # noqa: BLE001 — one channel down never stops the radar
            errors.append(f'{name}: {type(exc).__name__}')
            continue
        rows = []
        for x in page.items:
            try:
                age = now - common.parse(x['date'])
            except (TypeError, ValueError):
                continue
            text = re.sub(r'\n{3,}', '\n\n', x['text']).strip()
            if dt.timedelta(hours=12) <= age <= dt.timedelta(days=10) and len(text) > 120 and _views(x['views']):
                rows.append((x, _views(x['views']), text))
        if len(rows) < 3:
            continue
        median = statistics.median(v for _, v, _ in rows) or 1
        for x, views, text in rows:
            items.append({'channel': name, 'url': f"https://t.me/{x['post']}", 'date': x['date'][:10], 'views': views,
                          'lift': round(views / median, 2), 'text': text[:600]})
    items.sort(key=lambda x: -x['lift'])
    data = {'at': common.iso(now), 'items': items[:30], 'errors': errors}
    common.write_json(root() / 'radar.json', data)
    _set_state(radar_at=data['at'])
    return data


def radar():
    return common.read_json(root() / 'radar.json', {}) or {}


# ---------- the week of slots ----------

def plan(now=None):
    """The next plan_days days of the schedule, each slot a planned post (its rubric follows the schedule)."""
    now = now or common.now()
    cfg = settings()
    today = dt.date.fromisoformat(common.msk_date(now))
    made = 0
    for post in posts():  # a time the schedule no longer has: its unpublished post leaves the week
        slots = cfg['schedule'].get(WEEK[dt.date.fromisoformat(post['date']).weekday()], [])
        # (the same time with another rubric stays: a planned one is re-labelled below, a ready one is the owner's)
        if (post['rubric'] != 'intro' and not post.get('extra') and not any(t == post['time'] for t, _ in slots)
                and post['state'] in ('planned', 'ready', 'failed') and common.parse(post['slot_at']) > now):
            post.update(state='skipped', dropped=True, error='Слот убран из сетки')
            _log(post, 'слот убран из сетки')
            save(post)
    for i in range(int(cfg['plan_days'])):
        date = (today + dt.timedelta(days=i)).isoformat()
        for hhmm, key in cfg['schedule'].get(WEEK[(today + dt.timedelta(days=i)).weekday()], []):
            if key not in RUBRICS:
                continue
            slot = common.at_msk(date, hhmm)
            pid = f"{date.replace('-', '')}-{hhmm.replace(':', '')}"
            post = load(pid)
            if isinstance(post, dict):
                if post['state'] == 'planned' and post['rubric'] != key and not post.get('extra'):
                    post.update(rubric=key, rubric_used=None)
                    save(post)
                continue
            if slot <= now:
                continue
            save({'id': pid, 'date': date, 'time': hhmm, 'slot_at': common.iso(slot), 'rubric': key, 'rubric_used': None,
                  'state': 'planned', 'version': 0, 'attempts': 0, 'created_at': common.iso()})
            made += 1
    return made


# ---------- making a post ----------

def _schema(props, required=None):
    return {'type': 'object', 'additionalProperties': False, 'required': required or list(props), 'properties': props}


STR = {'type': 'string'}
BRIEF_SCHEMA = _schema({
    'topic': STR, 'angle': STR, 'hook': STR,
    'facts': {'type': 'array', 'items': _schema({'fact': STR, 'source': STR})},
    'journal_ids': {'type': 'array', 'items': STR},
    'battle_task': STR, 'test_template': STR, 'test_filled': STR,
    'poll_question': STR, 'poll_options': {'type': 'array', 'items': STR},
    'screenshot_urls': {'type': 'array', 'items': STR},
})
POST_SCHEMA = _schema({
    'text': STR, 'cover_title': STR, 'cover_mark': STR,
    'pose': {'type': 'string', 'enum': list(POSES)},
    'poll_question': STR, 'poll_options': {'type': 'array', 'items': STR},
})
# 18.11 owner after the first covers: «чтобы на вставках не было документации какой-то непонятной, а картинка цепляла;
# первая (анонс Fable 5.2) вообще огонь» — the page must look striking on its first screen
SHOT_RULE = ('- screenshot_urls: 1–3 страницы для скриншота на обложке, лучшая первой. Скриншот — верх страницы, и он должен '
             'цеплять с первого взгляда, как постер: официальный анонс с крупным баннером (как страница новой модели на '
             'anthropic.com), лендинг продукта или сервиса с крупным названием и картинкой, интерфейс сервиса, страница '
             'репозитория на GitHub (github.com/автор/репозиторий). НЕ брать: справку, help-центр, документацию, API-доки, FAQ, условия и тарифы, '
             'статьи-простыни мелким текстом, Википедию, пересказы в СМИ, t.me, поиск, страницы входа. Открой страницу и '
             'проверь, что она есть. Нет такой — [].')
DOC_URL = re.compile(r'^(support|help|docs?|developers?|developer|platform|learn|api|wiki|faq|status|community|forum)\.'
                     r'|(^|\.)wikipedia\.org$|(^|\.)readthedocs\.io$|(^|\.)gitbook\.io$', re.I)
DOC_PATH = re.compile(r'/(docs?|documentation|help|support|faq|articles?|knowledge|kb|reference|api-reference|terms|'
                      r'privacy|legal|policies|policy|pricing|login|signin|sign-in|auth|search)(/|$|\?)', re.I)
JUDGE_SCHEMA = _schema({'verdict': {'type': 'string', 'enum': ['ok', 'bad']}, 'why': STR})


def shot_url_ok(url):
    """A page that can hook as a cover: not a help centre, docs, legal or search page (owner 18.11)."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or '').lower()
    if not host or host in ('t.me', 'www.t.me', 'telegram.me'):
        return False
    if re.search(r'(^|\.)(google|bing|duckduckgo|yandex)\.\w+$', host) and '/search' in parts.path:
        return False
    return not (DOC_URL.search(host) or DOC_PATH.search(parts.path))
REVIEW_SCHEMA = _schema({
    'verdict': {'type': 'string', 'enum': ['ok', 'fix']},
    'issues': {'type': 'array', 'items': _schema({'problem': STR, 'fix': STR})},
})


def _when(post):
    day = dt.date.fromisoformat(post['date'])
    names = ('понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье')
    return f"{names[day.weekday()]} {day.strftime('%d.%m')} в {post['time']}"


def _releases_topics():
    try:
        since = (dt.date.fromisoformat(common.msk_date()) - dt.timedelta(days=3)).isoformat()
        rows = registry.releases(since=since)
    except Exception:  # noqa: BLE001 — the registry is optional context
        return []
    seen, out = set(), []
    for r in rows:
        if r.get('topic') and r['topic'] not in seen:
            seen.add(r['topic'])
            out.append(r['topic'])
    return out[:25]


def factory_numbers():
    """Real numbers of the factory for «Посчитали»: the network's last 7 days."""
    try:
        since = (dt.date.fromisoformat(common.msk_date()) - dt.timedelta(days=7)).isoformat()
        rows = [r for r in registry.releases(since=since) if r['date'] <= common.msk_date()]
    except Exception:  # noqa: BLE001
        return ''
    if not rows:
        return ''
    kinds = {'carousel': 'каруселей', 'video': 'роликов'}
    made = [r for r in rows if r['state'] in ('ready', 'held', 'publishing', 'published')]
    out = [f'За последние 7 дней сеть запланировала {len(rows)} постов, собрано {len(made)}.']
    for kind, word in kinds.items():
        n = sum(1 for r in made if r['kind'] == kind)
        if n:
            out.append(f'Собрано {word}: {n}.')
    failed = sum(1 for r in rows if r['state'] == 'failed')
    if failed:
        out.append(f'Не собралось: {failed}.')
    return ' '.join(out)


def _recent(pid):
    out = []
    for p in posts():
        if p['id'] != pid and p['state'] in ('ready', 'published', 'publishing') and p.get('text'):
            out.append(f"- {p['date']} «{rubric(p)['name']}»: {p.get('topic') or ''} — {p['text'].splitlines()[0][:120]}")
    return out[-14:]


def _material(post, brief, runs):
    """Everything a number, a quote or a link of the post may come from."""
    parts = [f"{f['fact']} {f['source']}" for f in brief.get('facts', [])]
    used = set(brief.get('journal_ids') or [])
    parts += [x['text'] for x in journal() if x['id'] in used]
    parts += [factory_numbers(), brief.get('battle_task', ''), brief.get('test_template', ''), brief.get('test_filled', '')]
    for value in runs.values():
        parts.append(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
    parts += [_when(post), post['time'], '19:00', '10:00', *settings()['battle_labels'].values()]
    return '\n'.join(p for p in parts if p)


def _scout_prompt(post, spec):
    radar_items = radar().get('items') or []
    lines = [f"- [{x['lift']}× · {x['channel']} · {x['date']}] {x['text'][:400].replace(chr(10), ' ')} ({x['url']})"
             for x in radar_items[:15]]
    # the factory's stories are few: they go to «Из цеха», «Посчитали» and the short tricks only
    entries = [x for x in journal() if not x.get('used_by')] if post['rubric_used'] is None and post['rubric'] in (
        'lab', 'counted', 'trick') or post.get('rubric_used') in ('lab', 'counted') else []
    jlines = [f"- {x['id']} ({x['at'][:10]}): {x['text']}" for x in entries[-12:]]
    avoid = post.get('avoid') or []
    wish = post.get('wish')
    return '\n'.join([
        f"Ты — темщик Телеграм-канала «AI Factory Channel». Ведущий канала — краб, лаборант настоящего цеха ИИ-агентов "
        f"(агенты пишут сценарии, собирают ролики и карусели, проверяют друг друга). Выбери тему и угол для поста рубрики "
        f"«{spec['name']}» на {_when(post)}.",
        '', '## Рубрика', spec['about'],
        '', '## Правила канала',
        '- опыт только настоящий: журнал цеха, наши прогоны, факты со ссылкой; ничего не выдумывать;',
        '- не пересказ роликов и каруселей сети, README или чужого поста: нужна своя добавка — история, прогон, цифры, вывод, подвох;',
        '- читатель — обычный русский пользователь ChatGPT и Claude, не программист; ему нужна польза и интерес;',
        '- никаких советов по обходу блокировок и ограничений сервисов.',
        '', '## Радар: что сейчас разгоняют каналы-ориентиры (подъём = во сколько раз пост набрал больше просмотров, чем обычно в его канале)',
        '\n'.join(lines) or '- радар пуст',
        '', '## Журнал цеха — настоящие истории и цифры (ещё не использованные)',
        '\n'.join(jlines) or '- пусто',
        '', '## Цифры цеха за 7 дней', factory_numbers() or '- нет данных',
        '', '## Темы роликов и каруселей сети этих дней (уже вышли в Instagram — не повторяй как есть)',
        '\n'.join('- ' + t for t in _releases_topics()) or '- нет',
        '', '## Последние посты канала (не повторяйся)', '\n'.join(_recent(post['id'])) or '- канал только начинается',
        *(['', '## Эти темы владелец отклонил — возьми другую', *('- ' + a for a in avoid)] if avoid else []),
        *(['', '## Пожелание владельца', wish] if wish else []),
        '', '## Что вернуть (JSON по схеме)',
        '- topic: тема в 3–8 словах; angle: чем пост будет живым (история, прогон, цифры, подвох) — 1–2 предложения;',
        '- hook: черновик первой строки;',
        '- facts: 3–8 фактов для поста, каждый с источником: ссылка (проверь поиском), «журнал:<id>» или «цифры цеха»;',
        '- journal_ids: id записей журнала, на которых стоит пост, иначе [];',
        '- battle_task: только для «Битвы» — одна задача обычного человека одной-двумя фразами, как он сам написал бы её ИИ; иначе "";',
        '- test_template, test_filled: только для «Промпта дня» — промпт с [полями] и он же с подставленным примером для прогона; иначе "";',
        '- poll_question, poll_options: только для опросов — вопрос до 200 знаков и 3–6 вариантов до 90 знаков; иначе "" и [].',
        SHOT_RULE,
    ])


def _link_scout_prompt(post, spec, runs):
    """«Пост по ссылке»: the topic comes from the owner's material, not from the radar or the journal."""
    text = runs.get('source') or ''
    return '\n'.join([
        f"Ты — темщик Телеграм-канала «AI Factory Channel». Ведущий канала — краб, лаборант настоящего цеха ИИ-агентов. "
        f"Владелец принёс ссылку и хочет пост по ней — сейчас, вне сетки рубрик. Выбери тему и угол поста по этому материалу.",
        '', '## Рубрика', spec['about'],
        '', '## Ссылка владельца', runs['source_url'],
        *(['', '## Что на странице (прочитано программой)', runs.get('source_title') or '', text] if text else
          ['', '## Страница не прочиталась программой',
           'Открой ссылку сам поиском. Если и так не понять, о чём материал, — верни topic пустой строкой, остальное пустым: '
           'выдумывать содержание по адресу нельзя.']),
        *(['', '## Что владелец просил взять или как подать', runs['owner_note']] if runs.get('owner_note') else []),
        '', '## Правила канала',
        '- пост стоит на этом материале; факты и цифры — из него (источник — ссылка владельца) или проверенные поиском;',
        '- своя добавка обязательна: вывод, подвох, сравнение, простое объяснение — не пересказ абзацев подряд;',
        '- читатель — обычный русский пользователь ChatGPT и Claude, не программист; ему нужна польза и интерес;',
        '- никаких советов по обходу блокировок и ограничений сервисов, даже если они есть в материале — бери остальное.',
        '', '## Последние посты канала (не повторяйся)', '\n'.join(_recent(post['id'])) or '- канал только начинается',
        *(['', '## Пожелание владельца к переписке', post['wish']] if post.get('wish') else []),
        '', '## Что вернуть (JSON по схеме)',
        '- topic: тема в 3–8 словах; angle: чем пост будет живым и полезным — 1–2 предложения;',
        '- hook: черновик первой строки;',
        f"- facts: 3–8 фактов из материала, у каждого источник — ссылка владельца ({runs['source_url']}) или другая проверенная ссылка;",
        '- journal_ids: []; battle_task, test_template, test_filled, poll_question: ""; poll_options: [].',
        SHOT_RULE + ' Если ссылка владельца сама ведёт на такую страницу (не t.me) — верни её.',
    ])


def _author_prompt(post, spec, brief, runs, fixes=None, draft=None):
    rules = (ROLE / 'AGENTS.md').read_text(encoding='utf-8')
    examples = (ROLE / 'examples.md').read_text(encoding='utf-8')
    cfg = settings()
    lines = [rules, '', examples, '',
             f"# Задание: пост рубрики «{spec['name']}» на {_when(post)}", spec['about'],
             f"Длина текста: {LENGTH.get(spec['kind'], (600, 1300))[0]}–{LENGTH.get(spec['kind'], (600, 1300))[1]} знаков.",
             '', '## Тема и угол от темщика', json.dumps(brief, ensure_ascii=False, indent=1)]
    if runs.get('battle_a'):
        lines += ['', '## Настоящие ответы «Битвы» — процитируй оба дословно', f"Задача: {brief['battle_task']}",
                  f"🅰️ {cfg['battle_labels']['a']}:\n{runs['battle_a']}", f"🅱️ {cfg['battle_labels']['b']}:\n{runs['battle_b']}",
                  'Подпиши ответы так: **🅰️ <модель>:** и **🅱️ <модель>:**, ответ — цитатой > . В конце: голосование — в опросе под '
                  'постом, итоги — сегодня в 19:00.']
    if runs.get('test_answer'):
        lines += ['', '## Наш прогон промпта', f"Промпт: {brief['test_filled']}", f"Ответ ({cfg['battle_labels']['a']}):\n{runs['test_answer']}"]
    if runs.get('source_url'):
        lines += ['', '## Материал по ссылке владельца — главный источник поста', f"Ссылка: {runs['source_url']}",
                  runs.get('source_title') or '',
                  runs.get('source') or '(страница не прочиталась — опирайся только на факты темщика)']
        if runs.get('owner_note'):
            lines += ['', '## Что владелец просил взять или как подать', runs['owner_note']]
    lines += ['', '## Что сейчас есть в канале',
              '- комментарии: ' + ('открыты — можно звать обсудить в комментариях' if cfg['comments'] else
                                   'нет — не зови в комментарии'),
              '- реакции: ' + (('можно, но только эти: ' + ' '.join(cfg['reaction_emoji'])) if cfg['reactions'] and
                               cfg['reaction_emoji'] else 'выключены — не зови ставить реакции')]
    if spec['kind'] == 'poll':
        lines += ['', 'Это опрос: text — подводка 1–2 строки (можно пусто), poll_question и 3–6 poll_options обязательны.']
    if spec['kind'] in ('short', 'poll'):
        lines += ['Обложки у этого поста нет: cover_title и cover_mark — пустые строки, pose — "neutral".']
    if post.get('wish'):
        lines += ['', '## Пожелание владельца — выполни', post['wish']]
    if draft:
        lines += ['', '## Твой прошлый вариант', draft.get('text', '')]
    if fixes:
        lines += ['', '## Что исправить', *('- ' + f for f in fixes)]
    lines += ['', 'Верни JSON по схеме: text, cover_title, cover_mark, pose, poll_question, poll_options.']
    return '\n'.join(lines)


def _critic_prompt(post, spec, brief, runs, draft):
    rules = (ROLE / 'AGENTS.md').read_text(encoding='utf-8')
    return '\n'.join([
        'Ты — строгий редактор Телеграм-канала. Проверь пост краба по правилам ниже и по материалам. Ищи: мёртвую первую '
        'строку, пересказ вместо своей добавки, воду, выдуманный опыт или цифры, канцелярит, несколько мыслей в абзаце, '
        'слабый финал, просьбы про комментарии и реакции. Если пост хороший — verdict ok и пустой issues; иначе verdict '
        'fix и 1–5 конкретных правок.', '', rules, '',
        f"Рубрика «{spec['name']}»: {spec['about']}", '', '## Материалы', json.dumps(brief, ensure_ascii=False, indent=1),
        *([json.dumps(runs, ensure_ascii=False, indent=1)] if runs else []),
        '', '## Пост', draft.get('text', ''),
    ])


_URL = re.compile(r'(?:https?://)?(?:[a-z0-9-]+\.)+(?:com|io|ai|dev|app|org|net|ru|so|gg|sh|me|co|tv)(?:/[^\s)»"]*)?', re.I)
_EMOJI = re.compile('[\U0001F000-\U0001FAFF☀-➿⬀-⯿]')
BANNED = [(re.compile(p, re.I), name) for p, name in (
    (r'в\s+этом\s+посте', '«в этом посте»'), (r'давайте\s+разбер', '«давайте разберёмся»'),
    (r'\bданн(?:ый|ая|ое|ые|ого|ой|ом)\b', '«данный»'), (r'\bявляется\b', '«является»'), (r'\bосуществ', '«осуществлять»'),
    # 18.11: the rule is the call «сохраняйте пост», not the verb — «исходные файлы сохрани отдельно» broke a post
    (r'следует\s+отметить', '«следует отметить»'),
    (r'\bсохраняйте\b|\bсохрани(?:те)?\s+(?:себе|этот|эту|пост|в\s+избранн|в\s+заклад|на\s+потом|чтобы\s+не\s+потерять)',
     'призыв сохранить пост («сохраняйте», «сохрани себе»)'),
    (r'подпис(?:ывайся|ывайтесь|ывай|ись)', '«подписывайтесь»'), (r'\bдрузья\b', '«друзья»'),
    (r'\bуникальн', '«уникальный»'), (r'революционн', '«революционный»'), (r'в\s+современном\s+мире', '«в современном мире»'),
    (r'\bvpn\b|\bвпн\b|обойти\s+(?:блок|бан|огранич)', 'совет по обходу блокировок'))]


def _numbers(text):
    """Numbers of a text, one spelling each: «4 000», «4,000» and «4000» → 4000; «1,1» → 1.1."""
    out = set()
    for m in re.finditer(r'\d(?:[\d\s.,]*\d)?', str(text or '')):
        t = re.sub(r'\s', '', m.group())
        t = re.sub(r'(?<=\d)[.,](?=\d{3}(?!\d))', '', t)
        out.add(t.replace(',', '.'))
    return out


def _norm(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip().lower().replace('ё', 'е')


def check(post, spec, brief, runs, draft):
    """Program checks of a draft: [(code, text)] — every one must be fixed."""
    cfg = settings()
    out = []
    text = (draft.get('text') or '').strip()
    kind = spec['kind']
    low, high = LENGTH.get(kind, (0, 4000))
    if kind != 'poll' and not text:
        return [('EMPTY', 'Текст пустой.')]
    if text and not (low <= len(text) <= high):
        out.append(('LENGTH', f'Длина {len(text)} знаков, нужно {low}–{high}.'))
    first = text.splitlines()[0] if text else ''
    if kind in ('long', 'battle', 'short') and not re.fullmatch(r'\*\*[^*]{6,110}\*\*', first.strip()):
        out.append(('TITLE', 'Первая строка — жирный заголовок **…** до 110 знаков, без другого текста в строке.'))
    banned = list(BANNED)
    if not cfg.get('comments'):
        banned.append((re.compile(r'коммент', re.I), 'призыв в комментарии (их в канале нет)'))
    if not cfg.get('reactions'):
        banned.append((re.compile(r'реакци|\bлайк|ставь\s*[🔥❤👍]', re.I), 'призыв к реакциям (они выключены)'))
    for rx, name in banned:
        if rx.search(text):
            out.append(('BANNED', f'Убери {name}.'))
    if cfg.get('reactions') and cfg.get('reaction_emoji'):
        allowed = {e.replace('️', '') for e in cfg['reaction_emoji']}
        asked = [m.group(1) for m in re.finditer(r'(?:ставь|жми|реакци\w*)\s*([^\w\s«»"(),.:;—-]+)', text, re.I)]
        asked += [m.group(1) for m in re.finditer(r'^\s*([^\w\s]+?)\s*—', text, re.M) if _EMOJI.search(m.group(1))]
        for emoji in asked:
            if emoji.replace('️', '').strip() and emoji.replace('️', '').strip() not in allowed:
                out.append(('REACTION', f'Реакции {emoji.strip()} в канале нет — можно только {" ".join(cfg["reaction_emoji"])}.'))
    if len(_EMOJI.findall(text)) > 5:
        out.append(('EMOJI', 'Больше 5 эмодзи — оставь 1–4.'))
    material = _material(post, brief, runs)
    mat = _norm(material)
    for m in _URL.finditer(text):
        host = re.sub(r'^https?://', '', m.group().lower()).split('/')[0]
        if host and host not in material.lower():
            out.append(('LINK', f'Ссылка {m.group()} не из материалов.'))
    known = _numbers(material)
    flat = '|'.join(sorted(known))
    body = re.sub(r'```.*?```', ' ', text, flags=re.S)
    for number in _numbers(body):
        if len(re.sub(r'\D', '', number)) >= 2 and number not in known and number not in flat:
            out.append(('NUMBER', f'Число {number} не из материалов — убери или возьми точное.'))
    if kind == 'battle':
        for key in ('battle_a', 'battle_b'):
            answer = _norm(runs.get(key))
            if answer and _norm(answer[:60]) not in _norm(text.replace('> ', '')):
                out.append(('QUOTE', f'Ответ {"A" if key == "battle_a" else "B"} должен стоять дословно (хотя бы начало).'))
    if kind == 'long' and runs.get('test_answer'):
        source = _norm(material.replace('> ', ''))
        for line in text.splitlines():
            if line.startswith('> ') and len(line) > 30 and _norm(line[2:])[:50] not in source:
                out.append(('QUOTE', f'Цитата «{line[2:60]}…» не из нашего прогона — цитируй дословно.'))
                break
    if kind == 'poll':
        q, opts = (draft.get('poll_question') or '').strip(), [o.strip() for o in draft.get('poll_options') or [] if o.strip()]
        if not q or len(q) > 280 or not 2 <= len(opts) <= 10 or any(len(o) > 95 for o in opts):
            out.append(('POLL', 'Нужен вопрос до 280 знаков и 2–10 вариантов до 95 знаков.'))
    if kind in ('long', 'battle'):
        title, mark = (draft.get('cover_title') or '').strip(), (draft.get('cover_mark') or '').strip()
        if not title or len(title) > 60:
            out.append(('COVER', 'Заголовок обложки обязателен, до 60 знаков.'))
        elif mark and mark.lower() not in title.lower():
            out.append(('COVER', 'cover_mark должен быть частью заголовка обложки.'))
    return out


def _as_factory(cmd):
    return ['/usr/sbin/runuser', '-u', 'factory', '--'] + cmd if os.geteuid() == 0 else cmd


def claude_ready():
    """Is any of the own-broll Claude sign-ins alive (28.10 none was: the battle then becomes «Промпт дня»)."""
    if os.environ.get('NET_CHANNEL_FAKE_CLAUDE'):
        return os.environ['NET_CHANNEL_FAKE_CLAUDE'] != 'off'
    script = str(Path(__file__).with_name('tg_channel_claude.py'))
    try:
        return subprocess.run(_as_factory(['/usr/bin/python3', '-I', script, 'check']), capture_output=True,
                              timeout=60, cwd='/tmp').returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def ask_claude(prompt, pid, images=(), web=False):
    """The own-broll Claude engine, as factory (its sign-ins and account pool): the battle's second answer and, since
    01.12, everything «Форсится» thinks with — the text, the stories (web=True: WebSearch and WebFetch) and the picture
    checks (images: copied into the job, sent with the prompt)."""
    if os.environ.get('NET_CHANNEL_FAKE_CLAUDE'):
        return os.environ['NET_CHANNEL_FAKE_CLAUDE']
    job = root() / 'claude' / f'{pid}-{int(time.time())}'  # each call its own job: the engine pins a job to an account
    job.mkdir(parents=True, exist_ok=True)
    (job / 'prompt.txt').write_text(prompt, encoding='utf-8')
    names = []
    for k, path in enumerate(images or ()):
        name = f'img-{k}{Path(path).suffix.lower() or ".png"}'
        shutil.copyfile(path, job / name)
        names.append(name)
    (job / 'opts.json').write_text(json.dumps({'web': bool(web), 'images': names}), encoding='utf-8')
    out = job / 'answer.txt'
    if out.exists():
        out.unlink()
    model, effort = settings()['claude']
    cmd = ['/usr/bin/python3', '-I', str(Path(__file__).with_name('tg_channel_claude.py')), str(job), model, effort]
    if os.geteuid() == 0:
        import pwd
        user = pwd.getpwnam('factory')
        for path in (job.parent, job, job / 'prompt.txt', job / 'opts.json', *(job / n for n in names)):
            os.chown(path, user.pw_uid, user.pw_gid)
            os.chmod(path, 0o2770 if path.is_dir() else 0o660)
        cmd = ['/usr/sbin/runuser', '-u', 'factory', '--'] + cmd
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, cwd='/tmp')  # + up to 5 min for a free account
    if result.returncode or not out.is_file():
        raise RuntimeError('Claude не ответил: ' + (result.stdout + result.stderr).strip()[-300:])
    return out.read_text(encoding='utf-8').strip()


def _girl(post, n=0):
    """The post's heroine: kept across rewrites (post['girl']), else by its day and time — the days take turns."""
    if post.get('girl') in HEROINES:
        i = HEROINES.index(post['girl'])
    else:
        i = dt.date.fromisoformat(post['date']).toordinal() + int(post['time'].replace(':', ''))
    return HEROINES[(i + n) % len(HEROINES)]


def _pose_png(girl, pose):
    for name in (pose, 'point-left', 'neutral'):
        path = HEROINES_DIR / girl / f'{name}.png'
        if path.is_file():
            return path
    raise RuntimeError(f'Нет рисунка героини {girl} ({HEROINES_DIR})')


_HTTP = re.compile(r'https?://[^\s)\]»"<>]+')


def screenshot_urls(post, brief):
    """Pages for the cover, best first: the scout's picks, the owner's link, the facts' sources — help centres, docs,
    legal pages and Telegram posts left out (owner 18.11: «не документация непонятная — картинка должна цеплять»)."""
    brief = brief or {}
    found = [str(x or '') for x in brief.get('screenshot_urls') or []] + [str(brief.get('screenshot_url') or '')]
    found += [str(post.get('source_url') or '')] + [str(f.get('source') or '') for f in brief.get('facts') or []]
    out = []
    for text in found:
        for url in _HTTP.findall(text):
            url = url.rstrip('.,;:')
            if shot_url_ok(url) and not any(_same_url(url, x) for x in out):
                out.append(url)
    return out[:4]


GITHUB_REPO = re.compile(r'^https?://(www\.)?github\.com/[\w.-]+/[\w.-]+/?(#.*)?$', re.I)


def _judge_shot(post, path, url):
    """Does the screenshot hook as a cover? The model looks at it (a failed look counts as «no»). A GitHub repo's page
    passes as is — the owner approved its look on 18.11 («вот это норм, где репозиторий»)."""
    if os.environ.get('NET_CHANNEL_NO_JUDGE') or GITHUB_REPO.match(url):
        return True, ''
    try:
        if os.geteuid() == 0:  # Codex runs as factory: the file must be readable by its group
            import grp
            os.chown(path, 0, grp.getgrnam('factory').gr_gid)
            os.chmod(path, 0o640)
        answer = ai.ask('\n'.join([
            'Это скриншот верха веб-страницы. Он пойдёт на обложку поста Телеграм-канала про ИИ для обычных людей — в окне '
            'браузера рядом с нарисованной девушкой. Обложка должна цеплять с первого взгляда, как постер.',
            f"Тема поста: {post.get('topic') or post.get('cover_title') or ''}. Страница: {url}",
            'ok — если сразу видно что-то яркое и понятное: крупное название продукта или модели, баннер анонса, '
            'красивый интерфейс сервиса, картинка или логотип крупно, страница репозитория GitHub — и это по теме поста.',
            'bad — если это справка, документация, мелкий текст, таблица, статья-простыня, форма входа, баннер cookie на '
            'пол-экрана, пустая или почти пустая страница, ошибка, или не по теме.',
            'Верни verdict и why — одной короткой фразой по-русски.']),
            schema=JUDGE_SCHEMA, images=[path], tag='channel-shot-judge')
        return answer.get('verdict') == 'ok', str(answer.get('why') or '')[:200]
    except Exception as exc:  # noqa: BLE001
        return False, f'проверка не ответила: {str(exc)[:120]}'


def take_shot(post, url, judge=True):
    """posts/<id>/shot.png — the top of the material's page; a bot wall, an error page, a blank or a page that doesn't
    hook gives None (post['shot_error'] says why)."""
    out = post_dir(post['id']) / 'shot.png'
    if out.exists():
        out.unlink()
    try:
        _public_host(urllib.parse.urlsplit(url).hostname)
        env = {**os.environ, 'PLAYWRIGHT_BROWSERS_PATH': '/var/lib/video-factory/browsers'}
        result = subprocess.run([str(common.FACTORY_PY), '-I', str(Path(__file__).with_name('channel_cover.py')), 'shot',
                                 url, str(out)], capture_output=True, text=True, timeout=120, env=env)
        if result.returncode or not out.is_file():
            raise RuntimeError((result.stdout + result.stderr).strip()[-200:] or f'код {result.returncode}')
        if judge:
            good, why = _judge_shot(post, out, url)
            if not good:
                out.unlink(missing_ok=True)
                raise RuntimeError('не цепляет: ' + why)
    except Exception as exc:  # noqa: BLE001 — no screenshot: the next page, or the title and the heroine
        post.update(shot_url=url, shot_error=str(exc)[:200])
        post.setdefault('shot_rejects', []).append({'url': url, 'why': str(exc)[:200]})
        post['shot_rejects'] = post['shot_rejects'][-8:]
        return None
    post.update(shot_url=url, shot_error=None)
    return out


def render_cover(post, spec, draft, brief=None, shot_url=None):
    """posts/<id>/cover.jpg: the material's screenshot + the heroine + the title; a battle has two heroines."""
    if os.environ.get('NET_CHANNEL_NO_COVER'):
        return None
    plain = (draft.get('cover_title') or '').strip()
    title = html.escape(plain)
    mark = html.escape((draft.get('cover_mark') or '').strip())
    if mark and mark in title:
        title = title.replace(mark, f'<span class="mark">{mark}</span>', 1)
    pose = draft.get('pose') if draft.get('pose') in POSES else FACE_POSE.get(draft.get('crab_face') or spec.get('face'), 'present')
    cover = {'tag': spec['tag'], 'title': title, 'title_plain': plain, 'shot': '', 'host': ''}
    if spec['kind'] == 'battle':
        girl = _girl(post)
        cover.update(battle=True, girls=[str(_pose_png(girl, 'point-right')), str(_pose_png(_girl(post, 1), 'point-left'))])
    else:
        shot, url = None, None
        post['shot_rejects'] = []
        # the owner's (or `net channel cover <id> <url>`) page is taken as is; the found ones must hook the model
        for url in ([shot_url] if shot_url else screenshot_urls(post, brief))[:3]:
            shot = take_shot(post, url, judge=not shot_url)
            if shot:
                break
        if not shot and not post['shot_rejects']:
            post.update(shot_url=None, shot_error=None)
        if shot and pose in POINTING:
            pose = 'point-left'
        girl = _girl(post)
        cover.update(girls=[str(_pose_png(girl, pose))], shot=str(shot or ''),
                     host=re.sub(r'^https?://(www\.)?', '', url or '').rstrip('/')[:80] if shot else '')
        if not shot:
            post['shot_url'] = None  # the panel shows the cover's page only when it's really on the cover
    post.update(girl=girl, pose=pose)
    spec_file = post_dir(post['id']) / 'cover.json'
    common.write_json(spec_file, cover)
    out = post_dir(post['id']) / 'cover.jpg'
    env = {**os.environ, 'PLAYWRIGHT_BROWSERS_PATH': '/var/lib/video-factory/browsers'}
    result = subprocess.run([str(common.FACTORY_PY), '-I', str(Path(__file__).with_name('channel_cover.py')), str(spec_file),
                             str(out)], capture_output=True, text=True, timeout=180, env=env)
    if result.returncode or not out.is_file():
        raise RuntimeError('Обложка не нарисовалась: ' + (result.stdout + result.stderr).strip()[-300:])
    return out


def recover(pid, url=None):
    """`net channel cover <id> [url]`: draw a ready post's cover again in today's format (with that page if given)."""
    post = load(pid) if POST_ID.fullmatch(pid or '') else None
    if not isinstance(post, dict) or not post.get('text'):
        raise ValueError('Нет такого готового поста.')
    spec = rubric(post)
    if spec['kind'] not in ('long', 'battle'):
        raise ValueError('У этой рубрики обложки нет.')
    draft = {'cover_title': post.get('cover_title'), 'cover_mark': post.get('cover_mark'), 'pose': post.get('pose')}
    post['has_cover'] = bool(render_cover(post, spec, draft, post.get('brief') or {}, shot_url=url))
    _log(post, 'обложка перерисована' + (f' по {url}' if url else ''))
    return save(post)


def make(post):
    """Topic → real runs → author → checks and one critic round → cover. The post ends ready or raises."""
    if post['rubric'] == 'hot':
        from network import tg_hot
        return tg_hot.make(post)
    spec = RUBRICS[post['rubric']]
    used = post['rubric']
    if spec.get('journal') and not [x for x in journal() if not x.get('used_by')]:
        used = 'simple'  # no untold factory story left: the week's topic in plain words
    if spec['kind'] == 'battle' and not claude_ready():
        used = 'prompt'  # an honest battle needs both answers; Claude has no sign-in on the server
        registry.emit('channel_claude', 'Канал: на сервере не залогинен ни один аккаунт Claude — субботняя «Битва» '
                      'заменена «Промптом дня». Войти: sudo /opt/video-factory-own-broll/bin/claude-login', level='warn',
                      dedup='channel:claude:' + common.msk_date()[:7])
    post['rubric_used'] = used if used != post['rubric'] else None
    spec = RUBRICS[used]
    if spec['kind'] == 'auto':
        post.update(text='', topic='Итоги битвы — соберу в 19:00 по опросу', brief={}, runs={}, problems=[])
        return post
    if used == 'link':
        runs = _link_material(post)
        brief = ai.ask(_link_scout_prompt(post, spec, runs), schema=BRIEF_SCHEMA, tag='channel-link-scout', web_search=True)
        if not (brief.get('topic') or '').strip():
            raise LinkError('Не понял, что по ссылке: страница не прочиталась, и поиск не помог. Вставь текст поста в '
                            'поле «Что взять» и пришли ссылку ещё раз.')
    else:
        brief = ai.ask(_scout_prompt(post, spec), schema=BRIEF_SCHEMA, tag='channel-scout', web_search=True)
        runs = {}
    if spec['kind'] == 'battle':
        task = (brief.get('battle_task') or '').strip()
        if not task:
            raise RuntimeError('Темщик не дал задачу для битвы')
        runs['battle_a'] = ai.ask(PLAIN + task, tag='channel-battle-gpt').strip()
        runs['battle_b'] = ask_claude(PLAIN + task, post['id'])
    if used == 'prompt' and (brief.get('test_filled') or '').strip():
        runs['test_answer'] = ai.ask(PLAIN + brief['test_filled'], tag='channel-prompt-run').strip()
    draft = ai.ask(_author_prompt(post, spec, brief, runs), schema=POST_SCHEMA, tag='channel-author', model=AUTHOR)
    problems = check(post, spec, brief, runs, draft)
    fixes = [t for _, t in problems]
    if settings().get('critic') and spec['kind'] in ('long', 'battle'):
        review = ai.ask(_critic_prompt(post, spec, brief, runs, draft), schema=REVIEW_SCHEMA, tag='channel-critic')
        if review.get('verdict') == 'fix':
            fixes += [f"{x['problem']} → {x['fix']}" for x in review.get('issues') or []][:5]
    if fixes:
        second = ai.ask(_author_prompt(post, spec, brief, runs, fixes=fixes, draft=draft), schema=POST_SCHEMA,
                        tag='channel-author-fix', model=AUTHOR)
        again = check(post, spec, brief, runs, second)
        if len(again) <= len(problems):
            draft, problems = second, again
    if problems:
        raise RuntimeError('Пост не прошёл проверки: ' + '; '.join(t for _, t in problems)[:400])
    post.update(topic=brief.get('topic'), angle=brief.get('angle'), brief=brief, runs=runs, text=draft['text'].strip(),
                cover_title=draft.get('cover_title', ''), cover_mark=draft.get('cover_mark', ''), problems=[])
    if spec['kind'] in ('poll',):
        post['poll'] = {'question': draft['poll_question'].strip(), 'options': [o.strip() for o in draft['poll_options'] if o.strip()][:10]}
    if spec['kind'] == 'battle':
        labels = settings()['battle_labels']
        post['poll'] = {'question': 'Какой ответ ты бы отправил?', 'options': [f"🅰️ {labels['a']}", f"🅱️ {labels['b']}"]}
    post['has_cover'] = bool(spec['kind'] in ('long', 'battle') and render_cover(post, spec, draft, brief))
    if brief.get('journal_ids'):
        _journal_use(brief['journal_ids'], post['id'])
    return post


class LinkError(RuntimeError):
    """The owner's link can't give a post (a private channel, an internal address, nothing readable): no retry."""


def _link_material(post):
    """The text behind the owner's link (read once; a rewrite reuses it), his note, the link itself — all in `runs`,
    so the program checks accept the numbers and the link that come from there."""
    old = post.get('runs') or {}
    if old.get('source_url') == post['source_url'] and old.get('source'):
        source = {'title': old.get('source_title') or '', 'text': old['source']}
    else:
        try:
            source = read_link(post['source_url'])
        except LinkError as exc:
            if not post.get('link_note'):  # the owner pasted the text himself: the post stands on it
                raise
            source = {'title': '', 'text': '', 'error': str(exc)[:200]}
        except Exception as exc:  # noqa: BLE001 — a page that doesn't open: the scout searches for it
            source = {'title': '', 'text': '', 'error': type(exc).__name__}
        post['source_error'] = source.get('error')
    runs = {'source_url': post['source_url'], 'source_title': source.get('title') or '', 'source': source.get('text') or ''}
    if post.get('link_note'):
        runs['owner_note'] = post['link_note']
    return runs


def produce(now=None, only=None):
    """One planned post whose slot is within lead_hours (the earliest first), or `only`; the owner's link posts first."""
    now = now or common.now()
    cfg = settings()
    for p in posts():  # a maker that died mid-way: back to the queue
        try:
            if p['state'] == 'making' and now - common.parse(p['updated_at']) > dt.timedelta(minutes=90):
                p['state'] = 'planned'
                save(p)
        except (KeyError, TypeError, ValueError):
            pass
    due = [p for p in posts() if p['state'] == 'planned' and (only == p['id'] or (only is None and (p.get('extra') or (
        now < common.parse(p['slot_at']) <= now + dt.timedelta(hours=float(cfg['lead_hours'])) and
        common.parse(p['slot_at']) - now > dt.timedelta(minutes=10)))))]
    due.sort(key=lambda p: not p.get('extra'))  # stable: the owner's links, then the week by time
    if not due:
        return None
    post = due[0]
    post.update(state='making', attempts=int(post.get('attempts') or 0) + 1, error=None)
    save(post)
    try:
        post = make(post)
        post['version'] = int(post.get('version') or 0) + 1
        post.update(state='ready', made_at=common.iso(), wish=post.get('wish'), warned=False)
        _log(post, f"готов (версия {post['version']})")
        save(post)
        if post.get('rubric') == 'hot' and not (cfg.get('hot') or {}).get('auto') and \
                post.get('sent_me_version') != post['version']:
            try:
                preview(post)
            except Exception as exc:  # noqa: BLE001 — preview blip never breaks a ready post
                _log(post, f'предпросмотр не ушёл: {str(exc)[:160]}')
                save(post)
    except Exception as exc:  # noqa: BLE001 — the owner sees the reason in the panel
        post['error'] = str(exc)[:500]
        post['state'] = 'planned' if post['attempts'] < 2 and not isinstance(exc, LinkError) else 'failed'
        _log(post, 'не получился: ' + post['error'][:200])
        save(post)
        if post['state'] == 'failed':
            registry.emit('channel_failed', f"Канал: пост «{RUBRICS[post['rubric']]['name']}» на {_when(post)} не получился: "
                          f"{post['error'][:200]}. Открой «Канал» → «Другая тема» или «Переписать».", level='warn',
                          dedup=f"channel:failed:{post['id']}:{post.get('version')}")
    return post


# ---------- Telegram ----------

def to_html(text):
    """The post's markup (**bold**, '> ' quotes, ``` blocks, `code`) → Telegram HTML."""
    def inline(s):
        s = html.escape(s, quote=False)
        s = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)
        s = re.sub(r'\[([^\]\n]+)\]\((https?://[^)\s"<>]+)\)', r'<a href="\2">\1</a>', s)  # 01.12 «Пробуем [тут](…)»
        return re.sub(r'`([^`\n]+)`', r'<code>\1</code>', s)
    out, quote, pre = [], [], None
    for line in (text or '').split('\n'):
        if line.strip().startswith('```'):
            if pre is None:
                if quote:
                    out.append('<blockquote>' + '\n'.join(inline(q) for q in quote) + '</blockquote>')
                    quote = []
                pre = []
            else:
                out.append('<pre>' + html.escape('\n'.join(pre), quote=False) + '</pre>')
                pre = None
            continue
        if pre is not None:
            pre.append(line)
            continue
        if line.startswith('> ') or line == '>':
            quote.append(line[2:])
            continue
        if quote:
            out.append('<blockquote>' + '\n'.join(inline(q) for q in quote) + '</blockquote>')
            quote = []
        out.append(inline(line))
    if quote:
        out.append('<blockquote>' + '\n'.join(inline(q) for q in quote) + '</blockquote>')
    if pre is not None:
        out.append('<pre>' + html.escape('\n'.join(pre), quote=False) + '</pre>')
    return '\n'.join(out).strip()


_tokens = {}


def _api(token, method, payload):
    """The only HTTP boundary to Telegram; never log the token."""
    if common.dry_run():
        return {'ok': True, 'result': {'message_id': 1, 'poll': {'options': []}}}
    request = urllib.request.Request(f'https://api.telegram.org/bot{token}/{method}',
                                     data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            data = json.loads(exc.read().decode('utf-8'))
        except (ValueError, UnicodeError):
            data = {}
        return {'ok': False, 'description': data.get('description') or f'HTTP {exc.code}'}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {'ok': False, 'description': type(exc).__name__}


def _api_file(token, method, fields, field, path, mime):
    """A Bot API call with a local file (multipart): «Форсится» sends its video or proof picture itself."""
    if common.dry_run():
        return {'ok': True, 'result': {'message_id': 1}}
    boundary = 'vf' + hashlib.sha1(os.urandom(16)).hexdigest()
    body = bytearray()
    for key, value in fields.items():
        if value is None:
            continue
        value = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n').encode() + value.encode('utf-8') + b'\r\n'
    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{Path(path).name}"\r\n'
             f'Content-Type: {mime}\r\n\r\n').encode() + Path(path).read_bytes() + b'\r\n'
    body += f'--{boundary}--\r\n'.encode()
    request = urllib.request.Request(f'https://api.telegram.org/bot{token}/{method}', data=bytes(body), method='POST',
                                     headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            data = json.loads(exc.read().decode('utf-8'))
        except (ValueError, UnicodeError):
            data = {}
        return {'ok': False, 'description': data.get('description') or f'HTTP {exc.code}'}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {'ok': False, 'description': type(exc).__name__}


def channel_token():
    """The channel bot's token, found by its username among the instant-DM service's bots (root reads that file)."""
    cfg = settings()
    name = cfg['bot']
    if name in _tokens:
        return _tokens[name]
    if common.dry_run():
        return 'dry'
    # A self-hosted channel uses its own token file, independent of any DM service.
    # An explicitly configured legacy bot still takes precedence.
    if name == DEFAULTS['bot']:
        if not cfg.get('chat_id') or cfg['chat_id'] == DEFAULTS['chat_id']:
            raise RuntimeError('Укажите NET_TG_CHANNEL_ID в .env.')
        try:
            token = common.TELEGRAM_TOKEN.read_text(encoding='utf-8').strip()
        except OSError:
            token = ''
        if not re.fullmatch(r'[0-9]{6,}:[A-Za-z0-9_-]{30,}', token):
            raise RuntimeError('Проверьте файл токена бота NET_TELEGRAM_TOKEN.')
        return token
    found = []

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and re.fullmatch(r'\d{6,}:[A-Za-z0-9_-]{30,}', o) and o not in found:
            found.append(o)
    walk(common.read_json(settings()['bot_secrets'], {}))
    for token in found:
        me = _api(token, 'getMe', {})
        if me.get('ok') and me['result'].get('username') == name:
            _tokens[name] = token
            return token
    raise RuntimeError(f'Не нашёл токен бота @{name}')


def owner_chat():
    from network import notify
    return notify._chat_id()


CHANNEL_BOT_TOKEN = Path('/var/lib/video-factory/network-secrets/channel-bot.token')


def owner_token():
    for path in (CHANNEL_BOT_TOKEN, common.TELEGRAM_TOKEN):
        try:
            t = path.read_text(encoding='utf-8').strip()
            if t:
                return t
        except OSError:
            pass
    return None


def cover_url(post):
    """A public copy for Telegram's link preview: Caddy serves releases/<YYYYMMDD-…>/media/*.jpg behind a secret prefix."""
    src = post_dir(post['id']) / 'cover.jpg'
    base = (common.config().get('instagram_public_media_base_url') or '').rstrip('/')
    if not src.is_file() or not base:
        return None
    folder = f"{post['id'][:8]}-channel-{post['id'][9:]}"
    name = f"cover-v{post.get('version') or 1}.jpg"
    dst = common.RELEASES / folder / 'media' / name
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o644)
    return f'{base}/{folder}/media/{name}'


def tg_emoji_html(post, text):
    """The animated emoji chosen for this very text (tg_hot.dress_emoji, 01.12 «краб с мемами»): the k-th emoji of the
    HTML wrapped in <tg-emoji>. A text edited after the choice (the panel, hot-text) goes with its plain emoji."""
    dress = post.get('tg_emoji') or {}
    ids = dress.get('ids') or []
    if not ids or dress.get('text') != post.get('text'):
        return text
    seen = iter(range(10 ** 6))

    def wrap(m):
        k = next(seen)
        cid = str(ids[k] or '') if k < len(ids) else ''
        return f'<tg-emoji emoji-id="{cid}">{m.group()}</tg-emoji>' if cid.isdigit() else m.group()
    return _EMOJI.sub(wrap, text)


def _api_files(token, method, fields, files):
    """A Bot API call with several local files (multipart): files = {field: (path, mime)} — an album."""
    if common.dry_run():
        return {'ok': True, 'result': [{'message_id': 1}]}
    boundary = 'vf' + hashlib.sha1(os.urandom(16)).hexdigest()
    body = bytearray()
    for key, value in fields.items():
        value = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n').encode() + value.encode('utf-8') + b'\r\n'
    for field, (path, mime) in files.items():
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{Path(path).name}"\r\n'
                 f'Content-Type: {mime}\r\n\r\n').encode() + Path(path).read_bytes() + b'\r\n'
    body += f'--{boundary}--\r\n'.encode()
    request = urllib.request.Request(f'https://api.telegram.org/bot{token}/{method}', data=bytes(body), method='POST',
                                     headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            data = json.loads(exc.read().decode('utf-8'))
        except (ValueError, UnicodeError):
            data = {}
        return {'ok': False, 'description': data.get('description') or f'HTTP {exc.code}'}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {'ok': False, 'description': type(exc).__name__}


def _send(token, chat, post, header=None, collect=None):
    """The post into a chat: the text with the cover as a large preview above it, then the poll if any."""
    spec = rubric(post)
    sent, poll_id = [], None
    if header:
        r = _api(token, 'sendMessage', {'chat_id': chat, 'text': header, 'link_preview_options': {'is_disabled': True}})
        if not r.get('ok'):
            raise RuntimeError(r.get('description') or 'Телеграм не принял сообщение')
        if collect is not None and isinstance(r.get('result'), dict) and r['result'].get('message_id'):
            collect.append(r['result']['message_id'])
    text = to_html(post.get('text') or '')
    plain, text = text, tg_emoji_html(post, text)
    kept = []

    def go(call):
        """One Telegram call with the animated emoji; refused for them — the same call with the plain ones."""
        nonlocal text
        r = call(text)
        if not r.get('ok') and text != plain and re.search(r'emoji|entit', r.get('description') or '', re.I):
            post['tg_emoji_refused'] = r.get('description')
            text = plain
            r = call(text)
        if r.get('ok'):
            res = r.get('result') or {}
            kept.append(sum(e.get('type') == 'custom_emoji' for e in (res.get('caption_entities') or res.get('entities') or [])))
        return r
    fits = len(html.unescape(re.sub(r'<[^>]+>', '', text))) <= CAPTION_MAX
    media = post.get('media') if post.get('rubric') == 'hot' and not post.get('cover_off') else None
    extra = [m for m in (post.get('media_extra') or []) if (post_dir(post['id']) / m['file']).is_file()] if media else []
    if media and media['type'] == 'photo' and extra and (post_dir(post['id']) / media['file']).is_file():
        # 01.12 «прикреплять ещё 1–2 примера живых»: an album — the main picture with the caption, then the examples
        files = {f'p{k}': (post_dir(post['id']) / m['file'], 'image/jpeg') for k, m in enumerate([media] + extra)}

        def album(t):
            items = [{'type': 'photo', 'media': f'attach://p{k}'} for k in range(len(files))]
            if fits and t:
                items[0].update(caption=t, parse_mode='HTML')
            r = _api_files(token, 'sendMediaGroup', {'chat_id': str(chat), 'media': items}, files)
            if r.get('ok') and isinstance(r.get('result'), list):  # go() reads the first message's entities
                first = r['result'][0] if r['result'] else {}
                return {'ok': True, 'result': {**first, 'ids': [m.get('message_id') for m in r['result']]}}
            return r
        r = go(album)
        if not r.get('ok'):
            raise RuntimeError(r.get('description') or 'Телеграм не принял альбом')
        sent += r['result'].get('ids') or [r['result']['message_id']]
        if fits:
            text = ''
        media = None
    if media and (post_dir(post['id']) / media['file']).is_file():
        # «Форсится»: the source's video or the proof picture, uploaded as a file, the text as its caption when it fits
        video = media['type'] == 'video'
        fields = {'chat_id': str(chat)}
        if video:
            fields.update(supports_streaming='true', width=str(media.get('width') or ''), height=str(media.get('height') or ''),
                          duration=str(int(media.get('duration') or 0)))
            fields = {k: v for k, v in fields.items() if v not in ('', '0')}
        r = go(lambda t: _api_file(token, 'sendVideo' if video else 'sendPhoto',
                                   {**fields, **({'caption': t, 'parse_mode': 'HTML'} if fits and t else {})},
                                   'video' if video else 'photo', post_dir(post['id']) / media['file'],
                                   'video/mp4' if video else 'image/jpeg'))
        if not r.get('ok'):
            raise RuntimeError(r.get('description') or 'Телеграм не принял видео или картинку')
        sent.append(r['result']['message_id'])
        if fits:
            text = ''
    url = cover_url(post) if post.get('has_cover') and not post.get('cover_off') and post.get('rubric') != 'hot' else None
    if url:
        # a real photo, not a link preview (that one has the accent stripe); the text is its caption when it fits
        fits = len(html.unescape(re.sub(r'<[^>]+>', '', text))) <= CAPTION_MAX
        r = go(lambda t: _api(token, 'sendPhoto', {'chat_id': chat, 'photo': url,
                                                   **({'caption': t, 'parse_mode': 'HTML'} if fits and t else {})}))
        if not r.get('ok'):
            raise RuntimeError(r.get('description') or 'Телеграм не принял обложку')
        sent.append(r['result']['message_id'])
        if fits:
            text = ''
    if text:
        r = go(lambda t: _api(token, 'sendMessage', {'chat_id': chat, 'text': t, 'parse_mode': 'HTML',
                                                     'link_preview_options': {'is_disabled': True}}))
        if not r.get('ok'):
            raise RuntimeError(r.get('description') or 'Телеграм не принял пост')
        sent.append(r['result']['message_id'])
    poll = post.get('poll')
    if poll and spec['kind'] in ('poll', 'battle'):
        r = _api(token, 'sendPoll', {'chat_id': chat, 'question': poll['question'][:300], 'is_anonymous': True,
                                     'options': [{'text': o[:100]} for o in poll['options'][:10]]})
        if not r.get('ok'):
            raise RuntimeError(r.get('description') or 'Телеграм не принял опрос')
        poll_id = r['result']['message_id']
        sent.append(poll_id)
    if (post.get('tg_emoji') or {}).get('ids'):  # Telegram keeps or silently drops them: the channel's answer, per send
        post['tg_emoji_kept'] = {'at': common.iso(), 'chat': str(chat), 'wanted': sum(1 for i in post['tg_emoji']['ids'] if i),
                                 'kept': sum(kept)}
    return sent, poll_id


def preview(post):
    """«Прислать мне»: the post as it will look, into the owner's chat with the network bot; «Форсится» with 👍 / 👎."""
    token, chat = owner_token(), owner_chat()
    if not token or chat is None:
        raise RuntimeError('Нет бота владельца или его chat_id')
    all_ids = []
    story = post.get('story') or {}
    if story.get('youtube'):
        m = post.get('media') or {}
        extra_n = len(post.get('media_extra') or [])
        plain_len = len(html.unescape(re.sub(r'<[^>]+>', '', to_html(post.get('text') or ''))))
        if m.get('type') == 'video':
            host = re.sub(r'^www\.', '', urllib.parse.urlsplit(m.get('from') or '').hostname or '')
            m_tag = f"видео {int(round(float(m.get('duration') or 0)))} с" + (f' ({host})' if host else '')
        elif m.get('type') == 'photo':
            cnt = 1 + extra_n
            m_tag = f'{cnt} фото из сети' if cnt > 1 else 'фото из сети'
        else:
            m_tag = 'текст'
        src = (story.get('yt_info') or {}).get('speech_source') or ''
        hdr = f'👀 Предпросмотр: YouTube-разбор ({plain_len} зн. · {m_tag}' + (f' · {src}' if src else '') + ')'
    else:
        hdr = f"👀 Предпросмотр: «{rubric(post)['name']}», {_when(post)}"
    sent, _ = _send(token, chat, post, header=hdr, collect=all_ids)
    all_ids.extend(sent)
    if post.get('rubric') == 'hot' and sent:
        btn_id = vote_buttons(token, chat, post, sent)
        if btn_id and btn_id not in all_ids:
            all_ids.append(btn_id)
    prev = list(post.get('preview_msgs') or [])
    post['preview_msgs'] = (prev + [i for i in all_ids if i not in prev])[-24:]
    post['sent_me_at'] = common.iso()
    post['sent_me_version'] = post.get('version')
    save(post)


def vote_keyboard(pid):
    """01.12 owner: «присылаются посты, и там можно кнопкой тыкнуть палец вверх, палец вниз — прошёл, не прошёл».
    The network bot's process runs the buttons (feed_bot.py → `net channel hot-vote`)."""
    return {'inline_keyboard': [[{'text': '👍 Прошёл', 'callback_data': f'h:y:{pid}'},
                                 {'text': '👎 Не прошёл', 'callback_data': f'h:n:{pid}'}]]}


def vote_buttons(token, chat, post, sent, label=''):
    """The buttons under the post itself; an album takes no buttons — a short line right under it."""
    if len(sent) == 1 and _api(token, 'editMessageReplyMarkup', {'chat_id': chat, 'message_id': sent[0],
                                                                  'reply_markup': vote_keyboard(post['id'])}).get('ok'):
        return sent[0]
    r = _api(token, 'sendMessage', {'chat_id': chat, 'text': f"{label or (post.get('topic') or post['id'])[:60]} — берём?",
                                    'reply_markup': vote_keyboard(post['id'])})
    if not r.get('ok'):
        raise RuntimeError(f"Кнопки не отправились: {r.get('description')}")
    return r['result']['message_id']


def _battle_result(post, token, chat):
    """19:00: close the morning battle's poll and tell the score; no votes — the post is skipped."""
    battle = next((p for p in posts() if p['date'] == post['date'] and p['rubric'] == 'battle'), None)
    if not battle or battle['state'] != 'published' or not battle.get('poll_message_id'):
        return None
    r = _api(token, 'stopPoll', {'chat_id': chat, 'message_id': battle['poll_message_id']})
    if not r.get('ok'):
        raise RuntimeError(r.get('description') or 'Не закрылся опрос битвы')
    options = r['result'].get('options') or []
    votes = [int(o.get('voter_count') or 0) for o in options]
    total = sum(votes)
    if total == 0 or len(votes) < 2:
        return None
    labels = settings()['battle_labels']
    a, b = votes[0], votes[1]
    pa = round(100 * a / total)
    if a == b:
        head, line = '**⚔️ Итоги битвы: ничья**', 'Ничья. Краб доволен: у обоих есть сторонники.'
    else:
        win = labels['a'] if a > b else labels['b']
        head = f"**⚔️ Итоги битвы: побеждает {win}**"
        line = 'Краб записал в блокнот. В следующую субботу — новая задача.'
    task = ((battle.get('brief') or {}).get('battle_task') or '').strip()
    post['text'] = '\n'.join([head, '', *( [f'Задача была: «{task}»', ''] if task else []),
                              f"🅰️ {labels['a']}: {a} ({pa}%)", f"🅱️ {labels['b']}: {b} ({100 - pa}%)", '', line])
    return post


def publish_due(now=None, only=None):
    """Ready posts whose slot has come: out if approved (an approval after the slot sends at once, up to late_hours).
    only: the posts this run may touch (the paused channel: the ones the owner passed with 👍)."""
    now = now or common.now()
    cfg = settings()
    out = {'published': 0, 'waiting': 0, 'skipped': 0, 'failed': 0}
    for post in posts():
        if only and not only(post):
            continue
        if post.get('pool') and not post.get('pool_slot'):  # in the 👍 pool: out only when tg_hot.pool_pick gives a time
            continue
        if post['state'] == 'publishing':
            post.update(state='failed', error='Результат прошлой попытки неизвестен — проверь канал, повторно не шлю')
            save(post)
            continue
        if post['state'] not in ('ready', 'planned', 'making') or now < common.parse(post['slot_at']):
            continue
        slot = common.parse(post['slot_at'])
        # the owner's link post has no time of its own: it waits link_wait_hours for «Одобрить», then goes out at once
        wait = float(cfg['link_wait_hours'] if post.get('extra') else cfg['late_hours'])
        if post.get('rubric') == 'hot':  # «Форсится» is news: unapproved for half a day — too late to post
            wait = float((cfg.get('hot') or {}).get('wait_hours', 12))
        if post['state'] in ('planned', 'making'):
            if now - slot > dt.timedelta(hours=wait) and post['state'] == 'planned':
                post.update(state='skipped', error='Не успел собраться к своему времени')
                save(post)
                out['skipped'] += 1
            continue
        approved = approved_at(post) if cfg.get('require_approval') else slot
        start = max(slot, approved) if approved else slot
        if now - start > dt.timedelta(hours=float(cfg['late_hours'] if approved else wait)):
            post.update(state='skipped', error='Не одобрен вовремя' if not approved else 'Опоздание больше допустимого')
            save(post)
            out['skipped'] += 1
            continue
        if not approved:
            out['waiting'] += 1
            if not post.get('warned'):
                post['warned'] = True
                save(post)
                if post.get('extra'):
                    registry.emit('channel_awaiting', f"Канал: пост по ссылке готов — «{post.get('topic') or post['source_url']}». "
                                  'Открой «Канал» и нажми «Одобрить» — выйдет сразу', level='warn',
                                  dedup=f"channel:await:{post['id']}:{post['version']}")
                else:
                    registry.emit('channel_awaiting', f"Канал: пост «{rubric(post)['name']}» на {_when(post)} готов, время "
                                  'выхода наступило, но он не одобрен — открой «Канал» и нажми «Одобрить» (выйдет сразу)',
                                  level='warn', dedup=f"channel:await:{post['id']}:{post['version']}")
            continue
        post['state'] = 'publishing'
        save(post)
        try:
            token, chat = channel_token(), cfg['chat_id']
            if rubric(post)['kind'] == 'auto' and _battle_result(post, token, chat) is None:
                post.update(state='skipped', error='Битва не вышла или за неё никто не проголосовал')
                save(post)
                out['skipped'] += 1
                continue
            sent, poll_id = _send(token, chat, post)
            link = f"https://t.me/c/{str(chat).replace('-100', '', 1)}/{sent[0]}" if sent else None
            post.update(state='published', published_at=common.iso(now), message_ids=sent, poll_message_id=poll_id,
                        link=link, error=None)
            _log(post, 'вышел')
            save(post)
            out['published'] += 1
        except Exception as exc:  # noqa: BLE001
            post.update(state='failed', error=f'Не выложился: {str(exc)[:300]}')
            save(post)
            out['failed'] += 1
            registry.emit('channel_failed', f"Канал: пост «{rubric(post)['name']}» на {_when(post)} не выложился: "
                          f"{str(exc)[:200]}", level='error', dedup=f"channel:publish:{post['id']}:{post['version']}")
    return out


# ---------- the panel's view ----------

GROUP = {'planned': 'queued', 'making': 'making', 'ready': 'ready', 'publishing': 'out', 'published': 'out',
         'failed': 'problem', 'skipped': 'problem'}


def _sources(post):
    out = []
    for f in (post.get('brief') or {}).get('facts') or []:
        src = str(f.get('source') or '')
        if re.match(r'https?://', src):
            out.append({'title': f.get('fact', '')[:120], 'url': src})
    return out[:8]


def view():
    cfg = settings()
    now = common.now()
    today = common.msk_date(now)
    approvals = {x.get('id'): x.get('version') for x in control().get('approve') or [] if isinstance(x, dict)}
    applied = set(_state().get('applied') or [])
    pending = {x.get('id') for kind in ('rewrite', 'reroll') for x in _fresh(control().get(kind))
               if f"{kind}:{x.get('id', '')}:{x.get('at')}" not in applied}
    days, counts = {}, {'review': 0, 'ready': 0, 'making': 0, 'queued': 0, 'out': 0, 'problem': 0}
    links = []
    cover_req = {x.get('id'): bool(x.get('on')) for x in _fresh(control().get('cover'))  # the last one, not yet applied
                 if f"cover:{x.get('id', '')}:{x.get('at')}" not in applied}
    for p in posts():
        extra = bool(p.get('extra'))
        if extra:  # the owner's link posts: under the link form while they matter, whatever their date
            try:
                age = now - common.parse(p.get('updated_at') or p['slot_at'])
            except (TypeError, ValueError):
                age = dt.timedelta(days=99)
            if age > dt.timedelta(hours=float(cfg['link_wait_hours'] if p['state'] in LINK_PENDING else 48)):
                continue
        elif p.get('dropped') or (p['date'] < today and p['state'] not in ('published',)):
            continue
        elif p['date'] < (dt.date.fromisoformat(today) - dt.timedelta(days=2)).isoformat():
            continue
        spec = rubric(p)
        approved = approvals.get(p['id']) == p.get('version') or spec['kind'] == 'auto'
        group = GROUP.get(p['state'], 'problem')
        text = STATE_TEXT.get(p['state'], p['state'])
        if p['id'] in pending:
            group, text = 'making', 'переписываю по просьбе'
        elif extra and p['state'] == 'planned':
            group, text = 'making', ('переписываю по просьбе' if p.get('wish') else
                                     'нашёл, что форсится — пишу пост' if p.get('rubric') == 'hot' else 'читаю ссылку — пишу пост')
        elif extra and p['state'] == 'making':
            text = 'пишу пост — минут 5–10' if p.get('rubric') == 'hot' else 'пишу пост по ссылке — минут 5–10'
        elif p['state'] == 'ready' and cfg.get('require_approval'):
            if spec['kind'] == 'auto':
                text = 'соберётся сам в своё время'
            elif approved:
                text = (f"одобрен — выйдет {p['date'][8:10]}.{p['date'][5:7]} в {p['time']}" if p.get('scheduled')
                        else 'одобрен — выходит сейчас' if extra else 'одобрен — выйдет в своё время')
            else:
                group, text = 'review', 'готов — одобри, и выйдет сразу' if extra else 'готов — ждёт твоего одобрения'
        counts[group] = counts.get(group, 0) + 1
        has_cover = bool(p.get('has_cover') and p['state'] != 'planned')
        cover_off = (not cover_req[p['id']]) if p['id'] in cover_req else bool(p.get('cover_off'))
        try:  # a cover drawn again keeps its version: the file's time tells the browser it's new
            drawn = int((post_dir(p['id']) / 'cover.jpg').stat().st_mtime) if has_cover else 0
        except OSError:
            drawn = 0
        item = {
            'id': p['id'], 'date': p['date'], 'time': p['time'], 'rubric': p['rubric'],
            'rubric_name': RUBRICS[p['rubric']]['name'],
            'rubric_used': RUBRICS[p['rubric_used']]['name'] if p.get('rubric_used') else None,
            'kind': spec['kind'], 'state': p['state'], 'group': group, 'state_text': text, 'version': p.get('version'),
            'topic': p.get('topic'), 'angle': p.get('angle'), 'text': p.get('text') if p['state'] != 'planned' else None,
            'cover': f"/api/network/channel/cover/{p['id']}?v={p.get('version')}-{drawn}" if has_cover else None,
            'has_cover': has_cover, 'cover_off': cover_off,
            'coverable': has_cover and p['state'] in ('ready', 'failed') and spec['kind'] != 'auto',
            'girl': p.get('girl'), 'shot_url': p.get('shot_url') if not p.get('shot_error') else None,
            'poll': p.get('poll') if p['state'] != 'planned' else None,
            'runs': {k: v for k, v in (p.get('runs') or {}).items()} if p['state'] != 'planned' else None,
            'sources': _sources(p), 'error': p.get('error'), 'link': p.get('link'), 'wish': p.get('wish'),
            'approved': bool(approved and p['state'] in ('ready', 'publishing', 'published')),
            'approvable': p['state'] == 'ready' and spec['kind'] != 'auto' and p['id'] not in pending,
            'editable': p['state'] in ('ready', 'failed') and spec['kind'] != 'auto' and p['id'] not in pending,
            'rerollable': (p['state'] in ('ready', 'failed', 'planned') and spec['kind'] != 'auto' and p['id'] not in pending
                           and not extra),
            'sendable': p['state'] in ('ready', 'published') and bool(p.get('text') or p.get('poll')),
            'sent_me_at': p.get('sent_me_at'),
            # longer than a photo caption: the cover and the text go as two messages
            'split': bool(has_cover and not cover_off and p.get('text') and len(html.unescape(re.sub(
                r'<[^>]+>', '', to_html(p['text'])))) > CAPTION_MAX),
            'extra': extra, 'source_url': p.get('source_url'), 'note': p.get('link_note'),
        }
        if extra:
            links.append(item)
        else:
            days.setdefault(p['date'], []).append(item)
    for x in _fresh(control().get('link')):  # asked a moment ago, root's tick hasn't made the post yet
        if f"link:{x.get('id', '')}:{x.get('at')}" in applied:
            continue
        try:
            at = common.parse(x['at']).astimezone(common.MSK)
        except (KeyError, TypeError, ValueError):
            continue
        links.append({'id': str(x.get('id') or 'link'), 'date': at.date().isoformat(), 'time': at.strftime('%H:%M'),
                      'rubric': 'link', 'rubric_name': RUBRICS['link']['name'], 'rubric_used': None, 'kind': 'long',
                      'state': 'planned', 'group': 'making', 'state_text': 'принял ссылку — начинаю', 'version': 0,
                      'topic': None, 'angle': None, 'text': None, 'cover': None, 'poll': None, 'runs': None, 'sources': [],
                      'error': None, 'link': None, 'wish': None, 'approved': False, 'approvable': False, 'editable': False,
                      'rerollable': False, 'sendable': False, 'sent_me_at': None, 'split': False, 'extra': True,
                      'has_cover': False, 'cover_off': False, 'coverable': False, 'girl': None, 'shot_url': None,
                      'source_url': x.get('url'), 'note': x.get('wish') or None})
        counts['making'] += 1
    links.sort(key=lambda x: (x['date'], x['time']), reverse=True)
    r = radar()
    entries = journal()
    return {
        'links': links,
        'enabled': bool(cfg.get('enabled')), 'require_approval': bool(cfg.get('require_approval')),
        'comments': bool(cfg.get('comments')), 'reactions': bool(cfg.get('reactions')),
        'lead_hours': cfg['lead_hours'],
        'schedule_text': _schedule_text(cfg['schedule']),
        'days': [{'date': d, 'posts': sorted(v, key=lambda x: x['time'])} for d, v in sorted(days.items())],
        'counts': counts,
        'radar': {'at': r.get('at'), 'items': (r.get('items') or [])[:10], 'errors': r.get('errors') or []},
        'journal': {'unused': sum(1 for x in entries if not x.get('used_by')), 'total': len(entries),
                    'recent': [{'at': x['at'], 'text': x['text'][:300], 'used': bool(x.get('used_by'))} for x in entries[-6:]][::-1]},
    }


def _schedule_text(schedule):
    """«1 пост в день, в 10:00 МСК» for the panel's header."""
    per_day = max((len(v) for v in schedule.values()), default=0)
    if not per_day:
        hot = settings().get('hot') or {}
        return (f"сетки нет — «Форсится» до {hot.get('per_day', 5)} постов в день, "
                + ('выходят сами' if hot.get('auto') else 'каждый ждёт «Одобрить»'))
    times = sorted({t for v in schedule.values() for t, _ in v})
    word = 'пост' if per_day == 1 else 'поста' if per_day in (2, 3, 4) else 'постов'
    return f"{per_day} {word} в день, в {' и '.join(times)} МСК"


def cover_path(pid):
    path = post_dir(pid) / 'cover.jpg'
    if not path.is_file():
        raise LookupError(pid)
    return path


# ---------- the command ----------

def tick():
    cfg = settings()
    result = {}
    with common.lock('channel') as acquired:
        if not acquired:
            return {'ok': True, 'skipped': 'другой тик канала ещё идёт'}
        result['requests'] = apply_requests()
        from network import tg_hot
        try:
            result['pool'] = tg_hot.pool_pick()  # 12:00 / 16:00 / 20:00: one post of the owner's 👍 pool
        except Exception as exc:  # noqa: BLE001 — the rest of the tick goes on
            result['pool_error'] = str(exc)[:200]
        if not cfg.get('enabled'):  # paused: only the «Форсится» posts the owner passed with 👍 go out, at their time
            result['publish'] = publish_due(only=lambda p: p.get('rubric') == 'hot' and p.get('owner_vote') == 'yes')
            return {'ok': True, 'disabled': True, **result}
        try:
            chat_refresh()
        except Exception as exc:  # noqa: BLE001 — the old reading stays
            result['chat_error'] = type(exc).__name__
        result['planned'] = plan()
        result['publish'] = publish_due()
    try:
        radar_refresh()
    except Exception as exc:  # noqa: BLE001 — the radar is a helper
        result['radar_error'] = type(exc).__name__
    return {'ok': True, **result}


def make_next():
    """Its own unit (net-channel-make): making a post takes minutes and must never hold the publishing tick."""
    if not settings().get('enabled'):
        return {'ok': True, 'disabled': True}
    with common.lock('channel-make') as acquired:
        if not acquired:
            return {'ok': True, 'skipped': 'пост уже пишется'}
        from network import tg_hot
        tg_hot.maybe_plan()  # «Форсится»: when its time has come, the best fresh story becomes the next post
        made = produce()
    return {'ok': True, 'made': made and {'id': made['id'], 'state': made['state'], 'error': made.get('error')}}


def main(argv):
    argv = list(argv or ['tick'])
    if argv == ['tick']:
        return common.say(tick())
    if argv == ['produce']:
        return common.say(make_next())
    if argv == ['status']:
        return common.say({'ok': True, 'counts': view()['counts'], 'radar_at': radar().get('at'), 'journal': len(journal())})
    if argv == ['radar']:
        return common.say({'ok': True, **(radar_refresh(force=True) or {})})
    if argv and argv[0] in ('hot', 'hot-radar', 'hot-visual', 'hot-remake', 'hot-text', 'hot-emoji', 'hot-dress',
                            'hot-at', 'hot-vote', 'hot-repost', 'hot-youtube'):
        from network import tg_hot
        return tg_hot.main(argv)
    if len(argv) == 2 and argv[0] == 'make':
        with common.lock('channel-make', wait=True):
            post = produce(only=argv[1])
        return common.say({'ok': bool(post), 'post': post and {k: post.get(k) for k in ('id', 'state', 'error', 'topic')}})
    if len(argv) == 2 and argv[0] == 'preview':
        preview(load(argv[1]))
        return common.say({'ok': True})
    if len(argv) >= 2 and argv[0] == 'story':
        return common.say({'ok': True, 'id': journal_add(' '.join(argv[1:]), 'owner')})
    if len(argv) in (2, 3) and argv[0] == 'cover':  # draw a post's cover again: net channel cover <id> [page url]
        with common.lock('channel-make', wait=True):
            post = recover(argv[1], clean_url(argv[2]) if len(argv) == 3 else None)
        return common.say({'ok': True, 'id': post['id'], 'girl': post.get('girl'), 'pose': post.get('pose'),
                           'shot_url': post.get('shot_url'), 'shot_error': post.get('shot_error')})
    if len(argv) >= 2 and argv[0] == 'read-link':  # what the writer will see behind a link (nothing is saved)
        return common.say({'ok': True, **read_link(clean_url(argv[1]))})
    if len(argv) >= 2 and argv[0] == 'link':
        post = link_post(argv[1], ' '.join(argv[2:]) or None)
        kick_maker()
        return common.say({'ok': True, 'id': post['id'], 'state': post['state']})
    return common.say({'ok': False, 'error': 'Используйте net channel tick|produce|status|radar|make <id>|preview <id>|'
                                             'story <текст>|link <ссылка> [что взять]|read-link <ссылка>|hot-radar|hot [N]|'
                                             'hot-visual <id>'}, 2)
