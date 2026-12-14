"""Trial Reels branch for the video network: build after main video, stage, publish as MANUAL Trial Reel, register auto-DM.

Owner 2026-12-07:
  - Runs as an independent branch after a main video finishes; NEVER blocks or fails the main release.
  - Enabled per-account via config.json -> trial_reels (all 4 eligible accounts >=200 followers configured).
  - Always publishes with trial_params={"graduation_strategy":"MANUAL"} (non-followers only; owner graduates hits).
  - Delays trial publish by delay_hours (default +5h) after main slot/approval, and requires main approval when
    config.require_approval is true.
  - Registers the same code word & gift in dm_rules for the trial reel's media_id automatically.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from network import accounts, common, content_plan, dm_rules, registry
from network.platforms import instagram

TRIAL_TOOL = Path('/opt/video-factory-own-broll/tools/trial_reel.py')
VENV_PYTHON = Path('/opt/video-factory/venv/bin/python')
SUBSCRIPTION_FILE = Path('/srv/video-factory/projects/voice-bridge/subscription.json')
ENGINE_FILE = Path('/opt/video-factory-own-broll/engine.json')
JOBS_ROOT = Path('/srv/video-factory/projects/own-broll-mode/jobs')

BACKOFF_MINUTES = (10, 30, 60)
BUILD_RETRY_MINUTES = 30
ACTIVE_MAIN_STATES = ('ready', 'publishing', 'published')

DEFAULTS = {
    'enabled': False,
    'accounts': ['miss', 'creator-delta', 'creator-alpha', 'creator-beta'],
    'delay_hours': 5,
    'graduation_strategy': 'MANUAL',
    'max_parallel': 1,
    'total_parallel': 0,
    'min_voice_chars': 1000,
    'min_agy_week_pct': 10.0,
    'since_date': '2026-12-07',
    'since_slot_at': '2026-12-07T15:00:00+00:00',
    'late_publish_hours': 18,
    'stage_minutes': 180,
    'stage_stop_minutes': 5,
    'max_build_attempts': 2,
    'max_publish_attempts': 5,
}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS trial_reels(
  release_id TEXT PRIMARY KEY,
  account TEXT NOT NULL,
  order_slug TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending',
  publish_at TEXT,
  video TEXT,
  cover TEXT,
  caption TEXT,
  word TEXT,
  remote_id TEXT,
  permalink TEXT,
  published_at TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  build_attempts INTEGER NOT NULL DEFAULT 0,
  next_try_at TEXT,
  error TEXT,
  receipt TEXT,
  meta TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS trial_reels_state ON trial_reels(state, publish_at);
'''


def _ensure_table(conn):
    for stmt in SCHEMA.strip().split(';'):
        s = stmt.strip()
        if s:
            conn.execute(s)


def _decode(row):
    if not row:
        return None
    out = dict(row)
    for col in ('receipt', 'meta'):
        if isinstance(out.get(col), str):
            try:
                out[col] = json.loads(out[col])
            except ValueError:
                pass
    return out


def _encode(val):
    if val is None or isinstance(val, str):
        return val
    return json.dumps(val, ensure_ascii=False, default=str)


def settings(config=None):
    cfg = config if config is not None else common.config()
    raw = cfg.get('trial_reels') if isinstance(cfg, dict) else None
    out = dict(DEFAULTS)
    if isinstance(raw, dict):
        for k, v in raw.items():
            if v is not None:
                out[k] = v
    out['enabled'] = bool(out.get('enabled'))
    out['accounts'] = [str(a) for a in (out.get('accounts') or []) if a]
    return out


def get(release_id, conn=None):
    conn, own = registry._conn(conn)
    try:
        _ensure_table(conn)
        row = conn.execute('SELECT * FROM trial_reels WHERE release_id=?', (release_id,)).fetchone()
        return _decode(row)
    finally:
        if own:
            conn.close()


def rows(states=None, limit=None, conn=None):
    conn, own = registry._conn(conn)
    try:
        _ensure_table(conn)
        sql = 'SELECT * FROM trial_reels'
        params = []
        if states:
            marks = ','.join('?' * len(states))
            sql += f' WHERE state IN ({marks})'
            params.extend(states)
        sql += ' ORDER BY COALESCE(publish_at, created_at) ASC'
        if limit:
            sql += ' LIMIT ?'
            params.append(int(limit))
        return [_decode(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        if own:
            conn.close()


def _upsert(release_id, fields, conn=None):
    stamp = common.iso()
    fields = dict(fields, updated_at=stamp)
    with registry.tx(conn) as c:
        _ensure_table(c)
        exists = c.execute('SELECT 1 FROM trial_reels WHERE release_id=?', (release_id,)).fetchone()
        if exists:
            cols = ', '.join(f'{k}=?' for k in fields)
            c.execute(f'UPDATE trial_reels SET {cols} WHERE release_id=?',
                      [_encode(fields[k]) for k in fields] + [release_id])
        else:
            row = {'release_id': release_id, 'created_at': stamp, **fields}
            cols = list(row)
            c.execute(f'INSERT INTO trial_reels({",".join(cols)}) VALUES({",".join("?" * len(cols))})',
                      [_encode(row[k]) for k in cols])


def _unit_name(slug):
    safe = ''.join(ch if ch.isalnum() or ch in '-_' else '-' for ch in str(slug))
    return f'trial-reel-{safe}.service'


def _unit_active(slug):
    try:
        r = subprocess.run(['systemctl', 'is-active', _unit_name(slug)],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() in ('active', 'activating', 'reloading')
    except Exception:
        return False


def _unit_exit_code(slug):
    try:
        r = subprocess.run(['systemctl', 'show', _unit_name(slug), '-p', 'ExecMainStatus', '--value'],
                           capture_output=True, text=True, timeout=10)
        return int(r.stdout.strip() or '0')
    except Exception:
        return 1


MAIN_INFRA_UNITS = {'own-broll-dispatch'}


def _active_main_builds():
    try:
        r = subprocess.run(
            ['systemctl', 'list-units', '--type=service', '--state=active,activating,reloading',
             '--no-legend', '--plain', 'own-broll-*'],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode != 0:
            return None
        names = {line.split()[0].removesuffix('.service') for line in r.stdout.splitlines() if line.strip()}
        return len(names - MAIN_INFRA_UNITS)
    except Exception:
        return None


def _effective_max_parallel(opts):
    base = max(1, int(opts.get('max_parallel') or 1))
    total = int(opts.get('total_parallel') or 0)
    if total <= base:
        return base
    main_active = _active_main_builds()
    if main_active is None:
        return base
    return max(base, total - main_active)


def _budgets_ok(opts):
    # ElevenLabs reserve check
    try:
        sub = json.loads(SUBSCRIPTION_FILE.read_text(encoding='utf-8'))
        limit = int(sub.get('character_limit') or 0)
        used = int(sub.get('character_count') or 0)
        if limit > 0 and (limit - used) < int(opts['min_voice_chars']):
            return False, f'ElevenLabs запас {limit - used} < {opts["min_voice_chars"]}'
    except (OSError, ValueError):
        pass
    # Antigravity weekly quota check (read cached usage-last.json, no network)
    try:
        eng = json.loads(ENGINE_FILE.read_text(encoding='utf-8'))
        accs = (eng.get('claude') or {}).get('accounts') or []
        acc = next((a for a in accs if str(a.get('name') or '').startswith('agy-acc-')), None)
        if acc and acc.get('home'):
            last = Path(acc['home']) / 'usage-last.json'
            if last.is_file():
                saved = json.loads(last.read_text(encoding='utf-8'))
                if not saved.get('exit') and saved.get('stdout'):
                    sys.path.insert(0, str(TRIAL_TOOL.parent))
                    import agy_run
                    wins = agy_run.windows_of(json.loads(saved['stdout']))
                    used = (wins.get('seven_day') or {}).get('used')
                    if used is not None and (100.0 - float(used)) < float(opts['min_agy_week_pct']):
                        return False, f'Gemini запас {100.0 - float(used):.1f}% < {opts["min_agy_week_pct"]}%'
    except Exception:
        pass
    return True, 'ok'


def _job_dir(release):
    out = release.get('out') or {}
    if isinstance(out, dict) and out.get('job'):
        return Path(out['job'])
    if release.get('order_slug'):
        return JOBS_ROOT / release['order_slug']
    return None


def _main_ig_word(release):
    prep = release.get('prepared') or {}
    if isinstance(prep, dict):
        ig = prep.get('instagram:reels') or {}
        if isinstance(ig, dict) and ig.get('word'):
            return str(ig['word'])
    pubs = registry.publications(release_id=release['id'])
    for p in pubs:
        if p.get('platform') == 'instagram' and p.get('word'):
            return str(p['word'])
    return None


def _main_ig_caption(release):
    prep = release.get('prepared') or {}
    if isinstance(prep, dict):
        ig = prep.get('instagram:reels') or {}
        if isinstance(ig, dict) and ig.get('caption'):
            return str(ig['caption'])
    return ''


def _effective_publish_at(release, opts, config):
    slot = common.parse(release['slot_at'])
    approved = content_plan.approved_at(release) if config.get('require_approval') else None
    base = max(slot, approved) if approved else slot
    return base + dt.timedelta(hours=float(opts['delay_hours']))


def _stage_media_to_release(release_id, meta):
    """Copy trial video & cover inside common.RELEASES/<release_id>/media/ so instagram._public_url can serve them."""
    src_v = Path(meta['video'])
    src_c = Path(meta['cover']) if meta.get('cover') else None
    if not src_v.is_file():
        raise RuntimeError(f'Нет готового файла пробного рилса: {src_v}')
    media_dir = common.RELEASES / release_id / 'media'
    media_dir.mkdir(parents=True, exist_ok=True)
    dst_v = media_dir / 'trial-video.mp4'
    tmp_v = media_dir / '.trial-video.partial.mp4'
    shutil.copyfile(src_v, tmp_v)
    os.chmod(tmp_v, 0o644)
    os.replace(tmp_v, dst_v)
    dst_c = None
    if src_c and src_c.is_file():
        dst_c = media_dir / 'trial-cover.jpg'
        tmp_c = media_dir / '.trial-cover.partial.jpg'
        shutil.copyfile(src_c, tmp_c)
        os.chmod(tmp_c, 0o644)
        os.replace(tmp_c, dst_c)
    return str(dst_v), (str(dst_c) if dst_c else None)


def _discover(opts, config, now):
    added = 0
    eligible = set(opts['accounts'])
    since = str(opts.get('since_date') or '')
    since_slot = common.parse(opts['since_slot_at']) if opts.get('since_slot_at') else None
    with registry.connect() as conn:
        _ensure_table(conn)
        existing = {r['release_id'] for r in conn.execute('SELECT release_id FROM trial_reels').fetchall()}
    for release in registry.releases(states=ACTIVE_MAIN_STATES):
        if release['kind'] != 'video' or release['account'] not in eligible:
            continue
        if since and str(release.get('date') or '') < since:
            continue
        if since_slot and release.get('slot_at') and common.parse(release['slot_at']) < since_slot:
            continue
        if release['id'] in existing or not release.get('order_slug'):
            continue
        job = _job_dir(release)
        if not job or not (job / 'broll' / 'renders' / 'broll.mp4').is_file() or not (job / 'voice' / 'narration.mp3').is_file():
            continue
        pub_at = _effective_publish_at(release, opts, config)
        _upsert(release['id'], {
            'account': release['account'],
            'order_slug': release['order_slug'],
            'state': 'pending',
            'publish_at': common.iso(pub_at),
            'word': _main_ig_word(release),
            'error': None,
        })
        added += 1
    return added


def _reap_builds(opts, now):
    finished = 0
    for row in rows(states=('building',)):
        slug = row['order_slug']
        if _unit_active(slug):
            continue
        release = registry.get_release(row['release_id'])
        job = _job_dir(release) if release else (JOBS_ROOT / slug)
        meta_path = job / 'trial' / 'meta.json' if job else None
        meta = common.read_json(meta_path, {}) if meta_path and meta_path.is_file() else {}
        if meta.get('status') == 'ready' and meta.get('video') and Path(meta['video']).is_file():
            try:
                video, cover = _stage_media_to_release(row['release_id'], meta)
                caption = (meta.get('caption') or _main_ig_caption(release) or '').strip()
                word = row.get('word') or (_main_ig_word(release) if release else None)
                _upsert(row['release_id'], {
                    'state': 'ready',
                    'video': video,
                    'cover': cover,
                    'caption': caption,
                    'word': word,
                    'meta': meta,
                    'next_try_at': None,
                    'error': None,
                })
                finished += 1
            except Exception as exc:
                _upsert(row['release_id'], {'state': 'failed', 'error': f'Копирование пробного: {exc}'})
        else:
            code = _unit_exit_code(slug)
            if code == 2:
                # BudgetHold: retry later without spending a build attempt
                _upsert(row['release_id'], {
                    'state': 'pending',
                    'next_try_at': common.iso(now + dt.timedelta(minutes=BUILD_RETRY_MINUTES)),
                    'error': 'Ожидание запаса кредитов ElevenLabs/Gemini',
                })
            else:
                attempts = int(row.get('build_attempts') or 0) + 1
                if attempts < int(opts['max_build_attempts']):
                    _upsert(row['release_id'], {
                        'state': 'pending',
                        'build_attempts': attempts,
                        'next_try_at': common.iso(now + dt.timedelta(minutes=BUILD_RETRY_MINUTES)),
                        'error': f'Сборка пробного не завершилась (код {code}), повтор через {BUILD_RETRY_MINUTES} мин',
                    })
                else:
                    err = f'Сборка пробного рилса не удалась после {attempts} попыток (код {code})'
                    _upsert(row['release_id'], {'state': 'failed', 'build_attempts': attempts, 'error': err})
                    registry.emit('trial_build_failed', f'Пробный рилс ({row["account"]}): {err}',
                                  level='warn', account=row['account'], release_id=row['release_id'],
                                  dedup=f'trial_build_failed:{row["release_id"]}')
    return finished


def _start_builds(opts, now):
    active = len(rows(states=('building',)))
    limit = _effective_max_parallel(opts)
    if active >= limit:
        return 0, None
    ok, reason = _budgets_ok(opts)
    if not ok:
        return 0, reason
    started = 0
    for row in rows(states=('pending',)):
        if active + started >= limit:
            break
        if row.get('next_try_at') and common.parse(row['next_try_at']) > now:
            continue
        release = registry.get_release(row['release_id'])
        if not release or release['state'] in ('skipped', 'failed', 'publish_failed'):
            _upsert(row['release_id'], {'state': 'skipped', 'error': 'Основной выпуск снят'})
            continue
        slug = row['order_slug']
        if _unit_active(slug):
            _upsert(row['release_id'], {'state': 'building'})
            started += 1
            continue
        cmd = [
            'systemd-run',
            f'--unit={_unit_name(slug)}',
            '--property=User=factory',
            '--property=Group=factory',
            '--property=Nice=10',
            f'--property=WorkingDirectory={TRIAL_TOOL.parent.parent}',
            str(VENV_PYTHON), str(TRIAL_TOOL), 'build', slug,
            '--min-voice-chars', str(int(opts['min_voice_chars'])),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30)
        _upsert(row['release_id'], {'state': 'building', 'error': None, 'next_try_at': None})
        started += 1
    return started, None


def _item_of(row, opts):
    return {
        'video': row['video'],
        'cover': row.get('cover'),
        'caption': row.get('caption') or '',
        'graduation_strategy': opts.get('graduation_strategy') or 'MANUAL',
    }


def _publish_ready(opts, config, now):
    staged_n, published_n, failed_n = 0, 0, 0
    if not common.running():
        return staged_n, published_n, failed_n
    limit = max(1, int(opts['max_publish_attempts']))

    for row in rows(states=('ready', 'failed')):
        if row['state'] == 'failed':
            if not row.get('next_try_at') or int(row.get('attempts') or 0) >= limit:
                continue
            if common.parse(row['next_try_at']) > now:
                continue
        release = registry.get_release(row['release_id'])
        if not release or release['state'] in ('skipped', 'failed', 'publish_failed'):
            _upsert(row['release_id'], {'state': 'skipped', 'error': 'Основной выпуск снят'})
            continue
        account = accounts.get(row['account'])
        if not account:
            continue
        if config.get('require_approval'):
            if content_plan.approved_at(release) is None:
                continue
        pub_at = _effective_publish_at(release, opts, config)
        if row.get('publish_at') != common.iso(pub_at):
            _upsert(row['release_id'], {'publish_at': common.iso(pub_at)})
            row['publish_at'] = common.iso(pub_at)

        item = _item_of(row, opts)
        receipt = dict(row.get('receipt') or {})

        # Stage ahead (before publish_at)
        stage_from = pub_at - dt.timedelta(minutes=float(opts['stage_minutes']))
        stage_stop = pub_at - dt.timedelta(minutes=float(opts['stage_stop_minutes']))
        if stage_from <= now <= stage_stop and not receipt.get('staged_ready'):
            res = instagram.stage('trial_reels', item, account)
            r = res.get('receipt') or {}
            receipt.update(staged_ready=bool(res.get('ok') and r.get('ready')),
                           container_id=r.get('container_id'),
                           stage_status=r.get('container_status'))
            _upsert(row['release_id'], {'receipt': receipt})
            if res.get('ok'):
                staged_n += 1
            continue

        if now < pub_at:
            continue

        # Too late check (first attempt only)
        if not int(row.get('attempts') or 0) and now - pub_at > dt.timedelta(hours=float(opts['late_publish_hours'])):
            _upsert(row['release_id'], {'state': 'skipped', 'error': f'Опоздание больше {opts["late_publish_hours"]} ч'})
            continue

        attempts = int(row.get('attempts') or 0) + 1
        _upsert(row['release_id'], {'state': 'publishing', 'attempts': attempts, 'next_try_at': None})
        res = instagram.publish('trial_reels', item, account)
        rec = res.get('receipt') or {}
        if res.get('ok'):
            remote_id = res.get('remote_id')
            permalink = res.get('permalink')
            _upsert(row['release_id'], {
                'state': 'published',
                'attempts': attempts,
                'remote_id': remote_id,
                'permalink': permalink,
                'published_at': common.iso(now),
                'receipt': rec,
                'error': None,
                'next_try_at': None,
            })
            link = permalink or 'ссылка не получена'
            registry.emit('published', f'Пробный рилс {common.msk(release["slot_at"]).split()[0]} вышел в Instagram: {link}',
                          account=row['account'], release_id=row['release_id'], level='info',
                          dedup=f'trial_published:{row["release_id"]}', permalink=permalink,
                          platform='instagram', format='trial_reels')
            word = row.get('word') or _main_ig_word(release)
            if word and remote_id:
                try:
                    outcome = dm_rules.register(
                        {'id': f'trial:{row["release_id"]}', 'remote_id': remote_id,
                         'permalink': permalink, 'word': word},
                        release, account,
                    )
                    if not outcome.get('ok'):
                        registry.emit('autoreply_failed',
                                      f'Автодирект на «{word}» не включён для пробного рилса: {outcome.get("reason")}',
                                      level='warn', account=row['account'], release_id=row['release_id'],
                                      dedup=f'trial_dm:{row["release_id"]}', platform='instagram')
                except Exception as exc:
                    registry.emit('autoreply_failed', f'Автодирект пробного рилса: {exc}',
                                  level='warn', account=row['account'], release_id=row['release_id'],
                                  dedup=f'trial_dm:{row["release_id"]}', platform='instagram')
            published_n += 1
        else:
            retry = bool(res.get('retryable')) and attempts < limit
            delay = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
            next_at = common.iso(now + dt.timedelta(minutes=delay)) if retry else None
            err = res.get('error') or 'Instagram не опубликовал пробный рилс'
            _upsert(row['release_id'], {
                'state': 'failed',
                'attempts': attempts,
                'next_try_at': next_at,
                'receipt': rec,
                'error': err,
            })
            if not retry:
                registry.emit('trial_publish_failed', f'Пробный рилс ({row["account"]}): {err}',
                              level='warn', account=row['account'], release_id=row['release_id'],
                              dedup=f'trial_pub_failed:{row["release_id"]}', platform='instagram')
                failed_n += 1
    return staged_n, published_n, failed_n


def tick(now=None):
    now = common.parse(now) if now is not None else common.now()
    config = common.config()
    opts = settings(config)
    if not opts['enabled']:
        return {'enabled': False}
    added = _discover(opts, config, now)
    built = _reap_builds(opts, now)
    started, hold = _start_builds(opts, now)
    staged, published, failed = _publish_ready(opts, config, now)
    out = {'enabled': True, 'discovered': added, 'built': built, 'started': started,
           'staged': staged, 'published': published, 'failed': failed}
    if hold:
        out['budget_hold'] = hold
    return out


def build_one(target, *, force_budget=False):
    """Synchronously build & register a trial reel for one release_id or order_slug (does NOT publish)."""
    config = common.config()
    opts = settings(config)
    release = registry.get_release(target)
    if not release:
        with registry.connect() as conn:
            row = conn.execute('SELECT id FROM releases WHERE order_slug=? ORDER BY updated_at DESC LIMIT 1', (target,)).fetchone()
            if row:
                release = registry.get_release(row['id'])
    if not release:
        raise ValueError(f'Выпуск не найден: {target}')
    slug = release.get('order_slug')
    if not slug:
        raise ValueError(f'У выпуска {release["id"]} нет заказа')
    cmd = [str(VENV_PYTHON), str(TRIAL_TOOL), 'build', slug,
           '--min-voice-chars', str(int(opts['min_voice_chars']))]
    if force_budget:
        cmd.append('--force-budget')
    run_kw = {}
    if os.geteuid() == 0:
        import pwd
        u = pwd.getpwnam('factory')
        run_kw = {'user': u.pw_uid, 'group': u.pw_gid, 'extra_groups': [],
                  'env': {**os.environ, 'HOME': u.pw_dir}}
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600, **run_kw)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or f'код {proc.returncode}')[-800:])
    meta = json.loads(proc.stdout)
    video, cover = _stage_media_to_release(release['id'], meta)
    caption = (meta.get('caption') or _main_ig_caption(release) or '').strip()
    word = _main_ig_word(release)
    pub_at = _effective_publish_at(release, opts, config)
    _upsert(release['id'], {
        'account': release['account'],
        'order_slug': slug,
        'state': 'ready',
        'publish_at': common.iso(pub_at),
        'video': video,
        'cover': cover,
        'caption': caption,
        'word': word,
        'meta': meta,
        'error': None,
        'next_try_at': None,
    })
    return get(release['id'])


def set_enabled(flag: bool):
    cfg = common.config()
    block = dict(DEFAULTS, **(cfg.get('trial_reels') if isinstance(cfg.get('trial_reels'), dict) else {}))
    block['enabled'] = bool(flag)
    cfg['trial_reels'] = block
    common.write_json(common.CONFIG_FILE, cfg)
    return block


def main(argv):
    if not argv or argv == ['status']:
        opts = settings()
        ok, reason = _budgets_ok(opts)
        all_rows = rows()
        counts = {}
        for r in all_rows:
            counts[r['state']] = counts.get(r['state'], 0) + 1
        return common.say({
            'ok': True, 'config': opts, 'budget': {'ok': ok, 'note': reason},
            'counts': counts, 'recent': all_rows[-15:],
        })
    if argv == ['enable']:
        return common.say({'ok': True, 'trial_reels': set_enabled(True)})
    if argv == ['disable']:
        return common.say({'ok': True, 'trial_reels': set_enabled(False)})
    if argv == ['tick']:
        return common.say({'ok': True, 'result': tick()})
    if len(argv) >= 2 and argv[0] == 'build':
        force = '--force-budget' in argv[2:]
        try:
            res = build_one(argv[1], force_budget=force)
            return common.say({'ok': True, 'trial': res})
        except Exception as exc:
            return common.say({'ok': False, 'error': str(exc)}, 1)
    return common.say({'ok': False, 'error': 'Используйте: net trial status|enable|disable|tick|build <release_id|slug> [--force-budget]'}, 2)
