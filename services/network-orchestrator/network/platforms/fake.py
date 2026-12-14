"""A platform without the network for the dry run and tests: publishes into common.DATA/fake-platform/<name>.jsonl.
NET_FAKE_FAIL=instagram:reels makes that format fail (retryable) — to test retries and the bot."""
import json
import os
import uuid

from network import common

FORMATS = {'instagram': ('carousel', 'reels'), 'youtube': ('shorts',)}


class Platform:
    def __init__(self, name):
        self.name = name
        self.FORMATS = FORMATS[name]

    def publish(self, fmt, item, account, *, dry_run=False):
        if fmt not in self.FORMATS:
            return {'ok': False, 'remote_id': None, 'permalink': None, 'error': f'формат {fmt} не поддерживается',
                    'retryable': False, 'receipt': {}}
        if f'{self.name}:{fmt}' in os.environ.get('NET_FAKE_FAIL', '').split(','):
            return {'ok': False, 'remote_id': None, 'permalink': None, 'error': 'тестовый отказ площадки',
                    'retryable': True, 'receipt': {}}
        remote = uuid.uuid4().hex[:12]
        log = common.DATA / 'fake-platform' / f'{self.name}.jsonl'
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('a', encoding='utf-8') as f:
            f.write(json.dumps({'at': common.iso(), 'account': account.get('id'), 'format': fmt, 'remote_id': remote,
                                'item': item}, ensure_ascii=False, default=str) + '\n')
        return {'ok': True, 'remote_id': remote, 'permalink': f'https://example.invalid/{self.name}/{remote}',
                'error': None, 'retryable': False, 'receipt': {'fake': True}}

    def stage(self, fmt, item, account):
        """Owner 2026-11-19 «отложенная публикация»: the upload ahead, logged into <name>-stage.jsonl;
        NET_FAKE_FAIL=youtube:stage fails it. Nothing counts as published."""
        if fmt not in self.FORMATS:
            return {'ok': False, 'remote_id': None, 'permalink': None, 'error': f'формат {fmt} не поддерживается',
                    'retryable': False, 'receipt': {}}
        if f'{self.name}:stage' in os.environ.get('NET_FAKE_FAIL', '').split(','):
            return {'ok': False, 'remote_id': None, 'permalink': None, 'error': 'тестовый отказ площадки',
                    'retryable': True, 'receipt': {}}
        remote = uuid.uuid4().hex[:12]
        self._log(f'{self.name}-stage', {'at': common.iso(), 'account': account.get('id'), 'format': fmt,
                                         'remote_id': remote, 'item': item})
        at = item.get('publish_at') if self.name == 'youtube' and isinstance(item, dict) else None
        return {'ok': True, 'remote_id': remote if self.name == 'youtube' else None, 'permalink': None,
                'error': None, 'retryable': False, 'receipt': {'fake': True, 'stage': True, 'ready': True,
                                                               'scheduled': bool(at), 'publish_at': at}}

    def schedule(self, item, account, video_id, publish_at, *, dry_run=False):
        """Owner 2026-11-20: a schedule set or taken off, logged into youtube-schedule.jsonl;
        NET_FAKE_FAIL=youtube:schedule fails it (retryable)."""
        if f'{self.name}:schedule' in os.environ.get('NET_FAKE_FAIL', '').split(','):
            return {'ok': False, 'remote_id': None, 'permalink': None, 'error': 'тестовый отказ площадки',
                    'retryable': True, 'receipt': {}}
        self._log(f'{self.name}-schedule', {'at': common.iso(), 'account': account.get('id'), 'video_id': video_id,
                                            'publish_at': publish_at})
        return {'ok': True, 'remote_id': video_id, 'permalink': None, 'error': None, 'retryable': False,
                'receipt': {'fake': True, 'schedule': publish_at}}

    def go_public(self, item, account, video_id, *, dry_run=False, scheduled=False):
        """The slot of a short uploaded ahead: logged into youtube.jsonl like any publication."""
        failures = os.environ.get('NET_FAKE_FAIL', '').split(',')
        if f'{self.name}:go_public' in failures or f'{self.name}:go_public_denied' in failures:
            return {'ok': False, 'remote_id': None, 'permalink': None, 'error': 'тестовый отказ площадки',
                    'retryable': f'{self.name}:go_public' in failures, 'receipt': {'staged': True}}
        self._log(self.name, {'at': common.iso(), 'account': account.get('id'), 'format': 'shorts',
                              'remote_id': video_id, 'item': item, 'staged': True})
        return {'ok': True, 'remote_id': video_id, 'permalink': f'https://example.invalid/{self.name}/{video_id}',
                'error': None, 'retryable': False, 'receipt': {'fake': True, 'staged': True}}

    def _log(self, name, record):
        log = common.DATA / 'fake-platform' / f'{name}.jsonl'
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')

    def check_access(self, account):
        return {'ok': True, 'error': None, 'expires_at': None}
