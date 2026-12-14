"""Drive network releases through the existing carousel and own-B-roll launchers.

Owner 2026-10-11/12: make each account's daily carousel and video without approval, use a donor only once, publish
only the modes' checked delivery. Keep their pipelines intact; resume once per donor, then take dated reserves.
The caller holds common.lock('tick'). Retry bookkeeping lives in registry.kv, without changing the shared schema.
"""
import datetime as dt
import json
import re
import subprocess

from network import accounts, common, registry

SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
RESUME_MESSAGE = 'Продолжи с сохранённого состояния до проверенной выдачи. Исправь причину сбоя; новый голос не заказывай.'


def _unit_active(mode, slug):
    """One replaceable systemd probe; own-B-roll normalizes its unit name like launcher.unit."""
    name = f'carousel-{slug}' if mode == 'carousel' else 'own-broll-' + re.sub(r'[^a-z0-9-]', '-', slug.lower())[:80]
    try:
        result = subprocess.run(['systemctl', 'is-active', name], capture_output=True, text=True, timeout=3)
        return result.stdout.strip() in ('active', 'activating', 'reloading')
    except (OSError, subprocess.TimeoutExpired):
        return False


def _command(args, stdin=None):
    result = subprocess.run([str(a) for a in args], input=stdin or '', capture_output=True, text=True,
                            encoding='utf-8', timeout=180)
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        raise RuntimeError('режим вернул некорректный JSON') from None
    if not isinstance(answer, dict):
        raise RuntimeError('ответ режима — не объект')
    if result.returncode or answer.get('ok') is not True:
        raise RuntimeError(str(answer.get('error') or f'режим завершился с кодом {result.returncode}')[:500])
    return answer


def _slug(release):
    slug = release.get('order_slug') or f'net-{release["id"]}'
    if not release.get('order_slug') and release.get('fallbacks'):
        slug += f'-f{release["fallbacks"]}'
    if not SLUG.fullmatch(slug):
        raise ValueError('некорректный slug выпуска')
    return slug


def _job(release):
    root = common.CAROUSEL_JOBS if release['kind'] == 'carousel' else common.OBR_JOBS
    return root / _slug(release)


def _meta(release, now):
    slug = _slug(release)
    value = registry.kv_get(f'producer:{release["id"]}', {}) or {}
    if value.get('slug') != slug:
        value = {'slug': slug, 'start_failures': 0, 'resumes': 0,
                 'requested_at': release.get('updated_at') or common.iso(now)}
        _save_meta(release, value)
    return value


def _save_meta(release, value, conn=None):
    registry.kv_set(f'producer:{release["id"]}', value, conn=conn)


def _label(release):
    card = accounts.get(release['account']) or {}
    title = 'Карусель' if release['kind'] == 'carousel' else 'Ролик'
    return f'{title} {dt.date.fromisoformat(release["date"]):%d.%m} для @{card.get("nick") or release["account"]}'


def _signature(*paths):
    result = []
    for path in paths:
        try:
            stat = path.stat()
            result.append([path.name, stat.st_mtime_ns, stat.st_size])
        except FileNotFoundError:
            result.append([path.name, None, None])
    return result


def _idle(job, release, meta, now):
    # The request clock protects a resumed order while its old files are still visible.
    stamps = [common.parse(meta['requested_at'])]
    for key in ('updated_at', 'updated', 'started', 'created_at', 'created'):
        try:
            value = common.parse(release.get(key))
            if value:
                stamps.append(value)
        except (TypeError, ValueError):
            pass
    try:
        stamps.append(dt.datetime.fromtimestamp((job / 'job.json').stat().st_mtime, dt.timezone.utc))
    except FileNotFoundError:
        pass
    return (now - max(stamps)).total_seconds() > 600


def _carousel_out(job):
    spec = common.read_json(job / 'slides.json')
    rows = spec.get('slides') if isinstance(spec, dict) else None
    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
        return None
    slides = [job / 'out' / f'slide-{n:02d}.mp4' for n in range(1, len(rows) + 1)]
    pngs = [p.with_suffix('.png') for p in slides]
    if not all(p.is_file() for p in slides + pngs):
        return None
    if slides[0].with_suffix('.jpg').is_file():  # owner 28.10 «как у Кирилла»: the cover goes out as a picture
        slides[0] = slides[0].with_suffix('.jpg')
    if not all((job / 'out' / name).is_file() for name in ('caption.md', 'gift.md')):
        return None
    word = next((s.get('word') or '' for s in reversed(rows) if s.get('type') == 'cta'), '')
    return {'job': str(job), 'slides': [str(p) for p in slides], 'pngs': [str(p) for p in pngs],
            'caption': str(job / 'out' / 'caption.md'), 'gift': str(job / 'out' / 'gift.md'), 'word': word}


def _agent_result(job):
    """The panel's final-event rules, restricted to the latest run and its last 400 KB."""
    runs = sorted((job / 'agent').glob('run-*.jsonl'))
    if not runs:
        return None
    with runs[-1].open('rb') as handle:
        handle.seek(max(0, runs[-1].stat().st_size - 400_000))
        lines = handle.read().decode('utf-8', errors='replace').splitlines()
    result = None
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get('type')
        if kind == 'result':
            result = {'is_error': event.get('is_error'), 'text': str(event.get('result') or '')[:500]}
        elif kind == 'turn.completed':
            result = {'is_error': False}
        elif kind in ('turn.failed', 'error'):
            error = event.get('error') or {}
            message = error.get('message') if kind == 'turn.failed' and isinstance(error, dict) else event.get('message')
            result = {'is_error': True, 'text': str(message or '')[:500]}
    return result


def _inspect(release, meta, now):
    """Return delivery, failure reason and fingerprint; empty delivery/reason means waiting."""
    job = _job(release)
    mode = 'carousel' if release['kind'] == 'carousel' else 'own-broll'
    active = _unit_active(mode, job.name)
    if active and meta.pop('last_failure', None) is not None:
        _save_meta(release, meta)
    if release['kind'] == 'carousel':
        data = common.read_json(job / 'job.json', {}) or {}
        state = data.get('state')
        token = _signature(job / 'job.json')
        if state in ('done', 'rendered'):
            out = _carousel_out(job)
            if out:
                return out, None, None
        if active:
            return None, None, None
        if state == 'done':
            return None, 'режим завершён без полного набора файлов out/', token
        if state in ('stuck', 'failed', 'stopped'):
            return None, str(data.get('note') or data.get('error') or f'состояние заказа: {state}')[:500], token
        if _idle(job, data, meta, now):
            return None, 'юнит карусели не активен, заказ без завершения дольше 10 мин', token
        return None, None, None

    # Same precedence as OwnBrollStore.summary: running, queue, question, delivery, exit/log.
    if active:
        return None, None, None
    queued = common.read_json(common.OBR_QUEUE / f'{job.name}.json')
    if isinstance(queued, dict) and queued.get('slug') == job.name:
        return None, None, None
    if (job / 'agent' / 'question.md').is_file():
        return None, 'агент остановился с вопросом вместо выдачи', _signature(job / 'agent' / 'question.md')
    review = common.read_json(job / 'delivery' / 'review.json')
    if isinstance(review, dict) and (job / 'delivery' / 'final-x1.15.mp4').is_file():
        return {'job': str(job), 'video': str(job / 'delivery' / 'final-x1.15.mp4'),
                'original': str(job / 'delivery' / 'final.mp4'), 'script': str(job / 'script' / 'narration.txt')}, None, None
    exit_info = common.read_json(job / 'agent' / 'last-exit.json', {}) or {}
    result = _agent_result(job)
    runs = sorted((job / 'agent').glob('run-*.jsonl'))
    token = _signature(job / 'agent' / 'last-exit.json', *runs[-1:])
    if exit_info.get('exit') not in (None, 0) or (result or {}).get('is_error'):
        return None, str(exit_info.get('error') or (result or {}).get('text') or 'агент завершился с ошибкой')[:500], token
    if result or exit_info:
        return None, 'агент остановился без проверенной выдачи ×1.15', token
    return None, None, None


def _finish(release, out, summary):
    from network import topics

    ready = {**release, 'out': out}
    extracted = topics.record_from_job(ready)
    registry.set_release(release['id'], state='produced', out=out, topic=extracted['topic'],
                         tools=extracted['tools'], error=None)
    summary['produced'] += 1


def _failed(release, reason, summary):
    with registry.tx() as conn:
        if release.get('donor_id'):
            registry.set_donor(release['donor_id'], status='failed', note=reason, conn=conn)
        registry.set_release(release['id'], state='failed', error=reason, conn=conn)
        registry.emit('order_failed', f'{_label(release)} не вышла: {reason}' if release['kind'] == 'carousel'
                      else f'{_label(release)} не вышел: {reason}', level='error', account=release['account'],
                      release_id=release['id'], dedup=f'order_failed:{release["id"]}', conn=conn, reason=reason)
    summary['failed'] += 1


def _failure(release, meta, reason, token, conf, now, summary):
    retries = conf['retries']
    job = _job(release)
    if (meta.get('last_failure') == token and token is not None and
            (now - common.parse(meta['requested_at'])).total_seconds() <= 600):
        return
    # owner 2026-11-01: an order of the skill agent stops and waits for the owner. A resume wipes its clean render and a fallback
    # donor would start an ordinary order without the agent; the donor stays as it is.
    # 2026-11-14: the same for an order of the studio's graphics (job.json → studio_graphics)
    if any((common.read_json(job / 'job.json', {}) or {}).get(k) for k in ('broll_skill', 'studio_graphics', 'kinetic_graphics')):
        with registry.tx() as conn:
            registry.set_release(release['id'], state='failed', error=reason, conn=conn)
            registry.emit('order_failed', f'{_label(release)}: заказ агента остановлен и ждёт владельца: {reason}', level='error',
                          account=release['account'], release_id=release['id'], dedup=f'order_failed:{release["id"]}',
                          conn=conn, reason=reason)
        summary['failed'] += 1
        return
    if meta['resumes'] < min(1, max(0, int(retries['resume']))) and (job / 'job.json').is_file():
        meta.update(resumes=meta['resumes'] + 1, requested_at=common.iso(now), last_failure=token)
        with registry.tx() as conn:
            _save_meta(release, meta, conn)
            registry.set_release(release['id'], state='producing', attempts=release['attempts'] + 1,
                                 error=reason, conn=conn)
            registry.emit('order_retry', f'{_label(release)}: продолжаю заказ после сбоя', account=release['account'],
                          release_id=release['id'], conn=conn, action='resume', slug=job.name, reason=reason)
        summary['retried'] += 1
        args = [common.CAROUSEL_BIN, 'resume', job.name] if release['kind'] == 'carousel' else [
            common.OBR_BIN, 'resume', job.name, '--message-stdin']
        try:
            _command(args, None if release['kind'] == 'carousel' else RESUME_MESSAGE)
            registry.set_release(release['id'], error=None)
            return
        except Exception as error:
            reason = f'не удалось продолжить заказ: {str(error)[:400]}'
            release = registry.get_release(release['id'])

    if release['fallbacks'] < max(0, int(retries['fallback_donors'])):
        from network import topics

        selected = None
        with registry.tx() as conn:
            for donor in registry.donors(status='reserve', kind=release['kind'], picked_for=release['date'], conn=conn):
                if donor.get('used_by') or registry.donor_used(donor['id'], conn):
                    continue
                if registry.variant_blocked(donor, release['account'], release['date'], conn=conn):
                    continue
                if topics.conflicts(release['account'], release['date'], release['kind'], donor.get('topic'),
                                    donor.get('tools') or [], conn=conn, release_id=release['id']):
                    continue
                selected = donor
                break
            if selected:
                fallback = release['fallbacks'] + 1
                slug = f'net-{release["id"]}-f{fallback}'
                registry.set_donor(release['donor_id'], status='failed', note=reason, conn=conn)
                registry.set_donor(selected['id'], status='used', used_by=release['id'], conn=conn)
                registry.set_release(release['id'], state='starting', donor_id=selected['id'], order_slug=slug,
                                     fallbacks=fallback, topic=selected.get('topic'), tools=selected.get('tools') or [],
                                     out=None, error=None, conn=conn)
                _save_meta(release, {'slug': slug, 'start_failures': 0, 'resumes': 0,
                                    'requested_at': common.iso(now)}, conn)
                registry.emit('order_retry', f'{_label(release)}: беру запасного донора №{fallback}',
                              account=release['account'], release_id=release['id'], conn=conn,
                              action='fallback', donor_id=selected['id'], slug=slug, reason=reason)
        if selected:
            summary['retried'] += 1
            _start(registry.get_release(release['id']), conf, now, summary)
            return
    # owner 2026-10-24 «база на неделю»: a later day keeps its post — the next donor of the base, not a lost day
    from network import content_plan
    tries = int(registry.kv_get(f'plan:refailed:{release["id"]}', 0) or 0)
    if release['date'] > common.msk_date(now) and tries < content_plan.REFAIL_MAX:
        release = registry.get_release(release['id'])
        with registry.tx() as conn:
            content_plan.reopen(release, reason, donor_status='failed', conn=conn)
            registry.kv_set(f'plan:refailed:{release["id"]}', tries + 1, conn)
            registry.emit('order_retry', f'{_label(release)}: заказ не вышел — беру другого донора из базы',
                          level='warn', account=release['account'], release_id=release['id'], conn=conn,
                          action='reopen', reason=reason)
        content_plan.kick()
        summary['retried'] += 1
        return
    _failed(release, reason, summary)


def _start(release, conf, now, summary):
    meta = _meta(release, now)
    slug = _slug(release)
    mode = 'carousel' if release['kind'] == 'carousel' else 'own-broll'
    job = _job(release)
    # A timed-out launcher may have created the order. Never create the same slug twice.
    if isinstance(common.read_json(job / 'job.json'), dict):
        registry.set_release(release['id'], state='producing', order_slug=slug, order_mode=mode, error=None)
        _save_meta(release, meta)
        summary['started'] += 1
        return
    card = accounts.get(release['account'])
    if card and card.get('status') == 'paused':
        registry.set_release(release['id'], state='skipped', error='аккаунт на паузе')
        return
    registry.set_release(release['id'], state='starting', order_slug=slug, order_mode=mode,
                         attempts=release['attempts'] + 1)
    meta['requested_at'] = common.iso(now)
    _save_meta(release, meta)
    try:
        from network import topics

        if not card:
            raise RuntimeError('нет карточки аккаунта')
        donor = registry.get_donor(release['donor_id'])
        if not donor:
            raise RuntimeError('нет донора выпуска')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{2,76}', release['id']):
            raise RuntimeError('некорректный id выпуска')
        # owner 2026-11-24 («убирай этот бриф пусть он не дается он бесполезный»): a video order gets no network
        # brief (notes stay empty); the carousel keeps its --brief-file
        if release['kind'] == 'carousel':
            brief = topics.brief(card, release['kind'], donor, release['date'])
            path = common.write_text(common.RELEASES / release['id'] / 'brief.md', brief)
        args = [common.CAROUSEL_BIN, 'start', donor['url'], slug, '--account', release['account'],
                '--brief-file', path] if release['kind'] == 'carousel' else [
            common.OBR_BIN, 'start', '--url', donor['url'], '--slug', slug, '--account', release['account'], '--notes-stdin',
            '--engine', common.video_engine()]
        answer = _command(args, None)
        if answer.get('slug') != slug:
            raise RuntimeError('режим вернул другой slug заказа')
    except Exception as error:
        reason = f'запуск: {str(error)[:450]}'
        meta['start_failures'] += 1
        _save_meta(release, meta)
        registry.set_release(release['id'], error=reason)
        if meta['start_failures'] >= 3:
            _failure(registry.get_release(release['id']), meta, reason, None, conf, now, summary)
        return
    registry.set_release(release['id'], state='producing', error=None)
    summary['started'] += 1


HOLD_SETTINGS = '/srv/video-factory/autolaunch/settings.json'


def _held():
    """Owner 25.11 «ролики к этим аккаунтам пока не запускаем в производство»: the autopilot's settings hold_accounts
    (/srv/video-factory/autolaunch/settings.json) — their posts are planned but never made on purpose."""
    data = common.read_json(HOLD_SETTINGS, {})
    return set(data.get('hold_accounts') or ()) if isinstance(data, dict) else set()


def _held_dates():
    """Owner 27.11 «на воскресенье пусть ролики пока не будут идти в сборку»: the autopilot's settings hold_dates
    (MSK dates YYYY-MM-DD) — their posts are planned but not made on purpose."""
    data = common.read_json(HOLD_SETTINGS, {})
    return set(data.get('hold_dates') or ()) if isinstance(data, dict) else set()


def _late(release, now):
    if release['state'] not in ('planned', 'starting', 'producing'):
        return
    if release['state'] == 'planned' and release['account'] in _held():
        return   # owner 25.11: a held account's post is not late, it is not made yet on purpose
    if release['state'] == 'planned' and common.msk_date(common.parse(release['slot_at'])) in _held_dates():
        return   # owner 27.11 «на воскресенье пусть ролики пока не будут идти в сборку»: settings hold_dates
    if now < common.parse(release['slot_at']) - dt.timedelta(minutes=10):
        return
    key = f'producer_late:{release["id"]}'
    with registry.tx() as conn:
        if registry.kv_get(key, False, conn):
            return
        registry.emit('order_late', f'{_label(release)} ещё не готова; до публикации осталось не больше 10 мин'
                      if release['kind'] == 'carousel' else
                      f'{_label(release)} ещё не готов; до публикации осталось не больше 10 мин',
                      level='warn', account=release['account'], release_id=release['id'],
                      dedup=f'order_late:{release["id"]}', conn=conn)
        registry.kv_set(key, True, conn)


def _revive(now):
    """Owner 2026-11-21 («проверь что с роликом»): a failed order can run again outside the network — the owner's resume,
    or the removal of a Claude account that hands it to a free one (own-broll tools/claude_connect.op_claude_remove). Its
    release stayed 'failed', the card said «не собрался» over a delivered video. A failed release whose order now runs,
    waits in the queue or has its checked delivery is followed again; the next steps are the usual ones. Never a publisher
    failure (out is set there) and never a slot that has passed. -> the number of releases taken back."""
    revived = 0
    for release in registry.releases(states='failed', since=common.msk_date(now)):
        try:
            if release.get('out') or release.get('order_mode') not in ('carousel', 'own-broll') or not release.get('order_slug'):
                continue
            if common.parse(release['slot_at']) <= now:
                continue
            job = _job(release)
            if not (job / 'job.json').is_file():
                continue
            mode = 'carousel' if release['kind'] == 'carousel' else 'own-broll'
            how = None
            if _unit_active(mode, job.name):
                how = 'заказ снова идёт'
            elif mode == 'carousel':
                state = (common.read_json(job / 'job.json', {}) or {}).get('state')
                if state in ('done', 'rendered') and _carousel_out(job):
                    how = 'заказ сдан'
            else:
                queued = common.read_json(common.OBR_QUEUE / f'{job.name}.json')
                if isinstance(queued, dict) and queued.get('slug') == job.name:
                    how = 'заказ снова в очереди'
                elif (isinstance(common.read_json(job / 'delivery' / 'review.json'), dict)
                      and (job / 'delivery' / 'final-x1.15.mp4').is_file()):
                    how = 'заказ сдан'
            if not how:
                continue
            meta = _meta(release, now)
            meta.pop('last_failure', None)
            meta['requested_at'] = common.iso(now)
            with registry.tx() as conn:
                _save_meta(release, meta, conn)
                registry.set_release(release['id'], state='producing', error=None, conn=conn)
                donor = registry.get_donor(release['donor_id'], conn=conn) if release.get('donor_id') else None
                if donor and donor['status'] == 'failed' and donor.get('used_by') == release['id']:
                    registry.set_donor(donor['id'], status='used', conn=conn)
                registry.emit('order_retry', f'{_label(release)}: после сбоя {how} — выпуск снова в работе',
                              account=release['account'], release_id=release['id'], conn=conn, action='revive',
                              slug=job.name, reason=release.get('error'))
            revived += 1
        except Exception:  # noqa: BLE001 — the release stays failed, as before this check
            continue
    return revived


def tick(now=None):
    """Advance independent orders, contain each order's errors, return integer counters."""
    now = common.parse(now) if now is not None else common.now()
    conf = common.config()
    summary = {'started': 0, 'produced': 0, 'failed': 0, 'retried': 0}
    # owner 14.10: the panel's switch — stopped: no new orders and no retries; running orders are still followed
    active = common.running()
    if not active:
        summary['stopped'] = True
    # owner 2026-11-21: a failed order that runs again or was delivered — its release is followed again
    try:
        revived = _revive(now)
    except Exception:  # noqa: BLE001 — never stops the tick
        revived = 0
    if revived:
        summary['revived'] = revived
    current = registry.releases(states=('starting', 'producing'))
    planned = registry.releases(states='planned')
    # owner 27.10: test mode — config test_dates: only these days are produced, the rest of the plan waits untouched
    only = set(conf.get('test_dates') or ())
    for release in current + planned:
        if only and release['state'] == 'planned' and release['date'] not in only:
            continue
        try:
            if release['kind'] not in common.KINDS:
                raise ValueError('неизвестный вид выпуска')
            if release['state'] in ('planned', 'starting') and not active:
                continue
            if release['state'] == 'planned':
                busy = len(registry.releases(states=('starting', 'producing'), kind=release['kind']))
                if common.parse(release['start_at']) <= now and busy < int(conf['parallel'][release['kind']]):
                    _start(release, conf, now, summary)
            elif release['state'] == 'starting':
                _start(release, conf, now, summary)
            else:
                meta = _meta(release, now)
                out, reason, token = _inspect(release, meta, now)
                if out:
                    _finish(release, out, summary)
                elif reason and active:
                    _failure(release, meta, reason, token, conf, now, summary)
        except Exception as error:
            registry.set_release(release['id'], error=f'производство: {type(error).__name__}: {str(error)[:400]}')
        if not active:
            continue
        try:
            _late(registry.get_release(release['id']), now)
        except Exception as error:
            registry.set_release(release['id'], error=f'проверка срока: {str(error)[:400]}')
    return summary
