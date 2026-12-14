"""Read-only projection for the panel's «Статистика» page (owner 2026-10-19: «отдельное окно … по каждому аккаунту
можно было выбрать, а там по нему вся статистика»). Rows come from network/channel_stats.py (`net channels`, hourly);
nothing is written here and the registry is opened mode=ro like the rest of the network page.
"""
import datetime as dt
import re
import sqlite3
from itertools import islice
from zoneinfo import ZoneInfo

from network import accounts, channel_stats, common, youtube_channel_stats, youtube_retention

from .store import platform_profiles, read_connection

THUMB = re.compile(r'(\d{1,30}|profile-[a-z0-9][a-z0-9-]{1,31}|yt-[A-Za-z0-9_-]{11}|yt-profile-[a-z0-9][a-z0-9-]{1,31})\.jpg')
MEDIA_ID = re.compile(r'(?:\d{1,30}|yt:[A-Za-z0-9_-]{11})')
HISTORY_DAYS = 90
GROWTH_POSTS = 5   # lines on the «Просмотры с момента публикации» chart (fixed colour slots, no cycling)
KINDS = {'REELS': 'reels', 'CAROUSEL_ALBUM': 'carousel', 'IMAGE': 'photo', 'VIDEO': 'video'}


def _missing(exc):
    text = str(exc)
    return 'no such table:' in text or 'unable to open database file' in text


def _rows(conn, sql, args=()):
    return [channel_stats._decode(dict(row)) for row in conn.execute(sql, args).fetchall()]


def _msk_day(stamp):
    return common.parse(stamp).astimezone(common.MSK).date().isoformat()


def _picture(account_id):
    return (f'/api/network/stats/thumb/profile-{account_id}.jpg'
            if (channel_stats.thumbs_dir() / f'profile-{account_id}.jpg').is_file() else None)


def _card(card, state=None, followers=None, youtube_state=None):
    ig = (card.get('platforms') or {}).get('instagram') or {}
    yt = (card.get('platforms') or {}).get('youtube') or {}
    profile = (state or {}).get('profile') or {}
    first, last = (followers or (None, None))
    return {
        'id': card['id'], 'nick': card.get('nick'), 'title': card.get('title'), 'status': card.get('status'),
        'picture': _picture(card['id']),
        'instagram': {
            'enabled': bool(ig.get('enabled')), 'username': profile.get('username') or ig.get('username'),
            'name': profile.get('name'), 'followers': profile.get('followers_count'),
            'follows': profile.get('follows_count'), 'posts': profile.get('media_count'),
            'followers_week': (last - first) if isinstance(first, int) and isinstance(last, int) else None,
            'ok_at': (state or {}).get('ok_at'), 'error': (state or {}).get('error'),
            'error_at': (state or {}).get('error_at'),
        },
        'youtube': _youtube_card(card, youtube_state),
    }


def _old_subscribers(card):
    """Owner 03.11 «940 подписчиков … старые и не отображают реальный прирост»: subscribers a channel had before its
    heroine (Alisa's former channel) — the card's youtube.subscribers_before, taken off every count on the page."""
    value = ((card.get('platforms') or {}).get('youtube') or {}).get('subscribers_before')
    return value if type(value) is int and value > 0 else 0


def _youtube_card(card, state=None):
    identity = platform_profiles(card)['youtube']
    profile = (state or {}).get('profile') or {}
    fields = ('name', 'subscribers', 'hidden_subscribers', 'posts', 'views', 'uploads_complete',
              'uploads_limit', 'uploads_returned', 'analytics_status', 'analytics_error',
              'video_analytics_error', 'available_through', 'timezone')
    result = {**identity, **{k: profile.get(k) for k in fields},
              'picture': _youtube_thumb(profile.get('picture')),
              'ok_at': (state or {}).get('ok_at'), 'error': (state or {}).get('error'),
              'error_at': (state or {}).get('error_at')}
    if type(result.get('subscribers')) is int:
        result['subscribers'] -= _old_subscribers(card)
    return result


def _youtube_thumb(name):
    return (f'/api/network/stats/thumb/{name}' if isinstance(name, str) and name.startswith('yt-')
            and THUMB.fullmatch(name) and (channel_stats.thumbs_dir() / name).is_file() else None)


def _shown_cards():
    """Owner 2026-11-21 «веру и дашу … убрать как минимум из статистики … пока уберем их в архив»: a paused
    (archived) heroine leaves the page and the network totals; her rows stay in the registry for a comeback."""
    return [card for card in accounts.load()
            if isinstance(card, dict) and card.get('id') and card.get('status') != 'paused']


def overview():
    """Every card with its headline numbers — the account picker on top of the page."""
    states, weeks, youtube_states = {}, {}, {}
    first_day = None
    try:
        with read_connection() as conn:
            first_day = conn.execute("""
                SELECT MIN(day) AS first_day FROM (
                    SELECT MIN(day) AS day FROM channel_days
                    UNION ALL SELECT date(MIN(at), '+3 hours') FROM channel_snapshots
                    UNION ALL SELECT date(MIN(published_at), '+3 hours') FROM channel_media
                )
            """).fetchone()['first_day']
            for row in _rows(conn, "SELECT * FROM channel_state WHERE platform='instagram'"):
                states[row['account']] = row
            for row in _rows(conn, "SELECT * FROM channel_state WHERE platform='youtube'"):
                youtube_states[row['account']] = row
            since = common.iso(common.now() - dt.timedelta(days=7))
            for row in _rows(conn, "SELECT account, metrics FROM channel_snapshots "
                                   "WHERE platform='instagram' AND at>=? ORDER BY at", (since,)):
                value = (row['metrics'] or {}).get('followers')
                if isinstance(value, int):
                    first, _ = weeks.get(row['account'], (value, value))
                    weeks[row['account']] = (first, value)
    except sqlite3.OperationalError as exc:
        if not _missing(exc):
            raise
    return {'at': common.iso(), 'today': common.msk_date(), 'first_day': first_day,
            'accounts': [_card(card, states.get(card['id']), weeks.get(card['id']), youtube_states.get(card['id']))
                                             for card in _shown_cards()]}


def _report_window(today, dates):
    start, end = dates or (today - dt.timedelta(days=HISTORY_DAYS - 1), today)
    # Include yesterday's close for follower growth on the first selected day.
    baseline = start - dt.timedelta(days=1) if dates else start
    after = end + dt.timedelta(days=1)
    return (start.isoformat(), end.isoformat(), common.iso(common.at_msk(baseline.isoformat(), '00:00')),
            common.iso(common.at_msk(after.isoformat(), '00:00')))


def _growth_posts(rows, dates):
    eligible = (row for row in rows if row.get('published_at') and not row.get('deleted_at'))
    if dates:
        start, end = (d.isoformat() for d in dates)
        eligible = (row for row in eligible if start <= _msk_day(row['published_at']) <= end)
    return list(islice(eligible, GROWTH_POSTS))


def _video_counter_days(conn, account, platform, since_day, cutoff=None, end_day=None):
    """Sum changes of eligible video counters by Moscow day. Ignore legacy uploads."""
    end_day = end_day or common.msk_date()
    next_day = dt.date.fromisoformat(end_day) + dt.timedelta(days=1)
    # The first sample in the next day's midnight minute can close the final selected day.
    stop_at = common.iso(common.at_msk(next_day.isoformat(), '00:01'))
    samples = conn.execute("""
        SELECT m.media_id, m.published_at, s.at, json_extract(s.metrics, '$.views') AS views
        FROM channel_media m JOIN channel_media_snapshots s ON s.media_id=m.media_id
        WHERE m.account=? AND m.platform=? AND (m.platform!='instagram' OR m.product='REELS')
          AND date(m.published_at,'+3 hours')>=?
          AND s.at>=? AND s.at<? AND json_type(s.metrics,'$.views')='integer'
        ORDER BY m.media_id, s.at
    """, (account, platform, cutoff or '0001-01-01', common.iso(common.at_msk(since_day, '00:00')), stop_at))
    # Keep the first and last observations per day. An upload starts at zero
    # on publication. A video first seen later needs a pair of measurements.
    bounds = {}
    for sample in samples:
        day = _msk_day(sample['at'])
        key = (sample['media_id'], day)
        if key not in bounds:
            bounds[key] = [sample, sample]
        else:
            bounds[key][1] = sample
    totals = {}
    for (media_id, day), (first, last) in bounds.items():
        if not since_day <= day <= end_day:
            continue
        # Never credit an overnight change when the opening count is missing.
        # Tomorrow's midnight sample also closes a completed day.
        next_day = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
        following = bounds.get((media_id, next_day))
        if following and common.parse(following[0]['at']).astimezone(common.MSK).strftime('%H:%M') == '00:00':
            last = following[0]
        if _msk_day(first['published_at']) == day:
            base = 0
        elif first['at'] != last['at']:
            base = first['views']
        else:
            continue
        change = last['views'] - base
        if change >= 0:
            totals[day] = totals.get(day, 0) + change
    return [{'account': account, 'day': day, 'views': value} for day, value in sorted(totals.items())]


def _fill_today_reel_views(conn, account_ids, today, days):
    """Keep each account's official views (including zero) as soon as available."""
    reports = {r['account']: r for r in days if r['platform'] == 'instagram' and r['day'] == today}
    for account in account_ids:
        row = reports.get(account)
        if row is not None and 'views' in row['metrics']:
            continue
        readings = _video_counter_days(conn, account, 'instagram', today)
        measured = next((r['views'] for r in readings if r['day'] == today), None)
        if measured is None:
            continue
        if row is None:
            row = {'account': account, 'day': today, 'platform': 'instagram', 'metrics': {}}
            days.append(row)
        row['metrics']['views'] = measured
        row['views_source'] = 'reels'


def _reel_view_days(conn, account, since_day, end_day):
    """Owner 18.11 («почему статистика разная показывается»): the reel's own curve said 1 911 while the table said
    1 425. Instagram's account report counts a day by Pacific time (its 18.11 runs 11:00 → 11:00 МСК) and is asked
    once an hour, so today lags and days split differently (over whole weeks both agree within a few views).
    Instagram views per Moscow day are counted like YouTube's: the change of every reel's own counter (net channels
    measures each reel at 00:00 МСК). Days before the account's first fully measured day stay with the report."""
    first = conn.execute(
        "SELECT min(s.at) AS at FROM channel_media m JOIN channel_media_snapshots s ON s.media_id=m.media_id "
        "WHERE m.account=? AND m.platform='instagram' AND m.product='REELS'", (account,)).fetchone()
    first_at = first['at'] if first else None
    if not first_at:
        return {}
    start = max(since_day, (dt.date.fromisoformat(_msk_day(first_at)) + dt.timedelta(days=1)).isoformat())
    if start > end_day:
        return {}
    return {r['day']: r['views'] for r in _video_counter_days(conn, account, 'instagram', start, end_day=end_day)}


def _apply_reel_views(rows, counted, make_row):
    """Put the counted views into the day rows (the report's number stays as report_views)."""
    by_day = {row['day']: row for row in rows}
    for day, views in counted.items():
        row = by_day.get(day)
        if row is None:
            row = make_row(day)
            rows.append(row)
        metrics = row['metrics'] if 'metrics' in row else row
        if 'views' in metrics:
            metrics['report_views'] = metrics['views']
        metrics['views'] = views
        row['views_source'] = 'reels'


def totals(dates=None):
    """Owner 28.10 «плашка общая статистика … общее кол-во просмотров/подписок/переходов»: every heroine, both
    platforms. Rows stay per account and day — the page sums them for the chosen period and per heroine."""
    today = dt.date.fromisoformat(common.msk_date())
    since_day, end_day, since_at, stop_at = _report_window(today, dates)
    cards = {card['id']: card for card in _shown_cards()}
    # YouTube shows only what came since the card's youtube.since (Alisa's former channel), as on the channel page
    cutoff = {}
    for account_id, card in cards.items():
        since = ((card.get('platforms') or {}).get('youtube') or {}).get('since')
        cutoff[account_id] = since if isinstance(since, str) else ''
    skip = lambda account_id, platform, day: account_id not in cards or (platform == 'youtube' and day < cutoff[account_id])
    result = {'at': common.iso(), 'today': today.isoformat(), 'history_days': (dates[1] - dates[0]).days + 1 if dates else HISTORY_DAYS,
              'start': since_day, 'end': end_day,
              'accounts': overview()['accounts'], 'days': [], 'youtube_view_days': [], 'followers': [], 'posts': [], 'funnel_total': {}}
    try:
        with read_connection() as conn:
            for row in _rows(conn, "SELECT account, platform, day, metrics FROM channel_days WHERE day BETWEEN ? AND ? ORDER BY day", (since_day, end_day)):
                if skip(row['account'], row['platform'], row['day']):
                    continue
                values = {k: v for k, v in (row['metrics'] or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
                result['days'].append({'account': row['account'], 'platform': row['platform'], 'day': row['day'], 'metrics': values})
            ig_accounts = [a for a, card in cards.items() if ((card.get('platforms') or {}).get('instagram') or {}).get('enabled')]
            for account in ig_accounts:
                counted = _reel_view_days(conn, account, since_day, min(end_day, today.isoformat()))
                own = [r for r in result['days'] if r['account'] == account and r['platform'] == 'instagram']
                fresh = len(own)
                _apply_reel_views(own, counted, lambda day, account=account: {
                    'account': account, 'platform': 'instagram', 'day': day, 'metrics': {}})
                result['days'].extend(own[fresh:])
            result['days'].sort(key=lambda r: r['day'])
            last = {}
            today_open = {}
            for row in _rows(conn, "SELECT account, platform, at, metrics FROM channel_snapshots WHERE at>=? AND at<? ORDER BY at", (since_at, stop_at)):
                account, platform, at = row['account'], row['platform'], row['at']
                day = _msk_day(at)
                if skip(account, platform, day) or day > today.isoformat():
                    continue
                metrics = row['metrics'] or {}
                followers = metrics.get('followers')
                if platform == 'youtube' and type(followers) is int:
                    followers -= _old_subscribers(cards[account])
                if type(followers) is int:
                    key = (account, platform, day)
                    daily = {'account': account, 'platform': platform, 'day': day, 'followers': followers}
                    if day == result['today']:
                        first_at, first_count = today_open.setdefault(key, (at, followers))
                        daily['first_at'] = first_at
                        daily['today_change'] = followers - first_count if at != first_at else None
                    last[key] = daily
            for account, card in cards.items():
                if ((card.get('platforms') or {}).get('youtube') or {}).get('enabled'):
                    result['youtube_view_days'].extend(_video_counter_days(conn, account, 'youtube', since_day, cutoff[account], end_day))
            result['followers'] = list(last.values())
            for row in _rows(conn, "SELECT account, platform, published_at, deleted_at, funnel, metrics FROM channel_media"):
                day = _msk_day(row['published_at']) if row.get('published_at') else None
                if day is None or skip(row['account'], row['platform'], day):
                    continue
                # owner 25.11 «почему 3 публикации»: шорт, загруженный заранее (за 3 ч до слота), закрыт до выхода —
                # это ещё не публикация; YouTube ставит ему датой время загрузки, после выхода дата — время открытия
                if (row['metrics'] if isinstance(row.get('metrics'), dict) else {}).get('_privacy_status') == 'private':
                    continue
                # owner 28.10 «столбик просмотры с ютуба»: Analytics days lag 2–3 days, a video's own count is fresh
                views = (row['metrics'] if isinstance(row.get('metrics'), dict) else {}).get('views')
                result['posts'].append({'account': row['account'], 'platform': row['platform'], 'day': day,
                                        'deleted': bool(row.get('deleted_at')),
                                        'views': views if isinstance(views, (int, float)) and not isinstance(views, bool) else 0})
                for key, value in (row['funnel'] if isinstance(row.get('funnel'), dict) else {}).items():
                    if isinstance(value, int) and not isinstance(value, bool):
                        result['funnel_total'][key] = result['funnel_total'].get(key, 0) + value
    except sqlite3.OperationalError as exc:
        if not _missing(exc):
            raise
    return result


LOOP_SLACK_S = 60   # watch seconds a stretch between two snapshots may hold over what its new views allow


def _clean_loops(conn, rows):
    """Owner 2026-11-06 («показывать средний % без зацикленных просмотров»): on 04.11 two reels showed 64 % and 75 %
    because a phone played each of them for a long while (watch time +3 h 42 min while views +16). Between two snapshots
    the new watch time may hold 1.5 × duration per new view + LOOP_SLACK_S; the rest is a loop. avg_watch_ms of a reel
    with a loop is scaled by the share of watch time left; the raw value stays in avg_watch_ms_raw, the loop in
    loop_watch_ms."""
    reels = {r['media_id']: r for r in rows if isinstance(r.get('duration'), (int, float)) and r['duration'] > 0
             and isinstance(r.get('metrics'), dict) and isinstance(r['metrics'].get('avg_watch_ms'), (int, float))
             and isinstance(r['metrics'].get('watch_total_ms'), (int, float)) and r['metrics']['watch_total_ms'] > 0}
    if not reels:
        return
    marks = ','.join('?' * len(reels))
    prev, excess = {}, {}
    for snap in _rows(conn, f'SELECT media_id, at, metrics FROM channel_media_snapshots WHERE media_id IN ({marks}) '
                            'ORDER BY media_id, at', list(reels)):
        m = snap['metrics'] if isinstance(snap.get('metrics'), dict) else {}
        v, t = m.get('views'), m.get('watch_total_ms')
        if not isinstance(v, (int, float)) or not isinstance(t, (int, float)):
            continue
        mid = snap['media_id']
        if mid in prev:
            pv, pt = prev[mid]
            extra = (t - pt) / 1000 - (max(0, v - pv) * reels[mid]['duration'] * 1.5 + LOOP_SLACK_S)
            if extra > 0:
                excess[mid] = excess.get(mid, 0) + extra
        prev[mid] = (v, t)
    for mid, extra in excess.items():
        m = reels[mid]['metrics']
        total = m['watch_total_ms'] / 1000
        share = max(0.0, min(1.0, (total - extra) / total))
        reels[mid]['metrics'] = dict(m, avg_watch_ms=round(m['avg_watch_ms'] * share), avg_watch_ms_raw=m['avg_watch_ms'],
                                     loop_watch_ms=round(extra * 1000))


def _media(row, releases, trial_releases=None):
    metrics = row.get('metrics') if isinstance(row.get('metrics'), dict) else {}
    mid = str(row['media_id'])
    is_trial = bool(trial_releases is not None and mid in trial_releases)
    release = releases.get(row.get('publication_id'))
    if release is None and is_trial:
        release = trial_releases.get(mid) or None
    return {
        'media_id': row['media_id'],
        'kind': 'reels' if row.get('product') == 'REELS' else KINDS.get(row.get('media_type') or '', 'post'),
        'trial': is_trial,
        'permalink': row.get('permalink'), 'caption': (row.get('caption') or '')[:2200],
        'published_at': row.get('published_at'),
        'thumb': f"/api/network/stats/thumb/{row['thumb']}" if row.get('thumb') and THUMB.fullmatch(row['thumb'])
                 and (channel_stats.thumbs_dir() / row['thumb']).is_file() else None,
        'likes': row.get('likes'), 'comments': row.get('comments'), 'duration': row.get('duration'),
        'metrics': metrics, 'metrics_at': row.get('metrics_at'),
        'funnel': row.get('funnel') if isinstance(row.get('funnel'), dict) else None,
        'deleted': bool(row.get('deleted_at')), 'deleted_at': row.get('deleted_at'),
        'release': release,
    }


def account(account_id, platform='instagram', dates=None):
    """Everything about one account: profile, the follower curve, days, every post and the audience."""
    if platform not in ('instagram', 'youtube') or not common.ID.fullmatch(str(account_id or '')):
        raise LookupError(account_id)
    card = accounts.get(account_id)
    if card is None:
        raise LookupError(account_id)
    if platform == 'youtube':
        return _youtube_account(card, dates)
    today = dt.date.fromisoformat(common.msk_date())
    since_day, end_day, since_at, stop_at = _report_window(today, dates)
    result = {'at': common.iso(), 'today': today.isoformat(), 'history_days': (dates[1] - dates[0]).days + 1 if dates else HISTORY_DAYS,
              'start': since_day, 'end': end_day,
              'platform': 'instagram', 'timezone': 'Europe/Moscow',
              'account': _card(card), 'days': [], 'followers': [], 'media': [], 'growth': [], 'demographics': None,
              'demographics_at': None, 'funnel_total': {}}
    try:
        with read_connection() as conn:
            state = (_rows(conn, "SELECT * FROM channel_state WHERE account=? AND platform='instagram'",
                           (account_id,)) or [None])[0]
            daily = {}
            for row in _rows(conn, "SELECT at, metrics FROM channel_snapshots WHERE account=? AND platform='instagram' "
                                   "AND at>=? AND at<? ORDER BY at", (account_id, since_at, stop_at)):
                metrics = row['metrics'] or {}
                daily[_msk_day(row['at'])] = {'day': _msk_day(row['at']), 'at': row['at'], **metrics}
            result['followers'] = list(daily.values())
            week = [row for row in result['followers']
                    if row['day'] >= (today - dt.timedelta(days=7)).isoformat() and isinstance(row.get('followers'), int)]
            result['account'] = _card(card, state, (week[0]['followers'], week[-1]['followers']) if week else None)
            result['days'] = [{'day': row['day'], 'final': bool(row['final']), **(row['metrics'] or {})}
                              for row in _rows(conn, "SELECT day, final, metrics FROM channel_days WHERE account=? "
                                                     "AND platform='instagram' AND day BETWEEN ? AND ? ORDER BY day",
                                               (account_id, since_day, end_day))]
            _apply_reel_views(result['days'], _reel_view_days(conn, account_id, since_day, min(end_day, today.isoformat())),
                              lambda day: {'day': day, 'final': False})
            result['days'].sort(key=lambda r: r['day'])
            rows = _rows(conn, "SELECT * FROM channel_media WHERE account=? AND platform='instagram' "
                               "ORDER BY published_at DESC", (account_id,))
            _clean_loops(conn, rows)   # owner 06.11: the average watch without a reel playing on a loop
            ids = sorted({row['publication_id'] for row in rows if row.get('publication_id')})
            releases = {}
            if ids:
                marks = ','.join('?' * len(ids))
                for pub in conn.execute(
                        f'SELECT p.id AS pid, r.id, r.kind, r.order_mode, r.order_slug, r.topic, r.donor_id, d.url '
                        f'FROM publications p JOIN releases r ON r.id = p.release_id '
                        f'LEFT JOIN donors d ON d.id = r.donor_id WHERE p.id IN ({marks})', ids).fetchall():
                    releases[pub['pid']] = {k: pub.get(k) for k in ('id', 'kind', 'order_mode', 'order_slug', 'topic',
                                                                     'donor_id')} | {'donor_url': pub.get('url')}
            trial_releases = {}
            try:
                for tr in conn.execute(
                        'SELECT t.remote_id, r.id, r.kind, r.order_mode, r.order_slug, r.topic, r.donor_id, d.url '
                        'FROM trial_reels t LEFT JOIN releases r ON r.id = t.release_id '
                        'LEFT JOIN donors d ON d.id = r.donor_id '
                        "WHERE t.account=? AND t.remote_id IS NOT NULL AND t.remote_id != ''", (account_id,)).fetchall():
                    tr = dict(tr)
                    trial_releases[str(tr['remote_id'])] = (
                        {k: tr.get(k) for k in ('id', 'kind', 'order_mode', 'order_slug', 'topic', 'donor_id')}
                        | {'donor_url': tr.get('url')}
                    ) if tr.get('id') else None
            except sqlite3.OperationalError:
                pass
            result['media'] = [_media(row, releases, trial_releases) for row in rows]
            # owner 19.10: «кривую … кол-во просмотров с момента публикации» — the latest posts, hours since release
            latest = _growth_posts(rows, dates)
            if latest:
                marks = ','.join('?' * len(latest))
                points = {}
                for snap in _rows(conn, f'SELECT media_id, at, age_hours, metrics FROM channel_media_snapshots '
                                        f'WHERE media_id IN ({marks}) ORDER BY at', [r['media_id'] for r in latest]):
                    views = (snap['metrics'] or {}).get('views')
                    if isinstance(views, (int, float)) and isinstance(snap['age_hours'], (int, float)):
                        points.setdefault(snap['media_id'], []).append(
                            {'x': round(snap['age_hours'], 2), 'y': views, 'at': snap['at']})
                result['growth'] = [{
                    'media_id': row['media_id'], 'published_at': row['published_at'],
                    'kind': 'reels' if row.get('product') == 'REELS' else KINDS.get(row.get('media_type') or '', 'post'),
                    'trial': str(row['media_id']) in trial_releases,
                    'name': ((row.get('caption') or '').strip().split('\n')[0] or 'Без подписи')[:60],
                    'points': points.get(row['media_id'], []),
                } for row in latest]
            if state:
                result['demographics'] = state.get('demographics') if isinstance(state.get('demographics'), dict) else None
                result['demographics_at'] = state.get('demographics_at')
    except sqlite3.OperationalError as exc:
        if not _missing(exc):
            raise
    total = {}
    for item in result['media']:
        for key, value in (item['funnel'] or {}).items():
            if isinstance(value, int) and not isinstance(value, bool):
                total[key] = total.get(key, 0) + value
    result['funnel_total'] = total
    return result


def _youtube_account(card, dates=None):
    account_id = card['id']
    pacific = ZoneInfo('America/Los_Angeles')
    today = common.now().astimezone(pacific).date()
    since_day, end_day, since_at, stop_at = _report_window(today, dates)
    result = {'at': common.iso(), 'today': today.isoformat(), 'history_days': (dates[1] - dates[0]).days + 1 if dates else HISTORY_DAYS,
              'start': since_day, 'end': end_day,
              'platform': 'youtube', 'timezone': 'America/Los_Angeles', 'available_through': None,
              'account': _card(card), 'days': [], 'followers': [], 'media': [], 'growth': [],
              'demographics': None, 'demographics_at': None, 'audience': None, 'audience_at': None, 'funnel_total': {}}
    # owner 26.10 «убрать старые видео… и эти тоже»: a channel that had a life before its heroine (Alisa's former
    # channel) shows only what came since the card's youtube.since (a day): videos, days, followers, audience
    cutoff = ((card.get('platforms') or {}).get('youtube') or {}).get('since')
    cutoff = cutoff if isinstance(cutoff, str) and cutoff else None
    scope = youtube_channel_stats.video_scope_since(card)
    try:
        with read_connection() as conn:
            state = (_rows(conn, "SELECT * FROM channel_state WHERE account=? AND platform='youtube'", (account_id,)) or [None])[0]
            ig_state = (_rows(conn, "SELECT * FROM channel_state WHERE account=? AND platform='instagram'", (account_id,)) or [None])[0]
            result['account'] = _card(card, ig_state, youtube_state=state)
            # Owner 19.10: audience (sources, countries, subscribers or not, devices, age/gender) — 28 days and all time.
            audience = (state or {}).get('demographics')
            if isinstance(audience, dict) and cutoff:  # a window from before the heroine waits for the recollection
                audience = {k: v for k, v in audience.items() if isinstance(v, dict) and str(v.get('start') or '') >= cutoff} or None
            if scope and isinstance(audience, dict):
                audience = {k: v for k, v in audience.items() if v.get('video_since') == scope} or None
            result['audience'] = audience if isinstance(audience, dict) else None
            result['audience_at'] = (state or {}).get('demographics_at')
            daily = {}
            # The follower curve is our own snapshots: days by Moscow, like the rest of the panel (Analytics days stay Pacific).
            for row in _rows(conn, "SELECT at,metrics FROM channel_snapshots WHERE account=? AND platform='youtube' AND at>=? AND at<? ORDER BY at",
                             (account_id, since_at, stop_at)):
                day = common.parse(row['at']).astimezone(common.MSK).date().isoformat()
                daily[day] = {'day': day, 'at': row['at'], **(row['metrics'] or {})}
            result['followers'] = [f for f in daily.values() if not cutoff or f['day'] >= cutoff]
            old = _old_subscribers(card)
            for f in result['followers']:
                if type(f.get('followers')) is int:
                    f['followers'] -= old
            result['days'] = [{'day': row['day'], 'final': bool(row['final']), **(row['metrics'] or {})}
                              for row in _rows(conn, "SELECT day,final,metrics FROM channel_days WHERE account=? AND platform='youtube' AND day BETWEEN ? AND ? ORDER BY day",
                                               (account_id, max(since_day, cutoff or ''), end_day))]
            result['available_through'] = result['account']['youtube'].get('available_through') or max((row['day'] for row in result['days']), default=None)
            if scope:
                report = ((state or {}).get('profile') or {}).get('video_views_report') or {}
                eligible = report.get('days', {}) if report.get('since') == scope else {}
                by_day = {row['day']: row for row in result['days']}
                for row in by_day.values():
                    row.pop('views', None)
                for day, views in eligible.items():
                    if max(since_day, cutoff or '') <= day <= end_day:
                        by_day.setdefault(day, {'day': day, 'final': False})['views'] = views
                result['days'] = [by_day[day] for day in sorted(by_day)]
                result['view_scope_since'] = scope
            rows = _rows(conn, "SELECT * FROM channel_media WHERE account=? AND platform='youtube' ORDER BY published_at DESC", (account_id,))
            if cutoff:
                kept = [row for row in rows if (not scope and not row.get('published_at')) or (row.get('published_at') and _msk_day(row['published_at']) >= cutoff)]
                result['hidden_before'] = {'since': cutoff, 'count': len(rows) - len(kept)}
                rows = kept
            releases = {}
            pub_ids = sorted({row['publication_id'] for row in rows if row.get('publication_id')})
            if pub_ids:
                marks = ','.join('?' * len(pub_ids))
                for pub in conn.execute(f'SELECT p.id AS pid,r.id,r.kind,r.order_mode,r.order_slug,r.topic,d.url '
                                        f'FROM publications p JOIN releases r ON r.id=p.release_id LEFT JOIN donors d ON d.id=r.donor_id WHERE p.id IN ({marks})', pub_ids):
                    releases[pub['pid']] = {k: pub.get(k) for k in ('id', 'kind', 'order_mode', 'order_slug', 'topic')} | {'donor_url': pub.get('url')}
            for row in rows:
                result['media'].append({'media_id': row['media_id'], 'kind': 'video', 'permalink': row.get('permalink'),
                    'caption': (row.get('caption') or '')[:2200], 'published_at': row.get('published_at'),
                    'thumb': _youtube_thumb(row.get('thumb')), 'likes': row.get('likes'), 'comments': row.get('comments'),
                    'duration': row.get('duration'), 'metrics': {k: v for k, v in (row.get('metrics') or {}).items() if not k.startswith('_')},
                    'metrics_at': row.get('metrics_at'), 'analytics_at': (row.get('metrics') or {}).get('_analytics_at'),
                    'analytics_period': ({'start': row['metrics']['_analytics_start'], 'end': row['metrics']['_analytics_end']}
                        if (row.get('metrics') or {}).get('_analytics_start') and (row.get('metrics') or {}).get('_analytics_end') else None),
                    'analytics_status': (row.get('metrics') or {}).get('_analytics_status'),
                    'data_at': (row.get('metrics') or {}).get('_data_at'),
                    'privacy_status': (row.get('metrics') or {}).get('_privacy_status'),
                    'funnel': None, 'deleted': bool(row.get('deleted_at')), 'deleted_at': row.get('deleted_at'),
                    'release': releases.get(row.get('publication_id'))})
            # Owner 20.11: shorts uploaded ahead stay private until their slot — not a post yet; and the samples
            # taken while private count from the upload (YouTube's publishedAt then), so they are dropped.
            public = [row for row in rows if (row.get('metrics') or {}).get('_privacy_status') != 'private']
            for row in _growth_posts(public, dates):
                points = []
                try:
                    went_out = common.parse(row['published_at'])
                except (TypeError, ValueError, KeyError):
                    went_out = None
                for snap in _rows(conn, 'SELECT at,age_hours,metrics FROM channel_media_snapshots WHERE media_id=? ORDER BY at', (row['media_id'],)):
                    try:
                        if went_out and common.parse(snap['at']) < went_out:
                            continue
                    except (TypeError, ValueError):
                        pass
                    views = (snap.get('metrics') or {}).get('views')
                    if isinstance(views, (int, float)) and isinstance(snap.get('age_hours'), (int, float)):
                        points.append({'x': round(snap['age_hours'], 2), 'y': views, 'at': snap['at']})
                result['growth'].append({'media_id': row['media_id'], 'published_at': row['published_at'], 'kind': 'video',
                                        'name': (row.get('caption') or 'Без названия')[:60], 'points': points})
    except sqlite3.OperationalError as exc:
        if not _missing(exc):
            raise
    return result


def media_history(media_id):
    """Every snapshot of one post (age in hours and metrics) — the growth chart in the post card."""
    if not MEDIA_ID.fullmatch(str(media_id or '')):
        raise LookupError(media_id)
    try:
        with read_connection() as conn:
            result = {'media_id': media_id, 'points': [
                {'at': row['at'], 'age_hours': row['age_hours'],
                 **{k: v for k, v in (row['metrics'] or {}).items() if not k.startswith('_')}}
                for row in _rows(conn, 'SELECT at, age_hours, metrics FROM channel_media_snapshots '
                                       'WHERE media_id=? ORDER BY at', (media_id,))]}
            if media_id.startswith('yt:'):
                result['retention'] = youtube_retention.read(conn, media_id)
            return result
    except sqlite3.OperationalError as exc:
        if not _missing(exc):
            raise
        result = {'media_id': media_id, 'points': []}
        if media_id.startswith('yt:'):
            result['retention'] = {'status': 'pending', 'points': [], 'period': None,
                'attempt_at': None, 'ok_at': None, 'error': None, 'stale': False,
                'refresh_hours': None, 'next_refresh_at': None}
        return result


def thumb_path(name):
    if not THUMB.fullmatch(str(name or '')):
        raise LookupError(name)
    path = channel_stats.thumbs_dir() / name
    if not path.is_file():
        raise LookupError(name)
    return path
