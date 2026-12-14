"""Plan the network's day from picked donors, then reserves, without changing existing orders.

Owner 2026-10-11/12: one donor once across the network, a carousel at 12:00 and a video at 18:00 Moscow time
per active account; different topics/tools within a day. The 05:00 planner assigns all carousels before videos.
A shortage can be filled on the next run. Unconnected platforms still get orders; the publisher holds them.
Owner 2026-10-23: the accounts take turns at the best donor (the order shifts by the date, the video by one more);
a strong donor's variant (<id>#v2) goes only to another account on a later day (registry.variant_blocked).
Owner 2026-11-06 «на все 5 аватаров»: the copies (#v2, #v3…) of a donor he chose — one a day, each to an account
without one, offered before the day's other donors.
Owner 2026-10-24: «один день карусель, один день видео» — with config alternate an account gets one format a day
(accounts.day_kinds); a planned release of the other format is removed by donor_feed.free_slots.
Owner 2026-11-26 «1 донор на все аккаунты на одно время… с послезавтра» (config same_donor_from): from that date the
videos of one time take one donor — the donor itself and its copies (_same_donor_times).
Owner 2026-11-28 «ранжировку… в 9 утра на алисе тема 1 артем тема 2 лиза тема 3, потом в 12 часов алиса тема 3 артем
тема 1 лиза тема 2 и тд» (config rotate_topics_from): the day's donors go round — at one time every account has another
one, at the next time each donor moves on to the next account (_rotated_times).
"""
import argparse
import collections
import datetime as dt

from network import accounts as account_store
from network import common, registry

SHORTAGE_ERROR = 'Нет подходящего донора на день.'
SAME_DONOR_NOTE = 'копия «Один донор на все аккаунты в одно время»'


def _date(value):
    try:
        parsed = dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError('Дата должна быть в формате ГГГГ-ММ-ДД.') from None
    if parsed.isoformat() != value:
        raise ValueError('Дата должна быть в формате ГГГГ-ММ-ДД.')
    return value


def plan(date, now=None, accounts=None, quiet=False) -> list[dict]:
    """Assign donors in card order in one transaction; return every release of the day. quiet: no shortage events
    (donor_feed.week plans days ahead and warns once for the week)."""
    date = _date(date)
    now = common.parse(now) if now is not None else common.now()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('Время запуска должно содержать часовой пояс.')
    cards = account_store.active() if accounts is None else list(accounts)
    config = common.config()

    # Topics is built separately; importing the planner itself does not require it.
    from network import topics

    with registry.tx() as conn:
        active = []
        for card in cards:
            if card.get('status') not in ('pilot', 'live'):
                continue
            timezone = card.get('timezone', 'Europe/Moscow')
            if timezone != 'Europe/Moscow':
                registry.emit(
                    'planner_error', f'{card["id"]}: часовой пояс {timezone} не поддерживается; аккаунт пропущен.',
                    level='error', account=card['id'], dedup=f'planner_timezone:{date}:{card["id"]}',
                    conn=conn, date=date, timezone=timezone,
                )
                continue
            active.append(card)

        for kind in common.KINDS:
            donors = registry.donors(status='picked', kind=kind, picked_for=date, conn=conn)
            donors += registry.donors(status='reserve', kind=kind, picked_for=date, conn=conn)
            # owner 2026-10-23: the best donor goes to a different account every day, and the day's carousel and video
            # leaders to different accounts — no account lives on the leftovers
            order = list(active)
            if order:
                shift = (dt.date.fromisoformat(date).toordinal() + common.KINDS.index(kind)) % len(order)
                order = order[shift:] + order[:shift]
            pain_order = [a for a in (config.get('pain_order') or []) if isinstance(a, str)]
            if kind == 'video' and pain_order:
                # owner 05.11 («вноси все по шагам»): the strongest pain of the day goes to the accounts in config
                # pain_order (Vera and Liza had the hits; Dasha — a week of pain only as a test); the rest keep the turn
                def pain_key(donor):
                    try:
                        return -int((donor.get('card') or {}).get('pain') or 0), -float(donor.get('score') or 0)
                    except (TypeError, ValueError):
                        return 0, 0
                picked = [d for d in donors if d['status'] == 'picked']
                donors = sorted(picked, key=pain_key) + [d for d in donors if d['status'] != 'picked']
                order = ([c for a in pain_order for c in order if c['id'] == a]
                         + [c for c in order if c['id'] not in pain_order])
            # owner 06.11 «на все 5 аватаров»: the chosen donor (or its copy) is offered first — the first account in the
            # turn without a copy takes it (registry.variant_blocked), so it never waits for the one it cannot go to
            donors.sort(key=lambda d: d['status'] != 'picked' or not (d.get('card') or {}).get('everywhere'))
            if kind == 'video' and account_store.same_donor(date):   # owner 26.11: one donor a time on all accounts
                # owner 28.11 «ранжировку»: the day's donors go round the accounts time by time (rotate_topics)
                fill = _rotated_times if account_store.rotate_topics(date) else _same_donor_times
                fill(date, kind, order, donors, now, config, conn, quiet)
                continue
            # owner 2026-11-20 «три ролика… в 16 18 и 20»: an account may have several slots a day (accounts.times);
            # the accounts take the day's donors round by round — every account's first slot, then the second…
            day = [(card, account_store.slots(card, kind, date)) for card in order
                   if kind in account_store.day_kinds(card, date)]   # owner 24.10: a carousel day, a video day
            rounds = [(card, slot) for n in range(max((len(s) for _, s in day), default=0))
                      for card, s in day if n < len(s) for slot in (s[n],)]
            for card, (index, hhmm, release_id) in rounds:
                existing = registry.get_release(release_id, conn=conn)
                planned_at = common.at_msk(date, hhmm)
                if (existing and existing['state'] in ('planned', 'skipped')
                        and common.parse(existing['slot_at']) != planned_at
                        and account_store.table_times(card, kind, date) is not None):
                    # not started yet: the slot follows config video_times (a card's own new hour moves nothing)
                    registry.set_release(release_id, conn=conn, slot_at=common.iso(planned_at))
                    existing = registry.get_release(release_id, conn=conn)
                if existing and not (
                    existing['state'] == 'skipped' and not existing['donor_id']
                    and existing['error'] == SHORTAGE_ERROR
                ):
                    continue

                if existing:
                    slot_at = common.parse(existing['slot_at'])
                    start_at = max(common.parse(existing['start_at']), now)
                else:
                    slot_at = planned_at
                    start_at = max(slot_at - dt.timedelta(minutes=config['lead_minutes'][kind]), now)

                selected = None
                for donor in donors:
                    if registry.donor_used(donor['id'], conn=conn):
                        continue
                    if registry.variant_blocked(donor, card['id'], date, conn=conn):
                        continue
                    if topics.conflicts(card['id'], date, kind, donor['topic'], donor['tools'], conn=conn,
                                        release_id=release_id):
                        continue
                    selected = donor
                    break

                if selected is None:
                    if existing:
                        continue
                    registry.add_release({
                        'id': release_id, 'date': date, 'account': card['id'], 'kind': kind,
                        'slot_at': common.iso(slot_at), 'start_at': common.iso(start_at),
                        'order_mode': 'carousel' if kind == 'carousel' else 'own-broll',
                        'state': 'skipped', 'error': SHORTAGE_ERROR,
                    }, conn=conn)
                    if quiet:
                        continue
                    label = ('карусель' if kind == 'carousel' else 'ролик') + f' {hhmm}'
                    registry.emit(
                        'donor_shortage', f'{date}, {card["id"]}: пропущен выпуск «{label}» — нет подходящего донора.',
                        level='warn', account=card['id'], release_id=release_id,
                        dedup=f'donor_shortage:{release_id}', conn=conn, date=date, release_kind=kind,
                    )
                    continue

                fields = {
                    'donor_id': selected['id'], 'topic': selected['topic'], 'tools': selected['tools'],
                    'state': 'planned', 'error': None, 'start_at': common.iso(start_at),
                }
                if existing:
                    registry.set_release(release_id, conn=conn, **fields)
                else:
                    registry.add_release({
                        'id': release_id, 'date': date, 'account': card['id'], 'kind': kind,
                        'slot_at': common.iso(slot_at),
                        'order_mode': 'carousel' if kind == 'carousel' else 'own-broll', **fields,
                    }, conn=conn)
                registry.set_donor(selected['id'], status='used', used_by=release_id, conn=conn)

        releases = registry.releases(date=date, conn=conn)
        snapshot = [
            {**release, 'slot_msk': common.msk(release['slot_at']), 'start_msk': common.msk(release['start_at'])}
            for release in releases
        ]
        # Write last, under the same writer transaction; a file error rolls back the assignments.
        common.write_json(common.PLANS / f'{date}.json', snapshot)
    return releases


def _base(donor):
    return ((donor or {}).get('card') or {}).get('variant_of') or (donor or {}).get('id')


def _shortage(release):
    return release['state'] == 'skipped' and not release['donor_id'] and release['error'] == SHORTAGE_ERROR


def _carried(release, conn=None):
    """Owner 02.12 (content_plan.carry_over): a donor carried here from a passed slot that was not made — the account's
    own, not the day's time or position donor; the planner copies it to no one (the others had its topic already)."""
    return bool(release and release['donor_id']) and registry.kv_get(
        f'carried:{release["id"]}', None, conn) == release['donor_id']


def _taken_back(base, release_id, conn):
    """The owner took this donor (or a copy of it) off this very slot («Убрать», content_plan.REMOVED_NOTE)."""
    from network import content_plan
    prefix = base + '#v'
    return bool(registry._select(
        conn, 'SELECT 1 FROM donors WHERE (id=? OR substr(id, 1, ?)=?) AND used_by=? AND note=? LIMIT 1',
        (base, len(prefix), prefix, release_id, content_plan.REMOVED_NOTE)))


def _copy(base, release_id, date, conn):
    """One more copy <base>#vN of a time's donor for one more account's slot: the same video, topic and tools; the
    brief's «Вариант донора» (topics._variant_lines) asks for another hook and order."""
    from network import donor_feed
    donor = registry.get_donor(base, conn)
    numbers = [int(i.rsplit('#v', 1)[1]) for i in donor_feed.copy_ids(base, conn)]
    copy = f'{base}#v{max(numbers, default=1) + 1}'
    card = {k: v for k, v in (donor.get('card') or {}).items() if k != 'everywhere'}
    registry.upsert_donor({**{k: donor.get(k) for k in registry.DONOR_REFRESH}, 'id': copy, 'note': SAME_DONOR_NOTE},
                          conn=conn)
    registry.set_donor(copy, conn=conn, status='used', used_by=release_id, picked_for=date,
                       screened_at=donor.get('screened_at') or common.iso(), verdict=donor.get('verdict'),
                       score=float(donor.get('score') or 0) - 0.5, topic=donor.get('topic'),
                       tools=donor.get('tools') or [], card={**card, 'variant_of': base, 'same_time': True})
    return registry.get_donor(copy, conn)


def _same_donor_times(date, kind, order, donors, now, config, conn, quiet):
    """Owner 2026-11-26 «1 донор на все аккаунты на одно время… надо на день 5 крутых донорских видео… с послезавтра»
    (config same_donor_from): every account's video at one time takes one donor — the first account in the turn the
    donor itself, each other account a copy <id>#vN (its brief's «Вариант донора»: another hook, the hooks made so far
    not repeated). An empty slot of a time that has its donor gets a copy of it, unless the owner took that donor off
    this very slot («Убрать»: the slot stays empty; taken off every account, the time takes the next donor). A time
    with no donor takes the day's next picked one (the pain and score order above). The 14-day tool rule
    (topics.conflicts) is not asked here: the donor goes to every account at once (owner 19.11 «одна тема на всех»)."""
    groups = {}
    for card in order:
        if kind in account_store.day_kinds(card, date):
            for _, hhmm, release_id in account_store.slots(card, kind, date):
                groups.setdefault(hhmm, []).append((card, release_id))
    fresh = [d for d in donors if not (d.get('card') or {}).get('variant_of')]
    for hhmm in sorted(groups):
        planned_at = common.at_msk(date, hhmm)
        rows = []
        for card, release_id in groups[hhmm]:
            existing = registry.get_release(release_id, conn=conn)
            if (existing and existing['state'] in ('planned', 'skipped')
                    and common.parse(existing['slot_at']) != planned_at
                    and account_store.table_times(card, kind, date) is not None):
                registry.set_release(release_id, conn=conn, slot_at=common.iso(planned_at))
                existing = registry.get_release(release_id, conn=conn)
            rows.append((card, release_id, existing))
        todo = [(card, rid, r) for card, rid, r in rows if r is None or _shortage(r)]
        if not todo:
            continue
        held = collections.Counter(
            b for b in (_base(registry.get_donor(r['donor_id'], conn)) for _, _, r in rows
                        if r and r['donor_id'] and r['state'] not in ('skipped', 'failed')
                        and not _carried(r, conn)) if b)
        base = held.most_common(1)[0][0] if held else next(
            (d['id'] for d in fresh if not registry.donor_used(d['id'], conn=conn)), None)
        source = registry.get_donor(base, conn) if base else None
        if source is not None and source['status'] == 'rejected':
            source = None   # deleted from the base or not passed: its posts made stay, its empty slots too
        for card, release_id, existing in todo:
            donor = None
            if source is not None and not _taken_back(base, release_id, conn):
                donor = source if not registry.donor_used(base, conn=conn) else _copy(base, release_id, date, conn)
            _fill(card, release_id, hhmm, existing, donor, date, kind, planned_at, now, config, conn, quiet)


def _fill(card, release_id, hhmm, existing, donor, date, kind, planned_at, now, config, conn, quiet):
    """One video slot of a day of one donor a time takes the donor; None — the slot stays empty (a new one is added
    as skipped «Нет подходящего донора» and warned about unless quiet)."""
    if existing:
        slot_at = common.parse(existing['slot_at'])
        start_at = max(common.parse(existing['start_at']), now)
    else:
        slot_at = planned_at
        start_at = max(slot_at - dt.timedelta(minutes=config['lead_minutes'][kind]), now)
    if donor is None:
        if existing:
            return
        registry.add_release({
            'id': release_id, 'date': date, 'account': card['id'], 'kind': kind,
            'slot_at': common.iso(slot_at), 'start_at': common.iso(start_at),
            'order_mode': 'own-broll', 'state': 'skipped', 'error': SHORTAGE_ERROR,
        }, conn=conn)
        if not quiet:
            registry.emit(
                'donor_shortage', f'{date}, {card["id"]}: пропущен выпуск «ролик {hhmm}» — нет подходящего донора.',
                level='warn', account=card['id'], release_id=release_id,
                dedup=f'donor_shortage:{release_id}', conn=conn, date=date, release_kind=kind,
            )
        return
    fields = {
        'donor_id': donor['id'], 'topic': donor['topic'], 'tools': donor['tools'],
        'state': 'planned', 'error': None, 'start_at': common.iso(start_at),
    }
    if existing:
        registry.set_release(release_id, conn=conn, **fields)
    else:
        registry.add_release({
            'id': release_id, 'date': date, 'account': card['id'], 'kind': kind,
            'slot_at': common.iso(slot_at), 'order_mode': 'own-broll', **fields,
        }, conn=conn)
    registry.set_donor(donor['id'], status='used', used_by=release_id, conn=conn)


def rotation_cells(date, kind, cards):
    """Owner 2026-11-28 «ранжировку… в 9 утра на алисе тема 1 артем тема 2 лиза тема 3, потом в 12 часов алиса тема 3
    артем тема 1 лиза тема 2 и тд» (accounts.rotate_topics): ([(card, 'HH:MM', release id, position)], positions) of
    the day's slots of a kind. The accounts stand in config rotate_order (the others after them by id), the times in
    order; account i at time j takes position (i - j) mod n, n = max(accounts, times) — the day's donors: a donor
    moves on to the next account at the next time, no account gets one donor twice a day, no two accounts one donor at
    one time."""
    names = [a for a in (common.config().get('rotate_order') or []) if isinstance(a, str)]
    rank = {a: n for n, a in enumerate(names)}
    day = [(card, account_store.slots(card, kind, date)) for card in cards
           if kind in account_store.day_kinds(card, date)]
    day = sorted([(card, s) for card, s in day if s],
                 key=lambda item: (rank.get(item[0]['id'], len(rank)), item[0]['id']))
    times = sorted({hhmm for _, s in day for _, hhmm, _ in s})
    size = max(len(day), len(times))
    cells = [(card, hhmm, release_id, (n - times.index(hhmm)) % size)
             for n, (card, s) in enumerate(day) for _, hhmm, release_id in s]
    return cells, size


def open_positions(rows, date, kind='video'):
    """Owner 28.11 (accounts.rotate_topics): how many donors the day still needs — its positions (rotation_cells) with
    an empty slot and no donor in any slot (an empty slot of a position that has its donor is the planner's copy, or
    the owner's «Убрать»)."""
    cards = [c for c in account_store.active() if c.get('status') in ('pilot', 'live')]
    where = {release_id: position for _, _, release_id, position in rotation_cells(date, kind, cards)[0]}
    held = {where.get(r['id']) for r in rows if r['kind'] == kind and r['donor_id'] and not _carried(r)}
    empty = {where.get(r['id']) for r in rows if r['kind'] == kind and _shortage(r)}
    return len(empty - held - {None})


def _rotated_times(date, kind, order, donors, now, config, conn, quiet):
    """Owner 2026-11-28 «ранжировку… в 9 утра на алисе тема 1 артем тема 2 лиза тема 3, потом в 12 часов алиса тема 3
    артем тема 1 лиза тема 2 и тд» (accounts.rotate_topics): the day's donors stand in positions (rotation_cells), a slot
    takes the donor of its position — the donor itself in the first slot, a copy <id>#vN in the others (its brief's
    «Вариант донора», as on a day of one donor a time). A position's donor is the one its slots already hold; one with
    none takes the day's next picked donor not on the day yet (the pain and score order above). «Убрать» on a slot
    keeps it empty; taken off every slot of the position (or deleted from the base) — the position takes the next
    donor. A donor the account already has that day, or another account at that time, never goes into the slot. The
    14-day tool rule (topics.conflicts) is not asked, as on a day of one donor a time."""
    cells, _ = rotation_cells(date, kind, order)
    rows = []
    for card, hhmm, release_id, position in cells:
        planned_at = common.at_msk(date, hhmm)
        existing = registry.get_release(release_id, conn=conn)
        if (existing and existing['state'] in ('planned', 'skipped')
                and common.parse(existing['slot_at']) != planned_at
                and account_store.table_times(card, kind, date) is not None):
            registry.set_release(release_id, conn=conn, slot_at=common.iso(planned_at))
            existing = registry.get_release(release_id, conn=conn)
        rows.append((card, hhmm, release_id, position, planned_at, existing))
    todo = [row for row in rows if row[5] is None or _shortage(row[5])]
    if not todo:
        return
    votes = collections.defaultdict(collections.Counter)
    mine, at_time = collections.defaultdict(set), collections.defaultdict(set)
    for card, hhmm, _, position, _, existing in rows:
        if existing and existing['donor_id'] and existing['state'] not in ('skipped', 'failed'):
            base = _base(registry.get_donor(existing['donor_id'], conn))
            if base:
                if not _carried(existing, conn):   # owner 02.12: a carried donor is not its position's donor
                    votes[position][base] += 1
                mine[card['id']].add(base)
                at_time[hhmm].add(base)
    lineup = {position: count.most_common(1)[0][0] for position, count in votes.items()}
    on_day = set(lineup.values()) | {base for bases in mine.values() for base in bases}
    fresh = [d for d in donors if not (d.get('card') or {}).get('variant_of')]
    for position in sorted({row[3] for row in todo} - set(lineup)):
        base = next((d['id'] for d in fresh if d['id'] not in on_day and not registry.donor_used(d['id'], conn=conn)),
                    None)
        if base is None:
            break
        lineup[position] = base
        on_day.add(base)
    for card, hhmm, release_id, position, planned_at, existing in sorted(todo, key=lambda row: row[1]):
        base = lineup.get(position)
        source = registry.get_donor(base, conn) if base else None
        if source is not None and source['status'] == 'rejected':
            source = None   # deleted from the base or not passed: its posts made stay, its empty slots too
        donor = None
        if (source is not None and not _taken_back(base, release_id, conn)
                and base not in mine[card['id']] and base not in at_time[hhmm]):
            donor = source if not registry.donor_used(base, conn=conn) else _copy(base, release_id, date, conn)
            mine[card['id']].add(base)
            at_time[hhmm].add(base)
        _fill(card, release_id, hhmm, existing, donor, date, kind, planned_at, now, config, conn, quiet)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='net plan', description='План выпусков на день.')
    parser.add_argument('--date', help='Дата по Москве, ГГГГ-ММ-ДД.')
    args = parser.parse_args(argv)
    date = args.date if args.date is not None else common.msk_date()
    try:
        releases = plan(date)
    except ValueError as exc:
        return common.say({'ok': False, 'error': str(exc)}, code=2)
    return common.say({
        'date': date, 'planned': sum(r['state'] == 'planned' for r in releases),
        'skipped': sum(r['state'] == 'skipped' for r in releases), 'releases': releases,
    })


if __name__ == '__main__':
    raise SystemExit(main())
