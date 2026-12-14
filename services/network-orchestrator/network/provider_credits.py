"""Watch provider balances and the Windows speech worker for the account network.

Owner 2026-10-11: warn before HeyGen/ElevenLabs run out; report a silent voice
worker only when speech is waiting. ElevenLabs is queried exclusively on the PC.
"""
import base64
import datetime as dt
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

from network import common, registry


def _dict(path):
    value = common.read_json(path, {})
    return value if isinstance(value, dict) else {}


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
        return value if math.isfinite(value) and value >= 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def _time(value):
    try:
        return common.parse(value) if value else None
    except (ValueError, TypeError, OverflowError):
        return None


def _mtime(path):
    try:
        return dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc)
    except (OSError, ValueError, OverflowError):
        return None


def _takes(path):
    values = _dict(path).get('takes', [])
    return [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []


def _bridge_path(identifier):
    if isinstance(identifier, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', identifier):
        return common.VOICE_BRIDGE / identifier / 'manifest.json'
    return None


def heygen_whoami():
    """Delegate authentication to the existing read-only client."""
    command = [sys.executable, str(common.OBR_CODE / 'tools' / 'heygen.py'), 'whoami']
    # OAuth refresh must keep the existing factory-owned credentials usable.
    if os.geteuid() == 0:
        command = ['runuser', '-u', 'factory', '--', *command]
    process = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
    if process.returncode:
        raise ValueError('heygen_unavailable')
    value = json.loads(process.stdout)
    if not isinstance(value, dict) or value.get('ok') is False:
        raise ValueError('heygen_unavailable')
    return value


def _heygen_remaining(value):
    data = value.get('data', value)
    if not isinstance(data, dict):
        return None
    subscription = data.get('subscription')
    if isinstance(subscription, dict):
        pools = subscription.get('credits', {})
        if isinstance(pools, dict):
            premium = pools.get('premium_credits', {})
            addon = pools.get('add_on_credits', {})
            remaining = _number(premium.get('remaining')) if isinstance(premium, dict) else None
            extra = _number(addon.get('remaining')) if isinstance(addon, dict) else None
            if remaining is not None:
                return remaining + (extra or 0)
    wallet = data.get('wallet')
    if isinstance(wallet, dict) and wallet.get('currency') == 'credits':
        return _number(wallet.get('remaining_balance'))
    for key in ('remaining_credits', 'credits_remaining', 'remaining'):
        if key in data:
            return _number(data[key])
    return None


def _heygen_plan(value):
    """Owner 2026-11-11 «когда закончится подписка»: тариф и день, когда обновятся кредиты подписки."""
    data = value.get('data', value) if isinstance(value, dict) else None
    subscription = data.get('subscription') if isinstance(data, dict) else None
    if not isinstance(subscription, dict):
        return {}
    pools = subscription.get('credits')
    premium = pools.get('premium_credits') if isinstance(pools, dict) else None
    reset = premium.get('resets_at') if isinstance(premium, dict) else None
    plan = subscription.get('plan')
    return {'plan': plan if isinstance(plan, str) and len(plan) <= 40 else None,
            'renews_at': reset if isinstance(reset, str) and _time(reset) else None}


def _heygen(stamp):
    cached = registry.kv_get('provider_credits:heygen', {})
    checked = _time(cached.get('checked_at')) if isinstance(cached, dict) else None
    if checked and 0 <= (stamp - checked).total_seconds() < 3600:
        return dict(cached)
    result = {'ok': False, 'remaining': None, 'unit': 'credits',
              'checked_at': common.iso(stamp)}
    # Persist the attempt before querying, including failures and interruptions.
    registry.kv_set('provider_credits:heygen', result)
    try:
        value = heygen_whoami()
        remaining = _heygen_remaining(value)
        result.update(_heygen_plan(value))   # owner 2026-11-11: тариф и дата для «Подписок» в панели
        if remaining is None:
            result['error'] = 'heygen_balance_unknown'
        else:
            result.update(ok=True, remaining=remaining)
    except Exception:
        result['error'] = 'heygen_unavailable'
    registry.kv_set('provider_credits:heygen', result)
    return result


def _usage(stamp):
    cutoff = stamp - dt.timedelta(days=7)
    avatars = characters = 0.0
    estimated = False
    unknown_avatars = 0
    waiting = set()
    seen_avatars = set()
    seen_voice = set()
    rate = _number(common.config().get('heygen_avatar_credits_per_minute', 7))
    for directory in sorted(common.OBR_JOBS.glob('*')):
        if not directory.is_dir():
            continue
        voices = _takes(directory / 'paid' / 'voice.json')
        for index, take in enumerate(voices):
            identifier = take.get('bridge_id')
            manifest_path = _bridge_path(identifier)
            manifest = _dict(manifest_path) if manifest_path else {}
            completed = take.get('state') == 'succeeded' or bool(manifest.get('result'))
            state = take.get('state', take.get('bridge_state_at_submit', 'queued'))
            if manifest_path and not completed and state not in ('cancelled', 'failed', 'needs_review', 'rejected'):
                waiting.add(identifier)
            if not completed:
                continue
            when = _time(take.get('completed_at') or take.get('requested_at'))
            if when is None or not cutoff <= when <= stamp:
                continue
            identity = identifier or (directory.name, index)
            if identity in seen_voice:
                continue
            seen_voice.add(identity)
            payload = manifest.get('payload', {})
            text = payload.get('text') if isinstance(payload, dict) else None
            count = _number(take.get('characters'))
            if isinstance(text, str):
                count = len(text)
            if count is None:
                # Only the current narration with the receipt's hash is trustworthy.
                text_path = directory / 'script' / 'narration.txt'
                try:
                    raw = text_path.read_bytes()
                    if hashlib.sha256(raw).hexdigest() == take.get('text_sha256'):
                        count = len(raw.decode('utf-8').strip())
                except (OSError, UnicodeError):
                    pass
            characters += count or 0
        for index, take in enumerate(_takes(directory / 'paid' / 'avatar.json')):
            when = _time(take.get('completed_at') or take.get('created_at'))
            if not when or not cutoff <= when <= stamp or take.get('state') in ('cancelled', 'failed'):
                continue
            if take.get('state') != 'succeeded' and not take.get('video_id'):
                continue
            identity = take.get('video_id') or take.get('call_id') or (directory.name, index)
            if identity in seen_avatars:
                continue
            seen_avatars.add(identity)
            cost = _number(take.get('credits'))
            if cost is None:
                seconds = _number(take.get('seconds'))
                if seconds is None:
                    voice = next((v for v in voices if v.get('audio_sha256') and
                                  v.get('audio_sha256') == take.get('audio_sha256')), {})
                    seconds = _number(voice.get('seconds'))
                if seconds is not None and rate is not None:
                    cost = seconds / 60 * rate
                    estimated = True
            if cost is None:
                unknown_avatars += 1
            else:
                avatars += cost
    return {'heygen': avatars / 7, 'elevenlabs': characters / 7,
            'estimated': estimated, 'unknown_avatars': unknown_avatars,
            'waiting_jobs': len(waiting)}


def _elevenlabs(stamp):
    value = _dict(common.VOICE_BRIDGE / 'subscription.json')
    count = value.get('character_count')
    limit = value.get('character_limit')
    valid = all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in (count, limit))
    reported = _time(value.get('reported_at') or value.get('observed_at'))
    fresh = reported is not None and 0 <= (stamp - reported).total_seconds() <= 7200
    reset = value.get('next_character_count_reset_unix')
    reset_valid = reset is None or (isinstance(reset, int) and not isinstance(reset, bool) and reset >= 0)
    expired = reset_valid and reset is not None and reset <= stamp.timestamp()
    return {'ok': bool(valid and fresh and reset_valid and not expired and
                       value.get('status', 'ok') == 'ok'),
            'remaining': max(0, limit - count) if valid else None,
            'limit': limit if valid else None, 'unit': 'characters',
            'reported_at': common.iso(reported) if reported else None,
            'next_character_count_reset_unix': reset if reset_valid else None}


def _worker(stamp, waiting):
    seen = []
    for name in ('catalog.json', 'subscription.json'):
        path = common.VOICE_BRIDGE / name
        value = _dict(path)
        # checked_at is a heartbeat even when ElevenLabs cannot be reached.
        when = _time(value.get('checked_at') or value.get('reported_at') or value.get('observed_at'))
        when = when or (_mtime(path) if value else None)
        if when and when <= stamp:
            seen.append(when)
    last = max(seen) if seen else None
    age = (stamp - last).total_seconds() / 60 if last else None
    return {'ok': age is not None and age <= 15,
            'last_seen': common.iso(last) if last else None,
            'age_minutes': round(age, 2) if age is not None else None,
            'waiting_jobs': waiting}


def _emit(kind, message, stamp, hours, level='warn', **data):
    key = 'provider_credits:event:' + kind
    with registry.tx() as conn:
        previous = _time(registry.kv_get(key, conn=conn))
        if previous and (stamp - previous).total_seconds() < hours * 3600:
            return
        # Rotating keys let notify's six-hour guard deliver the two-hour warning.
        dedup = kind + ':' + common.iso(stamp)
        registry.emit(kind, message, level=level, dedup=dedup, conn=conn, **data)
        registry.kv_set(key, common.iso(stamp), conn=conn)


# Owner 2026-11-11 «когда закончится подписка»: день продления или конца подписки ChatGPT у входов Codex.
CODEX_ROOT = Path('/var/lib/video-factory')
GPT_URL = 'https://chatgpt.com/backend-api/accounts/check/v4-2023-04-27'


def _claims(token):
    try:
        part = token.split('.')[1]
        value = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
        return value if isinstance(value, dict) else {}
    except (AttributeError, IndexError, ValueError, TypeError):
        return {}


def _text(value):
    return value if isinstance(value, str) and len(value) <= 64 else None


def _flag(value):
    return value if isinstance(value, bool) else None


def _gpt_check(token, account_id):
    """One read-only GET with the login's current access token; tokens are never refreshed or written here."""
    request = urllib.request.Request(GPT_URL, headers={
        'Authorization': 'Bearer ' + token, 'ChatGPT-Account-Id': account_id, 'Accept': 'application/json',
        'User-Agent': 'codex_cli_rs', 'originator': 'codex_cli_rs'})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read(1024 * 1024 + 1))
    accounts = data.get('accounts') if isinstance(data, dict) else None
    if not isinstance(accounts, dict) or not accounts:
        raise ValueError('gpt_no_accounts')
    entry = accounts.get(account_id) or accounts.get('default') or next(iter(accounts.values()))
    entitlement = entry.get('entitlement') or {}
    last = entry.get('last_active_subscription') or {}
    account = entry.get('account') or {}
    return {'plan': _text(account.get('plan_type')) or _text(entitlement.get('subscription_plan')),
            'active': _flag(entitlement.get('has_active_subscription')),
            'renews_at': _text(entitlement.get('renews_at')), 'expires_at': _text(entitlement.get('expires_at')),
            'cancels_at': _text(entitlement.get('cancels_at')), 'will_renew': _flag(last.get('will_renew')),
            'billing_period': _text(entitlement.get('billing_period')),
            'delinquent': _flag(entitlement.get('is_delinquent'))}


def _gpt(stamp):
    """ChatGPT subscriptions of the Codex logins (codex-*/auth.json), one entry per ChatGPT account.
    Cached 6 h (1 h after a failed request); an expired login keeps the dates of its last check."""
    key = 'provider_credits:gpt'
    cached = registry.kv_get(key, {})
    cached = cached if isinstance(cached, dict) else {}
    previous = [a for a in cached.get('accounts') or [] if isinstance(a, dict)]
    checked = _time(cached.get('checked_at'))
    ttl = 3600 if any(a.get('error') == 'gpt_unavailable' for a in previous) else 6 * 3600
    if checked and 0 <= (stamp - checked).total_seconds() < ttl:
        return previous
    # Persist the attempt before querying, like HeyGen: an interrupted check does not repeat every 5 minutes.
    registry.kv_set(key, {'checked_at': common.iso(stamp), 'accounts': previous})
    old = {a.get('id'): a for a in previous}
    logins = {}
    for path in sorted(CODEX_ROOT.glob('codex-*/auth.json')):
        try:
            if path.is_symlink() or path.stat().st_size > 65536:
                continue
            tokens = json.loads(path.read_text(encoding='utf-8')).get('tokens') or {}
            account_id, token = tokens.get('account_id'), tokens.get('access_token')
            if not isinstance(account_id, str) or not account_id or not isinstance(token, str):
                continue
        except (OSError, ValueError, AttributeError):
            continue
        ident = hashlib.sha256(account_id.encode()).hexdigest()[:12]
        email = _claims(tokens.get('id_token') or '').get('email')
        entry = logins.setdefault(ident, {'account_id': account_id, 'email': email if isinstance(email, str) else None,
                                          'logins': [], 'token': None, 'expires': 0})
        entry['logins'].append(path.parent.name)
        expires = _number(_claims(token).get('exp')) or 0
        if expires > entry['expires']:
            entry.update(token=token, expires=expires)
    result = []
    for ident, entry in logins.items():
        row = {'id': ident, 'email': entry['email'], 'logins': sorted(entry['logins'])}
        earlier = {k: v for k, v in old.get(ident, {}).items() if k not in row and k != 'error'}
        if entry['expires'] <= stamp.timestamp() + 60:
            row.update(earlier, error='login_expired')
            result.append(row)
            continue
        try:
            row.update(_gpt_check(entry['token'], entry['account_id']), checked_at=common.iso(stamp))
        except Exception:
            # Provider/auth answers may carry account details: keep only the earlier dates.
            row.update(earlier, error='gpt_unavailable')
        result.append(row)
    registry.kv_set(key, {'checked_at': common.iso(stamp), 'accounts': result})
    return result


def run(now=None) -> dict:
    stamp = common.parse(now) if now is not None else common.now()
    with common.lock('provider-credits', wait=True):
        usage = _usage(stamp)
        heygen = _heygen(stamp)
        heygen.update(per_day=usage['heygen'], estimated=usage['estimated'],
                      unknown_usage_jobs=usage['unknown_avatars'])
        elevenlabs = _elevenlabs(stamp)
        elevenlabs['per_day'] = usage['elevenlabs']
        for name, provider in (('heygen', heygen), ('elevenlabs', elevenlabs)):
            rate = provider['per_day']
            remaining = provider['remaining']
            provider['days_left'] = remaining / rate if remaining is not None and rate > 0 else None
            if provider['ok'] and (remaining == 0 or
                                   provider['days_left'] is not None and provider['days_left'] < 3):
                title = 'HeyGen' if name == 'heygen' else 'ElevenLabs'
                days = provider['days_left']
                runway = f'{days:.1f} дня' if days is not None else '0 кредитов'
                _emit(name + '_low', f'{title}: осталось {remaining:g}, запас {runway}.',
                      stamp, 24, remaining=remaining, days_left=days)
        worker = _worker(stamp, usage['waiting_jobs'])
        if worker['waiting_jobs'] and not worker['ok']:
            count = worker['waiting_jobs']
            word = 'ролик' if count % 10 == 1 and count % 100 != 11 else (
                'ролика' if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14) else 'роликов')
            _emit('voice_worker_down',
                  f'Озвучка ждёт: ноутбук/ПК выключен или без VPN. Ждёт {count} {word}.',
                  stamp, 2, level='error', **worker)
        try:
            gpt = _gpt(stamp)   # owner 2026-11-11: «Подписки» в панели; never break the balance watch
        except Exception:
            gpt = []
        result = {'at': common.iso(stamp), 'heygen': heygen,
                  'elevenlabs': elevenlabs, 'voice_worker': worker, 'gpt': gpt}
        common.write_json(common.STATE / 'providers.json', result)
        return result
