"""Owner Telegram notifications and morning figures for the account network.

Owner 2026-10-12: failures go to the bot, info goes into a short Moscow morning
summary. The bot's existing webhook belongs to another project: only sendMessage
is used here. Missing chat_id leaves the queue intact. Stdlib, fakeable HTTP.
"""
import datetime as dt
import html
import json
import math
import time
import urllib.error
import urllib.request

from network import accounts, common, registry


def _chat_id():
    data = common.read_json(common.SECRETS / 'telegram.json', {})
    value = data.get('chat_id') if isinstance(data, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value != 0 else None


def _request(token, payload):
    """The only HTTP boundary. Never include its URL or exceptions in logs."""
    request = urllib.request.Request(
        'https://api.telegram.org/bot' + token + '/sendMessage',
        data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            data = json.loads(exc.read().decode('utf-8'))
        except (ValueError, UnicodeError):
            data = {}
        finally:
            exc.close()
        if not isinstance(data, dict):
            data = {}
        data['ok'] = False
        data['error_code'] = exc.code
        return data


def _chunks(text):
    """Prefer whole lines; escape before counting and never split an entity."""
    parts, current, size = [], '', 0
    for line in str(text).splitlines(keepends=True):
        escaped = html.escape(line, quote=False)
        # Count astral characters twice, conservatively respecting UTF-16 limits.
        line_size = len(escaped) + sum(ord(char) > 0xffff for char in line)
        if line_size <= 4000:
            if current and size + line_size > 4000:
                parts.append(current)
                current, size = '', 0
            current += escaped
            size += line_size
            continue
        if current:
            parts.append(current)
            current, size = '', 0
        for char in line:
            escaped_char = html.escape(char, quote=False)
            char_size = len(escaped_char) + (ord(char) > 0xffff)
            if size + char_size > 4000:
                parts.append(current)
                current, size = '', 0
            current += escaped_char
            size += char_size
    if current:
        parts.append(current)
    return parts


def send(text: str, silent: bool = False) -> bool:
    """Send escaped plain text in HTML mode, with at most three attempts/chunk."""
    parts = _chunks(text)
    chat_id = _chat_id()
    if common.dry_run():
        with common.lock('telegram-dry', wait=True):
            path = common.LOGS / 'telegram-dry.log'
            try:
                previous = path.read_text(encoding='utf-8')
            except FileNotFoundError:
                previous = ''
            common.write_text(path, previous + common.iso() + ' ' +
                              json.dumps({'text': str(text), 'silent': bool(silent)},
                                         ensure_ascii=False) + '\n')
        return chat_id is not None and bool(parts)
    if chat_id is None or not parts:
        return False
    try:
        token = common.TELEGRAM_TOKEN.read_text(encoding='utf-8').strip()
    except (OSError, UnicodeError):
        return False
    if not token or '\n' in token or '\r' in token:
        return False
    for part in parts:
        payload = {'chat_id': chat_id, 'text': part, 'parse_mode': 'HTML',
                   'disable_web_page_preview': True, 'disable_notification': bool(silent)}
        for attempt in range(3):
            delay = 2 ** attempt
            try:
                result = _request(token, payload)
            except (OSError, urllib.error.URLError, ValueError):
                result = None
            if isinstance(result, dict):
                if result.get('ok') is True:
                    break
                code = result.get('error_code')
                if code == 429:
                    try:
                        retry_after = float((result.get('parameters') or {}).get('retry_after', delay))
                        if math.isfinite(retry_after) and retry_after >= 0:
                            delay = retry_after
                    except (TypeError, ValueError, OverflowError):
                        pass
                elif code not in (500, 502, 503, 504):
                    return False
            if attempt == 2:
                return False
            time.sleep(delay)
    return True


def _pending_events(conn):
    """Registry extension: all open events, including queues over 500 rows."""
    return conn.execute('SELECT * FROM events WHERE notified_at IS NULL ORDER BY id').fetchall()


def _resolved(event, conn):
    """order_failed whose release is no longer failed: resumed, made, published, moved away or removed."""
    if event['kind'] != 'order_failed' or not event['release_id']:
        return False
    release = registry.get_release(event['release_id'], conn=conn)
    return release is None or release['state'] != 'failed'


def _nick(account_id, cards):
    if not account_id:
        return 'Система'
    return '@' + str((cards.get(account_id) or {}).get('nick') or account_id).lstrip('@')


def flush(now=None) -> int:
    """Deliver grouped alerts. Return the number of delivered/coalesced events.

    A suppressed key stays queued until its window opens; multiple queued events
    with that key use the newest message. Dry runs never acknowledge the queue.
    """
    stamp = common.parse(now) if now is not None else common.now()
    if _chat_id() is None:
        return 0
    with common.lock('notify') as acquired:
        if not acquired:
            return 0
        conn = registry.connect()
        try:
            events = _pending_events(conn)
            # owner 2026-11-29 «вот эти уведомления мне не нужны»: config notify_mute_kinds (event kind) and
            # notify_mute_texts (part of the message) never reach Telegram; the rows stay in the registry and the panel
            cfg = common.config()
            mute_kinds = set(cfg.get('notify_mute_kinds') or ())
            mute_texts = [text for text in (cfg.get('notify_mute_texts') or ()) if isinstance(text, str) and text]
            muted = [event['id'] for event in events if event['level'] in ('warn', 'error') and (
                event['kind'] in mute_kinds or any(text in (event['message'] or '') for text in mute_texts))]
            if muted and not common.dry_run():
                registry.mark_notified(muted, conn=conn)
            events = [event for event in events if event['id'] not in set(muted)]
            info = [event['id'] for event in events if event['level'] == 'info']
            if info and not common.dry_run():
                registry.mark_notified(info, conn=conn)
            hours = max(0, float(common.config()['notify_dedup_hours']))
            selected, ids_by_key, resolved = {}, {}, []
            for event in events:
                if event['level'] not in ('warn', 'error'):
                    continue
                key = event['dedup']
                group_key = ('dedup', key) if key else ('event', event['id'])
                if key:
                    last = registry.kv_get('notify:dedup:' + key, conn=conn)
                    # owner 2026-12-01 «почини»: a repeat held by dedup reached the bot 6 h late (Nika 16:25 -> 22:00),
                    # after the video had gone out. A repeat of an alert already sent goes only while its release is
                    # still failed; otherwise it is marked delivered silently and stays in the registry and the panel.
                    if last and _resolved(event, conn):
                        resolved.append(event['id'])
                        continue
                    if last and stamp < common.parse(last) + dt.timedelta(hours=hours):
                        continue
                selected[group_key] = event
                ids_by_key.setdefault(group_key, []).append(event['id'])
            if resolved and not common.dry_run():
                registry.mark_notified(resolved, conn=conn)
            if not selected:
                return 0
            cards = {card['id']: card for card in accounts.load()}
            grouped = {}
            for event in selected.values():
                grouped.setdefault(event['account'], []).append(event)
            lines = ['Уведомления сети (МСК)']
            for account_id, group in grouped.items():
                lines.append(_nick(account_id, cards))
                for event in group:
                    icon = '❗' if event['level'] == 'error' else '⚠️'
                    lines.append(f"{icon} {event['message']} — {common.msk(event['at'])}")
            if not send('\n'.join(lines)) or common.dry_run():
                return 0
            delivered = [eid for ids in ids_by_key.values() for eid in ids]
            with registry.tx(conn):
                registry.mark_notified(delivered, conn=conn)
                for event in selected.values():
                    if event['dedup']:
                        registry.kv_set('notify:dedup:' + event['dedup'], common.iso(stamp), conn=conn)
            return len(delivered)
        finally:
            conn.close()


def _kind(kind):
    return {'carousel': 'карусель', 'video': 'ролик'}.get(kind, kind)


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'{value:g}'
    return 'нет данных'


def _resources():
    limits = common.read_json(common.STATE / 'limits.json', {}) or {}
    providers = common.read_json(common.STATE / 'providers.json', {}) or {}
    codex, disk = limits.get('codex') or {}, limits.get('disk') or {}
    heygen, eleven = providers.get('heygen') or {}, providers.get('elevenlabs') or {}
    lines = []
    if codex.get('ok') and codex.get('used_percent') is not None:
        line = 'ChatGPT за неделю: ' + _number(codex['used_percent']) + ' %'
        if codex.get('resets_at'):
            line += ', сброс ' + common.msk(codex['resets_at']) + ' МСК'
        lines.append(line)
    else:
        lines.append('ChatGPT за неделю: нет данных')
    if heygen.get('ok') and heygen.get('remaining') is not None:
        line = 'HeyGen: ' + _number(heygen['remaining']) + ' кредитов'
        if heygen.get('days_left') is not None:
            line += ' (на ' + _number(heygen['days_left']) + ' дн.)'
        lines.append(line)
    else:
        lines.append('HeyGen: нет данных')
    if eleven.get('ok') and eleven.get('remaining') is not None:
        line = 'ElevenLabs: ' + _number(eleven['remaining'])
        if eleven.get('limit') is not None:
            line += ' из ' + _number(eleven['limit'])
        lines.append(line + ' символов')
    else:
        lines.append('ElevenLabs: нет данных')
    line = ('Диск: свободно ' + _number(disk['free_gb']) + ' ГБ'
            if disk.get('free_gb') is not None else 'Диск: нет данных')
    if disk.get('used_percent') is not None:
        line += ', занято ' + _number(disk['used_percent']) + ' %'
    lines.append(line)
    return lines


def _autodm():
    """Owner 2026-10-17: the instant comment-DM funnel for the last 24 hours, from the service's stats.json."""
    path = common.config().get('dm_stats_file')
    data = common.read_json(path, None) if path else None
    if not isinstance(data, dict) or not isinstance(data.get('last_24h'), list):
        return []
    try:
        fresh = (common.now() - dt.datetime.fromtimestamp(float(data['generated_at']), dt.timezone.utc)).total_seconds() < 86400
    except (KeyError, TypeError, ValueError, OverflowError):
        fresh = False
    if not fresh:
        return ['Автодирект: статистика не обновлялась больше суток — проверьте программу автодиректа']
    posts = data['last_24h']
    count = lambda post, *keys: sum(int(post.get(key) or 0) for key in keys)
    total = lambda *keys: sum(count(post, *keys) for post in posts)
    if not total('comments', 'dm_words'):
        return ['Автодирект за сутки: кодовое слово никто не писал']
    # owner 18.10: the gift may live in the Telegram bot — «получили» counts Instagram links and bot deliveries
    lines = [f"Автодирект за сутки: написали слово {total('comments', 'dm_words')}, нажали кнопку {total('tapped')}, "
             + (f"открыли бота {total('bot_started')}, " if total('bot_link') else
                f"просили подписаться {total('asked_follow')}, ")
             + f"получили материалы {total('got_links', 'bot_delivered')}, перешли по ссылкам {total('clicked')}"]
    for post in posts[:5]:
        word = f"«{post['keyword']}»" if post.get('keyword') else 'пост удалён'
        bot = f" → бот {count(post, 'bot_started')}" if count(post, 'bot_link') else ''
        lines.append(f"  {word}: {count(post, 'comments', 'dm_words')} → нажали {count(post, 'tapped')}{bot} → "
                     f"получили {count(post, 'got_links', 'bot_delivered')} {post.get('post_url') or ''}".rstrip())
    contacts = data.get('contacts') or {}
    if contacts.get('total') or contacts.get('bot_users'):
        lines.append(f"  Контактов в базе: {contacts.get('total') or 0}, в Телеграм-боте: {contacts.get('bot_users') or 0}")
    return lines


def summary(date=None) -> str:
    """Yesterday's Moscow results and today's plan; date means the plan day."""
    today = dt.date.fromisoformat(str(date)) if date is not None else dt.date.fromisoformat(common.msk_date())
    yesterday = today - dt.timedelta(days=1)
    start = common.at_msk(yesterday.isoformat(), '00:00')
    end = common.at_msk(today.isoformat(), '00:00')
    cards = {card['id']: card for card in accounts.load()}
    conn = registry.connect()
    try:
        yesterday_releases = registry.releases(date=yesterday.isoformat(), conn=conn)
        today_releases = registry.releases(date=today.isoformat(), conn=conn)
        publications = registry.publications(conn=conn)
        by_release = {}
        published = []
        for publication in publications:
            by_release.setdefault(publication['release_id'], []).append(publication)
            if publication['state'] == 'published' and publication['published_at']:
                when = common.parse(publication['published_at'])
                if start <= when < end:
                    published.append(publication)
        lines = [f"Сводка за {yesterday.strftime('%d.%m')} · план на {today.strftime('%d.%m')} (МСК)",
                 f'Вышло публикаций: {len(published)}']
        grouped = {}
        for publication in published:
            grouped.setdefault((publication['account'], publication['platform']), []).append(publication)
        for (account_id, platform), group in grouped.items():
            label = {'instagram': 'Instagram', 'youtube': 'YouTube'}.get(platform, platform)
            lines.append(f'{_nick(account_id, cards)} · {label}: {len(group)}')
            for publication in group:
                label = {'carousel': 'карусель', 'reels': 'рилс', 'shorts': 'Shorts'}.get(
                    publication['format'], publication['format'])
                lines.append(f"  {label}: {publication['permalink'] or 'ссылка не получена'}")

        failed = []
        for release in yesterday_releases:
            pubs = by_release.get(release['id'], [])
            for publication in pubs:
                if publication['state'] in ('failed', 'skipped'):
                    failed.append(f"{_nick(release['account'], cards)} · {_kind(release['kind'])} · "
                                  f"{publication['platform']}: {publication['error'] or 'публикация пропущена'}")
            if not any(p['state'] in ('failed', 'skipped') for p in pubs) and release['state'] not in (
                    'published', 'held'):
                if not pubs or not all(p['state'] == 'published' for p in pubs):
                    reason = release['error'] or {'failed': 'не удалось подготовить',
                             'publish_failed': 'публикация не прошла',
                             'skipped': 'выпуск пропущен'}.get(release['state'], 'не вышло к сроку')
                    failed.append(f"{_nick(release['account'], cards)} · {_kind(release['kind'])}: {reason}")
            # A partially published release can still have unresolved platforms.
            for publication in pubs:
                if publication['state'] in ('pending', 'publishing') and release['state'] == 'published':
                    failed.append(f"{_nick(release['account'], cards)} · {publication['platform']}: "
                                  'публикация ещё не завершена')
        lines.append(f'Не вышло: {len(failed)}')
        lines.extend(failed)
        held = registry.releases(states='held', conn=conn)
        lines.append(f'Готово, но не выложено (нет доступа): {len(held)}')
        lines.extend(f"{_nick(release['account'], cards)} · {_kind(release['kind'])}: "
                     f"{release['topic'] or 'тема не указана'}" for release in held)
        planned = [release for release in today_releases if release['state'] != 'skipped']
        carousels = sum(release['kind'] == 'carousel' for release in planned)
        videos = sum(release['kind'] == 'video' for release in planned)
        lines.append(f'На сегодня: карусели — {carousels}, ролики — {videos}')
        for release in today_releases:
            line = (f"{_nick(release['account'], cards)} · "
                    f"{common.msk(release['slot_at']).split(' ')[1]} · {_kind(release['kind'])}: "
                    f"{release['topic'] or 'тема не указана'}")
            if release['state'] in ('skipped', 'failed', 'publish_failed'):
                line += ' — ' + (release['error'] or 'выпуск не готов')
            lines.append(line)
        if not today_releases:
            lines.append('План ещё не составлен')
        lines.extend(_autodm())
        lines.extend(_resources())
        return '\n'.join(lines)
    finally:
        conn.close()


def main(argv) -> int:
    args = list(argv)
    if not args:
        return common.say({'notified': flush(), 'dry_run': common.dry_run()})
    if args == ['summary']:
        ok = send(summary(), silent=True)
        return common.say({'sent': ok, 'dry_run': common.dry_run()}, 0 if ok else 1)
    if args == ['test']:
        ok = send('Проверка сети аккаунтов: бот работает. ' + common.msk() + ' МСК')
        return common.say({'sent': ok, 'dry_run': common.dry_run()}, 0 if ok else 1)
    return common.say({'error': 'Использование: net notify [summary|test]'}, 2)


if __name__ == '__main__':
    import sys
    raise SystemExit(main(sys.argv[1:]))
