"""The content plan — «база что выкладывать» (owner 2026-10-24: «контент-план на неделю… база что выкладывать»,
«вся неделя», «сам, если не убрал»).

The network makes every post of the week ahead as early as it can (config lead_minutes = the plan window; the producer
takes the earliest slots first), the publisher prepares it at once, and it goes out on its own at its slot. The panel's
«Контент-план» shows the ready posts; «Убрать» there writes CONTROL/plan.json (the panel writes only control/), and
root's net-week (net-week.path) applies it before laying the week out: the order stops and goes to its mode's trash,
the donor leaves the pool for good, the slot opens again under a fresh order slug, the week puts the next donor of the base there
and the producer makes the replacement. A later day's post whose order failed with no reserve left reopens the same way
(the producer, at most REFAIL_MAX times), so the week keeps its days. Owner 2026-10-27: a post dragged onto another one
in the panel swaps their donors («поменять местами», CONTROL/plan.json "swap"); net-week applies it the same way. Stdlib
only.
"""
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import time

from network import common, registry

# not out yet and not on its way out: the owner may still take it back
REMOVABLE = ('planned', 'starting', 'producing', 'produced', 'preparing', 'ready', 'held', 'failed')
# owner 2026-11-22 «при переносе готовый ролик ушёл в корзину и типо надо заново собирать… реши эту проблему»: a post
# made or being made moves with its donor between slots of one account and one format — nothing is made again
CARRY = ('starting', 'producing', 'produced', 'preparing', 'ready', 'held')
CONTENT = ('donor_id', 'state', 'order_mode', 'order_slug', 'attempts', 'fallbacks', 'topic', 'tools', 'out',
           'prepared', 'error')
# owner 2026-11-25 «в контент плане сделай кнопку чтобы можно было отправить ролик полностью на переделку»: a video made or
# being made is made again from zero with the same donor and slot (script, voice, graphics) — «Переделать» (remakes)
REMAKEABLE = ('starting', 'producing', 'produced', 'preparing', 'ready', 'held', 'failed')
REMADE_NOTE = 'переделывается с нуля по кнопке владельца'
AUTOLAUNCH = '/srv/video-factory/autolaunch'
REFAIL_MAX = 3   # a later day's failed order: the next donor of the base at most this many times
KEEP_DAYS = 14
RELEASE = re.compile(r'\d{8}-[a-z0-9][a-z0-9-]{1,31}-(carousel|video)(-[2-9])?')   # owner 20.11: -2, -3 — the day's later slots
REMOVED_NOTE = 'убран владельцем из контент-плана'
MOVED_NOTE = 'владелец перенёс отсюда пост — место оставлено пустым'


def path():
    return common.CONTROL / 'plan.json'


def kick_path():
    return common.CONTROL / 'week-kick.json'


@contextlib.contextmanager
def _locked():
    common.CONTROL.mkdir(parents=True, exist_ok=True)
    with open(common.CONTROL / '.plan.lock', 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _data():
    data = common.read_json(path(), {}) or {}
    return data if isinstance(data, dict) else {}


def requests():
    """The owner's «Убрать» requests: [{'release', 'donor', 'at'}] (applied ones stay a while — kv marks them)."""
    items = _data().get('remove')
    return [x for x in items if isinstance(x, dict) and isinstance(x.get('release'), str)] if isinstance(items, list) else []


# owner 2026-10-26: «отправляется на выкладку только при условии, что я там одобрил… чтобы брак не опубликовался»:
# with config require_approval a ready post goes out only after «Одобрить» in the panel (CONTROL/plan.json "approve");
# the approval holds for that donor only — a replacement needs its own
def approvals():
    """{release: {'donor', 'at'}} — the owner's «Одобрить»."""
    items = _data().get('approve')
    return {x['release']: {'donor': x['donor'], 'at': x.get('at')} for x in items if isinstance(x, dict)
            and isinstance(x.get('release'), str) and isinstance(x.get('donor'), str)} if isinstance(items, list) else {}


def approve(release_id, donor_id, on=True):
    """The panel: approve this post (the release with this donor) for publishing, or take the approval back."""
    if not isinstance(release_id, str) or not RELEASE.fullmatch(release_id):
        raise ValueError('Нет такого выпуска.')
    if not isinstance(donor_id, str) or not donor_id:
        raise ValueError('У выпуска нет донора — одобрять нечего.')
    since = common.now() - dt.timedelta(days=KEEP_DAYS)
    with _locked():
        data = _data()
        items = []
        for x in data.get('approve') if isinstance(data.get('approve'), list) else []:
            try:
                if isinstance(x, dict) and x.get('release') != release_id and common.parse(x.get('at')) >= since:
                    items.append(x)
            except (TypeError, ValueError):
                pass
        if on:
            items.append({'release': release_id, 'donor': donor_id, 'at': common.iso()})
        common.write_json(path(), {**data, 'approve': items})
    return True


def approved_at(release):
    """When the owner approved this post (with its current donor), else None."""
    item = approvals().get(release['id'])
    if not item or not release.get('donor_id') or item['donor'] != release['donor_id']:
        return None
    try:
        return common.parse(item['at'])
    except (TypeError, ValueError):
        return common.now()


def request(release_id, donor_id):
    """The panel: take this post (the release with this donor) out of the plan; root's net-week applies it."""
    if not isinstance(release_id, str) or not RELEASE.fullmatch(release_id):
        raise ValueError('Нет такого выпуска.')
    if not isinstance(donor_id, str) or not donor_id:
        raise ValueError('У выпуска нет донора — убирать нечего.')
    since = common.now() - dt.timedelta(days=KEEP_DAYS)
    with _locked():
        items = []
        for item in requests():
            try:
                if common.parse(item.get('at')) >= since:
                    items.append(item)
            except (TypeError, ValueError):
                pass
        if not any(x['release'] == release_id and x.get('donor') == donor_id for x in items):
            items.append({'release': release_id, 'donor': donor_id, 'at': common.iso()})
        common.write_json(path(), {**_data(), 'remove': items})
    return True


# owner 2026-10-27: «удерживаю карточку ролика донора и хочу, чтобы из него сделалась карусель на другом аккаунте…
# возможность менять местами» — post A dragged onto post B swaps their donors; each slot keeps its account, day, time and
# format, so A's video donor becomes B's carousel and B's donor A's video. Dropped on a slot with no donor, A's donor
# moves there and A's slot takes the next donor of the base. A started order goes to its mode's trash, the post is made
# again under a fresh slug; an approval stays with its donor and slot, so both need a new one.
# Owner 2026-11-22: within one account and one format a made post (or one being made) is not made again — its order,
# video, captions, publications and approval move with the donor to the other slot (_carry). Another account or format
# still makes it anew: the heroine's face and voice are in the video, and a video is not a carousel.
def swaps():
    """The owner's swaps: [{'a', 'a_donor', 'b', 'b_donor' (None — b is empty), 'at'}]."""
    items = _data().get('swap')
    return [x for x in items if isinstance(x, dict) and isinstance(x.get('a'), str) and isinstance(x.get('b'), str)
            ] if isinstance(items, list) else []


def remakes():
    """The owner's «Переделать»: [{'release', 'donor', 'at'}] (applied ones stay a while — kv marks them)."""
    items = _data().get('remake')
    return [x for x in items if isinstance(x, dict) and isinstance(x.get('release'), str)] if isinstance(items, list) else []


def remake(release_id, donor_id):
    """The panel: make this video again from zero (the release with this donor); root's net-week applies it."""
    if not isinstance(release_id, str) or not RELEASE.fullmatch(release_id):
        raise ValueError('Нет такого выпуска.')
    if not isinstance(donor_id, str) or not donor_id:
        raise ValueError('У выпуска нет донора — переделывать нечего.')
    since = common.now() - dt.timedelta(days=KEEP_DAYS)
    with _locked():
        data = _data()
        items = []
        for item in remakes():
            try:
                if common.parse(item.get('at')) >= since:
                    items.append(item)
            except (TypeError, ValueError):
                pass
        pending = [x for x in items if x['release'] == release_id and x.get('donor') == donor_id
                   and not registry.kv_get(_remake_key(x), False)]
        if not pending:
            items.append({'release': release_id, 'donor': donor_id, 'at': common.iso()})
        common.write_json(path(), {**data, 'remake': items})
    return True


def _remake_key(item):
    return f"plan:remade:{item['release']}:{item.get('donor')}:{item.get('at')}"


def remaking():
    """Releases with a «Переделать» root's net-week has not applied yet."""
    out = set()
    for item in remakes():
        try:
            if not registry.kv_get(_remake_key(item), False):
                out.add(item['release'])
        except Exception:   # noqa: BLE001 — the panel shows the plan even when the registry is busy
            pass
    return out


def _apply_remakes(out):
    """Under the tick lock: the order to its trash (stopped if it runs), the post planned again under a fresh order slug
    with the SAME donor, its publications and prepared media gone; the approval goes after the lock (_after_remakes)."""
    for item in remakes():
        key = _remake_key(item)
        if registry.kv_get(key, False):
            continue
        release = registry.get_release(item['release'])
        if release is None or not release['donor_id'] or release['donor_id'] != item.get('donor'):
            registry.kv_set(key, 'stale')
            out['stale'] += 1
            continue
        if release['kind'] != 'video' or release['state'] not in REMAKEABLE:
            registry.kv_set(key, 'refused')
            out['refused'].append(release['id'])
            registry.emit('plan_remake_refused', f'{_label(release)}: '
                          + ('уже выкладывается или вышел' if release['kind'] == 'video' else 'это не ролик')
                          + ' — не переделываю', level='warn', account=release['account'], release_id=release['id'],
                          dedup=f'plan_remake_refused:{key}')
            continue
        retired = _retire(release)
        with registry.tx() as conn:
            slug = _next_slug(release['id'], conn)
            registry.set_release(release['id'], conn=conn, state='planned', error=None, order_slug=slug, out=None,
                                 prepared=None, attempts=0)
            _clear(release['id'], conn)
            registry.kv_set(key, 'remade', conn)
            registry.emit('plan_remade', f'{_label(release)} переделывается с нуля — тот же донор, новый заказ',
                          account=release['account'], release_id=release['id'], conn=conn,
                          donor_id=release['donor_id'], order=retired, new_order=slug)
        out.setdefault('remade', []).append({'release': release['id'], 'donor': release['donor_id']})


def _after_remakes(out):
    """Outside the tick lock: the old approval goes, and the post starts at once the way the autopilot starts one
    (autolaunch/start.py: the mode by the heroine, the voice checked) — under the autopilot's own lock."""
    for item in out.get('remade') or []:
        try:
            approve(item['release'], item['donor'], on=False)
        except (OSError, ValueError):
            pass
        try:
            done = subprocess.run(['flock', f'{AUTOLAUNCH}/.lock', 'python3', '-B', f'{AUTOLAUNCH}/start.py', item['release']],
                                  capture_output=True, text=True, encoding='utf-8', timeout=900, cwd='/opt/video-factory-network')
            item['started'] = done.returncode == 0
            item['log'] = (done.stdout + done.stderr).strip()[-400:]
        except (OSError, subprocess.TimeoutExpired) as error:
            item['started'], item['log'] = False, str(error)[:300]
        if not item['started']:
            registry.emit('plan_remake_start_failed', f'Переделка {item["release"]} не запустилась сразу — выпуск в плане, '
                          'его возьмёт автопилот или запуск вручную', level='warn', release_id=item['release'],
                          dedup=f'plan_remake_start_failed:{item["release"]}:{common.msk_date()}', log=item.get('log'))


def fits(donor, kind):
    """A donor makes its own format, a YouTube video either (the carousel mode retells a YouTube link); an Instagram
    carousel has no video and the carousel mode does not take a reel."""
    return donor['kind'] == kind or donor['platform'] == 'youtube'


def swap(a_release, a_donor, b_release, b_donor=None):
    """The panel: swap the donors of two posts (b_donor None: move A's donor to the empty slot B); net-week applies it."""
    for rid in (a_release, b_release):
        if not isinstance(rid, str) or not RELEASE.fullmatch(rid):
            raise ValueError('Нет такого выпуска.')
    if a_release == b_release:
        raise ValueError('Это тот же пост.')
    if not isinstance(a_donor, str) or not a_donor:
        raise ValueError('У выпуска нет донора — переставлять нечего.')
    if b_donor is not None and (not isinstance(b_donor, str) or not b_donor):
        raise ValueError('Нет такого донора.')
    since = common.now() - dt.timedelta(days=KEEP_DAYS)
    with _locked():
        data = _data()
        items = []
        for item in swaps():
            try:
                if common.parse(item.get('at')) >= since:
                    items.append(item)
            except (TypeError, ValueError):
                pass
        new = {'a': a_release, 'a_donor': a_donor, 'b': b_release, 'b_donor': b_donor}
        if not any({k: x.get(k) for k in new} == new for x in items):
            items.append({**new, 'at': common.iso()})
        common.write_json(path(), {**data, 'swap': items})
    return True


def kick():
    """Ask root's net-week to lay the week out now (net-week.path watches the file)."""
    common.write_json(kick_path(), {'at': common.iso()})


def _fresh_slug(release_id, n):
    while any((root / f'net-{release_id}-r{n}').exists() for root in (common.CAROUSEL_JOBS, common.OBR_JOBS)):
        n += 1
    return f'net-{release_id}-r{n}'


def _next_slug(rid, conn):
    n = int(registry.kv_get(f'plan:reopened:{rid}', 0, conn) or 0) + 1
    registry.kv_set(f'plan:reopened:{rid}', n, conn)
    return _fresh_slug(rid, n)


def _clear(rid, conn):
    """The post's not-published publication rows and prepared media go (it is made again)."""
    registry.drop_publications(rid, conn=conn)
    registry.kv_set(f'producer_late:{rid}', False, conn)
    shutil.rmtree(common.RELEASES / rid / 'media', ignore_errors=True)
    (common.RELEASES / rid / 'prepared.json').unlink(missing_ok=True)


def reopen(release, reason, donor_status='failed', conn=None):
    """The slot is empty for the planner again (planner.SHORTAGE_ERROR) under a fresh order slug; the donor leaves the
    pool for good ('failed' — donor_feed.sync brings a 'rejected' feed card back; None — it stays where it is, a swap
    moved it), the not-published publication rows and the prepared media go. The caller holds the tick lock."""
    from network import planner
    rid = release['id']
    slug = _next_slug(rid, conn)
    if release.get('donor_id') and donor_status:
        registry.set_donor(release['donor_id'], conn=conn, status=donor_status, note=reason)
    registry.set_release(rid, conn=conn, state='skipped', donor_id=None, error=planner.SHORTAGE_ERROR, order_slug=slug,
                         out=None, prepared=None, topic=None, tools=[], attempts=0)
    _clear(rid, conn)
    return slug


def _vacate(release, conn):
    """A → the empty slot B: A's slot after the move; True — it stays empty. Owner 01.12 («почему когда я переставил
    донора с прошлого дня он не ушел из контент плана?»): on a day of one donor a time (accounts.same_donor, the
    rotation too) the planner fills an empty slot with its time's or position's donor — a copy of the very donor just
    moved, one topic twice for the account. There the slot keeps the owner's mark instead (the planner refills only
    planner.SHORTAGE_ERROR; a post dragged onto it still goes there). Another day: the next donor of the base, as
    before. Owner 05.12 («почему у нас тут пусто? хотя на следующие дни доноры расставлены»): a post the week carried
    here from a passed slot (carry_over, planner._carried) is not its time's or position's donor — the slot is no repeat
    risk and takes the day's donor again (06.12: six slots of Alisa, Artem and Mark stood empty after their carried
    posts of 04.12 were dragged onto the Antons' empty 05.12). The caller holds the tick lock."""
    from network import accounts as account_store
    from network import planner
    carried = planner._carried(release, conn)   # before reopen: the slot still holds the carried donor
    reopen(release, None, donor_status=None, conn=conn)
    if release['kind'] == 'video' and account_store.same_donor(release['date']) and not carried:
        registry.set_release(release['id'], conn=conn, error=MOVED_NOTE)
        return True
    return False


# owner 02.12 «мы остановили пока что производство и я просил сделать так чтобы доноры которые не были использованы
# переставлялись на следующие»: the passed slot's note after its donor went on (carry_over)
CARRIED_NOTE = 'ролик не собран к выходу — донор перенесён на {when}'


def _free_place(release):
    """An empty slot a carried donor may take: no donor, not out, not a day the owner skipped on purpose."""
    return (release['state'] == 'skipped' and not release['donor_id']
            and 'пропущен' not in (release.get('error') or ''))


def _next_place(a, at, conn=None):
    """The account's next empty slot of A's format after `at` where A's donor fits the day as the planner keeps it (one
    donor a time: not twice for the account that day, not two accounts at one time); None — nothing empty ahead."""
    from network import planner
    base = planner._base(registry.get_donor(a['donor_id'], conn))
    ahead = [r for r in registry.releases(account=a['account'], kind=a['kind'], states='skipped',
                                          since=common.msk_date(at), conn=conn)
             if _free_place(r) and common.parse(r['slot_at']) > at]
    for b in sorted(ahead, key=lambda r: (common.parse(r['slot_at']), r['id'])):
        when = common.parse(b['slot_at'])
        if not any(r['id'] != a['id'] and r['donor_id'] and r['state'] not in ('skipped', 'failed')
                   and (r['account'] == b['account'] or common.parse(r['slot_at']) == when)
                   and planner._base(registry.get_donor(r['donor_id'], conn)) == base
                   for r in registry.releases(date=b['date'], kind=b['kind'], conn=conn)):
            return b
    return None


def carry_over(now=None):
    """Owner 02.12 «мы остановили пока что производство и я просил сделать так чтобы доноры которые не были использованы
    переставлялись на следующие»: a video post still planned when its slot comes (nothing was made — the autopilot off,
    the production stopped, no free Claude account) does not burn its donor. The donor goes on to the account's next
    empty slot ahead (_next_place: a day with no donor, a place the owner emptied; never a day he skipped), as the
    panel's move puts it; the passed slot keeps CARRIED_NOTE and stays empty. The planner does not spread a carried
    donor to the other accounts of that day (kv carried:<release>, planner._carried): they had its topic already.
    Nothing empty ahead: the post stays where it is (free_slots ends it the next day, as before). A failed order is
    not carried: its card has «Переделать». Root, donor_feed.week (the hourly net-plan, every net-week) -> [(from, to)]."""
    from network import accounts as account_store
    at = common.parse(now) if now is not None else common.now()
    since = (dt.date.fromisoformat(common.msk_date(at)) - dt.timedelta(days=1)).isoformat()
    live = {c.get('id') for c in account_store.active() if c.get('status') in ('pilot', 'live')}
    late = [r for r in registry.releases(states='planned', kind='video', since=since)
            if r['donor_id'] and r['account'] in live and common.parse(r['slot_at']) <= at]
    moved = []
    if not late:
        return moved
    with common.lock('tick', wait=True):
        for item in late:
            a = registry.get_release(item['id'])
            if a is None or a['state'] != 'planned' or a['donor_id'] != item['donor_id']:
                continue
            if _next_place(a, at) is None:
                registry.emit('plan_carry_stuck', f'{_label(a)} {common.msk(a["slot_at"])[-5:]}: ролик не собран к '
                              'выходу, а свободных мест впереди нет — донор остался на прошедшем слоте', level='warn',
                              account=a['account'], release_id=a['id'],
                              dedup=f'plan_carry_stuck:{a["id"]}:{a["donor_id"]}')
                continue
            retired = _retire(a)   # a planned post has no order yet; a leftover one goes to its mode's trash
            with registry.tx() as conn:
                b = _next_place(a, at, conn)
                donor = registry.get_donor(a['donor_id'], conn)
                if b is None or donor is None:
                    continue
                _place(b, donor, conn)
                registry.kv_set(f'carried:{b["id"]}', donor['id'], conn)
                reopen(a, None, donor_status=None, conn=conn)
                registry.set_release(a['id'], conn=conn, error=CARRIED_NOTE.format(when=common.msk(b['slot_at'])))
                registry.emit('plan_carried', f'{_label(a)} {common.msk(a["slot_at"])[-5:]} не собран к выходу — донор '
                              f'перенесён на следующее свободное место, {common.msk(b["slot_at"])}',
                              account=a['account'], release_id=a['id'], conn=conn, to=b['id'], donor_id=donor['id'],
                              order=retired)
            moved.append((a['id'], b['id']))
    return moved


def _place(release, donor, conn):
    """The slot takes this donor afresh as a planned post of its own format; a started one gets a fresh order slug."""
    rid = release['id']
    started = release['state'] not in ('planned', 'skipped')
    slug = _next_slug(rid, conn) if started else release.get('order_slug')
    registry.set_release(rid, conn=conn, state='planned', donor_id=donor['id'], error=None, order_slug=slug, out=None,
                         prepared=None, topic=donor['topic'], tools=donor['tools'] or [], attempts=0)
    registry.set_donor(donor['id'], conn=conn, kind=release['kind'], status='used', used_by=rid)
    _clear(rid, conn)


def _swap_problem(a, b, item, today):
    """None — fine; 'stale' — the posts changed since; else the reason it is refused."""
    if a is None or b is None or a['donor_id'] != item.get('a_donor') or b['donor_id'] != item.get('b_donor') \
            or not a['donor_id']:
        return 'stale'
    if a['state'] not in REMOVABLE or (b['donor_id'] and b['state'] not in REMOVABLE):
        return 'уже выкладывается или вышел'
    if not b['donor_id'] and b['state'] != 'skipped':
        return 'слот занят'
    if min(a['date'], b['date']) < today:
        return 'день прошёл'
    donors = [registry.get_donor(r['donor_id']) for r in (a, b) if r['donor_id']]
    if any(d is None for d in donors):
        return 'stale'
    if not fits(donors[0], b['kind']) or (len(donors) > 1 and not fits(donors[1], a['kind'])):
        return 'карусель из Instagram не станет роликом, а рилс — каруселью'
    return None


def _carries(a, b):
    """The swap keeps what is made: one account, one format, and a side made or being made."""
    return a['account'] == b['account'] and a['kind'] == b['kind'] and (
        a['state'] in CARRY or bool(b['donor_id'] and b['state'] in CARRY))


def _repath(value, old, new):
    """JSON text or a decoded value with the post's files under releases/<old>/ pointed at releases/<new>/."""
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    fixed = text.replace(f'/releases/{old}/', f'/releases/{new}/')
    return fixed if isinstance(value, str) else json.loads(fixed)


def _swap_folders(a_id, b_id):
    """releases/<a> ⇄ releases/<b> (either may be missing), the file paths inside the JSON files rewritten for their
    new place. The renames are all or nothing (a failure puts them back and raises); a file that cannot be rewritten
    keeps its old paths (the registry's prepared is what goes out). Symmetric: a second call puts everything back."""
    root = common.RELEASES
    pa, pb = root / a_id, root / b_id
    tmp = root / f'.{a_id}.swap-{time.time_ns()}'
    had_a, had_b = pa.exists(), pb.exists()
    plan = ([(pa, tmp)] if had_a else []) + ([(pb, pa)] if had_b else []) + ([(tmp, pb)] if had_a else [])
    done = []
    try:
        for src, dst in plan:
            os.rename(src, dst)
            done.append((src, dst))
    except OSError:
        for src, dst in reversed(done):
            os.rename(dst, src)
        raise
    for folder, old, new, had in ((pa, b_id, a_id, had_b), (pb, a_id, b_id, had_a)):
        if not had:
            continue
        for path in [*folder.glob('*.json'), *folder.glob('media/*.json')]:
            try:
                text = path.read_text(encoding='utf-8')
                fixed = _repath(text, old, new)
                if fixed != text:
                    with open(path, 'w', encoding='utf-8') as handle:   # in place: owner, mode and ACL stay
                        handle.write(fixed)
            except (OSError, UnicodeError):
                continue


def _move_approvals(moves):
    """{(release, donor): new release} — the owner's «Одобрить» goes with the made post."""
    if not moves:
        return
    with _locked():
        data = _data()
        changed = False
        for x in data.get('approve') if isinstance(data.get('approve'), list) else []:
            target = moves.get((x.get('release'), x.get('donor'))) if isinstance(x, dict) else None
            if target:
                x['release'], changed = target, True
        if changed:
            common.write_json(path(), data)


def _carry(a, b, key):
    """A ⇄ B (or A → the empty slot B) of one account and format. A side made or being made moves as it is: the release
    content (donor, order, video, captions…), its publication rows, the producer's note, its releases/<id> folder and
    the approval; the other side's donor is placed afresh as before (a failed order of it goes to the trash). The
    caller holds the tick lock."""
    keep_a, keep_b = a['state'] in CARRY, bool(b['donor_id'] and b['state'] in CARRY)
    retired = [x for x in (None if keep_a else _retire(a), None if keep_b or not b['donor_id'] else _retire(b)) if x]
    _swap_folders(a['id'], b['id'])
    try:
        with registry.tx() as conn:
            a_donor = registry.get_donor(a['donor_id'], conn)
            b_donor = registry.get_donor(b['donor_id'], conn) if b['donor_id'] else None
            for side, keep in ((a, keep_a), (b, keep_b)):
                if not keep:
                    registry.drop_publications(side['id'], conn=conn)
            # UNIQUE(release_id, platform, format): the rows step aside under a temporary id first
            moves = {src['id']: dst['id'] for src, dst, keep in ((a, b, keep_a), (b, a, keep_b)) if keep}
            rows = {src: [r['id'] for r in conn.execute('SELECT id FROM publications WHERE release_id=?', (src,))]
                    for src in moves}
            for src, ids in rows.items():
                conn.executemany('UPDATE publications SET release_id=? WHERE id=?', [(f'{src}.moving', i) for i in ids])
            for src, ids in rows.items():
                conn.executemany('UPDATE publications SET release_id=? WHERE id=?', [(moves[src], i) for i in ids])
            notes = {r['id']: registry.kv_get(f'producer:{r["id"]}', None, conn) for r in (a, b)}
            registry.kv_set(f'producer:{a["id"]}', notes[b['id']], conn)
            registry.kv_set(f'producer:{b["id"]}', notes[a['id']], conn)
            for src, dst, keep, donor in ((a, b, keep_a, a_donor), (b, a, keep_b, b_donor)):
                if keep:
                    fields = {f: src[f] for f in CONTENT}
                    fields['prepared'] = _repath(fields['prepared'], src['id'], dst['id'])
                    registry.set_release(dst['id'], conn=conn, **fields)
                    registry.set_donor(donor['id'], conn=conn, used_by=dst['id'])
                    registry.kv_set(f'producer_late:{dst["id"]}', False, conn)
                elif donor:
                    _place(dst, donor, conn)
            # moved onto an empty slot: A's slot takes the next donor of the base, or stays empty (_vacate)
            vacated = _vacate(a, conn) if not b_donor else False
            registry.kv_set(key, 'swapped', conn)
            made = 'сделанное переехало вместе с донором — заново не собираю' if keep_a and (keep_b or not b_donor) \
                else 'сделанное переехало вместе с донором, второй пост соберу в свою очередь'
            registry.emit('plan_swapped', f'{_label(a)} ⇄ {_label(b)}: поменялись местами, {made}' if b_donor
                          else f'{_label(a)} → {_label(b)}: {made}; '
                          + ('старое место оставлено пустым' if vacated else 'на старое место возьму следующего донора'),
                          account=a['account'], release_id=a['id'], conn=conn, orders=retired, carried=sorted(moves))
    except Exception:
        _swap_folders(a['id'], b['id'])   # the registry stayed as it was: the folders go back too
        raise
    _move_approvals({(src['id'], src['donor_id']): dst['id'] for src, dst, keep in ((a, b, keep_a), (b, a, keep_b))
                     if keep})


def _apply_swaps(out):
    today = common.msk_date()
    for item in swaps():
        key = f"plan:swapped:{item['a']}:{item.get('a_donor')}:{item['b']}:{item.get('b_donor')}"
        if registry.kv_get(key, False):
            continue
        a, b = registry.get_release(item['a']), registry.get_release(item['b'])
        problem = _swap_problem(a, b, item, today)
        if problem == 'stale':
            registry.kv_set(key, 'stale')
            out['stale'] += 1
            continue
        if problem:
            registry.kv_set(key, 'refused')
            out['refused'].append(item['a'])
            registry.emit('plan_swap_refused', f'{_label(a)} ⇄ {_label(b)}: {problem} — не переставляю', level='warn',
                          account=a['account'], release_id=a['id'], dedup=f'plan_swap_refused:{key}')
            continue
        if _carries(a, b):
            _carry(a, b, key)
            out['swapped'] += 1
            continue
        retired = [x for x in (_retire(a), _retire(b) if b['donor_id'] else None) if x]
        with registry.tx() as conn:
            a_donor = registry.get_donor(a['donor_id'], conn)
            b_donor = registry.get_donor(b['donor_id'], conn) if b['donor_id'] else None
            _place(b, a_donor, conn)
            vacated = False
            if b_donor:
                _place(a, b_donor, conn)
            else:   # moved: A's slot takes the next donor of the base (net-week plans it right after) or stays empty
                vacated = _vacate(a, conn)
            registry.kv_set(key, 'swapped', conn)
            registry.emit('plan_swapped', f'{_label(a)} ⇄ {_label(b)}: доноры поменялись местами — собираю заново'
                          if b_donor else f'{_label(a)} → {_label(b)}: донор переехал, '
                          + ('старое место оставлено пустым' if vacated else 'на старое место возьму следующего'),
                          account=a['account'], release_id=a['id'], conn=conn, orders=retired)
        out['swapped'] += 1


def _mode(args):
    try:
        result = subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding='utf-8', timeout=180)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _retire(release):
    """The removed post's order: stopped if it runs, then to its mode's trash (restorable there)."""
    slug, mode = release.get('order_slug'), release.get('order_mode')
    if not slug or mode not in ('carousel', 'own-broll'):
        return None
    root, binary = (common.CAROUSEL_JOBS, common.CAROUSEL_BIN) if mode == 'carousel' else (common.OBR_JOBS, common.OBR_BIN)
    if not (root / slug / 'job.json').is_file():
        return None
    if release['state'] in ('starting', 'producing'):
        _mode([binary, 'stop', slug])
    return {'slug': slug, 'trashed': _mode([binary, 'trash', slug])}


def _label(release):
    title = 'Карусель' if release['kind'] == 'carousel' else 'Ролик'
    return f'{title} {dt.date.fromisoformat(release["date"]):%d.%m} (@{release["account"]})'


def apply(now=None):
    """Root (net-week): the owner's «Убрать» and swaps -> {'removed', 'swapped', 'stale', 'refused'}. Under the tick
    lock: the producer and the publisher never see a post half taken back."""
    out = {'removed': 0, 'swapped': 0, 'stale': 0, 'refused': []}
    items = requests()
    if not items and not swaps() and not remakes():
        return out
    with common.lock('tick', wait=True):
        for item in items:
            key = f"plan:removed:{item['release']}:{item.get('donor')}"
            if registry.kv_get(key, False):
                continue
            release = registry.get_release(item['release'])
            if release is None or not release['donor_id'] or release['donor_id'] != item.get('donor'):
                registry.kv_set(key, 'stale')
                out['stale'] += 1
                continue
            if release['state'] not in REMOVABLE:
                registry.kv_set(key, 'refused')
                out['refused'].append(release['id'])
                registry.emit('plan_remove_refused', f'{_label(release)} уже выкладывается или вышел — не убираю',
                              level='warn', account=release['account'], release_id=release['id'],
                              dedup=f'plan_remove_refused:{key}')
                continue
            retired = _retire(release)
            with registry.tx() as conn:
                reopen(release, REMOVED_NOTE, conn=conn)
                registry.kv_set(key, 'removed', conn)
                registry.emit('plan_removed', f'{_label(release)} убран из контент-плана — собираю замену',
                              account=release['account'], release_id=release['id'], conn=conn,
                              donor_id=item.get('donor'), order=retired)
            out['removed'] += 1
        _apply_swaps(out)
        _apply_remakes(out)
    _after_remakes(out)
    return out
