"""The owner's own donor links (owner 2026-10-23: «база доноров в панели… мои ссылки — сразу в базу без проверки,
первыми в очереди»).

The panel writes CONTROL/donors.json — the only folder it may write (root:factory 2770); donor_feed.sync (root) brings
the links into the registry as take donors with the top score: no picture check, no admission, no age limit. Stdlib.
"""
import contextlib
import datetime as dt
import fcntl
import re

from network import common

YT = re.compile(r'^(?:https?://)?(?:www\.|m\.)?(?:youtube\.com/(?:shorts/|live/|watch\?(?:[^#]*&)?v=)|youtu\.be/)'
                r'([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])')
IG = re.compile(r'^(?:https?://)?(?:www\.)?instagram\.com/(?:[A-Za-z0-9._]+/)?(p|reels?|tv)/([A-Za-z0-9_-]{5,20})(?![A-Za-z0-9_-])')
KINDS = ('video', 'carousel')
MAX_LINKS = 300
NOTE_LIMIT = 300
HIDE_DAYS = 30
APPROVE_DAYS = 60   # outlives a trusted channel's month in the base


def path():
    return common.CONTROL / 'donors.json'


def parse(url, kind=None):
    """A YouTube video or an Instagram post / reel -> {'id', 'url', 'platform', 'kind'} (the feed's id scheme)."""
    if kind not in (None, '') + KINDS:
        raise ValueError('Формат: ролик или карусель.')
    url = str(url or '').strip()
    m = YT.match(url)
    if m:
        return {'id': 'yt:' + m.group(1), 'url': f'https://www.youtube.com/shorts/{m.group(1)}', 'platform': 'youtube',
                'kind': kind or 'video'}
    m = IG.match(url)
    if m:
        code = m.group(2)
        kind = kind or ('carousel' if m.group(1) == 'p' else 'video')
        # own-broll takes a reel by its /reel/ link, the carousel mode a post by its /p/ link
        return {'id': 'ig:' + code, 'url': f"https://www.instagram.com/{'reel' if kind == 'video' else 'p'}/{code}/",
                'platform': 'instagram', 'kind': kind}
    raise ValueError('Нужна ссылка на ролик YouTube или на пост / рилс Instagram.')


def _data():
    data = common.read_json(path(), {}) or {}
    data = data if isinstance(data, dict) else {}
    items, gone, back, ok = data.get('donors'), data.get('hidden'), data.get('restored'), data.get('approved')
    every = data.get('everywhere')
    return {'donors': [x for x in items if isinstance(x, dict) and isinstance(x.get('id'), str)] if isinstance(items, list) else [],
            'hidden': {k: v for k, v in gone.items() if isinstance(k, str)} if isinstance(gone, dict) else {},
            'restored': {k: v for k, v in back.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(back, dict) else {},
            'approved': {k: v for k, v in ok.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(ok, dict) else {},
            'everywhere': {k: v for k, v in every.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(every, dict) else {}}


def _at(mark):
    return mark if isinstance(mark, str) else (mark or {}).get('at') if isinstance(mark, dict) else None


def _save(data):
    # a deleted feed card ages out of the feed in 14 days; the mark is kept a little longer (a returned one too)
    kept = {'hidden': {}, 'restored': {}, 'approved': {}, 'everywhere': {}}
    for name, marks in kept.items():
        since = common.now() - dt.timedelta(days=APPROVE_DAYS if name in ('approved', 'everywhere') else HIDE_DAYS)
        for key, mark in data[name].items():
            try:
                if common.parse(_at(mark)) >= since:
                    marks[key] = mark
            except (TypeError, ValueError):
                pass
    common.write_json(path(), {'donors': data['donors'], **kept})


def load():
    return _data()['donors']


def hidden():
    """Videos the owner took out of the base (owner 2026-10-23: «удаление из базы… не полностью — может ролик просто
    не подходящий»): the network does not take them, the panel shows them under «Удалённые» with «Вернуть». Only
    this one video — its author stays in every list."""
    return set(_data()['hidden'])


def hidden_marks():
    """{id: {'at', 'entry'}} — entry is the owner's own link as it was (restored with its note and place)."""
    return {k: {'at': _at(v), 'entry': v.get('entry') if isinstance(v, dict) else None}
            for k, v in _data()['hidden'].items()}


def restored():
    """{id: when} — cards the owner returned from «Пропущено» (owner 2026-10-26: «возможность восстановить из
    пропущенных»): a repeated topic, the bot's «Пропустить», the picture or language rule, a failed donor. The network
    takes them like any other donor of the base; the time tells a new return from an old one (donor_feed.sync)."""
    return dict(_data()['restored'])


def approved():
    """{id: when} — feed cards the owner passed (owner 2026-10-28: «оценка — прошёл он мою проверку или нет, и чтобы
    он использовался как донор только после моего одобрения»). With config donor_approval the network takes a feed
    donor only from here (donor_feed.approved); «Не прошёл» is hide(). His own links need no mark — he added them."""
    return dict(_data()['approved'])


@contextlib.contextmanager
def _locked():
    common.CONTROL.mkdir(parents=True, exist_ok=True)
    with open(common.CONTROL / '.donors.lock', 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def add(url, kind=None, note=''):
    entry = parse(url, kind or None)
    entry.update(note=' '.join(str(note or '').split())[:NOTE_LIMIT], added_at=common.iso())
    with _locked():
        data = _data()
        if any(x['id'] == entry['id'] for x in data['donors']):
            raise ValueError('Эта ссылка уже в базе.')
        if len(data['donors']) >= MAX_LINKS:
            raise ValueError(f'В базе уже {MAX_LINKS} своих ссылок — уберите лишние.')
        data['donors'].append(entry)
        data['hidden'].pop(entry['id'], None)   # added again after a deletion: back in the base
        _save(data)
    return entry


def remove(donor_id):
    """The owner's link out of the list, no mark (a feed card with the same id comes back; hide() takes it out)."""
    with _locked():
        data = _data()
        kept = [x for x in data['donors'] if x['id'] != donor_id]
        if len(kept) == len(data['donors']):
            return False
        data['donors'] = kept
        _save(data)
    return True


def hide(ids):
    """Take videos out of the base: the owner's links leave the list (kept in the mark), every id is marked."""
    ids = {i for i in ids if isinstance(i, str)}
    with _locked():
        data = _data()
        own = {x['id']: x for x in data['donors']}
        data['donors'] = [x for x in data['donors'] if x['id'] not in ids]
        stamp = common.iso()
        for donor_id in ids:
            data['hidden'][donor_id] = {'at': stamp, 'entry': own.get(donor_id)}
            data['approved'].pop(donor_id, None)   # «Не прошёл» after «Прошёл»: the last word counts
            data['everywhere'].pop(donor_id, None)
        _save(data)
    return len(ids)


def restore(ids):
    """Back in the base: the mark goes, the owner's own link returns to its old place in the queue. -> how many."""
    ids = {i for i in ids if isinstance(i, str)}
    with _locked():
        data = _data()
        back = 0
        for donor_id in ids:
            mark = data['hidden'].pop(donor_id, None)
            if mark is None:
                continue
            back += 1
            entry = mark.get('entry') if isinstance(mark, dict) else None
            if isinstance(entry, dict) and not any(x['id'] == donor_id for x in data['donors']):
                data['donors'].append(entry)
        # the queue is the order of adding
        data['donors'].sort(key=lambda x: str(x.get('added_at') or ''))
        _save(data)
    return back


def allow(ids):
    """Back to the network's queue from «Пропущено» (restored()) — the owner's own choice, so passed as well. -> how many."""
    ids = {i for i in ids if isinstance(i, str)}
    with _locked():
        data = _data()
        stamp = common.iso()
        for donor_id in ids:
            data['restored'][donor_id] = stamp
            data['approved'][donor_id] = stamp
        _save(data)
    return len(ids)


def approve(ids):
    """«Прошёл»: the network may take these feed cards (a card taken out of the base comes back with it). -> how many."""
    ids = {i for i in ids if isinstance(i, str)}
    with _locked():
        data = _data()
        stamp = common.iso()
        for donor_id in ids:
            data['approved'][donor_id] = stamp
            mark = data['hidden'].pop(donor_id, None)
            entry = mark.get('entry') if isinstance(mark, dict) else None
            if isinstance(entry, dict) and not any(x['id'] == donor_id for x in data['donors']):
                data['donors'].append(entry)
        data['donors'].sort(key=lambda x: str(x.get('added_at') or ''))
        _save(data)
    return len(ids)


def unapprove(ids):
    """The «Прошёл» mark taken back: the card waits for the owner's check again. -> how many had it."""
    ids = {i for i in ids if isinstance(i, str)}
    with _locked():
        data = _data()
        back = sum(1 for donor_id in ids if data['approved'].pop(donor_id, None) is not None)
        _save(data)
    return back


def everywhere():
    """{id: when} — donors the owner sent to every avatar (owner 2026-11-06: «чтобы один донор с его темой мог пойти на
    все 5 аватаров… в базу доноров в кнопку»): donor_feed makes a copy (#v2, #v3…) for each other active account, one
    account a day, each with its own hook (topics._variant_lines). Works with config variants false too."""
    return dict(_data()['everywhere'])


def spread(ids):
    """«На все аватары»: the mark, and the owner's pass with it (a card waiting for his check or taken out of the base
    comes back, as approve() does). -> how many."""
    ids = {i for i in ids if isinstance(i, str)}
    with _locked():
        data = _data()
        stamp = common.iso()
        for donor_id in ids:
            data['everywhere'][donor_id] = stamp
            data['approved'][donor_id] = stamp
            mark = data['hidden'].pop(donor_id, None)
            entry = mark.get('entry') if isinstance(mark, dict) else None
            if isinstance(entry, dict) and not any(x['id'] == donor_id for x in data['donors']):
                data['donors'].append(entry)
        data['donors'].sort(key=lambda x: str(x.get('added_at') or ''))
        _save(data)
    return len(ids)


def unspread(ids):
    """The mark taken back: copies not started yet leave the week (donor_feed.free_slots). -> how many had it."""
    ids = {i for i in ids if isinstance(i, str)}
    with _locked():
        data = _data()
        back = sum(1 for donor_id in ids if data['everywhere'].pop(donor_id, None) is not None)
        _save(data)
    return back
