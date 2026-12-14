"""Test sandbox: every NET_* path in a temporary folder, the clock fixed, Codex and platforms faked.

    class T(util.NetTest):
        def test_x(self):
            self.account()                     # the pilot card in accounts.json
            registry.add_release({...})
"""
import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from network import accounts, ai, common

ENV = ('NET_DATA', 'NET_SECRETS', 'NET_TELEGRAM_TOKEN', 'NET_CAROUSEL_JOBS', 'NET_PHOTO_PACKS', 'NET_OBR_JOBS',
       'NET_OBR_QUEUE', 'NET_VOICE_BRIDGE', 'NET_CAROUSEL_BIN', 'NET_OBR_BIN', 'NET_NOW', 'NET_DRY_RUN',
       'NET_FAKE_PLATFORMS', 'NET_FAKE_FAIL', 'NET_YT_COOKIES', 'NET_FEED_DB', 'NET_FEED_TOOLS')


class NetTest(unittest.TestCase):
    now = '2026-10-13T03:00:00+00:00'  # 06:00 in Moscow

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='net-test-'))
        self._env = {k: os.environ.get(k) for k in ENV}
        for name, sub in (('NET_DATA', 'data'), ('NET_SECRETS', 'secrets'), ('NET_CAROUSEL_JOBS', 'carousel-jobs'),
                          ('NET_PHOTO_PACKS', 'photo-packs'), ('NET_OBR_JOBS', 'obr-jobs'), ('NET_OBR_QUEUE', 'obr-queue'),
                          ('NET_VOICE_BRIDGE', 'voice-bridge')):
            (self.tmp / sub).mkdir(parents=True, exist_ok=True)
            os.environ[name] = str(self.tmp / sub)
        os.environ['NET_TELEGRAM_TOKEN'] = str(self.tmp / 'secrets' / 'telegram-bot.token')
        os.environ['NET_YT_COOKIES'] = str(self.tmp / 'secrets' / 'cookies.txt')
        os.environ['NET_FEED_DB'] = str(self.tmp / 'feed' / 'feed.sqlite')   # never the live donor feed
        os.environ['NET_FEED_TOOLS'] = str(self.tmp / 'feed-tools')
        for name in ('NET_NOW', 'NET_DRY_RUN', 'NET_FAKE_PLATFORMS', 'NET_FAKE_FAIL'):
            os.environ.pop(name, None)
        common.reload()
        common.set_now(self.now)
        ai.set_fake(self.fake_ai)

    def tearDown(self):
        common.set_now(None)
        ai.set_fake(None)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        common.reload()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake_ai(self, tag, prompt, schema):
        raise AssertionError(f'unexpected Codex call {tag}: override fake_ai in the test')

    def account(self, **changes):
        card = copy.deepcopy(accounts.PILOT)
        card.update(changes)
        cards = [c for c in accounts.load() if c['id'] != card['id']] + [card]
        accounts.save(cards)
        return card

    def pack(self, pack_id, ready=True):
        d = common.PHOTO_PACKS / pack_id
        d.mkdir(parents=True, exist_ok=True)
        common.write_json(d / 'layout.json', {'pack': pack_id, 'ready': ready})
        return d
