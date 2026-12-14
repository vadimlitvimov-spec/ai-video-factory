"""«Контент-план» of the panel (owner 2026-10-24: «база что выкладывать… контент-план на неделю», «вся неделя»,
«сам, если не убрал»).

Read only: the week's slots as «Неделя» of the donor base lays them out (donors_view.week), each with its release — the
state, the ready media (releases/<id>/media), the captions, the word and the gift, the links once out. The writes go to
CONTROL/plan.json (network/content_plan): «Убрать», «Одобрить» and, owner 27.10, a post dragged onto another one —
«поменять местами»; root's net-week applies them and the network makes what changed.
"""
import contextlib
import fcntl
import os
import re
import sqlite3
import subprocess
import threading
from pathlib import Path

from network import autoreply, common, content_plan

from . import donors_view
from .store import read_connection

MEDIA = re.compile(r'[a-z0-9][a-z0-9._-]{0,60}\.(mp4|jpg|jpeg|png)')
TYPES = {'.mp4': 'video/mp4', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png'}
GIFT_LIMIT = 6000
# owner 2026-10-28 «панель лагает»: the week's cards showed the full files (covers 0.3–0.6 MB, carousel slides 2–4 MB
# each, autoplaying) — 18 MB a screen through the VPN tunnel; now they load small frames, made once per file version.
THUMBS = Path(os.environ.get('PLAN_THUMBS', '/tmp/plan-thumbs'))
THUMB_WIDTH = 320  # cards are 160 css px wide
_thumb_slots = threading.BoundedSemaphore(2)  # a week of cards must not start ffmpeg per card (unit TasksMax=64)
TEXT = {
    'planned': 'в очереди на сборку', 'starting': 'собирается', 'producing': 'собирается',
    'produced': 'собран — пишу подписи', 'preparing': 'собран — пишу подписи', 'ready': 'готов',
    'held': 'готов, площадки не подключены', 'publishing': 'выкладывается', 'published': 'вышел',
    'publish_failed': 'не выложился', 'failed': 'не собрался',
}
# owner 2026-11-25: «в карточке оставлять оценку ролику 1-10» — the owner's own score of a made post, kept by
# its order (the made video: it moves with a dragged post) in CONTROL/ratings.json; publishing does not read it.
RATEABLE = ('produced', 'preparing', 'ready', 'held', 'publishing', 'published', 'publish_failed')
GROUP = {'planned': 'queued', 'starting': 'making', 'producing': 'making', 'produced': 'making', 'preparing': 'making',
         'ready': 'ready', 'held': 'ready', 'publishing': 'out', 'published': 'out', 'publish_failed': 'problem',
         'failed': 'problem'}


def _rid(date, account, kind):
    return f'{date.replace("-", "")}-{account}-{kind}'


def _media(release_id, value):
    name = str(value or '').rsplit('/', 1)[-1]
    if not MEDIA.fullmatch(name):
        return None
    try:  # owner 28.10: a rebuilt post keeps its file names — the version makes the browser fetch the new file
        version = f'?v={(common.RELEASES / release_id / "media" / name).stat().st_mtime_ns // 1_000_000}'
    except OSError:
        version = ''
    return f'/api/network/plan/media/{release_id}/{name}{version}'


def _post(release):
    """The ready post from the publisher's prepared files and texts (per platform:format)."""
    prepared = release.get('prepared') or {}
    if not isinstance(prepared, dict) or not prepared:
        return None
    rid, post = release['id'], {'word': None, 'instagram': None, 'youtube': None, 'video': None, 'cover': None, 'slides': []}
    for key, item in prepared.items():
        if not isinstance(item, dict):
            continue
        post['video'] = post['video'] or _media(rid, item.get('video'))
        post['cover'] = post['cover'] or _media(rid, item.get('cover'))
        if isinstance(item.get('items'), list) and not post['slides']:
            post['slides'] = [m for m in (_media(rid, x) for x in item['items']) if m]
        word = item.get('word')
        if word and word != 'None':
            post['word'] = word
        if key.startswith('instagram:'):
            post['instagram'] = {'caption': item.get('caption') or ''}
        elif key.startswith('youtube:'):
            post['youtube'] = {k: item.get(k) for k in ('title', 'description', 'hashtags', 'tags')}
    return post


def _gift(release):
    try:
        text = autoreply.gift_path(release).read_text(encoding='utf-8')
    except (OSError, UnicodeError, ValueError):
        return None
    return text.strip()[:GIFT_LIMIT] or None


def _order(release):
    slug, mode = release.get('order_slug'), release.get('order_mode')
    if not slug or release['state'] in ('planned', 'skipped'):
        return None
    return {'slug': slug, 'href': ('#/carousels/' if mode == 'carousel' else '#/own-broll/') + slug}


def view():
    week = donors_view.week()
    dates = [d['date'] for d in week['days']]
    rows, pubs = {}, {}
    try:
        with read_connection() as conn:
            if dates:
                for r in conn.execute('SELECT * FROM releases WHERE date>=? AND date<=?', (dates[0], dates[-1])).fetchall():
                    rows[r['id']] = r
                for p in conn.execute('SELECT * FROM publications WHERE release_id IN (SELECT id FROM releases '
                                      'WHERE date>=? AND date<=?)', (dates[0], dates[-1])).fetchall():
                    pubs.setdefault(p['release_id'], []).append(p)
    except sqlite3.Error:
        pass
    pending = {(x['release'], x.get('donor')) for x in content_plan.requests()}
    swapping = _swapping()
    redoing = content_plan.remaking()   # owner 25.11: «Переделать» — not applied by root yet
    # owner 26.10: a ready post goes out only after «Одобрить» (config require_approval)
    approvals, need = content_plan.approvals(), bool(common.config().get('require_approval'))
    scores = _ratings()
    counts = {'ready': 0, 'making': 0, 'queued': 0, 'out': 0, 'problem': 0, 'removing': 0, 'empty': 0, 'review': 0}
    days = []
    for day in week['days']:
        slots = []
        for s in day['slots']:
            rid = s.get('release') or _rid(day['date'], s['account'], s['kind'])   # owner 20.11: -2, -3 slots
            r = rows.get(rid)
            slot = {**s, 'release': rid, 'date': day['date']}
            if r is None or not r['donor_id']:
                counts['empty'] += 1
                # owner 27.10: a post may be dragged onto an empty slot of the week (laid out, no donor yet)
                slot['droppable'] = bool(r is not None and r['state'] == 'skipped' and rid not in swapping)
                slots.append(slot)
                continue
            removing = (rid, r['donor_id']) in pending
            moving = rid in swapping
            remaking = rid in redoing and not removing and not moving
            group = 'removing' if removing or moving else 'making' if remaking else GROUP.get(r['state'], 'problem')
            mark = approvals.get(rid)
            approved = bool(mark and mark['donor'] == r['donor_id'])
            text = ('убираю — соберу замену' if removing else 'меняю местами' if moving
                    else 'переделываю с нуля' if remaking else TEXT.get(r['state'], r['state']))
            if not removing and not moving and not remaking and need and r['state'] in ('ready', 'held'):
                if approved:
                    text = 'одобрен — выйдет в своё время'
                else:
                    group, text = 'review', 'готов — ждёт твоего одобрения'
            if group in counts:
                counts[group] += 1
            slot.update(
                approved=approved and not remaking,
                approvable=need and not removing and not remaking and r['state'] in ('ready', 'held'),
                state=r['state'], group=group, state_text=text,
                donor_id=r['donor_id'], topic=r['topic'], error=r['error'] if r['state'] in ('failed', 'publish_failed') else None,
                order=_order(r), post=_post(r), gift=_gift(r) if r['state'] in ('ready', 'held', 'publishing', 'published') else None,
                links=[{'platform': p['platform'], 'format': p['format'], 'url': p['permalink']}
                       for p in pubs.get(rid, []) if p['state'] == 'published' and p['permalink']],
                removable=not removing and not moving and r['state'] in content_plan.REMOVABLE,
                swappable=not removing and not moving and not remaking and r['state'] in content_plan.REMOVABLE,
                remakeable=(not removing and not moving and not remaking and r['kind'] == 'video'
                            and r['state'] in content_plan.REMAKEABLE),
                remaking=remaking,
                rateable=bool(r['order_slug']) and r['state'] in RATEABLE,
                rating=(scores.get(r['order_slug']) or {}).get('score') if r['order_slug'] else None,
            )
            slots.append(slot)
        days.append({'date': day['date'], 'slots': slots})
    total = sum(len(d['slots']) for d in days)
    return {'days': days, 'counts': counts, 'total': total, 'plan_days': week['plan_days'], 'accounts': week['accounts'],
            'running': week['running'], 'lead_days': round(max(common.config()['lead_minutes'].values()) / 1440, 1),
            'require_approval': need}


def approve(body):
    """{'release', 'donor', 'on'} -> the owner's approval (network.content_plan) — only a ready post of that donor."""
    rid = body.get('release') if isinstance(body, dict) else None
    donor = body.get('donor') if isinstance(body, dict) else None
    on = bool(body.get('on', True)) if isinstance(body, dict) else True
    if not isinstance(rid, str) or not content_plan.RELEASE.fullmatch(rid):
        raise ValueError('Нет такого поста.')
    try:
        with read_connection() as conn:
            release = conn.execute('SELECT * FROM releases WHERE id=?', (rid,)).fetchone()
    except sqlite3.Error:
        raise ValueError('Реестр сети сейчас недоступен — попробуйте через минуту.') from None
    if release is None or release['donor_id'] != donor:
        raise ValueError('Пост уже поменялся — обновите страницу.')
    if on and release['state'] not in ('ready', 'held'):
        raise ValueError('Пост ещё не готов — одобрить можно, когда он соберётся.')
    if not on and release['state'] in ('publishing', 'published'):
        raise ValueError('Пост уже выкладывается или вышел.')
    content_plan.approve(rid, donor, on)
    return {'ok': True}


def _ratings_path():
    return common.CONTROL / 'ratings.json'


def _ratings():
    data = common.read_json(_ratings_path(), {}) or {}
    items = data.get('orders') if isinstance(data, dict) else None
    return items if isinstance(items, dict) else {}


@contextlib.contextmanager
def _ratings_locked():
    common.CONTROL.mkdir(parents=True, exist_ok=True)
    with open(common.CONTROL / '.ratings.lock', 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def rate(body):
    """{'release', 'donor', 'score'} -> the owner's score 1..10 of this made post (None clears it)."""
    body = body if isinstance(body, dict) else {}
    rid, donor, score = body.get('release'), body.get('donor'), body.get('score')
    if not isinstance(rid, str) or not content_plan.RELEASE.fullmatch(rid):
        raise ValueError('Нет такого поста.')
    if score is not None and (isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 10):
        raise ValueError('Оценка — число от 1 до 10.')
    try:
        with read_connection() as conn:
            release = conn.execute('SELECT * FROM releases WHERE id=?', (rid,)).fetchone()
    except sqlite3.Error:
        raise ValueError('Реестр сети сейчас недоступен — попробуйте через минуту.') from None
    if release is None or release['donor_id'] != donor or not release['order_slug']:
        raise ValueError('Пост уже поменялся — обновите страницу.')
    if release['state'] not in RATEABLE:
        raise ValueError('Оценить можно, когда пост соберётся.')
    slug = release['order_slug']
    with _ratings_locked():
        data = common.read_json(_ratings_path(), {}) or {}
        data = data if isinstance(data, dict) else {}
        items = data.get('orders') if isinstance(data.get('orders'), dict) else {}
        if score is None:
            items.pop(slug, None)
        else:
            items[slug] = {'score': score, 'release': rid, 'donor': donor, 'account': release['account'],
                           'date': release['date'], 'kind': release['kind'], 'topic': release['topic'], 'at': common.iso()}
        common.write_json(_ratings_path(), {**data, 'orders': items})
    return {'ok': True, 'score': score}


def remove(body):
    """{'release', 'donor'} -> the request for root (network.content_plan)."""
    rid = body.get('release') if isinstance(body, dict) else None
    donor = body.get('donor') if isinstance(body, dict) else None
    if not isinstance(rid, str) or not content_plan.RELEASE.fullmatch(rid):
        raise ValueError('Нет такого поста.')
    try:
        with read_connection() as conn:
            release = conn.execute('SELECT * FROM releases WHERE id=?', (rid,)).fetchone()
    except sqlite3.Error:
        raise ValueError('Реестр сети сейчас недоступен — попробуйте через минуту.') from None
    if release is None or release['donor_id'] != donor:
        raise ValueError('Пост уже поменялся — обновите страницу.')
    if release['state'] not in content_plan.REMOVABLE:
        raise ValueError('Этот пост уже выкладывается или вышел — убрать нельзя.')
    content_plan.request(rid, donor)
    return {'ok': True}


def remake(body):
    """{'release', 'donor'} -> «Переделать» for root (network.content_plan): the video is made again from zero, same donor."""
    rid = body.get('release') if isinstance(body, dict) else None
    donor = body.get('donor') if isinstance(body, dict) else None
    if not isinstance(rid, str) or not content_plan.RELEASE.fullmatch(rid):
        raise ValueError('Нет такого поста.')
    try:
        with read_connection() as conn:
            release = conn.execute('SELECT * FROM releases WHERE id=?', (rid,)).fetchone()
    except sqlite3.Error:
        raise ValueError('Реестр сети сейчас недоступен — попробуйте через минуту.') from None
    if release is None or release['donor_id'] != donor:
        raise ValueError('Пост уже поменялся — обновите страницу.')
    if release['kind'] != 'video':
        raise ValueError('Переделать можно только ролик.')
    if release['state'] not in content_plan.REMAKEABLE:
        raise ValueError('Этот ролик ещё не собирался, уже выкладывается или вышел — переделывать нечего.')
    content_plan.remake(rid, donor)
    return {'ok': True}


def _swapping():
    """Releases of a swap root's net-week has not applied yet (it marks an applied one in kv)."""
    items = content_plan.swaps()
    if not items:
        return set()
    keys = {f"plan:swapped:{x['a']}:{x.get('a_donor')}:{x['b']}:{x.get('b_donor')}": x for x in items}
    try:
        with read_connection() as conn:
            done = {r['key'] for r in conn.execute(
                f"SELECT key FROM kv WHERE key IN ({','.join('?' * len(keys))})", list(keys)).fetchall()}
    except sqlite3.Error:
        return set()
    return {rid for key, x in keys.items() if key not in done for rid in (x['a'], x['b'])}


def swap(body):
    """{'a', 'a_donor', 'b', 'b_donor'} -> the owner's swap for root (network.content_plan): post A dragged onto post B
    (b_donor null — an empty slot). Each slot keeps its format: a YouTube donor goes either way."""
    body = body if isinstance(body, dict) else {}
    a, b, a_donor, b_donor = body.get('a'), body.get('b'), body.get('a_donor'), body.get('b_donor')
    for rid in (a, b):
        if not isinstance(rid, str) or not content_plan.RELEASE.fullmatch(rid):
            raise ValueError('Нет такого поста.')
    if a == b:
        raise ValueError('Это тот же пост.')
    try:
        with read_connection() as conn:
            rows = {r['id']: r for r in conn.execute('SELECT * FROM releases WHERE id IN (?, ?)', (a, b)).fetchall()}
            ids = [x for x in (a_donor, b_donor) if isinstance(x, str)]
            donors = {d['id']: d for d in conn.execute(
                f"SELECT * FROM donors WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()} if ids else {}
    except sqlite3.Error:
        raise ValueError('Реестр сети сейчас недоступен — попробуйте через минуту.') from None
    ra, rb = rows.get(a), rows.get(b)
    if ra is None or rb is None or not ra['donor_id'] or ra['donor_id'] != a_donor or rb['donor_id'] != b_donor:
        raise ValueError('Пост уже поменялся — обновите страницу.')
    # owner 2026-11-18 (the slot of an applied «Убрать» refused a drop for 14 days): a removal holds a post only while
    # the post still has that donor — as view() shows it; applied requests stay in plan.json for KEEP_DAYS
    removing = {(x['release'], x.get('donor')) for x in content_plan.requests()}
    swapping = _swapping()
    if ((a, ra['donor_id']) in removing or (rb['donor_id'] and (b, rb['donor_id']) in removing)
            or a in swapping or b in swapping):
        raise ValueError('Этот пост уже убирается или переставляется — подождите минуту.')
    if ra['state'] not in content_plan.REMOVABLE or (rb['donor_id'] and rb['state'] not in content_plan.REMOVABLE):
        raise ValueError('Пост уже выкладывается или вышел — переставить нельзя.')
    if not rb['donor_id'] and rb['state'] != 'skipped':
        raise ValueError('Этот слот занят — обновите страницу.')
    if min(ra['date'], rb['date']) < common.msk_date():
        raise ValueError('Этот день уже прошёл.')
    da, db = donors.get(a_donor), donors.get(b_donor)
    if da is None or (b_donor and db is None):
        raise ValueError('Донора уже нет в базе — обновите страницу.')
    for donor, kind in ((da, rb['kind']), (db, ra['kind'])):
        if donor is not None and not content_plan.fits(donor, kind):
            raise ValueError('Карусель из Instagram не станет роликом, а рилс из Instagram — каруселью. '
                             'Ролики YouTube переставляются в любой формат.')
    content_plan.swap(a, a_donor, b, b_donor)
    return {'ok': True}


def media_path(release_id, name):
    if not content_plan.RELEASE.fullmatch(release_id or '') or not MEDIA.fullmatch(name or ''):
        raise LookupError(name)
    path = common.RELEASES / release_id / 'media' / name
    if not path.is_file():
        raise LookupError(name)
    return path, TYPES[path.suffix.lower()]


def thumb(release_id, name, end=False):
    """A small JPEG of a plan picture or video: a video's frame at 1.5 s, with `end` — its last frame (a carousel slide
    after its animation, the finished slide). Cached in THUMBS/<release>/ per file version."""
    path, media = media_path(release_id, name)
    st = path.stat()
    out = THUMBS / release_id / f'{name}-{st.st_mtime_ns:x}-{st.st_size:x}-{"end" if end else "at"}.jpg'
    if out.is_file():
        return out
    with _thumb_slots:
        if out.is_file():
            return out
        out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = out.with_name(f'.{out.name}.{threading.get_ident()}.part')
        try:
            if media.startswith('image/'):
                from PIL import Image
                with Image.open(path) as im:
                    im.draft('RGB', (THUMB_WIDTH * 2, THUMB_WIDTH * 4))
                    im = im.convert('RGB')
                    im.thumbnail((THUMB_WIDTH, THUMB_WIDTH * 4))
                    im.save(tmp, 'JPEG', quality=80)
            else:
                for seek in ((['-sseof', '-0.3'],) if end else ()) + (['-ss', '1.5'], ['-ss', '0']):
                    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-threads', '1', '-filter_threads', '1',
                                    *seek, '-i', str(path), '-frames:v', '1', '-vf', f'scale={THUMB_WIDTH}:-2',
                                    '-c:v', 'mjpeg', '-q:v', '4', '-f', 'image2', '-update', '1', str(tmp)],
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
                    if tmp.is_file() and tmp.stat().st_size:
                        break
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        if tmp.is_file() and tmp.stat().st_size:
            os.replace(tmp, out)
            for old in out.parent.glob(f'{name}-*.jpg'):  # frames of a rebuilt post's old file
                if old != out and old.name.endswith(out.name[-7:]):
                    old.unlink(missing_ok=True)
            return out
        tmp.unlink(missing_ok=True)
    raise LookupError(name)
