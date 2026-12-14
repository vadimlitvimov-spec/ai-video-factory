"""Read-only projection of account-limit snapshots; never infer quota from tokens."""
import json
import math
import threading
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID


_cache = {}
_lock = threading.Lock()


def _stamp(value):
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError, AttributeError):
        return None


def records(root):
    """Small private sidecars only; no Codex prompts, auth cache or model requests."""
    root = Path(root)
    key = str(root)
    with _lock:
        saved = _cache.get(key)
        if saved and time.monotonic() - saved[0] < 10:
            return saved[1]
        result = []
        try:
            for folder in root.iterdir():
                if folder.is_symlink() or not folder.is_dir():
                    continue
                try:
                    job_id = str(UUID(folder.name))
                except ValueError:
                    continue
                for path in folder.glob('*.json'):
                    try:
                        if path.is_symlink() or path.stat().st_size > 128_000:
                            continue
                        value = json.loads(path.read_text(encoding='utf-8'))
                        if (value.get('schema_version') == 1 and value.get('job_id') == job_id
                                and UUID(value['id']) == UUID(path.stem)):
                            result.append(value)
                    except (OSError, ValueError, KeyError, TypeError, AttributeError):
                        continue
        except OSError:
            pass
        _cache[key] = (time.monotonic(), result)
        return result


def _buckets(snapshot):
    result = {}
    if not isinstance(snapshot, dict) or snapshot.get('status') != 'ok':
        return result
    for bucket in snapshot.get('buckets', []):
        try:
            value = bucket['used_percent']
            minutes = bucket['window_minutes']
            reset = bucket['resets_at']
            if (bucket.get('status') != 'ok' or isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or not 0 <= value <= 100
                    or not isinstance(minutes, int) or isinstance(minutes, bool) or minutes <= 0
                    or not isinstance(reset, (int, float)) or not math.isfinite(reset)):
                continue
            key = (str(bucket['limit_id']), minutes)
            # primary/secondary are positions, not the identity of the quota window.
            if key not in result:
                result[key] = bucket
        except (KeyError, TypeError):
            continue
    return result


def _interval(record):
    start = _stamp((record.get('before') or {}).get('observed_at')) or _stamp(record.get('started_at'))
    end = _stamp((record.get('after') or {}).get('observed_at')) or _stamp(record.get('ended_at'))
    return start, end


def summarize(all_records, job_id, expected_calls=0):
    """Keep accounts/windows separate; merge own overlapping measurements once."""
    own = {r.get('id'): r for r in all_records if r.get('job_id') == str(job_id)}
    if not own:
        return {'status': 'unmeasured', 'windows': [], 'calls': 0, 'measured_calls': 0,
                'note': 'Для этого выпуска замеры подписки не сохранены.'}
    groups = {}
    measured = set()
    unknown = False
    running = False
    for record in own.values():
        before, after = _buckets(record.get('before')), _buckets(record.get('after'))
        account = record.get('account_sha256')
        route = record.get('route') if record.get('route') in {'primary', 'secondary'} else 'unknown'
        start, end = _interval(record)
        active = (record.get('call_status') == 'running' and not record.get('ended_at')
                  and start is not None and time.time() - start < 900)
        running |= active
        if not before and not after:
            unknown = True
        for bucket_key in before.keys() | after.keys():
            key = (account, *bucket_key)
            group = groups.setdefault(key, {'segments': [], 'reasons': set(), 'routes': set()})
            group['routes'].add(route)
            reason = None
            first, last = before.get(bucket_key), after.get(bucket_key)
            if active:
                reason = 'measuring'
            elif not first or not last or not start or not end or end < start or not account:
                reason = 'missing_snapshot'
            elif record.get('account_changed'):
                reason = 'account_changed'
            elif (abs(first['resets_at'] - last['resets_at']) > 60
                  or first['used_percent'] > last['used_percent']
                  or start < first['resets_at'] <= end):
                reason = 'limit_reset'
            else:
                # The same account running another factory order cannot be charged
                # to both orders, even if the other call's final snapshot is missing.
                for other in all_records:
                    identities = (other.get('account_sha256'), other.get('account_sha256_after'))
                    if other.get('job_id') == str(job_id) or account not in identities:
                        continue
                    other_start, other_end = _interval(other)
                    if other_start is not None and max(start, other_start) < min(end, other_end or other_start + 900):
                        reason = 'concurrent_orders'
                        break
            if reason:
                group['reasons'].add(reason)
                unknown = True
            else:
                group['segments'].append((start, end, first, last, record['id']))
    windows = []
    accounts = sorted({k[0] for k in groups if k[0]})
    for (account, limit_id, minutes), group in groups.items():
        route = next(iter(group['routes'])) if len(group['routes']) == 1 else 'unknown'
        clusters = []
        for segment in sorted(group['segments'], key=lambda s: (s[0], s[1])):
            observations = [(segment[0], segment[2]), (segment[1], segment[3])]
            if clusters and segment[0] < clusters[-1][1]:
                previous = clusters[-1]
                previous[5].extend(observations)
                previous[6].add(segment[4])
                if segment[1] > previous[1]:
                    previous[1], previous[3] = segment[1], segment[3]
            else:
                clusters.append([*segment[:4], True, observations, {segment[4]}])
        for cluster in clusters:
            # Include nested calls: their readings can contradict the outer
            # interval even when each individual before/after pair increases.
            observations = sorted(cluster[5], key=lambda item: item[0])
            reset = observations[0][1]['resets_at']
            inconsistent = any(abs(bucket['resets_at'] - reset) > 60 for _, bucket in observations)
            for earlier, later in zip(observations, observations[1:]):
                first_value, last_value = earlier[1]['used_percent'], later[1]['used_percent']
                if first_value > last_value or (earlier[0] == later[0] and first_value != last_value):
                    inconsistent = True
            if inconsistent:
                group['reasons'].add('limit_reset')
                cluster[4] = False
        good = [s for s in clusters if s[4]]
        for cluster in good:
            measured.update(cluster[6])
        value = sum(s[3]['used_percent'] - s[2]['used_percent'] for s in good) if good else None
        # No decimal places are invented. A rounded unchanged counter is not
        # proof of a free model call: show below the provider's 1% precision.
        below = value == 0 and all(float(s[i]['used_percent']).is_integer() for s in good for i in (2, 3))
        # With multiple distinct observations, every rounded interval may hide
        # a fraction. Do not mislabel an accumulated 0 as necessarily <1%.
        precision = len(good) if below else 1
        names = {'primary': 'Основной аккаунт', 'secondary': 'Резервный аккаунт', 'unknown': 'Аккаунт Codex'}
        same_route_accounts = {k[0] for k, g in groups.items() if route in g['routes']}
        account_label = names[route]
        if len(same_route_accounts) > 1 and account in accounts:
            account_label += ' · ' + str(accounts.index(account) + 1)
        windows.append({'route': route, 'limit_id': limit_id, 'window_minutes': minutes,
                        'percent': round(value, 6) if value is not None else None,
                        'status': 'unavailable' if value is None else 'partial' if group['reasons'] else 'measured',
                        'below_precision': below, 'precision_percent': precision, 'account_label': account_label,
                        'no_visible_change': value == 0 and not below,
                        'reason': ','.join(sorted(group['reasons'])) or None})
    partial = unknown or expected_calls > len(own) or any(g['reasons'] for g in groups.values())
    status = 'measuring' if running else 'partial' if partial else 'measured'
    windows.sort(key=lambda w: (w['route'], w['limit_id'], -w['window_minutes']))
    note = 'Оценка по лимиту аккаунта. Другая работа в этом аккаунте тоже может влиять на расход.'
    if any('concurrent_orders' in (w['reason'] or '') for w in windows):
        note = 'Одновременно шёл другой заказ в том же аккаунте: общий расход нельзя достоверно разделить.'
    elif partial:
        note = 'Учтена только часть запросов: есть пропуски замеров или обновление лимита. ' + note
    return {'status': status, 'windows': windows, 'calls': len(own), 'measured_calls': len(measured), 'note': note}
