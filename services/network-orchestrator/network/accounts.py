"""Account cards (owner 2026-10-11: each account has its own heroine, nick, bio and HeyGen avatar; one ElevenLabs
voice for all; accent colours shared). accounts.json under common.DATA; the modes take the nick, bio, photo packs and
avatar from here instead of their constants. The pilot is one card: the current heroine @demo_creator.
"""
import datetime as dt
import json
import re

from network import common, registry

STATUSES = ('pilot', 'live', 'paused')
PLATFORM_FORMATS = {'instagram': ('carousel', 'reels'), 'youtube': ('shorts',)}
HHMM = re.compile(r'([01]\d|2[0-3]):[0-5]\d')
PILOT = {
    'id': 'miss', 'status': 'pilot', 'title': 'Мисс — пилот', 'nick': 'demo_creator',
    'bio': 'блог про ИИ-инструменты\nпростым языком', 'photo_packs': '*', 'heygen_look_id': None, 'voice_id': None,
    'timezone': 'Europe/Moscow', 'schedule': {'carousel': '12:00', 'video': '18:00'}, 'hashtags': [],
    'telegram': None,  # owner 12.10: the videos keep «полный разбор — в Телеграме»; the account's channel link
    'platforms': {'instagram': {'enabled': False, 'username': None, 'user_id': None, 'formats': ['carousel', 'reels']},
                  'youtube': {'enabled': False, 'handle': None, 'channel_id': None, 'formats': ['shorts']}},
}


def load():
    data = common.read_json(common.ACCOUNTS_FILE, {'accounts': []}) or {'accounts': []}
    return list(data.get('accounts') or [])


def get(account_id):
    for card in load():
        if card.get('id') == account_id:
            return card
    return None


def active():
    """Cards the planner works for (pilot and live; paused ones get nothing)."""
    return [c for c in load() if c.get('status') in ('pilot', 'live') and not validate(c)]


def kinds(card, date=None):
    """The formats of the card's schedule less the paused ones. Owner 2026-10-29: «пока подписчиков нет — рилсы каждый
    день, карусели потом» — config paused {kind: first Moscow date}; without a date a pause counts from any date."""
    paused = common.config().get('paused') or {}
    return [kind for kind in common.KINDS if kind in (card.get('schedule') or {})
            and not (kind in paused and (date is None or date >= str(paused[kind])))
            and (date is None or times(card, kind, date))]


def times(card, kind, date=None):
    """The Moscow times of the account's posts of a kind on a date, earliest first; [] — none that day.
    Owner 2026-11-20 «оставим Алису, Нику и Лизу… с таймингами в 16 18 и 20», «на пятницу два ролика… в 17 и в 20»:
    config video_times {first Moscow date: {account id or "*": ["HH:MM", …]}} — from that date on (until a later key)
    the account's videos go out at these times, several a day; an account the entry does not name (and no "*") keeps
    its card's schedule. Without the key — the card's schedule, one a day. Without a date — today."""
    schedule = card.get('schedule') or {}
    if kind not in schedule:
        return []
    table = table_times(card, kind, date)
    return [str(schedule[kind])] if table is None else table


def table_times(card, kind, date=None):
    """The times config video_times sets for the account that day, or None — the card's schedule rules (accounts.times).
    The planner moves a slot that has not started to its table hour; a card's own hour never moves an existing one."""
    table = common.config().get('video_times') if kind == 'video' else None
    if not isinstance(table, dict):
        return None
    date = date or common.msk_date()
    starts = sorted(k for k in table if isinstance(k, str) and k <= date)
    entry = table[starts[-1]] if starts else None
    value = entry.get(card.get('id'), entry.get('*')) if isinstance(entry, dict) else None
    if not isinstance(value, list):
        return None
    return sorted({str(t) for t in value if HHMM.fullmatch(str(t))})


def same_donor(date):
    """Owner 2026-11-26 «1 донор на все аккаунты на одно время… надо на день 5 крутых донорских видео… с послезавтра»:
    config same_donor_from (a Moscow date) — from that day every account's video at one time takes one donor (the
    planner: the donor itself to one account, its copies <id>#vN to the others), so a day needs a donor per time, not
    per slot. Without the key — a donor per slot, as before."""
    start = common.config().get('same_donor_from')
    return isinstance(start, str) and bool(date) and str(date) >= start


def rotate_topics(date):
    """Owner 2026-11-28 «ранжировку… в 9 утра на алисе тема 1 артем тема 2 лиза тема 3, потом в 12 часов алиса тема 3
    артем тема 1 лиза тема 2 и тд»: config rotate_topics_from (a Moscow date), on a day of one donor a time
    (same_donor) — the accounts at one time take different donors of the day, and a donor moves on to the next account
    (config rotate_order) at the next time (planner._rotated_times). Without the key — one donor a time everywhere."""
    start = common.config().get('rotate_topics_from')
    return same_donor(date) and isinstance(start, str) and str(date) >= start


def slots(card, kind, date):
    """[(index, 'HH:MM', release id)] of the account's posts of a kind on a date (common.release_id)."""
    return [(n, t, common.release_id(date, card['id'], kind, n)) for n, t in enumerate(times(card, kind, date))]


def day_kinds(card, date, cards=None):
    """The formats an account publishes on a Moscow date. Owner 2026-10-24: «один день карусель, один день видео» —
    with config alternate an account that schedules both takes one a day, by turns; the accounts start on different
    formats by their place in accounts.json (a new card goes last, so the others keep their turn), and the network
    makes both formats every day. A paused format (owner 29.10) leaves the other one for every day."""
    scheduled = kinds(card, date)
    if len(scheduled) < 2 or not common.config().get('alternate'):
        return scheduled
    ids = [c.get('id') for c in (load() if cards is None else cards) if isinstance(c, dict)]
    place = ids.index(card.get('id')) if card.get('id') in ids else 0
    return [scheduled[(dt.date.fromisoformat(date).toordinal() + place) % 2]]


def validate(card):
    """Problems of a card in Russian; [] = usable."""
    errs = []
    if not isinstance(card, dict):
        return ['карточка — не объект']
    if not common.ID.fullmatch(str(card.get('id') or '')):
        errs.append('id: латиница в нижнем регистре, цифры и дефис, 2–32 знака')
    if card.get('status') not in STATUSES:
        errs.append(f'status: одно из {", ".join(STATUSES)}')
    if not re.fullmatch(r'[A-Za-z0-9._]{1,30}', str(card.get('nick') or '')):
        errs.append('nick: ник Instagram без @')
    if not str(card.get('bio') or '').strip():
        errs.append('bio: строка подвала слайда')
    packs_value = card.get('photo_packs')
    if packs_value != '*' and not (isinstance(packs_value, list) and packs_value and
                                   all(isinstance(p, str) for p in packs_value)):
        errs.append('photo_packs: "*" или список id паков')
    if card.get('telegram') is not None and not re.fullmatch(r'https://t\.me/(\+[A-Za-z0-9_-]{8,64}|[A-Za-z0-9_]{4,64})/?',
                                                              str(card['telegram'])):
        errs.append('telegram: ссылка на канал https://t.me/… (или приглашение t.me/+…) или null')
    schedule = card.get('schedule') or {}
    for kind in common.KINDS:
        if kind in schedule and not HHMM.fullmatch(str(schedule[kind])):
            errs.append(f'schedule.{kind}: время ЧЧ:ММ')
    for platform, conf in (card.get('platforms') or {}).items():
        if platform not in PLATFORM_FORMATS:
            errs.append(f'platforms.{platform}: неизвестная площадка')
            continue
        bad = [f for f in conf.get('formats') or [] if f not in PLATFORM_FORMATS[platform]]
        if bad:
            errs.append(f'platforms.{platform}.formats: нет форматов {", ".join(bad)}')
    return errs


def ready_packs():
    """Photo packs whose layout.json says ready (the same rule as crs next_pack)."""
    out = []
    for f in sorted(common.PHOTO_PACKS.glob('*/layout.json')):
        try:
            if json.loads(f.read_text(encoding='utf-8')).get('ready'):
                out.append(f.parent.name)
        except (OSError, ValueError):
            continue
    return out


def packs(card):
    """The card's photo packs that are ready: "*" = all of them."""
    ready = ready_packs()
    wanted = card.get('photo_packs')
    return ready if wanted == '*' else [p for p in wanted or [] if p in ready]


def formats(card, kind):
    """(platform, format) pairs this card publishes a release kind to: only enabled platforms and listed formats."""
    out = []
    for platform, fmt in registry.FORMATS[kind]:
        conf = (card.get('platforms') or {}).get(platform) or {}
        if conf.get('enabled') and fmt in (conf.get('formats') or []):
            out.append((platform, fmt))
    return out


def save(cards):
    """Write the cards back (validated): the panel edits them later; for now a person or a test does."""
    for card in cards:
        errs = validate(card)
        if errs:
            raise ValueError(f'{card.get("id")}: ' + '; '.join(errs))
    ids = [c['id'] for c in cards]
    if len(ids) != len(set(ids)):
        raise ValueError('повторяется id аккаунта')
    common.write_json(common.ACCOUNTS_FILE, {'accounts': cards})
