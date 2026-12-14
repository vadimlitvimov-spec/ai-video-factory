"""Prepare and publish network releases through the official platform adapters.

Owner 2026-10-11/12: a carousel at 12:00 and a video at 18:00 Moscow time, automatically, only after the mode's
checks pass. Unconnected accounts keep their prepared releases; the first publication may be at most 6 hours late.
Owner 2026-10-26: with config require_approval a ready release waits for «Одобрить» in the content plan
(content_plan.approved_at); approved after its slot it goes out at once, the 6 hours counting from the approval.
Owner 2026-11-19 «отложенная публикация нужна… чтобы ролики выходили в срок а не как попало… и для ютуба и для
инстаграмма»: an approved video is uploaded ahead (_stage); at the slot only the short is opened and the reel published.
The caller holds common.lock('tick'). Paths and clocks come from common; no network access in dry-run mode.
"""
import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from network import accounts, common, content_plan, platforms, registry

BACKOFF_MINUTES = (10, 30, 60)
ACTIVE_STATES = ('produced', 'preparing', 'ready', 'publishing')
PLATFORM_NAMES = {'instagram': 'Instagram', 'youtube': 'YouTube'}
STAGE_KEY = 'publisher:staged:'
# config.json stage_ahead: false (or {"enabled": false}) returns the old upload at the slot.
STAGE_DEFAULTS = {'enabled': True, 'minutes': 180, 'gap_minutes': 20, 'retry_minutes': 5, 'stop_minutes': 5,
                  'schedule': True}   # owner 20.11: the YouTube short goes up scheduled for its slot
PRINT_CHUNK = 1 << 20   # _file_print reads the first, middle and last MiB of a file


def _label(release, lower=False, genitive=False):
    name = 'Карусель' if release['kind'] == 'carousel' else 'Ролик'
    if genitive:
        name = 'карусели' if release['kind'] == 'carousel' else 'ролика'
    elif lower:
        name = name.lower()
    return f"{name} {common.msk(release['slot_at']).split()[0]}"


def _prepare(release, account):
    registry.set_release(release['id'], state='preparing', error=None)
    release = registry.get_release(release['id'])
    # Other tasks own these modules; importing publisher must work before they are installed.
    from network import captions, media_prep
    media = media_prep.prepare(release, account)
    text = captions.build(release, account)
    prepared = {}
    for key in media.keys() | text.keys():
        prepared[key] = {**media[key], **text[key]}
    try:  # owner 2026-11-19: the niche's key words hidden in the reel; never stops the release
        from network import hidden_words
        prepared = hidden_words.apply(release, prepared)
    except Exception:
        pass
    pairs = accounts.formats(account, release['kind'])
    for platform, fmt in pairs:
        if f'{platform}:{fmt}' not in prepared:
            raise ValueError(f'Нет подготовленных файлов и текста для {platform}:{fmt}')
    common.write_json(common.RELEASES / release['id'] / 'prepared.json', prepared)
    with registry.tx() as conn:
        for platform, fmt in pairs:
            row = registry.add_publication(release['id'], release['account'], platform, fmt, conn=conn,
                                           word=prepared[f'{platform}:{fmt}'].get('word'))
            _sync_word(registry.get_publication(row, conn=conn), prepared, conn)
        registry.set_release(release['id'], prepared=prepared, state='ready' if pairs else 'held', error=None,
                             conn=conn)
        if not pairs:
            missing = 'Instagram' if release['kind'] == 'carousel' else 'Instagram и YouTube'
            verb = 'не подключён' if release['kind'] == 'carousel' else 'не подключены'
            registry.emit('held_no_access', f'{_label(release)} готова, но {missing} {verb} — не выложена'
                          if release['kind'] == 'carousel' else
                          f'{_label(release)} готов, но {missing} {verb} — не выложен',
                          account=release['account'], release_id=release['id'], level='info',
                          dedup=f"held_no_access:{release['id']}", conn=conn)
    return registry.get_release(release['id'])


def _sync_word(publication, prepared, conn=None):
    """Owner 2026-10-28 (the 28.10 post asked «код», its autodirect waited for «контекст» of the post's first order):
    a publication not out yet carries the word of the caption that goes out — a re-made post may keep its rows."""
    key = f"{publication['platform']}:{publication['format']}"
    if key not in (prepared or {}) or publication['state'] not in ('pending', 'failed') or publication.get('remote_id'):
        return publication
    word = prepared[key].get('word')
    if publication.get('word') == word:
        return publication
    registry.set_publication(publication['id'], conn=conn, word=word)
    return registry.get_publication(publication['id'], conn=conn)


def _preparation_failed(release, error):
    with registry.tx() as conn:
        registry.set_release(release['id'], state='failed', error=error, conn=conn)
        registry.emit('order_failed', f"Не удалось подготовить {_label(release, lower=True)}: {error}",
                      level='error', account=release['account'], release_id=release['id'],
                      dedup=f"order_failed:prepare:{release['id']}", conn=conn)


def _access(adapter, platform, account, now):
    # check_access has no dry_run argument and may make a real request.
    if common.dry_run():
        return {'ok': True}
    key = f"publisher:access:{account['id']}:{platform}"
    cached = registry.kv_get(key)
    if isinstance(cached, dict):
        try:
            age = now - common.parse(cached['at'])
            cached_result = cached['result']
            if (dt.timedelta(0) <= age < dt.timedelta(hours=1) and isinstance(cached_result, dict)
                    and (cached_result.get('ok') or not cached_result.get('retryable'))):
                return cached_result
        except (KeyError, TypeError, ValueError):
            pass
    try:
        result = adapter.check_access(account)
        if not isinstance(result, dict) or 'ok' not in result:
            raise ValueError('Площадка вернула неверный ответ проверки доступа')
    except Exception as exc:
        result = {'ok': False, 'error': f'Ошибка проверки доступа: {exc}', 'retryable': True}
    is_yt_quota = (platform == 'youtube' and not result.get('ok')
                   and 'Квота YouTube исчерпана' in str(result.get('error') or ''))
    if (result.get('ok') or not result.get('retryable')) and not is_yt_quota:
        registry.kv_set(key, {'at': common.iso(now), 'result': result})
    return result


def _synthetic_media(release):
    """Owner 2026-11-18: YouTube's AI label only for a realistic presenter (HeyGen); an order of the studio's
    drawn graphics (job.json studio_graphics) goes without it. Unknown job -> the label stays."""
    try:
        job = (release.get('out') or {}).get('job')
        card = common.read_json(Path(job) / 'job.json', {}) if job else {}
        return not (isinstance(card, dict) and (card.get('studio_graphics') is True or card.get('kinetic_graphics') is True))
    except Exception:
        return True


def _item(publication, release):
    """The prepared item of a publication (None when missing); YouTube gets its AI label decision."""
    try:
        item = release['prepared'][f"{publication['platform']}:{publication['format']}"]
    except (KeyError, TypeError):
        return None
    if publication['platform'] == 'youtube' and isinstance(item, dict) and 'contains_synthetic_media' not in item:
        item = dict(item, contains_synthetic_media=_synthetic_media(release))
    if publication['platform'] == 'instagram' and isinstance(item, dict):
        try:  # hidden words switched off: the reel goes out from the clean file
            from network import hidden_words
            item = hidden_words.current(item)
        except Exception:
            pass
    return item


def _fingerprint(item):
    """What went up ahead: the item and its files' size and time — a re-made post never reuses an old upload."""
    files = []
    for key in ('video', 'cover'):
        value = item.get(key) if isinstance(item, dict) else None
        if value:
            try:
                stat = Path(value).stat()
                files.append([key, str(value), stat.st_size, stat.st_mtime_ns])
            except (OSError, TypeError, ValueError):
                files.append([key, str(value), None, None])
    raw = json.dumps([item, files], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _file_print(path):
    """A file by what is in it, not where it lies: its size and its first, middle and last MiB (a re-render differs
    all through; the whole video need not be read every tick). None when it cannot be read."""
    try:
        path = Path(path)
        size = path.stat().st_size
        digest = hashlib.sha256(str(size).encode('ascii'))
        with path.open('rb') as handle:
            for offset in sorted({0, max(0, size // 2 - PRINT_CHUNK // 2), max(0, size - PRINT_CHUNK)}):
                handle.seek(offset)
                digest.update(handle.read(PRINT_CHUNK))
        return digest.hexdigest()
    except (OSError, TypeError, ValueError):
        return None


def _content_print(item):
    """Owner 2026-11-27 (Off Grid went up on YouTube three times after two swaps in the plan): what an upload ahead
    carries, wherever its files lie. The swap (content_plan._carry) moves releases/<id> and rewrites the paths, the
    video stays the same — it keeps its upload and only the schedule moves."""
    def plain(value):
        if isinstance(value, dict):
            return {key: plain(inner) for key, inner in value.items()}
        if isinstance(value, list):
            return [plain(inner) for inner in value]
        if isinstance(value, str) and value.startswith('/'):
            digest = _file_print(value)
            if digest:
                return {'file': digest}
        return value
    raw = json.dumps(plain(item), sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _same(mark, publication, item):
    """The upload ahead in `mark` is of this content: YouTube also by what is in the files (a post moved in the plan
    keeps its upload); Instagram — and marks from before 27.11 — by the old fingerprint (the reel's container receipt
    is keyed by the file's place, a moved reel gets a new container, which nobody sees)."""
    if not isinstance(mark, dict) or not isinstance(item, dict):
        return False
    if mark.get('fingerprint') == _fingerprint(item):
        return True
    return bool(publication['platform'] == 'youtube' and mark.get('content')
                and mark['content'] == _content_print(item))


def _stage_settings(config):
    settings = dict(STAGE_DEFAULTS)
    value = config.get('stage_ahead', True)
    if isinstance(value, dict):
        settings.update(value)
    elif value is False:
        settings['enabled'] = False
    return settings


def _staged(publication, item):
    """The saved upload ahead of this publication, only while it matches what goes out now."""
    mark = registry.kv_get(STAGE_KEY + str(publication['id']))
    if not isinstance(mark, dict) or not mark.get('ready') or not _same(mark, publication, item):
        return None
    return mark


def _stage(release, account, now, config, started):
    """Upload an approved video ahead: from settings minutes before its slot until gap_minutes before it.

    YouTube gets a private video without a schedule (nothing goes out by itself; a removed or re-made release leaves a
    private copy), Instagram a processed container in the checkpoint publish() reads (it expires unpublished).
    Each publication is staged once per content; a failure is retried every retry_minutes and otherwise leaves the
    old upload at the slot. Stops stop_minutes before the slot so the slot's tick is never held up. Never raises."""
    try:
        settings = _stage_settings(config)
        if (not settings['enabled'] or release['kind'] != 'video' or release['state'] != 'ready' or not account
                or common.dry_run()):
            return 0
        slot = common.parse(release['slot_at'])
        if not slot - dt.timedelta(minutes=settings['minutes']) <= now <= slot - dt.timedelta(
                minutes=settings['gap_minutes']):
            return 0
        budget = started + (slot - now).total_seconds() - 60 * settings['stop_minutes']
        staged = 0
        for publication in registry.publications(release_id=release['id']):
            if time.monotonic() > budget:
                break
            if (publication['state'] != 'pending' or publication['attempts'] or publication.get('remote_id')
                    or (publication['platform'], publication['format']) not in (('youtube', 'shorts'),
                                                                                ('instagram', 'reels'))):
                continue
            item = _item(publication, release)
            if not isinstance(item, dict):
                continue
            key = STAGE_KEY + str(publication['id'])
            mark = registry.kv_get(key)
            mark = mark if isinstance(mark, dict) else {}
            stamp = _fingerprint(item)
            if not _same(mark, publication, item):
                # owner 20.11: a scheduled copy of the old post must not go out by itself — _reconcile takes it off
                orphans = list(mark.get('orphans') or []) + ([mark['video_id']] if mark.get('scheduled') else [])
                mark = {'replaced': mark.get('video_id')} if mark.get('video_id') else {}
                if orphans:
                    mark['orphans'] = orphans
            elif mark.get('ready') or (mark.get('next_at') and common.parse(mark['next_at']) > now):
                continue
            # owner 2026-11-20 «через запланированную публикацию чтобы ролик там на самом ютуб обработался»: the short
            # goes up scheduled for its slot (config stage_ahead {"schedule": false} — private without a schedule)
            upload = (dict(item, publish_at=release['slot_at'])
                      if publication['platform'] == 'youtube' and settings.get('schedule', True) else item)
            try:
                adapter = platforms.get(publication['platform'])
                if not callable(getattr(adapter, 'stage', None)) or (
                        publication['platform'] == 'youtube' and not callable(getattr(adapter, 'go_public', None))):
                    continue
                access = _access(adapter, publication['platform'], account, now)
                if not access.get('ok'):
                    result = {'ok': False, 'error': access.get('error') or 'Нет доступа к площадке',
                              'retryable': bool(access.get('retryable'))}
                else:
                    result = adapter.stage(publication['format'], upload, account)
                    if not isinstance(result, dict) or 'ok' not in result:
                        raise ValueError('Площадка вернула неверный ответ загрузки')
            except Exception as exc:
                result = {'ok': False, 'error': f'Ошибка площадки: {exc}', 'retryable': True}
            receipt = result.get('receipt') if isinstance(result.get('receipt'), dict) else {}
            ready = bool(result.get('ok') and receipt.get('ready'))
            if publication['platform'] == 'youtube':
                ready = ready and bool(result.get('remote_id'))
            mark.update(fingerprint=stamp, platform=publication['platform'], format=publication['format'],
                        at=common.iso(now), tries=int(mark.get('tries', 0)) + 1, ready=ready,
                        error=None if result.get('ok') else result.get('error'), next_at=None)
            if publication['platform'] == 'youtube':
                mark.update(account=account['id'], release=release['id'],
                            synthetic=item.get('contains_synthetic_media', True), content=_content_print(item))
                if ready:
                    mark.update(video_id=result['remote_id'], scheduled=bool(receipt.get('scheduled')),
                                publish_at=receipt.get('publish_at') if receipt.get('scheduled') else None)
                elif result.get('remote_id') and result['remote_id'] not in (mark.get('orphans') or []):
                    # uploaded but not taken as ready: it may still carry the schedule — _reconcile takes it off
                    mark['orphans'] = list(mark.get('orphans') or []) + [result['remote_id']]
            if publication['platform'] == 'instagram' and receipt.get('container_id'):
                mark['container_id'] = receipt['container_id']
            if not ready:
                retry = result.get('ok') or result.get('retryable')
                mark['next_at'] = common.iso(now + dt.timedelta(minutes=settings['retry_minutes']) if retry else slot)
            registry.kv_set(key, mark)
            staged += int(ready)
        return staged
    except Exception:
        return 0  # an upload ahead must never stop the release; the slot uploads the old way


def _wanted(key, mark, now, config):
    """(the schedule a short uploaded ahead should have now, whether it may want one again later): its slot while its
    post is approved, ready, unchanged and still this publication; None otherwise — and for good once the publication
    is gone, out or re-made."""
    try:
        publication = registry.get_publication(int(key[len(STAGE_KEY):]))
    except (TypeError, ValueError):
        return None, False
    if (not publication or publication['platform'] != 'youtube' or publication['state'] != 'pending'
            or publication.get('remote_id')):
        return None, False
    release = registry.get_release(publication['release_id'])
    item = _item(publication, release) if release else None
    if not isinstance(item, dict) or not _same(mark, publication, item):
        return None, False
    if release['id'] != mark.get('release'):
        # owner 2026-11-27: a swap in the plan (content_plan._carry) moved the made post with its publication rows —
        # its upload ahead goes along: the schedule follows the new slot, nothing goes up again
        mark['release'] = release['id']
    if (release['state'] not in ('ready', 'publishing') or not _stage_settings(config).get('schedule', True)
            or (config.get('require_approval') and content_plan.approved_at(release) is None)):
        return None, True
    return common.iso(common.parse(release['slot_at'])), True


def _reconcile(now, config, started, limit=20):
    """Owner 2026-11-20: a short uploaded ahead with a schedule goes out by itself — with the network stopped too. Every
    tick, whatever the switch, keeps each such schedule in line with its post: an approved ready post keeps its slot (a
    moved slot moves it), a removed, re-made, withdrawn or failed post — and every older copy — loses it (stays private).
    A schedule whose time has come is never touched (the video is out or going out). At most `limit` calls a tick;
    a failure is retried in 5 minutes and reported once. Never raises."""
    try:
        adapter = platforms.get('youtube')
        if not callable(getattr(adapter, 'schedule', None)):
            return 0
        with registry.tx() as conn:
            keys = [row['key'] for row in conn.execute('SELECT key FROM kv WHERE key LIKE ?', (STAGE_KEY + '%',))]
        calls = 0
        for key in keys:
            if calls >= limit or time.monotonic() - started > 120:
                break
            mark = registry.kv_get(key)
            if not isinstance(mark, dict) or mark.get('platform') != 'youtube':
                continue
            orphans = [v for v in mark.get('orphans') or [] if isinstance(v, str)]
            scheduled = bool(mark.get('scheduled') and mark.get('video_id') and mark.get('publish_at'))
            if not orphans and not scheduled and not (mark.get('off') and mark.get('video_id')):
                continue
            if mark.get('next_sched_at') and common.parse(mark['next_sched_at']) > now:
                continue
            account = accounts.get(mark.get('account') or '')
            if not account:
                continue
            before = json.dumps(mark, sort_keys=True, default=str)
            base = {'contains_synthetic_media': mark.get('synthetic', True)}
            errors, left = [], []
            for video in orphans:
                result = adapter.schedule(base, account, video, None)
                calls += 1
                receipt = result.get('receipt') or {}
                if result.get('ok') or receipt.get('public') or not result.get('retryable'):
                    if not result.get('ok') and not receipt.get('public'):
                        errors.append(f"{video}: {result.get('error')}")
                else:
                    left.append(video)
                    errors.append(f"{video}: {result.get('error')}")
            if orphans or 'orphans' in mark:
                mark['orphans'] = left
            current = mark['publish_at'] if scheduled else None
            if mark.get('video_id') and (scheduled or mark.get('off')) and not (
                    current and common.parse(current) <= now + dt.timedelta(minutes=1)):   # its time came: out
                wanted, alive = _wanted(key, mark, now, config)
                if wanted and common.parse(wanted) <= now + dt.timedelta(minutes=2):
                    wanted = current   # too close to the slot to move or set: the slot goes on as it is
                if (common.parse(wanted) if wanted else None) != (common.parse(current) if current else None):
                    result = adapter.schedule(base, account, mark['video_id'], wanted)
                    calls += 1
                    receipt = result.get('receipt') or {}
                    if result.get('ok') and not receipt.get('gone'):
                        mark.update(scheduled=bool(wanted), publish_at=wanted, off=None if wanted else alive or None)
                    elif result.get('ok') or receipt.get('public'):   # deleted in Studio / already out
                        mark.update(scheduled=False, publish_at=None, off=None, gone=bool(receipt.get('gone')) or None)
                    else:
                        errors.append(f"{mark['video_id']}: {result.get('error')}")
                elif not wanted and not alive and mark.get('off'):
                    mark['off'] = None   # the publication is gone or re-made: nothing to watch any more
            if errors:
                mark.update(sched_error='; '.join(errors)[:500],
                            next_sched_at=common.iso(now + dt.timedelta(minutes=5)))
                registry.emit('publish_failed', 'YouTube: не удалось поправить расписание заранее загруженного ролика '
                              f"(аккаунт {mark.get('account')}): {mark['sched_error']}. Проверьте YouTube Studio.",
                              level='warn', account=mark.get('account'), release_id=mark.get('release'),
                              dedup=f'youtube_schedule:{key}')
            elif mark.get('sched_error') or mark.get('next_sched_at'):
                mark.update(sched_error=None, next_sched_at=None)
            if json.dumps(mark, sort_keys=True, default=str) != before:
                registry.kv_set(key, mark)
        return calls
    except Exception:
        return 0


def _request(publication, release, account, now):
    if not account:
        return {'ok': False, 'error': f"Нет карточки аккаунта {release['account']}",
                'retryable': False, 'receipt': {}}
    item = _item(publication, release)
    if item is None:
        return {'ok': False, 'error': 'Не хватает подготовленных данных публикации',
                'retryable': False, 'receipt': {}}
    try:
        adapter = platforms.get(publication['platform'])
        access = _access(adapter, publication['platform'], account, now)
        if not access.get('ok'):
            return {'ok': False, 'error': access.get('error') or 'Нет доступа к площадке',
                    'retryable': bool(access.get('retryable')), 'receipt': {}}
        staged = _staged(publication, item) if publication['platform'] == 'youtube' else None
        if staged and staged.get('video_id') and callable(getattr(adapter, 'go_public', None)):
            result = adapter.go_public(item, account, staged['video_id'], dry_run=common.dry_run(), scheduled=bool(staged.get('scheduled')))
            stale = staged.get('replaced')
            if isinstance(result, dict) and not result.get('ok') and not result.get('retryable'):
                # YouTube refused to open the private copy (it stays private): the short goes out the old way.
                refused = result.get('error')
                result = adapter.publish(publication['format'], item, account, dry_run=common.dry_run())
                if isinstance(result, dict):
                    result = dict(result, receipt=dict(result.get('receipt') or {}, go_public_error=refused))
                stale = staged['video_id']
        else:
            result = adapter.publish(publication['format'], item, account, dry_run=common.dry_run())
            mark = registry.kv_get(STAGE_KEY + str(publication['id']))
            stale = (mark.get('video_id') or mark.get('replaced')) if isinstance(mark, dict) else None
        if stale and isinstance(result, dict):
            # The release changed after its upload ahead: that copy stays private on the channel.
            result = dict(result, receipt=dict(result.get('receipt') or {}, private_copy=stale))
        if not isinstance(result, dict) or 'ok' not in result:
            raise ValueError('Площадка вернула неверный ответ публикации')
        return result
    except Exception as exc:
        return {'ok': False, 'error': f'Ошибка площадки: {exc}', 'retryable': True, 'receipt': {}}


def _dm_rule(publication, release, account):
    """Owner 17.10: the instant DM service answers the code word; a failure here never blocks publishing."""
    try:
        from network import dm_rules
        outcome = dm_rules.register(publication, release, account)
    except Exception as exc:
        outcome = {'ok': False, 'reason': f'ошибка: {exc}'}
    if not outcome.get('ok'):
        registry.emit('autoreply_failed', f'Автодирект на «{publication["word"]}» не включён для '
                      f'{_label(release, genitive=True)}: {outcome.get("reason")}', level='warn',
                      account=release['account'], release_id=release['id'],
                      dedup=f"dm_rule:{publication['id']}", platform='instagram')
    return outcome


def _failed(publication, release, error, *, attempts, next_try_at=None, receipt=None):
    with registry.tx() as conn:
        registry.set_publication(publication['id'], state='failed', attempts=attempts, next_try_at=next_try_at,
                                 error=error, receipt=receipt, conn=conn)
        if next_try_at is None:
            name = PLATFORM_NAMES.get(publication['platform'], publication['platform'])
            registry.emit('publish_failed', f'{name} отказал в публикации {_label(release, genitive=True)}: {error}',
                          level='error', account=release['account'], release_id=release['id'],
                          dedup=f"publish_failed:{publication['id']}", platform=publication['platform'],
                          format=publication['format'], conn=conn)


def _receipt(release, publication):
    if publication['receipt'] is not None:
        path = common.RELEASES / release['id'] / 'receipts'
        common.write_json(path / f"{publication['platform']}-{publication['format']}.json", publication['receipt'])


def _finish(release, limit):
    publications = registry.publications(release_id=release['id'])
    for publication in publications:
        if publication['state'] in ('pending', 'publishing'):
            return registry.get_release(release['id'])
        if (publication['state'] == 'failed' and publication['next_try_at'] is not None
                and publication['attempts'] < limit):
            return registry.get_release(release['id'])
    ok = any(p['state'] == 'published' for p in publications)
    errors = [p['error'] for p in publications if p['state'] != 'published' and p['error']]
    registry.set_release(release['id'], state='published' if ok else 'publish_failed',
                         error=None if ok else '; '.join(errors) or 'Ни одна публикация не вышла')
    return registry.get_release(release['id'])


def _awaiting(release, now):
    """Its slot has come and the owner has not approved it: one warning (it reaches the owner's Telegram)."""
    key = f"awaiting_approval:{release['id']}:{release.get('donor_id')}"
    if now < common.parse(release['slot_at']) or registry.kv_get(key, False):
        return
    with registry.tx() as conn:
        registry.kv_set(key, True, conn)
        registry.emit('awaiting_approval', f'{_label(release)} (@{release["account"]}) готов, время выхода наступило, '
                      'но пост не одобрен — открой «Контент-план» и нажми «Одобрить» (выйдет сразу)', level='warn',
                      account=release['account'], release_id=release['id'], dedup=key, conn=conn)



def _quota_retry_at(publication, result, now):
    """07.12: if YouTube daily quota ran out before 00:00 PT, schedule an automatic retry at 00:02 PT
    instead of leaving the Shorts permanently failed."""
    if publication.get('platform') != 'youtube':
        return None
    receipt = result.get('receipt') or {}
    reasons = set(receipt.get('reasons') or ())
    err = str(result.get('error') or '')
    if (receipt.get('reason') == 'quotaExceeded'
            or reasons & {'quotaExceeded', 'dailyLimitExceeded'}
            or 'Квота YouTube исчерпана' in err):
        pt = ZoneInfo('America/Los_Angeles')
        local = now.astimezone(pt)
        reset = dt.datetime.combine(local.date() + dt.timedelta(days=1), dt.time(0, 2), tzinfo=pt)
        reset_utc = reset.astimezone(dt.timezone.utc)
        if dt.timedelta(0) < reset_utc - now <= dt.timedelta(hours=12):
            return common.iso(reset_utc)
    return None


def _publish(release, account, now, config, approved=None):
    slot = common.parse(release['slot_at'])
    if now < slot:
        return release
    limit = max(0, int(config['retries']['publish']))
    publications = registry.publications(release_id=release['id'])
    # The lateness window limits the first attempt, not retries of a release already being published; a post
    # approved after its slot counts from the approval.
    start = max(slot, approved) if approved else slot
    if (not any(p['attempts'] or p['state'] == 'published' for p in publications)
            and now - start > dt.timedelta(hours=float(config['late_publish_hours']))):
        error = f"Опоздание больше {config['late_publish_hours']} ч — выпуск не выложен"
        with registry.tx() as conn:
            for publication in publications:
                if publication['state'] in ('pending', 'failed'):
                    registry.set_publication(publication['id'], state='skipped', next_try_at=None, error=error,
                                             conn=conn)
            registry.set_release(release['id'], state='publish_failed', error=error, conn=conn)
            registry.emit('publish_failed', f'{_label(release)}: {error}', level='error',
                          account=release['account'], release_id=release['id'],
                          dedup=f"publish_failed:late:{release['id']}", conn=conn)
        return registry.get_release(release['id'])
    if release['state'] == 'ready':
        registry.set_release(release['id'], state='publishing', error=None)
    for publication in publications:
        # Recreate a receipt after a disk error without making another publication.
        _receipt(release, publication)
        if publication['state'] == 'publishing':
            # A process died with an unknown remote result; blindly retrying could publish twice.
            _failed(publication, release, 'Результат предыдущей попытки неизвестен — проверьте площадку',
                    attempts=publication['attempts'], receipt=publication['receipt'])
            continue
        if publication['state'] not in ('pending', 'failed'):
            continue
        if publication['state'] == 'failed' and publication['next_try_at'] is None:
            continue
        if publication['attempts'] >= limit:
            _failed(publication, release, publication['error'] or 'Попытки публикации закончились',
                    attempts=publication['attempts'], receipt=publication['receipt'])
            continue
        if publication['next_try_at'] and common.parse(publication['next_try_at']) > now:
            continue
        publication = _sync_word(publication, release.get('prepared'))
        attempts = publication['attempts'] + 1
        registry.set_publication(publication['id'], state='publishing', attempts=attempts, next_try_at=None)
        result = _request(publication, release, account, now)
        receipt = result.get('receipt') or {}
        if result.get('ok'):
            with registry.tx() as conn:
                registry.set_publication(publication['id'], state='published', attempts=attempts,
                                         remote_id=result.get('remote_id'), permalink=result.get('permalink'),
                                         published_at=common.iso(now), receipt=receipt, next_try_at=None,
                                         error=None, conn=conn)
                name = PLATFORM_NAMES.get(publication['platform'], publication['platform'])
                link = result.get('permalink') or 'ссылка не получена'
                registry.emit('published', f'{_label(release)} вышла в {name}: {link}'
                              if release['kind'] == 'carousel' else
                              f'{_label(release)} вышел в {name}: {link}',
                              account=release['account'], release_id=release['id'], level='info',
                              dedup=f"published:{publication['id']}", permalink=result.get('permalink'),
                              platform=publication['platform'], format=publication['format'], conn=conn)
            if publication['platform'] == 'instagram' and publication.get('word') and result.get('remote_id'):
                _dm_rule(registry.get_publication(publication['id']), release, account)
        else:
            quota_at = _quota_retry_at(publication, result, now) if attempts < limit else None
            if quota_at:
                next_try_at = quota_at
            else:
                retry = bool(result.get('retryable')) and attempts < limit
                delay = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
                next_try_at = common.iso(now + dt.timedelta(minutes=delay)) if retry else None
            _failed(publication, release, result.get('error') or 'Площадка не опубликовала выпуск',
                    attempts=attempts, next_try_at=next_try_at, receipt=receipt)
        # Persist the remote outcome first: a failed file write must never cause a duplicate publication.
        _receipt(release, registry.get_publication(publication['id']))
    return _finish(release, limit)


def tick(now=None):
    """Advance each release independently; counters count releases handled in this tick."""
    now = common.parse(now) if now is not None else common.now()
    started = time.monotonic()
    config = common.config()
    summary = {'prepared': 0, 'published': 0, 'failed': 0, 'held': 0}
    active = common.running()  # owner 14.10: stopped — finished orders are still prepared, nothing goes out
    if not active:
        summary['stopped'] = True
    # owner 20.11: YouTube schedules of shorts uploaded ahead follow their posts — with the network stopped too
    fixed = _reconcile(now, config, started)
    if fixed:
        summary['schedules'] = fixed
    for release in registry.releases(states=ACTIVE_STATES):
        preparing = release['state'] in ('produced', 'preparing')
        try:
            account = accounts.get(release['account'])
            if preparing:
                if not account:
                    raise ValueError(f"Нет карточки аккаунта {release['account']}")
                release = _prepare(release, account)
                summary['prepared'] += 1
                if release['state'] == 'held':
                    summary['held'] += 1
                    continue
            if not active:
                continue
            approved = content_plan.approved_at(release) if config.get('require_approval') else None
            if config.get('require_approval') and release['state'] == 'ready' and approved is None:
                _awaiting(release, now)
                summary['waiting'] = summary.get('waiting', 0) + 1
                continue
            staged = _stage(release, account, now, config, started)
            if staged:
                summary['staged'] = summary.get('staged', 0) + staged
            release = _publish(release, account, now, config, approved)
            if release['state'] == 'published':
                summary['published'] += 1
            elif release['state'] == 'publish_failed':
                summary['failed'] += 1
        except Exception as exc:
            summary['failed'] += 1
            error = str(exc)
            try:
                if preparing and registry.get_release(release['id'])['state'] in ('produced', 'preparing'):
                    _preparation_failed(release, error)
                else:
                    current = registry.get_release(release['id'])
                    with registry.tx() as conn:
                        registry.set_release(release['id'], error=error, conn=conn)
                        if current['error'] != error:
                            registry.emit('publish_failed', f'Не удалось завершить выкладку '
                                          f'{_label(release, genitive=True)}: {error}', level='error',
                                          account=release['account'], release_id=release['id'],
                                          dedup=f"publish_failed:processing:{release['id']}", conn=conn)
            except Exception:
                # A broken row or unavailable registry must not prevent the next release from running.
                pass
    return summary
