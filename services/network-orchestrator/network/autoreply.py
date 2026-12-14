"""Deliver gift links for Instagram keyword comments, without a public webhook.

Owner 2026-10-12: official APIs only, one heroine per account, automatic gifts
and a feminine public acknowledgement. Poll published media for seven days.
Owner 2026-10-12 (second round): Facebook Login for Business for the pilot;
Messenger private replies use the linked Page ID and its Page access token.
Instagram Login remains supported, including legacy tokens without an api field.
Meta allows 750 private replies/hour/account; we reserve at most 12 POSTs in
a rolling minute, including public replies and failed attempts. Stdlib only.
"""
import argparse
import datetime as dt
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from network import accounts, common, registry

API_VERSION = 'v25.0'
POSTS_PER_MINUTE = 12
MAX_ATTEMPTS = 3
PUBLIC_TEXT = 'Отправила в директ ✨'
FIELDS = 'id,text,timestamp,from,username,user'
WINDOW = dt.timedelta(days=7)


class APIError(RuntimeError):
    """A safe error containing codes only, never API URLs or token-bearing text."""


def _request(method, path, token, *, params=None, payload=None, api='instagram', api_version=None):
    """The only HTTP boundary; tokens travel in the Authorization header."""
    if common.dry_run():
        raise APIError('HTTP отключён: dry-run')
    host = {'instagram': 'graph.instagram.com', 'facebook': 'graph.facebook.com'}.get(api)
    if not host:
        raise APIError('Неизвестный вариант API Instagram')
    version = str(api_version or common.config().get('instagram_api_version', API_VERSION))
    if not re.fullmatch(r'v\d+\.\d+', version):
        raise APIError('Некорректная версия Instagram API')
    url = f'https://{host}/{version}/{path.lstrip("/")}'
    if params:
        url += '?' + urllib.parse.urlencode(params)
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    request = urllib.request.Request(url, data=body, method=method, headers={
        'Authorization': f'Bearer {token}', 'Content-Type': 'application/json',
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        # Error messages and response URLs may contain secrets.
        raise APIError(f'Instagram HTTP {exc.code}') from None
    except (urllib.error.URLError, OSError, ValueError):
        raise APIError('Instagram: сеть или некорректный JSON') from None
    if not isinstance(result, dict):
        raise APIError('Instagram: ответ не объект')
    if result.get('error'):
        error = result['error']
        code = error.get('code') if isinstance(error, dict) else None
        raise APIError(f'Instagram API code {code if isinstance(code, int) else "unknown"}')
    return result


def _normalize(text):
    return str(text or '').casefold().replace('ё', 'е')


def _one_edit(left, right):
    """One insertion, deletion or replacement; transposition is two edits."""
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        return sum(a != b for a, b in zip(left, right)) <= 1
    short, long = sorted((left, right), key=len)
    index = 0
    while index < len(short) and short[index] == long[index]:
        index += 1
    return short[index:] == long[index + 1:]


def matches_word(text, word):
    """Match whole Unicode tokens, with one edit for keywords of 6+ letters."""
    word = _normalize(word).strip()
    if not word or not re.fullmatch(r'[^\W\d_]+', word):
        return False
    for token in re.findall(r'\w+', _normalize(text)):
        if token == word:
            return True
        if len(word) >= 6 and token.isalpha() and _one_edit(token, word):
            return True
    return False


def gift_path(release):
    """out/gift.md of the release's order; dm_rules reads it too."""
    mode, slug = release.get('order_mode'), str(release.get('order_slug') or '')
    if not slug or slug in ('.', '..') or '/' in slug or '\\' in slug:
        raise ValueError('Не задан безопасный слаг заказа')
    root = {'carousel': common.CAROUSEL_JOBS, 'own-broll': common.OBR_JOBS}.get(mode)
    if root is None:
        raise ValueError('Неизвестный режим заказа')
    path = root / slug / 'out' / 'gift.md'
    # Retained text survives media cleanup. Never follow a link outside the job.
    if not path.resolve().is_relative_to((root / slug).resolve()):
        raise ValueError('Подарок вне папки заказа')
    return path


def _gift_message(release):
    path = gift_path(release)
    try:
        gift = path.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        raise ValueError('Не удалось прочитать out/gift.md') from None
    links = []
    for match in re.finditer(r'https?://[^\s<>"«»\[\]`]+', gift):
        url = match.group().rstrip('.,;!')
        while url.endswith(')') and url.count(')') > url.count('('):
            url = url[:-1]
        parsed = urllib.parse.urlsplit(url)
        if parsed.hostname and url not in links:
            links.append(url)
    if not links:
        raise ValueError('В out/gift.md нет ссылок')
    message = 'Привет! Лови ссылки ✨\n' + '\n'.join(links)
    if len(message) > 1000 or len(message.encode('utf-8')) > 1000:
        raise ValueError('Ссылки подарка не помещаются в 1000 байт')
    return message


def _warn_once(key, publication, message, **data):
    with registry.tx() as conn:
        if registry.kv_get(key, False, conn=conn):
            return
        registry.emit('autoreply_failed', message, level='warn',
                      account=publication['account'], release_id=publication['release_id'],
                      dedup=key, conn=conn, **data)
        registry.kv_set(key, True, conn=conn)


def _reply_state(comment_id):
    """Extra registry reader: replied() also returns True for failed rows."""
    if not registry.replied(comment_id):
        return {'private': 0, 'public': 0, 'private_sent': False, 'public_sent': False}
    conn = registry.connect()
    try:
        row = conn.execute('SELECT status, note FROM replies WHERE comment_id=?', (comment_id,)).fetchone()
    finally:
        conn.close()
    try:
        state = json.loads(row['note'] or '{}')
    except ValueError:
        state = {}
    if not isinstance(state, dict):
        state = {}
    # Legacy success/unknown statuses must never cause another private reply.
    sent = row['status'] != 'failed'
    state.setdefault('private_sent', sent)
    state.setdefault('public_sent', sent)
    state.setdefault('private', 0)
    state.setdefault('public', 0)
    return state


def _save_reply(publication, comment_id, state, status):
    registry.add_reply(comment_id, 'instagram', status, publication_id=publication['id'],
                       note=json.dumps(state, ensure_ascii=False))


def _reserve(account_id, stamp, limit):
    # A slow poll must charge each POST at its actual send time.
    stamp = max(stamp, common.now())
    key = f'autoreply:rate:{account_id}'
    with registry.tx() as conn:
        times = registry.kv_get(key, [], conn=conn)
        times = [value for value in times if common.parse(value) > stamp - dt.timedelta(seconds=60)]
        if len(times) >= limit:
            return False
        times.append(common.iso(stamp))
        registry.kv_set(key, times, conn=conn)
    return True


def _own_comment(comment, card, ig, credential):
    author = comment.get('from') or {}
    user = comment.get('user')
    user_id = user.get('id') if isinstance(user, dict) else user
    ids = {str(value) for value in (ig.get('user_id'), credential.get('user_id')) if value}
    if any(str(value) in ids for value in (author.get('id'), user_id) if value):
        return True
    names = {_normalize(value).lstrip('@') for value in
             (ig.get('username'), credential.get('username'), card.get('nick')) if value}
    return any(_normalize(value).lstrip('@') in names for value in
               (author.get('username'), comment.get('username')) if value)


def _comments(publication, token, cursor, stamp, *, api='instagram', api_version=None):
    """Page backwards to the local watermark; Meta does not support 'since'."""
    # The publication receipt can lag behind its first comments.
    boundary = common.parse(cursor.get('timestamp')) or stamp - WINDOW
    known = set(cursor.get('ids') or [])
    newest, newest_ids = boundary, set(known)
    found, after, seen = {}, None, set()
    while True:
        params = {'fields': FIELDS, 'limit': 50}
        if after:
            params['after'] = after
        page = _request('GET', f'{publication["remote_id"]}/comments', token, params=params,
                        api=api, api_version=api_version)
        if not isinstance(page, dict) or 'error' in page or not isinstance(page.get('data'), list):
            raise APIError('Instagram: некорректная страница комментариев')
        older = False
        for comment in page['data']:
            if not isinstance(comment, dict) or not comment.get('id'):
                raise APIError('Instagram: комментарий без ID')
            try:
                created = common.parse(comment.get('timestamp'))
            except (TypeError, ValueError):
                raise APIError('Instagram: некорректное время комментария') from None
            if created is None:
                raise APIError('Instagram: комментарий без времени')
            if created > stamp:
                continue
            cid = str(comment['id'])
            if created < boundary:
                older = True
                continue
            if created > newest:
                newest, newest_ids = created, {cid}
            elif created == newest:
                newest_ids.add(cid)
            if created > boundary or cid not in known:
                found[cid] = {**comment, 'id': cid, 'timestamp': common.iso(created)}
        paging = page.get('paging') or {}
        if older or not paging.get('next'):
            break
        # Rebuild the trusted edge URL; never follow next with an embedded token.
        after = (paging.get('cursors') or {}).get('after')
        if not after:
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(paging['next']).query)
            after = (query.get('after') or [None])[0]
        if not isinstance(after, str) or not after or after in seen:
            raise APIError('Instagram: зацикленная или некорректная пагинация')
        seen.add(after)
    state = {**cursor, 'timestamp': common.iso(newest), 'ids': sorted(newest_ids)}
    return list(found.values()), state


def _credentials(account_id):
    # auth is supplied by its owning task, so importing this module needs no secrets.
    from network import auth
    return auth.token('instagram', account_id)


def _send(publication, comment, token, messaging_id, message, public, stamp, limit, result,
          *, private_token=None, api='instagram', api_version=None):
    cid = comment['id']
    state = _reply_state(cid)
    if state['private_sent'] and (state['public_sent'] or not public):
        return True
    for phase in ('private', 'public'):
        if phase == 'public' and (not public or not state['private_sent']):
            continue
        if state[f'{phase}_sent']:
            continue
        if state[phase] >= MAX_ATTEMPTS:
            return True
        if not _reserve(publication['account'], stamp, limit):
            result['deferred'] += 1
            return False
        state[phase] += 1
        try:
            if phase == 'private':
                response = _request('POST', f'{messaging_id}/messages', private_token or token, payload={
                    'recipient': {'comment_id': cid}, 'message': {'text': message},
                }, api=api, api_version=api_version)
                success_id = response.get('message_id')
            else:
                response = _request('POST', f'{cid}/replies', token, payload={'message': PUBLIC_TEXT},
                                    api=api, api_version=api_version)
                success_id = response.get('id')
            if response.get('error') or not success_id:
                raise APIError('Instagram: ответ без ID')
        except (APIError, OSError, ValueError, TypeError, AttributeError):
            _save_reply(publication, cid, state, 'failed')
            result['failed'] += 1
            if state[phase] >= MAX_ATTEMPTS:
                _warn_once(f'autoreply:failed:{cid}:{phase}', publication,
                           f'Автоответ: 3 неудачи ({phase}), комментарий {cid}',
                           comment_id=cid, phase=phase, attempts=state[phase])
                return True
            return False
        state[f'{phase}_sent'] = True
        state[f'{phase}_id'] = str(success_id)
        # Persist the private success before attempting the public acknowledgement.
        _save_reply(publication, cid, state, 'sent')
        result['sent' if phase == 'private' else 'public'] += 1
    return True


def _run(stamp, result):
    config = common.config()
    if config.get('autoreply_instagram', True) is False:
        # Owner 2026-10-17: the instant webhook service answers Instagram code words (network/dm_rules.py).
        result['off'] = 'Instagram: отвечает программа автодиректа (dm_rules)'
        return result
    public = bool(config.get('autoreply_public', True))
    try:
        limit = max(1, min(POSTS_PER_MINUTE, int(config.get('autoreply_per_minute', POSTS_PER_MINUTE))))
    except (TypeError, ValueError):
        limit = POSTS_PER_MINUTE
    credentials = {}
    publications = registry.publications(platform='instagram', states='published',
                                         published_since=common.iso(stamp - WINDOW))
    for publication in publications:
        published = common.parse(publication['published_at'])
        if not publication.get('word') or not publication.get('remote_id') or published > stamp:
            continue
        result['publications'] += 1
        if common.dry_run():
            registry.emit('autoreply_dry_run', 'Автоответ: dry-run, опрос пропущен',
                          account=publication['account'], release_id=publication['release_id'],
                          publication_id=publication['id'])
            result['dry_run'] += 1
            continue
        release = registry.get_release(publication['release_id'])
        try:
            message = _gift_message(release or {})
        except ValueError as exc:
            _warn_once(f'autoreply:gift:{publication["release_id"]}', publication,
                       f'Автоответ: {exc}')
            result['failed'] += 1
            continue
        card = accounts.get(publication['account']) or {}
        ig = (card.get('platforms') or {}).get('instagram') or {}
        if card.get('status') == 'paused' or not ig.get('enabled'):
            result['skipped'] += 1
            continue
        account_id = publication['account']
        try:
            if account_id not in credentials:
                credentials[account_id] = _credentials(account_id) or {}
            credential = credentials[account_id]
            api = credential.get('api', 'instagram')
            if api in ('instagram', 'instagram_login', 'instagram-login', 'graph.instagram.com'):
                api = 'instagram'
            elif api in ('facebook', 'facebook_login', 'facebook-login', 'graph.facebook.com'):
                api = 'facebook'
            else:
                raise APIError('Неизвестный вариант API Instagram')
            version = str(credential.get('api_version') or config.get('instagram_api_version', API_VERSION))
            if not re.fullmatch(r'v\d+\.\d+', version):
                raise APIError('Некорректная версия Instagram API')
            token = credential.get('access_token')
            user_id = ig.get('user_id') or credential.get('user_id')
            if not token or not user_id:
                raise APIError('Не подключён токен или user_id Instagram')
            # The Messenger endpoint addresses the linked Page, not the IG user.
            private_token = credential.get('page_access_token') if api == 'facebook' else token
            messaging_id = credential.get('page_id') if api == 'facebook' else user_id
            if not private_token or not messaging_id:
                raise APIError('Не подключены page_id или токен страницы Facebook')
        except (ImportError, APIError, OSError, ValueError):
            _warn_once(f'autoreply:access:{account_id}', publication,
                       'Автоответ: нет доступа Instagram; проверьте net auth status')
            result['failed'] += 1
            continue
        key = f'autoreply:cursor:{publication["id"]}'
        cursor = registry.kv_get(key, {}) or {}
        pending = dict(cursor.get('pending') or {})
        poll_key = f'autoreply:poll:{publication["id"]}'
        try:
            comments, cursor = _comments(publication, token, cursor, stamp, api=api, api_version=version)
        except (APIError, OSError, ValueError, TypeError):
            attempts = registry.kv_get(poll_key, 0) + 1
            registry.kv_set(poll_key, attempts)
            result['failed'] += 1
            if attempts >= MAX_ATTEMPTS:
                _warn_once(f'{poll_key}:warn', publication,
                           'Автоответ: 3 неудачи чтения комментариев',
                           publication_id=publication['id'])
        else:
            registry.kv_set(poll_key, 0)
            result['comments'] += len(comments)
            for comment in comments:
                if _own_comment(comment, card, ig, credential):
                    result['skipped'] += 1
                elif matches_word(comment.get('text'), publication['word']):
                    pending.setdefault(comment['id'], comment)
                    result['matched'] += 1
        # Commit discovered work with the watermark before any POST.
        cursor['pending'] = pending
        registry.kv_set(key, cursor)
        for cid, comment in sorted(list(pending.items()), key=lambda item: (item[1]['timestamp'], item[0])):
            created = common.parse(comment['timestamp'])
            if created < stamp - WINDOW or created > stamp:
                _warn_once(f'autoreply:expired:{cid}', publication,
                           f'Автоответ: истекло окно 7 дней, комментарий {cid}', comment_id=cid)
                del pending[cid]
                result['skipped'] += 1
            elif _send(publication, comment, token, str(messaging_id), message, public, stamp, limit, result,
                       private_token=private_token, api=api, api_version=version):
                del pending[cid]
            cursor['pending'] = pending
            registry.kv_set(key, cursor)
    return result


def run_once(now=None):
    """Poll recent Instagram publications and drain durable per-publication queues."""
    stamp = common.parse(now) if now is not None else common.now()
    result = {'at': common.iso(stamp), 'publications': 0, 'comments': 0, 'matched': 0,
              'sent': 0, 'public': 0, 'failed': 0, 'deferred': 0, 'skipped': 0, 'dry_run': 0}
    with common.lock('autoreply') as locked:
        if not locked:
            return {**result, 'locked': True}
        result = _run(stamp, result)
        # 2026-11-11 (владелец: «сделай и у нас и у Сергея»): слово в комментариях YouTube — ответ под комментарием
        # «Напиши «слово» закреплённому боту в Телеграме» (network/yt_replies.py; config.json → youtube_replies)
        try:
            from network import yt_replies
            result['youtube'] = yt_replies.run(stamp)
        except Exception as exc:  # noqa: BLE001 — YouTube никогда не ломает Instagram
            result['youtube'] = {'error': type(exc).__name__}
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog='net autoreply')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    previous = os.environ.get('NET_DRY_RUN')
    try:
        if args.dry_run:
            os.environ['NET_DRY_RUN'] = '1'
        return common.say(run_once())
    finally:
        if previous is None:
            os.environ.pop('NET_DRY_RUN', None)
        else:
            os.environ['NET_DRY_RUN'] = previous


if __name__ == '__main__':
    raise SystemExit(main())
