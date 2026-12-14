"""Read-only network projection and manual-start account checks.

Owner 2026-10-12: show accounts, releases and limits in the existing private panel;
manual orders may choose an account, while orders without it keep their old payload.
No registry/schema writes and no access to network secrets; the one write is the start/stop switch (14.10).
"""
import contextlib
import datetime as dt
import math
import sqlite3

from network import accounts, common, registry


ACCOUNT_ERROR = 'Аккаунт: нужны 2–32 знака — строчные латинские буквы, цифры и дефис.'
NOT_PUBLISHED = ('failed', 'publish_failed', 'skipped', 'held')


def validate_account(value):
    """Shared by Start models and mailboxes; None keeps the legacy request."""
    if value is None:
        return None
    if not isinstance(value, str) or not common.ID.fullmatch(value):
        raise ValueError(ACCOUNT_ERROR)
    if accounts.get(value) is None:
        raise ValueError(f'Аккаунт «{value}» не найден в accounts.json.')
    return value


def start_payload(op, payload):
    payload = dict(payload)
    if op == 'start' and 'account' in payload:
        account = validate_account(payload['account'])
        if account is None:
            payload.pop('account')
        else:
            payload['account'] = account
    return payload


@contextlib.contextmanager
def read_connection():
    """registry.connect initializes schema/WAL; the panel must only open an existing DB."""
    conn = sqlite3.connect(common.REGISTRY_DB.resolve().as_uri() + '?mode=ro', uri=True, timeout=3)
    conn.row_factory = registry._row
    try:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('BEGIN')
        yield conn
    finally:
        conn.close()


def latest_events(conn):
    """Extend registry.events (oldest first) with the last 30, newest first."""
    return conn.execute('SELECT * FROM events ORDER BY id DESC LIMIT 30').fetchall()


def _msk(value):
    if not value:
        return None
    return common.parse(value).astimezone(common.MSK).isoformat(timespec='seconds')


def platform_profiles(card):
    """Public platform identities, separate from the account's content branding."""
    import re
    ig = (card.get('platforms') or {}).get('instagram') or {}
    yt = (card.get('platforms') or {}).get('youtube') or {}
    username = str(ig.get('username') or '').lstrip('@')
    channel = str(yt.get('channel_id') or '')
    return {
        'instagram': {'enabled': bool(ig.get('enabled')), 'username': username or None,
                      'display_name': '@' + username if username else 'Instagram',
                      'url': 'https://www.instagram.com/' + username + '/' if re.fullmatch(r'[A-Za-z0-9._]{1,30}', username) else None},
        'youtube': {'enabled': bool(yt.get('enabled')), 'handle': yt.get('handle'), 'channel_id': channel or None,
                    'display_name': yt.get('handle') or channel or 'YouTube',
                    'url': 'https://www.youtube.com/channel/' + channel if re.fullmatch(r'UC[A-Za-z0-9_-]{22}', channel) else None},
    }


class NetworkStore:
    def accounts(self):
        return [{k: card.get(k) for k in ('id', 'nick', 'title')} for card in accounts.active()]

    def system(self):
        """Owner 2026-10-14: the start/stop switch (network/common.py system_state)."""
        state = common.system_state()
        return {**state, 'changed_at_msk': _msk(state['changed_at']), 'video_engine': common.video_engine()}

    def set_video_engine(self, engine):
        """Owner 2026-11-01: control/video-engine.json, the mode of the plan's new videos."""
        common.set_video_engine(engine, 'panel')
        return self.system()

    def set_system(self, running):
        """The only write of the panel into the network: control/system.json (root:factory 2770)."""
        common.set_running(bool(running), 'panel')
        return self.system()

    def overview(self):
        today = dt.date.fromisoformat(common.msk_date())
        yesterday = today - dt.timedelta(days=1)
        since = today - dt.timedelta(days=6)
        result = {
            'at': common.iso(), 'timezone': 'Europe/Moscow',
            'today': today.isoformat(), 'yesterday': yesterday.isoformat(),
            'accounts': [], 'releases': {'today': [], 'yesterday': []},
            'counts': {'days': 7, 'since': since.isoformat(), 'through': today.isoformat(),
                       'published': 0, 'not_published': 0, 'pending': 0},
            'events': [],
            'system': self.system(),
        }
        for card in accounts.load():
            result['accounts'].append({
                **{k: card.get(k) for k in ('id', 'nick', 'title', 'status', 'schedule')},
                'timezone': card.get('timezone', 'Europe/Moscow'),
                'platforms': {p: bool((card.get('platforms', {}).get(p) or {}).get('enabled'))
                              for p in ('instagram', 'youtube')},
                'platform_profiles': platform_profiles(card),
            })
        try:
            with read_connection() as conn:
                releases = registry.releases(since=since.isoformat(), conn=conn)
                for release in releases:
                    if release['date'] > today.isoformat():
                        continue
                    state = release['state']
                    key = ('published' if state == 'published' else
                           'not_published' if state in NOT_PUBLISHED else 'pending')
                    result['counts'][key] += 1
                    day = ('today' if release['date'] == today.isoformat() else
                           'yesterday' if release['date'] == yesterday.isoformat() else None)
                    if day is None:
                        continue
                    donor = registry.get_donor(release['donor_id'], conn=conn) if release['donor_id'] else None
                    publications = registry.publications(release_id=release['id'], conn=conn)
                    result['releases'][day].append({
                        **{k: release.get(k) for k in
                           ('id', 'date', 'account', 'kind', 'donor_id', 'topic', 'state', 'error')},
                        'slot_at': release['slot_at'], 'slot_at_msk': _msk(release['slot_at']),
                        'donor': {k: donor.get(k) for k in ('id', 'url', 'title', 'channel')} if donor else None,
                        'publications': [
                            {**{k: pub.get(k) for k in
                                ('platform', 'format', 'state', 'permalink', 'published_at', 'error')},
                             'published_at_msk': _msk(pub['published_at'])} for pub in publications],
                    })
                result['events'] = [{**event, 'at_msk': _msk(event['at'])} for event in latest_events(conn)]
        except sqlite3.OperationalError as exc:
            # Missing DB or an as-yet uninitialized schema is an empty projection.
            if 'unable to open database file' not in str(exc) and 'no such table:' not in str(exc):
                raise
        return result

    def limits(self):
        limits = common.read_json(common.STATE / 'limits.json', {}) or {}
        providers = common.read_json(common.STATE / 'providers.json', {}) or {}
        codex = limits.get('codex') or {}
        percent = codex.get('used_percent')
        if (codex.get('ok') is False or isinstance(percent, bool) or
                not isinstance(percent, (int, float)) or not math.isfinite(percent) or percent < 0):
            percent = None
        hours = None
        if codex.get('resets_at'):
            try:
                hours = max(0, math.ceil((common.parse(codex['resets_at']) - common.now()).total_seconds() / 3600))
            except (ValueError, TypeError, OverflowError):
                pass
        return {
            'limits': limits, 'providers': providers,
            'derived': {'weekly_percent': percent, 'reset_hours': hours,
                        'reset_text': f'сброс через {hours} ч' if hours is not None else None,
                        'high': percent is not None and percent >= 85},
        }
