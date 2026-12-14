"""Unified network command and local status, without importing unrelated workers.

Owner 2026-10-11/12: one pilot first, Moscow slots, official APIs only.
Installation creates the pilot once; operational modules keep their own main(argv).
Owner 2026-10-12, second pass: adapt collection's subcommand and keep parser replies JSON.
"""
import contextlib
import copy
import datetime as dt
import importlib
import io
import sys
from collections import Counter

from network import common

SECTIONS = {
    'plan': 'planner', 'tick': 'tick', 'monitor': 'monitors', 'notify': 'notify',
    'cleanup': 'cleanup', 'autoreply': 'autoreply', 'stats': 'stats', 'auth': 'auth',
    'channels': 'channel_stats',  # owner 2026-10-19: account statistics for the panel's «Статистика»
    'channel': 'tg_channel',  # owner 2026-10-28: the Telegram channel «AI Factory Channel» (the crab's posts)
    'publish-local': 'publish_local',
    'trial': 'trial_reels',  # owner 2026-12-07: Trial Reels branch after main video
}
USAGE = ('net accounts list|show <id>|validate|init-pilot|upsert <id> --nick NAME [--title TITLE]|'
         'link <id> youtube|instagram; '
         'donors collect|screen|pick; plan; tick; monitor; notify; cleanup; autoreply; stats; channels [status]; channel tick|produce|status|radar|make <id>; '
         'auth; publish-local list|<slug> <account> youtube|instagram --title TITLE [--confirm]; status; '
         'system status|start|stop')
# owner 14.10: when the network is stopped these do nothing (tick itself only follows the running orders);
# 23.10: but for `donors pick` laying out the week ahead (donor_feed.week)
STOPPED_SKIP = ('donors', 'plan', 'autoreply')


def _system(argv):
    if argv in ([], ['status']):
        return common.say({'ok': True, **common.system_state()})
    if argv in (['start'], ['stop']):
        common.set_running(argv == ['start'], 'net')
        return common.say({'ok': True, **common.system_state()})
    return _error('Используйте net system status|start|stop.')


def _error(message, code=2):
    return common.say({'ok': False, 'error': message}, code)


def _accounts(argv):
    from network import accounts

    if argv[:1] in (['upsert'], ['link']):
        from network import channel_setup
        try:
            return common.say(channel_setup.edit(argv))
        except channel_setup.SetupError as exc:
            return _error(str(exc), 1)
    if argv == ['list']:
        return common.say({'accounts': accounts.load()})
    if len(argv) == 2 and argv[0] == 'show':
        card = accounts.get(argv[1])
        return common.say(card) if card else _error('Аккаунт не найден: ' + argv[1], 1)
    if argv == ['init-pilot']:
        with common.lock('accounts-init') as acquired:
            if not acquired:
                return _error('Карточки сейчас создаёт другой процесс; повторите команду.', 1)
            if common.ACCOUNTS_FILE.exists():
                return common.say({'ok': True, 'created': False})
            card = copy.deepcopy(accounts.PILOT)
            accounts.save([card])
            return common.say({'ok': True, 'created': True, 'account': card['id']})
    if argv == ['validate']:
        data = common.read_json(common.ACCOUNTS_FILE)
        if not isinstance(data, dict) or not isinstance(data.get('accounts'), list):
            return _error('accounts.json отсутствует или не содержит список accounts.', 1)
        errors, seen = [], set()
        for index, card in enumerate(data['accounts']):
            problems = accounts.validate(card)
            account_id = card.get('id') if isinstance(card, dict) else None
            if isinstance(account_id, str):
                if account_id in seen:
                    problems.append('повторяется id аккаунта')
                seen.add(account_id)
            if problems:
                errors.append({'index': index, 'account': account_id, 'errors': problems})
        return common.say({'ok': not errors, 'total': len(data['accounts']), 'errors': errors},
                          1 if errors else 0)
    return _error('Используйте net accounts list|show <id>|validate|init-pilot|upsert|link.')


def _donors_feed(argv):
    """net donors pick [--date D] with donor_source 'feed' (donor_feed.pick)."""
    if argv and not (len(argv) == 2 and argv[0] == '--date'):
        return _error('Используйте net donors pick [--date ГГГГ-ММ-ДД].')
    from network import donor_feed
    date = argv[1] if argv else common.msk_date()
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        return _error('Дата должна быть в формате ГГГГ-ММ-ДД.')
    result = donor_feed.pick(date)
    return common.say(result, code=0 if result['ok'] else 1)


def _counts(rows):
    return {'total': len(rows), 'by_state': dict(sorted(Counter(r['state'] for r in rows).items()))}


def latest_events(conn, limit=10):
    """registry.events returns the oldest rows; status needs the newest bounded page."""
    return conn.execute('SELECT * FROM events ORDER BY id DESC LIMIT ?', (limit,)).fetchall()


def _status(argv):
    if argv:
        return _error('Используйте net status без аргументов.')
    from network import accounts, registry

    stamp = common.now()
    date = common.msk_date(stamp)
    releases, publications, events = [], [], []
    if common.REGISTRY_DB.exists():
        conn = registry.connect()
        try:
            releases = registry.releases(date=date, conn=conn)
            publications = registry.publications(conn=conn)
            events = latest_events(conn)
        finally:
            conn.close()
    ids = {r['id'] for r in releases}
    today = [p for p in publications if p['release_id'] in ids]
    cards = [{'id': c.get('id'), 'status': c.get('status'), 'nick': c.get('nick'),
              'title': c.get('title')} for c in accounts.load()]
    return common.say({
        'at': common.iso(stamp), 'date': date, 'timezone': 'Europe/Moscow', 'accounts': cards,
        'releases': _counts(releases),
        'publications': {**_counts(publications), 'today': _counts(today)},
        'events': events, 'limits': common.read_json(common.STATE / 'limits.json'),
        'system': common.system_state(),
    })


def _dispatch(module_name, argv):
    name = 'network.' + module_name
    try:
        module = importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name == name:
            return _error('Раздел недоступен: модуль ' + name + ' ещё не установлен.', 1)
        return _error('Раздел недоступен: отсутствует зависимость модуля ' + name + '.', 1)
    handler = getattr(module, 'main', None)
    if not callable(handler):
        return _error('Раздел недоступен: в ' + name + ' нет main(argv).', 1)
    # Collection keeps its subcommand, unlike the other single-command workers.
    if module_name == 'donor_collect' and not argv:
        argv = ['collect']
    output, errors = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = handler(argv)
    except SystemExit as exc:
        if not output.getvalue() and not errors.getvalue():
            raise
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
        if code:
            # Parser diagnostics echo arguments, which can include OAuth codes.
            return _error('Некорректные аргументы команды. ' + USAGE, code)
        return common.say({'usage': output.getvalue().strip()})
    sys.stdout.write(output.getvalue())
    sys.stderr.write(errors.getvalue())
    return code


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv in (['-h'], ['--help'], ['help']):
        return common.say({'usage': USAGE})
    section, tail = argv[0], argv[1:]
    try:
        if section == 'accounts':
            return _accounts(tail)
        if section == 'status':
            return _status(tail)
        if section == 'system':
            return _system(tail)
        # owner 2026-10-23: the week's layout spends nothing — the owner reviews it before the start too
        week = (section == 'donors' and tail[:1] == ['pick'] and common.config().get('donor_source') == 'feed'
                and int(common.config().get('plan_days') or 1) > 1)
        if section in STOPPED_SKIP and not common.running() and not week and tail not in (['-h'], ['--help']):
            return common.say({'ok': True, 'skipped': 'система остановлена (панель → Сеть аккаунтов)'})
        if section == 'donors':
            if not tail or tail[0] not in ('collect', 'screen', 'pick'):
                return _error('Используйте net donors collect|screen|pick.')
            # owner 2026-10-23: with the donor feed as the source the network neither collects nor screens its own
            # channels (no GPT spent twice); pick takes the feed's screened donors
            if common.config().get('donor_source') == 'feed' and tail[0] in ('collect', 'screen'):
                return common.say({'ok': True, 'skipped': 'доноры берутся из ленты доноров (donor_source: feed)'})
            if common.config().get('donor_source') == 'feed':
                return _donors_feed(tail[1:])
            if tail[0] == 'collect':
                return _dispatch('donor_collect', tail[1:])
            return _dispatch('donor_screen', tail)
        if section in SECTIONS:
            if section == 'monitor' and tail:
                if tail in (['-h'], ['--help']):
                    return common.say({'usage': 'net monitor'})
                return _error('Используйте net monitor без аргументов.')
            return _dispatch(SECTIONS[section], tail)
        return _error('Неизвестная команда: ' + section + '. ' + USAGE)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except Exception as exc:
        # Worker exceptions may contain credentials; never echo their text.
        return _error('Команда ' + section + ' не выполнена (' + type(exc).__name__ +
                      '). Проверьте журнал соответствующего модуля.', 1)
