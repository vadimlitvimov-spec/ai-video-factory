"""YouTube: кодовое слово в комментарии → ответ под ним (владелец 2026-11-11: «а можно сделать? если да, сделай и у нас и
у Сергея»; текст — «Напиши «слово» закреплённому боту в Телеграме», бот — ссылкой в шапке профиля канала).

В YouTube нет личных сообщений, а ссылки в комментариях Shorts не нажимаются, поэтому ответ публичный и без ссылки:
бот закреплён в шапке канала (ставится руками один раз: YouTube Studio → Настройка канала → Основные сведения →
Ссылки — API этого не умеет), слово человек пишет боту сам; бот находит подарок по слову (у нас — бот автодиректа
героини, у Сергея — vf-tgbot).

Каждый запуск `net autoreply` (после Instagram): у канала, где за 7 дней выложен Shorts со словом подарка, —
commentThreads.list allThreadsRelatedToChannelId (1 единица, новые сверху, до 3 страниц до прошлой отметки);
комментарий верхнего уровня на таком ролике, где есть слово (autoreply.matches_word: целое слово, одна опечатка в
словах от 6 букв), не от самого канала, не старше включения (kv youtube_replies:since — старым комментариям не
отвечаем), ещё без ответа (таблица replies, comment_id «yt:<id>», и без ответа канала в ветке) →
comments.insert parentId (50 единиц). Квота — общая с выкладкой (platforms.youtube._quota, «общие единицы»).
Повторов нет: перед отправкой строка «sending», сбой связи — «uncertain» без повтора (лучше пропустить, чем дважды).

Слово ролика: у публикации YouTube; иначе у Instagram того же выпуска (Reels уже несёт слово); иначе подарок заказа
(captions._gift_cta). Настройки config.json: youtube_replies (true — включено), youtube_reply_text (с «{word}»),
youtube_replies_per_run (по умолчанию 10). Предпросмотр без отправки: python3 -m network.yt_replies --preview.

Сбой чтения (25.11, владелец: «Да, сделай»): при обрыве связи чтение канала повторяется один раз через READ_PAUSE с;
временный сбой (обрыв, 5xx) уведомляет владельца, только если канал не прочитался NOTIFY_AFTER прохода подряд
(счётчик kv youtube_replies:fail:<аккаунт>, сбрасывается удачным чтением); постоянный отказ (доступ, квота) — сразу.
Комментарии при сбое не теряются: следующий удачный проход читает их снова.

Тревога только при настоящем сбое (01.12, владелец: «писать если там реально лежит соединение с ютуб а не просто не
прошел один запрос и все паника»). Обрыв туннеля на 5–20 минут и сбой обновления токена во время обрыва (он приходит
как «Не удалось получить доступ… через auth») больше не пишут. Владельцу — только если канал не читается подряд
не меньше ALARM_PASSES проходов и не меньше ALARM_MINUTES минут с первого неудачного (config
youtube_replies_alarm_minutes; начало сбоя — kv youtube_replies:down_since:<аккаунт>). Если разом не читаются все
каналы, это связь цеха с YouTube, а не аккаунт, поэтому одно сообщение вместо пяти. Настоящий отзыв доступа сразу
сообщает сам network.auth (token_invalid). Квота YouTube — по-прежнему сразу.
"""
import argparse
import datetime as dt
import json
import time
import urllib.parse

from network import accounts, autoreply, common, registry
from network.platforms import youtube as yt

WINDOW = dt.timedelta(days=7)
TEXT = 'Напиши «{word}» закреплённому боту в Телеграме'
PAGES = 3
LIST_COST, INSERT_COST = 1, 50
REPLIES_RESERVE = 2000  # 07.12: keep 2000 general units for Shorts publishing (like STATS_RESERVE=2000)
POLL_MINUTES = 15       # 07.12: poll YouTube comments every 15 min (Instagram stays every 5 min)
SINCE_KEY = 'youtube_replies:since'
LAST_POLL_KEY = 'youtube_replies:last_poll'
FAIL_KEY = 'youtube_replies:fail:{account}'
DOWN_KEY = 'youtube_replies:down_since:{account}'
READ_TRIES, READ_PAUSE = 2, 10
ALARM_MINUTES, ALARM_PASSES = 60, 4
STREAK_GAP = dt.timedelta(minutes=35)
LATER = 'Комментарии не потеряются: прочитаю, как только канал снова откроется.'


def _top(thread):
    return ((thread.get('snippet') or {}).get('topLevelComment') or {})


def _release_word(publication):
    """Слово выпуска, если у самой публикации YouTube его нет (наша выкладка пишет слово только у Reels)."""
    rows = registry.publications(release_id=publication['release_id'], platform='instagram')
    for row in sorted(rows, key=lambda r: r.get('state') != 'published'):
        if row.get('word'):
            return str(row['word']).strip()
    release = registry.get_release(publication['release_id']) or {}
    try:
        from network import captions
        return captions._gift_cta(release)[1]
    except Exception:  # noqa: BLE001 — без слова ролик просто пропускается
        return None


def videos(stamp):
    """{канал: {video_id: (публикация, слово)}} — выложенные за 7 дней Shorts со словом подарка."""
    out = {}
    for pub in registry.publications(platform='youtube', states='published', published_since=common.iso(stamp - WINDOW)):
        if not pub.get('remote_id'):
            continue
        word = (pub.get('word') or '').strip() or _release_word(pub)
        if word:
            out.setdefault(pub['account'], {})[str(pub['remote_id'])] = (pub, word)
    return out



def _check_reserve(cost):
    """Raise yt._Failure(reason='quotaReserve') if charging `cost` would eat into the publishing reserve."""
    qconf = common.config().get('youtube_quota') or {}
    limit = int(qconf.get('daily_units', yt.DAILY_UNITS))
    want = int(qconf.get('replies_reserve', REPLIES_RESERVE))
    reserve = min(want, limit // 5)
    state = yt._quota('general')
    used = int(state.get('general', 0))
    if used + cost > limit - reserve:
        raise yt._Failure(
            f'Квота YouTube на сегодня почти исчерпана ({used}/{limit}) — ответы на комментарии ждут полуночи '
            'по тихоокеанскому времени, остаток оставлен публикациям.',
            receipt={'reason': 'quotaReserve', 'used': used, 'limit': limit, 'reserve': reserve},
        )


def _threads(access, channel, since):
    """Ветки комментариев канала, новые сверху, пока не дошли до since (не больше PAGES страниц по 100)."""
    out, token = [], None
    for _ in range(PAGES):
        _check_reserve(LIST_COST)
        yt._quota('general', LIST_COST, charge=True)
        query = {'part': 'snippet,replies', 'allThreadsRelatedToChannelId': channel, 'order': 'time',
                 'maxResults': 100, 'textFormat': 'plainText'}
        if token:
            query['pageToken'] = token
        _, _, payload = yt._call('GET', yt.API + '/commentThreads?' + urllib.parse.urlencode(query),
                                 headers={'Authorization': 'Bearer ' + access}, bucket='general')
        items = [i for i in payload.get('items') or [] if isinstance(i, dict)]
        out += items
        token = payload.get('nextPageToken')
        times = [common.parse(_top(i).get('snippet', {}).get('publishedAt')) for i in items
                 if _top(i).get('snippet', {}).get('publishedAt')]
        if not token or not times or min(times) < since:
            break
    return out


def _reply(access, thread_id, text):
    _check_reserve(INSERT_COST)
    yt._quota('general', INSERT_COST, charge=True)
    body = json.dumps({'snippet': {'parentId': thread_id, 'textOriginal': text}}, ensure_ascii=False).encode('utf-8')
    _, _, payload = yt._call('POST', yt.API + '/comments?part=snippet', body=body, bucket='general',
                             headers={'Authorization': 'Bearer ' + access, 'Content-Type': 'application/json'})
    if not payload.get('id'):
        raise yt._Failure('YouTube: ответ без id')
    return payload['id']


def _warn(account, message):
    """Одно предупреждение владельцу на канал в сутки."""
    registry.emit('autoreply_failed', message[:400], level='warn', account=account,
                  dedup=f'ytreply:{account}:{common.now().date().isoformat()}')


def _reason(exc):
    """Текст сбоя без хвоста про выкладку («загрузку можно продолжить» — это о загрузке ролика, не о комментариях)."""
    return str(exc).replace('; загрузку можно продолжить.', '.')


def _read(card, channel_id, since):
    """Токен и ветки канала; временный сбой (обрыв связи, 5xx) — ещё одна попытка через READ_PAUSE с."""
    for attempt in range(READ_TRIES):
        try:
            access = yt._access_token(card)
            return access, _threads(access, channel_id, since)
        except yt._Failure as exc:
            if not exc.retryable or 'Квота' in str(exc) or attempt + 1 >= READ_TRIES:
                raise
            time.sleep(READ_PAUSE)


def _fails(account, value=None):
    """Сколько проходов подряд канал не прочитался; value — записать."""
    key = FAIL_KEY.format(account=account)
    if value is not None:
        registry.kv_set(key, value)
        return value
    try:
        return int(registry.kv_get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _poll_minutes(config):
    try:
        return max(0, int(config.get('youtube_replies_interval_minutes', POLL_MINUTES)))
    except (TypeError, ValueError):
        return POLL_MINUTES


def _outage(account, stamp, gap=STREAK_GAP):
    """Канал не прочитался → (проходов подряд, минут с начала сбоя). Начало — первый неудачный проход; если
    проходов не было дольше STREAK_GAP (ноутбук был выключен), сбой считается заново, а не с прошлого раза."""
    key = DOWN_KEY.format(account=account)
    passes, mark = _fails(account), registry.kv_get(key)
    try:
        since = common.parse(mark['since']) if passes and isinstance(mark, dict) else None
        last = common.parse(mark['last']) if since else None
    except (KeyError, TypeError, ValueError):
        since = last = None
    alarmed = bool(isinstance(mark, dict) and mark.get('alarmed'))
    if since is None or last is None or stamp - last > gap:
        passes, since, alarmed = 0, stamp, False
    passes = _fails(account, passes + 1)
    registry.kv_set(key, {'since': common.iso(since), 'last': common.iso(stamp), 'alarmed': alarmed})
    return passes, max(0, int((stamp - since).total_seconds() // 60)), alarmed


def _mark_alarmed(account):
    """Один сбой — одно сообщение: пока канал не прочитается, больше не пишем."""
    key = DOWN_KEY.format(account=account)
    mark = registry.kv_get(key)
    if isinstance(mark, dict):
        registry.kv_set(key, {**mark, 'alarmed': True})


def _span(minutes):
    hours, rest = divmod(int(minutes), 60)
    if not hours:
        return f'{rest} мин'
    return f'{hours} ч' + (f' {rest} мин' if rest else '')


def _alarm_minutes(config):
    try:
        return max(15, int(config.get('youtube_replies_alarm_minutes', ALARM_MINUTES)))
    except (TypeError, ValueError):
        return ALARM_MINUTES


def _alarm(broken, tried, minutes, stamp):
    """broken — {аккаунт: (сбой, проходов, минут, уже писали)} этого прохода; tried — сколько каналов пробовали."""
    long = {a: v for a, v in broken.items() if v[1] >= ALARM_PASSES and v[2] >= minutes}
    if tried > 1 and len(broken) == tried and len(long) == tried:
        if all(v[3] for v in long.values()):
            return
        least = min(v[2] for v in long.values())
        exc = next(iter(long.values()))[0]
        registry.emit('autoreply_failed',
                      f'Ответы YouTube: ни один канал ({tried}) не читается уже {_span(least)} — похоже, у цеха нет '
                      f'связи с YouTube. {_reason(exc)} {LATER}'[:400],
                      level='warn', dedup=f'ytreply:all:{common.now().date().isoformat()}')
        for account in long:
            _mark_alarmed(account)
        return
    for account, (exc, _passes, mins, alarmed) in long.items():
        if not alarmed:
            _warn(account, f'Ответы YouTube: комментарии канала не читаются уже {_span(mins)} — {_reason(exc)} {LATER}')
            _mark_alarmed(account)


def run(stamp=None, preview=False, force=False):
    """Один проход по каналам. preview — читать и сопоставлять, ничего не отправлять (would — кому ответили бы)."""
    stamp = stamp or common.now()
    config = common.config()
    out = {'channels': 0, 'threads': 0, 'matched': 0, 'replied': 0, 'failed': 0, 'skipped': 0, 'deferred': 0}
    if not config.get('youtube_replies') and not preview:
        return {**out, 'off': 'youtube_replies выключен'}
    if common.dry_run():
        return {**out, 'dry_run': True}
    interval = _poll_minutes(config)
    if not preview and not force and interval > 0:
        last_raw = registry.kv_get(LAST_POLL_KEY)
        try:
            last_poll = common.parse(last_raw) if last_raw else None
        except (TypeError, ValueError):
            last_poll = None
        if last_poll is not None and stamp - last_poll < dt.timedelta(minutes=interval) - dt.timedelta(seconds=30):
            return {**out, 'throttled': True}
        registry.kv_set(LAST_POLL_KEY, common.iso(stamp))
    since = registry.kv_get(SINCE_KEY)
    if not since and not preview:
        since = common.iso(stamp)
        registry.kv_set(SINCE_KEY, since)   # с этого момента: на старые комментарии не отвечаем
    since = max(common.parse(since), stamp - WINDOW) if since else stamp - WINDOW
    text = str(config.get('youtube_reply_text') or TEXT)
    try:
        cap = max(1, int(config.get('youtube_replies_per_run', 10)))
    except (TypeError, ValueError):
        cap = 10
    sent = 0
    broken, tried = {}, 0
    for account_id, by_video in videos(stamp).items():
        card = accounts.get(account_id) or {}
        channel = ((card.get('platforms') or {}).get('youtube') or {})
        if card.get('status') == 'paused' or not channel.get('enabled') or not channel.get('channel_id'):
            out['skipped'] += 1
            continue
        channel_id = channel['channel_id']
        tried += 1
        try:
            access, threads = _read(card, channel_id, since)
        except yt._Failure as exc:
            out['failed'] += 1
            out.setdefault('errors', {})[account_id] = _reason(exc)
            if 'Квота' in str(exc):
                if not preview:
                    _warn(account_id, f'Ответы YouTube: не прочитались комментарии канала — {_reason(exc)}')
                break
            if not preview:
                broken[account_id] = (exc, *_outage(account_id, stamp, max(STREAK_GAP, dt.timedelta(minutes=interval * 2))))
            continue
        if not preview and _fails(account_id):
            _fails(account_id, 0)
        out['channels'] += 1
        out['threads'] += len(threads)
        for thread in threads:
            top = _top(thread)
            snippet = top.get('snippet') or {}
            video = snippet.get('videoId') or (thread.get('snippet') or {}).get('videoId')
            if video not in by_video or not snippet.get('publishedAt'):
                continue
            publication, word = by_video[video]
            if common.parse(snippet['publishedAt']) < since or \
                    (snippet.get('authorChannelId') or {}).get('value') == channel_id:
                continue
            if not autoreply.matches_word(snippet.get('textOriginal') or snippet.get('textDisplay'), word):
                continue
            out['matched'] += 1
            key = 'yt:' + str(top.get('id') or thread.get('id'))
            if registry.replied(key):
                continue
            answered = any(((r.get('snippet') or {}).get('authorChannelId') or {}).get('value') == channel_id
                           for r in (thread.get('replies') or {}).get('comments') or [])
            if answered:   # канал уже ответил руками
                if not preview:
                    registry.add_reply(key, 'youtube', 'manual', publication_id=publication['id'])
                continue
            if (thread.get('snippet') or {}).get('canReply') is False:
                out['skipped'] += 1
                continue
            line = text.replace('{word}', word)
            if preview:
                out.setdefault('would', []).append({'account': account_id, 'video': video, 'word': word,
                                                    'comment': (snippet.get('textOriginal') or '')[:80], 'reply': line})
                continue
            if sent >= cap:
                out['deferred'] += 1
                continue
            try:
                _check_reserve(INSERT_COST)
            except yt._Failure as exc:
                out['deferred'] += 1
                _warn(account_id, f'Ответы YouTube приостановлены — {_reason(exc)}')
                return out
            registry.add_reply(key, 'youtube', 'sending', publication_id=publication['id'])
            try:
                reply_id = _reply(access, thread['id'], line)
            except yt._Failure as exc:
                # сбой связи мог и дойти — не повторяем (uncertain); явный отказ — failed, тоже без повтора
                registry.add_reply(key, 'youtube', 'uncertain' if exc.retryable else 'failed',
                                   publication_id=publication['id'], note=json.dumps({'error': str(exc)[:200]},
                                                                                     ensure_ascii=False))
                out['failed'] += 1
                _warn(account_id, f'Ответы YouTube: ответ под комментарием не ушёл — {_reason(exc)}')
                if 'Квота' in str(exc):
                    return out
                continue
            registry.add_reply(key, 'youtube', 'sent', publication_id=publication['id'],
                               note=json.dumps({'reply_id': reply_id, 'video': video, 'word': word}, ensure_ascii=False))
            sent += 1
            out['replied'] += 1
    if broken:
        _alarm(broken, tried, _alarm_minutes(config), stamp)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python3 -m network.yt_replies')
    parser.add_argument('--preview', action='store_true', help='читать и сопоставлять, ничего не отправлять')
    parser.add_argument('--force', action='store_true', help='игнорировать интервал 15 мин')
    args = parser.parse_args(argv)
    return common.say(run(preview=args.preview, force=args.force))


if __name__ == '__main__':
    raise SystemExit(main())
