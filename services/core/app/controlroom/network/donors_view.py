"""«База доноров» of the panel (owner 2026-10-23: «база видео в панели, туда ссылки идут + сам добавляю понравившиеся;
мои ссылки — сразу в базу без проверки, первыми в очереди»).

Read only: the donor feed (feed.sqlite — the night's cards with the picture check and the points, and what the owner
did with them in the bot) and the network registry (who took a donor, when). The one write is the owner's own list
(network/manual.py → CONTROL/donors.json); donor_feed.sync brings it into the network's pool.
"""
import datetime as dt
import json
import re
import sqlite3

from network import accounts as account_store
from network import common, donor_feed, donor_screen, manual, planner, registry

from .store import read_connection

DAYS = 14
ID = re.compile(r'(yt|ig):[A-Za-z0-9_-]{5,20}')
RELEASE_STATES = {'planned': 'запланирован', 'starting': 'делается', 'producing': 'делается', 'produced': 'готов',
                  'preparing': 'готов', 'ready': 'готов', 'held': 'ждёт доступа к площадке', 'publishing': 'выкладывается',
                  'published': 'выложен', 'publish_failed': 'не выложен'}


def _msk(stamp):
    if stamp in (None, ''):
        return None
    when = (dt.datetime.fromtimestamp(stamp, dt.timezone.utc) if isinstance(stamp, (int, float))
            else common.parse(stamp))
    return when.astimezone(common.MSK).isoformat(timespec='seconds')


def _feed_items():
    if not common.FEED_DB.is_file():
        return []
    try:
        conn = sqlite3.connect(f'file:{common.FEED_DB}?mode=ro', uri=True, timeout=3)
        conn.row_factory = sqlite3.Row
        try:
            since = common.now().timestamp() - DAYS * 86400
            rows = conn.execute("SELECT * FROM items WHERE card LIKE '%\"points\"%' AND published>=? "
                                "ORDER BY published DESC",
                                (common.now().timestamp() - donor_screen.TRUSTED_MAX_AGE * 86400,)).fetchall()
            # the agents' rejections (news, narrow…) never reached the owner's bot either; a trusted channel's pick
            # stays a month (owner 2026-10-23)
            cards = [(r, json.loads(r['card'] or '{}')) for r in rows]
            # 'seen' with a card: a trusted channel's short the agents checked that did not get a place this week
            return [r for r, c in cards if c.get('verdict') in donor_feed.VERDICTS and r['state'] != 'seen'
                    and (r['published'] >= since or c.get('trusted'))]
        finally:
            conn.close()
    except sqlite3.Error:
        return []


def _secs(value):
    """Video length in whole seconds, or None when unknown (carousels, old cards)."""
    try:
        return round(float(value)) if value and float(value) > 0 else None
    except (TypeError, ValueError):
        return None


def _network():
    """donor id -> registry donor; donor id (variants folded to the base) -> its live releases."""
    donors, releases = {}, {}
    try:
        with read_connection() as conn:
            for d in conn.execute("SELECT * FROM donors WHERE card LIKE '%\"source\"%'").fetchall():
                donors[d['id']] = d
            for r in conn.execute("SELECT * FROM releases WHERE donor_id IS NOT NULL AND state NOT IN ('skipped','failed') "
                                  'ORDER BY date').fetchall():
                releases.setdefault(donor_feed.base_of(r['donor_id']), []).append(r)
    except sqlite3.Error:
        pass
    return donors, releases


def _named():
    """Donor ids any release names, live or not: registry.donor_used keeps them out of the pool for good."""
    try:
        with read_connection() as conn:
            return {r['donor_id'] for r in conn.execute('SELECT DISTINCT donor_id FROM releases WHERE donor_id IS NOT NULL')}
    except sqlite3.Error:
        return set()


def _started(rels):
    """A release past 'planned' (owner 2026-10-23, the week ahead: a planned one can still be taken out)."""
    return any(r['state'] != 'planned' for r in rels)


# under «Пропущено»; owner 2026-10-26 «возможность восстановить из пропущенных» — «Вернуть в очередь» (manual.allow)
SKIPPED = ('skipped', 'feed', 'failed')
# «На все аватары» (owner 2026-11-06): a donor the network may take or took — a card on the check passes with it
SPREADABLE = ('pool', 'picked', 'review', 'network')
PAIN_KINDS = {'limits': 'лимиты, деньги и подписки', 'access': 'блокировки и доступ', 'ai_text': 'текст звучит как ИИ',
              'routine': 'время и рутина', 'bad_answers': 'ИИ отвечает плохо'}


def _pain(card):
    """Owner 05.11 («почему в карточках не указывается какая боль и какое решение»): the mass pain (0–2, a feed card's
    points.pain or a network donor's pain), its kind, the viewer's words and the solution; {} for a card without it."""
    card = card or {}
    points = card.get('points') or {}
    if 'pain' not in points and 'pain' not in card and not card.get('solution_line'):
        return {}
    try:
        level = int(points.get('pain', card.get('pain')) or 0)
    except (TypeError, ValueError):
        level = 0
    return {'pain': level, 'pain_kind': PAIN_KINDS.get(card.get('pain_kind') or ''),
            'pain_line': card.get('pain_line') or '', 'solution_line': card.get('solution_line') or ''}


def _status(key, feed_state, donor, rels, nicks, running, back=None):
    """back: when the owner returned the card from «Пропущено» (manual.restored)."""
    if rels:
        parts = [f"@{nicks.get(r['account'], r['account'])} · {'карусель' if r['kind'] == 'carousel' else 'ролик'} "
                 f"{dt.date.fromisoformat(r['date']):%d.%m} · {RELEASE_STATES.get(r['state'], r['state'])}" for r in rels]
        return 'network', 'Взяла сеть: ' + '; '.join(parts)
    if feed_state == 'taken':
        return 'owner', 'Взял ты из бота'
    if feed_state == 'skipped' and not back:
        return 'skipped', 'Пропущен тобой в боте'
    if donor and donor['status'] in ('picked', 'reserve') and donor.get('picked_for'):
        word = 'Выбран сетью' if donor['status'] == 'picked' else 'Запасной'
        return 'picked', f"{word} на {dt.date.fromisoformat(donor['picked_for']):%d.%m}"
    # a failed donor the owner returned waits for the next sync (net-week.path runs it at once); failed again — shown
    if donor and donor['status'] == 'failed' and not (back and (donor.get('card') or {}).get('restored_at') != back):
        return 'failed', 'Не получился: ' + (donor.get('note') or 'сбой заказа')
    if feed_state == 'dup' and not back:   # 'net' with no release now: the week gave the donor back to the pool
        return 'skipped', 'Повтор темы'
    if back:
        return 'pool', 'Вернул ты · в очереди сети' if running else 'Вернул ты · в очереди, сеть остановлена'
    return 'pool', 'В очереди сети' if running else 'В очереди · сеть остановлена'


def listing():
    running = common.running()
    donors, releases = _network()
    nicks = {}
    for card in (common.read_json(common.ACCOUNTS_FILE, {}) or {}).get('accounts') or []:
        if isinstance(card, dict) and card.get('id'):
            nicks[card['id']] = str(card.get('nick') or card['id']).lstrip('@')
    items, seen = [], set()
    feed = _feed_items()
    by_key = {it['key']: it for it in feed}
    marks = manual.hidden_marks()   # taken out by the owner: listed under «Не прошли», can come back
    restored = manual.restored()    # returned by the owner from «Пропущено»
    ok = donor_feed.approved()      # owner 2026-10-28: passed by him — None, no such rule
    named = _named()
    own = manual.load()
    gone = [m['entry'] for m in marks.values() if isinstance(m.get('entry'), dict)]
    for position, entry in enumerate(own + gone):
        donor = donors.get(entry['id'])
        meta = ((donor or {}).get('card') or {}).get('meta') or {}
        fed = by_key.get(entry['id'])   # the owner's link that is also a feed card: its topic, author and cover
        fcard = json.loads(fed['card'] or '{}') if fed else {}
        rels = releases.get(entry['id'], [])
        code, text = _status(entry['id'], None, donor, rels, nicks, running, restored.get(entry['id']))
        if code == 'pool' and not donor:
            text = 'Ждёт подбора сети' if running else 'Ждёт запуска сети'
        items.append({
            '_started': _started(rels),
            'id': entry['id'], 'url': entry['url'], 'platform': entry.get('platform'), 'kind': entry.get('kind'),
            'source': 'manual', 'title': meta.get('title') or fcard.get('topic') or (fed['title'] if fed else None),
            'note': entry.get('note') or '', 'author': meta.get('channel') or (fed['author'] if fed else None),
            'added_at': _msk(entry.get('added_at')),
            'published_at': _msk(meta.get('published_at')) or (_msk(fed['published']) if fed else None),
            'views': meta.get('views') or (fed['views'] if fed else None), 'likes': meta.get('likes'),
            # owner 18.11 «пусть ещё будет показываться длительность ролика»
            'duration': _secs((donor or {}).get('duration') or meta.get('duration') or (fed['duration'] if fed else None)),
            'hook': fcard.get('hook'), 'status': code, 'status_text': text, **_pain(fcard),
            'queue': position + 1, 'removable': not _started(rels), 'thumb': bool(fed and _cover(fed)),
            'restorable': code == 'failed' and entry['id'] not in named,
            # owner 20.11: a link he sent the bot carries the «Прошёл» mark (feed_bot.add_link) — «✓ Прошёл проверку»
            'approved': ok is not None and entry['id'] in ok and code != 'network',
        })
        seen.add(entry['id'])
    for it in feed:
        if it['key'] in seen:
            continue
        seen.add(it['key'])
        card = json.loads(it['card'] or '{}')
        donor = donors.get(it['key'])
        rels = releases.get(it['key'], [])
        back = restored.get(it['key'])
        code, text = _status(it['key'], it['state'], donor, rels, nicks, running, back)
        passed = ok is not None and it['key'] in ok
        if code == 'pool' and not donor_feed.donor_of(it, restored_at=back):
            code, text = 'feed', 'Только в ленте: сети не подходит (' + (
                'картинка' if it['kind'] == 'video' and (card.get('visual') or {}).get('verdict') not in donor_feed.PICTURES
                else 'русский ролик' if it['kind'] == 'video' and it['lang'] == 'ru' else 'формат') + ')'
        elif code in ('pool', 'picked') and ok is not None and not passed:
            code, text = 'review', 'Ждёт твоей проверки — без «Прошёл» сеть не возьмёт'
        elif code == 'pool' and passed:
            text = 'Прошёл твою проверку · в очереди сети' if running else 'Прошёл твою проверку · в очереди, сеть остановлена'
        items.append({
            '_started': _started(rels),
            'id': it['key'], 'url': it['url'], 'platform': 'youtube' if it['platform'] == 'yt' else 'instagram',
            'kind': it['kind'], 'source': 'feed', 'title': card.get('topic') or it['title'], 'note': '',
            'author': it['author'], 'added_at': _msk(it['first_seen']),
            'published_at': _msk(it['published']), 'views': it['views'], 'likes': it['likes'],
            'duration': _secs(it['duration']),
            'total': card.get('total'), 'verdict': card.get('verdict'), 'picture': (card.get('visual') or {}).get('verdict'),
            'hook': card.get('hook'), 'gift_idea': card.get('gift_idea'), 'status': code, 'status_text': text,
            'removable': not _started(rels), 'thumb': _cover(it) is not None,
            'restorable': code in SKIPPED and it['kind'] in common.KINDS and it['key'] not in named,
            'trusted': card.get('trusted'), 'rank': card.get('rank'), 'useful_s': card.get('useful_s'), **_pain(card),
            # owner 06.11 («Только "уже делали"»): no longer a skip — the panel says what the network made before
            'duplicate_of': (card.get('duplicate_of') or '').strip() or None,
            'cta_at': card.get('cta_at'),
            # «Прошёл» / «Не прошёл» (removable) on a card waiting; a pass taken back while no release started
            'approvable': code == 'review', 'approved': passed and code != 'network',
            'unapprovable': passed and code in ('pool', 'picked') and not _started(rels),
        })
    for item in items:
        mark = marks.get(item['id'])
        started = item.pop('_started')
        if mark and not started:   # a release only planned gives the donor back on the next run
            when = f" {dt.datetime.fromisoformat(_msk(mark['at'])):%d.%m}" if mark.get('at') else ''
            item.update(status='deleted', status_text=f'Не прошёл · убран из базы{when} — сеть не возьмёт, можно вернуть',
                        removable=False, restorable=True, queue=None, approvable=False, approved=False,
                        unapprovable=False)
    # owner 06.11 «чтобы один донор с его темой мог пойти на все 5 аватаров»: the mark, and how many avatars have it
    marked = manual.everywhere()
    spread = donor_feed.spread_kinds()
    for item in items:
        of = spread.get(item['kind'], 0)
        done = len({r['account'] for r in releases.get(item['id'], [])})
        on = item['id'] in marked and item['status'] != 'deleted'
        item.update(everywhere=on, spread_of=of, spread_done=done,
                    spreadable=not on and of >= 2 and done < of and item['status'] in SPREADABLE)
    counts = {}
    for item in items:
        counts[item['status']] = counts.get(item['status'], 0) + 1
    return {'items': items, 'counts': counts, 'manual': sum(1 for i in items if i['source'] == 'manual'),
            'running': running, 'source': common.config().get('donor_source', 'own'), 'days': DAYS,
            'approval': ok is not None}


def week():
    """«Неделя» (owner 2026-10-23: «база на неделю сразу — я бы их отсматривал заодно и убирал лишнее»): the network's
    releases from today for config plan_days — day, account, format and the donor of each (donor_feed.week lays them
    out) — and how far the base reaches beyond them."""
    config = common.config()
    days = max(1, int(config.get('plan_days') or 1))
    start = dt.date.fromisoformat(common.msk_date())
    dates = [(start + dt.timedelta(days=n)).isoformat() for n in range(days)]
    cards = [c for c in (common.read_json(common.ACCOUNTS_FILE, {}) or {}).get('accounts') or []
             if isinstance(c, dict) and c.get('id') and c.get('status') in ('pilot', 'live')]
    hidden = manual.hidden()
    marked = manual.everywhere()
    spread = donor_feed.spread_kinds()
    feed = {it['key']: it for it in _feed_items()}
    rows, donors, pool = {}, {}, []
    try:
        with read_connection() as conn:
            for r in conn.execute('SELECT * FROM releases WHERE date>=? AND date<=?', (dates[0], dates[-1])).fetchall():
                rows[r['id']] = r   # owner 20.11: several videos a day — a slot is its release id (common.release_id)
            ids = sorted({r['donor_id'] for r in rows.values() if r['donor_id']})
            for d in conn.execute(f"SELECT * FROM donors WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall():
                donors[d['id']] = d
            pool = conn.execute("SELECT * FROM donors WHERE status IN ('screened','picked','reserve') "
                                "AND card LIKE '%\"source\"%'").fetchall()
    except sqlite3.Error:
        pass

    def slot(date, card, kind, rid, time):
        out = {'account': card['id'], 'nick': str(card.get('nick') or card['id']).lstrip('@'), 'kind': kind,
               'time': time, 'release': rid}
        r = rows.get(rid)
        if r is None:
            return {**out, 'state': 'none', 'state_text': 'ещё не разложено'}
        if not r['donor_id']:
            empty = r['state'] == 'skipped' and r['error'] == planner.SHORTAGE_ERROR
            return {**out, 'state': 'empty' if empty else r['state'],
                    'state_text': 'нет донора' if empty else f"пропущен: {r['error'] or 'без причины'}"}
        d = donors.get(r['donor_id']) or {}
        dcard = d.get('card') or {}
        base = donor_feed.base_of(r['donor_id'])
        fed = feed.get(dcard.get('feed_key') or base)
        of = spread.get(kind, 0)
        on = base in marked   # owner 06.11 «на все 5 аватаров»: which copy this is, a button on the donor's own slot
        state = RELEASE_STATES.get(r['state'], {'failed': 'не вышел', 'skipped': 'пропущен'}.get(r['state'], r['state']))
        return {**out, 'state': r['state'], 'state_text': state, 'donor': {
            'id': r['donor_id'], 'base': base, 'url': d.get('url'), 'title': d.get('topic') or d.get('title'),
            'author': d.get('channel'), 'platform': d.get('platform'), 'source': dcard.get('source'),
            'total': dcard.get('feed_total'), 'picture': dcard.get('picture'),
            'hook': dcard.get('hook') or (json.loads(fed['card'] or '{}').get('hook') if fed else None),
            'note': dcard.get('note'), 'views': d.get('views'), 'variant': bool(dcard.get('variant_of')),
            'thumb': bool(fed and _cover(fed)), 'trusted': dcard.get('trusted'), 'rank': dcard.get('rank'),
            **(_pain(dcard) or (_pain(json.loads(fed['card'] or '{}')) if fed else {})),
            'useful_s': dcard.get('useful_s'), 'cta_at': dcard.get('cta_at'),
            # a video donor in a carousel slot (owner 23.10: «вместо каруселей видео, если карусели не найдутся»)
            'as_carousel': kind == 'carousel' and d.get('platform') == 'youtube',
            'everywhere': on, 'copy': int(r['donor_id'].rsplit('#v', 1)[1]) if donor_feed.is_copy(r['donor_id']) else 1,
            'spread_of': of,
            'spreadable': not on and of >= 2 and not donor_feed.is_copy(r['donor_id']) and base not in hidden
                          and dcard.get('source') in ('feed', 'manual') and r['state'] not in ('failed', 'skipped')},
            'removable': r['state'] == 'planned' and base not in hidden, 'deleted': base in hidden}

    summary = {}
    for kind in common.KINDS:
        # owner 24.10 «один день карусель, один день видео»: the accounts making the format on each day
        # owner 20.11 «три ролика… в 16 18 и 20»: each of the account's slots that day (accounts.slots)
        mine = {date: [rid for c in cards if kind in account_store.day_kinds(c, date)
                       for _, _, rid in account_store.slots(c, kind, date)] for date in dates}
        per_day = sum(len(v) for v in mine.values()) / len(dates)
        need, full = max(len(v) for v in mine.values()), 0
        for date in dates if need else []:
            if sum(1 for rid in mine[date] if (rows.get(rid) or {}).get('donor_id')) < len(mine[date]):
                break
            full += 1
        free = [d for d in pool if d['kind'] == kind and (d.get('card') or {}).get('source') in ('feed', 'manual')
                and donor_feed.base_of(d['id']) not in hidden]
        fresh = sum(1 for d in free if not donor_feed.is_copy(d['id']))
        # two accounts or more: every donor goes to two of them (config variant_min_total 0, owner 23.10)
        # owner 24.10 «донор не на 2 аккаунта, а на один» (config variants false): one slot per donor
        # owner 06.11 «на все 5 аватаров»: each copy in the pool takes one more
        slots = (fresh * 2 if len(cards) >= 2 and config.get('variants', True) is not False else fresh) + len(free) - fresh
        summary[kind] = {'need': need, 'planned_days': full, 'free': fresh, 'more_days': int(slots / per_day) if need else 0,
                         'short_from': dates[full] if need and full < days else None}
    # owner 2026-10-28: feed cards waiting for his «Прошёл» — the week can take them once passed
    ok = donor_feed.approved()
    if ok is not None:
        named = _named()
        for kind in common.KINDS:
            summary[kind]['review'] = sum(
                1 for key, it in feed.items() if it['kind'] == kind and it['state'] in donor_feed.FEED_STATES
                and key not in ok and key not in hidden and key not in named and donor_feed.donor_of(it))
    # an empty carousel slot takes a YouTube video of the base (donor_feed.videos_as_carousels, owner 23.10)
    summary['carousel']['from_videos'] = sum(
        1 for d in pool if d['kind'] == 'video' and d['platform'] == 'youtube' and not donor_feed.is_copy(d['id'])
        and (d.get('card') or {}).get('source') in ('feed', 'manual') and d['id'] not in hidden)
    def day_slots(date):
        """The day's slots by their time (owner 20.11: several videos an account a day); a release the schedule no
        longer has (a slot taken off, a post moved here by hand) still shows at its own time."""
        out = []
        for place, c in enumerate(cards):
            for k in common.KINDS:
                planned = account_store.slots(c, k, date) if k in account_store.day_kinds(c, date) else []
                ids = {rid for _, _, rid in planned}
                extra = sorted((r for r in rows.values() if r['date'] == date and r['account'] == c['id']
                                and r['kind'] == k and r['id'] not in ids and r['donor_id']), key=lambda r: r['slot_at'])
                for _, t, rid in planned:
                    out.append((t, place, slot(date, c, k, rid, t)))
                for r in extra:
                    t = common.msk(r['slot_at']).split()[-1]
                    out.append((t, place, slot(date, c, k, r['id'], t)))
        return [s for _, _, s in sorted(out, key=lambda x: (x[0] or '', x[1]))]

    return {'days': [{'date': date, 'slots': day_slots(date)} for date in dates],
            'summary': summary, 'plan_days': days, 'accounts': len(cards), 'running': common.running(),
            'source': config.get('donor_source', 'own'), 'approval': ok is not None}


def _cover(item):
    path = common.FEED_DB.parent / 'days' / str(item['day'] or '') / 'material' / str(item['pid'] or '') / 'cover.jpg'
    return path if path.is_file() and path.stat().st_size > 2000 else None


def thumb_path(donor_id):
    if not ID.fullmatch(donor_id or ''):
        raise LookupError(donor_id)
    for it in _feed_items():
        if it['key'] == donor_id:
            path = _cover(it)
            if path:
                return path
    raise LookupError(donor_id)


def _taken(donor_id):
    """Who already took it: the network (a live release) or the owner (the bot's «В работу»)."""
    _, releases = _network()
    if releases.get(donor_id):
        return 'Этого донора уже взяла сеть.'
    for it in _feed_items():
        if it['key'] == donor_id and it['state'] == 'taken':
            return 'Этого донора ты уже взял в работу из бота.'
    return None


def add(body):
    if not isinstance(body, dict) or set(body) - {'url', 'kind', 'note'}:
        raise ValueError('Нужны поля url, kind (video | carousel, необязательно) и note (необязательно).')
    entry = manual.parse(body.get('url'), body.get('kind') or None)
    reason = _taken(entry['id'])
    if reason:
        raise ValueError(reason)
    return manual.add(body.get('url'), body.get('kind') or None, body.get('note') or '')


def remove(ids):
    """Delete donors from the base (owner 2026-10-23): any card but one a network release already started — a planned
    one leaves the week, and the next donor takes its place (net-week.path runs donor_feed.week at once)."""
    ids = [ids] if isinstance(ids, str) else list(ids or [])
    if not ids or len(ids) > 500 or any(not isinstance(i, str) or not ID.fullmatch(i) for i in ids):
        raise ValueError('Неизвестный донор.')
    _, releases = _network()
    taken = [i for i in ids if _started(releases.get(i, []))]
    if taken and len(taken) == len(ids):
        raise ValueError('По этим донорам сеть уже делает выпуски — убрать нельзя.' if len(taken) > 1 else
                         'По этому донору сеть уже делает выпуск — убрать нельзя.')
    removed = manual.hide([i for i in ids if i not in taken])
    return {'ok': True, 'removed': removed, 'kept': taken}


def approve(ids, on=True):
    """«Прошёл» / «Снять отметку» (owner 2026-10-28: «оценка — прошёл он мою проверку или нет, и чтобы он
    использовался как донор только после моего одобрения»): manual.approve / unapprove; net-week.path lays the week out
    at once. A pass taken back empties a planned slot (the next passed donor takes it), never a started release."""
    ids = [ids] if isinstance(ids, str) else list(ids or [])
    if not ids or len(ids) > 500 or any(not isinstance(i, str) or not ID.fullmatch(i) for i in ids):
        raise ValueError('Неизвестный донор.')
    if on:
        return {'ok': True, 'approved': manual.approve(ids)}
    _, releases = _network()
    free = [i for i in ids if not _started(releases.get(i, []))]
    if not free:
        raise ValueError('По этому донору сеть уже делает выпуск — отметку не снять.' if len(ids) == 1 else
                         'По этим донорам сеть уже делает выпуски — отметку не снять.')
    return {'ok': True, 'unapproved': manual.unapprove(free), 'kept': [i for i in ids if i not in free]}


def restore(ids):
    """«Вернуть» (owner 2026-10-23: «полностью удалять донора не надо»): back in the base and the network's pool.
    Owner 2026-10-26 «возможность восстановить из пропущенных»: a card under «Пропущено» goes back to the queue the
    same way (manual.allow) — net-week.path lays the week out at once."""
    ids = [ids] if isinstance(ids, str) else list(ids or [])
    if not ids or len(ids) > 500 or any(not isinstance(i, str) or not ID.fullmatch(i) for i in ids):
        raise ValueError('Неизвестный донор.')
    hidden = manual.hidden()
    gone = [i for i in ids if i in hidden]
    back = manual.restore(gone) if gone else 0
    skipped = [i for i in ids if i not in hidden]
    if skipped:
        can = {d['id'] for d in listing()['items'] if d.get('restorable')}
        skipped = [i for i in skipped if i in can]
        back += manual.allow(skipped) if skipped else 0
    if not back:
        raise ValueError('Вернуть нельзя: донор уже в очереди или его взяла сеть.')
    return {'ok': True, 'restored': back}


def everywhere(ids, on=True):
    """«На все аватары» (owner 2026-11-06: «чтобы один донор с его темой мог пойти на все 5 аватаров… в базу доноров в
    кнопку»): manual.spread — the mark and the owner's pass with it; net-week.path lays the week out at once: the donor
    first (if no account has it yet), then a copy (#v2, #v3…) a day for each other avatar, its own hook in the brief.
    on false: the copies not started leave the week (donor_feed.free_slots), what is made stays."""
    ids = [ids] if isinstance(ids, str) else list(ids or [])
    if not ids or len(ids) > 500 or any(not isinstance(i, str) or not ID.fullmatch(i) for i in ids):
        raise ValueError('Неизвестный донор.')
    items = {d['id']: d for d in listing()['items']}
    if on:
        can = [i for i in ids if (items.get(i) or {}).get('spreadable')]
        if not can:
            raise ValueError('Этого донора нельзя отправить на все аватары: сеть его не возьмёт, он уже у всех '
                             'или работает меньше двух аватаров.' if len(ids) == 1 else
                             'Этих доноров нельзя отправить на все аватары.')
        return {'ok': True, 'spread': manual.spread(can), 'kept': [i for i in ids if i not in can],
                'accounts': max((items[i]['spread_of'] for i in can), default=0)}
    can = [i for i in ids if (items.get(i) or {}).get('everywhere')]
    if not can:
        raise ValueError('У этого донора нет отметки «На все аватары».')
    return {'ok': True, 'unspread': manual.unspread(can), 'kept': [i for i in ids if i not in can]}
