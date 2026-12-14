"""Run production and publication once under the shared nonblocking tick lock.

Owner 2026-10-12: one minute timer, producer before publisher, independent failures.
Keep one JSON line per acquired run and one rotated log of at most 20 MiB.
"""
import importlib
import json

from network import common

MAX_LOG_BYTES = 20 * 1024 * 1024


def _log(record):
    path = common.LOGS / 'tick.log'
    line = json.dumps(record, ensure_ascii=False, default=str, separators=(',', ':')) + '\n'
    previous = path.read_text(encoding='utf-8') if path.exists() else ''
    if path.exists() and len(previous.encode('utf-8')) + len(line.encode('utf-8')) > MAX_LOG_BYTES:
        path.replace(path.with_name('tick.log.1'))
        previous = ''
    common.write_text(path, previous + line)


def main(argv) -> int:
    if argv:
        return common.say({'ok': False, 'error': 'Используйте net tick без аргументов.'}, 2)
    with common.lock('tick') as acquired:
        if not acquired:
            return 0
        stamp = common.now()
        record = {'at': common.iso(stamp), 'ok': True}
        for name in ('producer', 'publisher'):
            try:
                worker = importlib.import_module('network.' + name)
                result = worker.tick(stamp)
                record[name] = {'ok': not (isinstance(result, dict) and result.get('ok') is False),
                                'result': result}
                if not record[name]['ok']:
                    record['ok'] = False
            except Exception as exc:
                # Do not log exception text: API errors can carry a token.
                record[name] = {'ok': False, 'error': name + ': ' + type(exc).__name__}
                record['ok'] = False
        if isinstance(common.config().get('trial_reels'), dict) and common.config()['trial_reels'].get('enabled'):
            try:
                from network import trial_reels
                tr_res = trial_reels.tick(stamp)
                record['trial_reels'] = {'ok': True, 'result': tr_res}
            except Exception as exc:
                record['trial_reels'] = {'ok': False, 'error': 'trial_reels: ' + type(exc).__name__}
        try:
            _log(record)
        except Exception as exc:
            record['ok'] = False
            record['log_error'] = 'tick.log: ' + type(exc).__name__
        return common.say(record, 0 if record['ok'] else 1)
