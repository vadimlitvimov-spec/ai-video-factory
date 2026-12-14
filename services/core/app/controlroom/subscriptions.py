"""Owner 2026-11-11: «чтобы отображалось, когда закончится подписка» — ElevenLabs, HeyGen, Claude, GPT.

The panel only reads what the factory already knows and never calls a provider itself:
- ElevenLabs — the voice worker's reading (voice-bridge/subscription.json): the day the characters renew;
- HeyGen and ChatGPT — network/provider_credits.py (net monitor) in network/state/providers.json;
  a factory without them (no "heygen"/"gpt" key there) shows the row as «не подключён»;
- Claude has no date in the factory's tokens: the owner types it once («каждый месяц» moves it on by itself).
A date typed by hand wins over the automatic one for the same row.
"""
import calendar
import json
import os
import re
import tempfile
import threading
from datetime import date, datetime, timezone
from pathlib import Path

VOICE = Path('/srv/video-factory/projects/voice-bridge/subscription.json')
PROVIDERS = Path('/srv/video-factory/network/state/providers.json')
ENGINE = Path('/opt/video-factory-own-broll/engine.json')
MANUAL = Path('/var/lib/video-factory/subscriptions/manual.json')
DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
PLANS = {'prolite': 'Pro Lite', 'pro': 'Pro', 'plus': 'Plus', 'team': 'Team', 'free': 'Free', 'go': 'Go',
         'business': 'Business', 'enterprise': 'Enterprise', 'creator': 'Creator', 'max': 'Max'}
_lock = threading.Lock()


def _json(path, limit=262144):
    try:
        if path.is_symlink() or path.stat().st_size > limit:
            return {}
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _unix(value):
    """Unix seconds from a number or an ISO string; None for anything else."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if 0 < value < 32503680000 else None
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            return None
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()
    return None


def _plan(value):
    if not isinstance(value, str) or not value or len(value) > 40:
        return None
    key = value.lower().removeprefix('chatgpt')
    return PLANS.get(key, value[:1].upper() + value[1:])


def _add_months(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _manual_at(entry, today):
    try:
        day = date.fromisoformat(entry['date'])
    except (KeyError, TypeError, ValueError):
        return None
    if entry.get('monthly'):
        # Paid every month: the date moves on by itself, keeping the original day of the month.
        months = 0
        while _add_months(day, months) < today and months < 1200:
            months += 1
        day = _add_months(day, months)
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp()


def _row(key, service, account=None, plan=None, at=None, kind='renews', note=None, checked=None, connected=True):
    return {'key': key, 'service': service, 'account': account, 'plan': plan, 'at': at, 'kind': kind,
            'note': note, 'checked_at': checked, 'connected': connected}


def _elevenlabs():
    voice = _json(VOICE)
    reset = _unix(voice.get('next_character_count_reset_unix'))
    if not voice:
        return [_row('elevenlabs', 'ElevenLabs', note='Воркер озвучки ещё не прислал данные.')]
    return [_row('elevenlabs', 'ElevenLabs', at=reset, kind='characters', checked=voice.get('reported_at'),
                 note=None if reset else 'Воркер озвучки не прислал дату обновления символов.')]


def _heygen(providers):
    heygen = providers.get('heygen')
    if not isinstance(heygen, dict):
        return [_row('heygen', 'HeyGen', note='В этом цехе HeyGen не подключён.', connected=False)]
    at = _unix(heygen.get('renews_at'))
    return [_row('heygen', 'HeyGen', plan=_plan(heygen.get('plan')), at=at, kind='credits',
                 checked=heygen.get('checked_at'),
                 note=None if at else 'Дата появится после следующей проверки HeyGen (раз в час).')]


def _gpt(providers):
    accounts = providers.get('gpt')
    if not isinstance(accounts, list):
        return [_row('gpt', 'ChatGPT', note='В этом цехе GPT не подключён.', connected=False)]
    rows = []
    for item in accounts:
        if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not re.fullmatch(r'[0-9a-f]{6,32}', item['id']):
            continue
        ending = bool(item.get('cancels_at')) or item.get('will_renew') is False or item.get('active') is False
        at = _unix(item.get('cancels_at')) or _unix(item.get('renews_at')) or _unix(item.get('expires_at'))
        note = None
        if item.get('error') == 'login_expired':
            note = 'Вход Codex этого аккаунта устарел, ChatGPT дату не отдаёт — впишите её сами.'
        elif item.get('error'):
            note = 'Последняя проверка ChatGPT не ответила, дата — с прошлой проверки.' if at else 'ChatGPT не ответил.'
        elif item.get('delinquent'):
            note = 'ChatGPT пишет, что оплата не прошла.'
        rows.append(_row('gpt:' + item['id'], 'ChatGPT', account=item.get('email') if isinstance(item.get('email'), str) else None,
                         plan=_plan(item.get('plan')), at=at, kind='ends' if ending else 'renews', note=note,
                         checked=item.get('checked_at')))
    return rows or [_row('gpt', 'ChatGPT', note='Аккаунтов Codex не нашлось.')]


def _claude():
    try:
        accounts = (json.loads(ENGINE.read_text(encoding='utf-8')).get('claude') or {}).get('accounts') or []
    except (OSError, ValueError, AttributeError):
        accounts = []
    rows = []
    for account in accounts:
        name = account.get('name') if isinstance(account, dict) else None
        if isinstance(name, str) and re.fullmatch(r'[a-z0-9_-]{1,40}', name):
            if name.startswith('agy-acc-'):   # 2026-12-02: Antigravity — подписка Google AI, не Claude
                rows.append(_row('agy:' + name, 'Google AI', account=account.get('label') or name, kind='renews',
                                 note='Antigravity дату не сообщает — впишите её из one.google.com → Подписки.'))
                continue
            rows.append(_row('claude:' + name, 'Claude', account=account.get('label') or name, kind='renews',
                             note='Claude дату не сообщает — впишите её один раз из claude.ai → Настройки → Оплата.'))
    return rows or [_row('claude', 'Claude', note='Аккаунты Claude не подключены.', connected=False)]


def _rows():
    providers = _json(PROVIDERS)
    return _elevenlabs() + _heygen(providers) + _claude() + _gpt(providers)


def snapshot():
    rows = _rows()
    manual = _json(MANUAL).get('items')
    manual = manual if isinstance(manual, dict) else {}
    today = datetime.now(timezone.utc).date()
    for row in rows:
        row['source'] = 'auto' if row['at'] else None
        entry = manual.get(row['key'])
        at = _manual_at(entry, today) if isinstance(entry, dict) else None
        if at:
            row.update(auto_at=row['at'], at=at, source='manual',
                       manual={'date': entry['date'], 'monthly': bool(entry.get('monthly'))})
            if row['kind'] in ('characters', 'credits'):
                row['kind'] = 'renews'
    return {'items': rows, 'now': datetime.now(timezone.utc).timestamp()}


def set_manual(body):
    """The owner's own date for one row; an empty date removes it (the automatic one comes back)."""
    from fastapi import HTTPException
    if not isinstance(body, dict) or not set(body) <= {'key', 'date', 'monthly'} or not isinstance(body.get('key'), str):
        raise HTTPException(422, 'Нужно {"key": "...", "date": "ГГГГ-ММ-ДД" или null, "monthly": true | false}.')
    key, day, monthly = body['key'], body.get('date'), body.get('monthly', True)
    if key not in {row['key'] for row in _rows()}:
        raise HTTPException(404, 'Такой подписки в списке нет.')
    if not isinstance(monthly, bool):
        raise HTTPException(422, 'monthly — true или false.')
    if day not in (None, ''):
        try:
            if not isinstance(day, str) or not DAY.fullmatch(day) or not 2020 <= date.fromisoformat(day).year <= 2100:
                raise ValueError
        except ValueError:
            raise HTTPException(422, 'Дата — в виде ГГГГ-ММ-ДД.') from None
    with _lock:
        data = _json(MANUAL)
        items = data.get('items') if isinstance(data.get('items'), dict) else {}
        if day in (None, ''):
            items.pop(key, None)
        else:
            items[key] = {'date': day, 'monthly': monthly, 'saved_at': datetime.now(timezone.utc).isoformat()}
        try:
            fd, temporary = tempfile.mkstemp(prefix='.manual-', dir=MANUAL.parent)
        except OSError:
            raise HTTPException(503, 'Панель не может сохранить дату: нет папки ' + str(MANUAL.parent)) from None
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump({'items': items}, stream, ensure_ascii=False, indent=1)
            os.replace(temporary, MANUAL)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return snapshot()
