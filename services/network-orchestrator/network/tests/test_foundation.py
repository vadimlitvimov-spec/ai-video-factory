import unittest

from network import accounts, common, platforms, registry
from network.tests import util


class Foundation(util.NetTest):
    def test_paths_follow_the_sandbox(self):
        self.assertTrue(str(common.REGISTRY_DB).startswith(str(self.tmp)))
        self.assertEqual(common.iso(), '2026-10-13T03:00:00+00:00')
        self.assertEqual(common.msk(), '13.10 06:00')
        self.assertEqual(common.iso(common.at_msk('2026-10-13', '12:00')), '2026-10-13T09:00:00+00:00')

    def test_config_overrides(self):
        common.write_json(common.CONFIG_FILE, {'parallel': {'carousel': 1}})
        conf = common.config()
        self.assertEqual(conf['parallel'], {'carousel': 1, 'video': 2})
        self.assertEqual(conf['donor_channels'], common.DEFAULT_CONFIG['donor_channels'])

    def test_accounts(self):
        self.pack('01-apartment')
        self.pack('02-evening-spb', ready=False)
        card = self.account()
        self.assertEqual(accounts.validate(card), [])
        self.assertEqual(accounts.packs(card), ['01-apartment'])
        self.assertEqual(accounts.formats(card, 'video'), [])
        card['platforms']['youtube']['enabled'] = True
        self.assertEqual(accounts.formats(card, 'video'), [('youtube', 'shorts')])
        self.assertIn('nick', ' '.join(accounts.validate({**card, 'nick': '@bad nick'})))
        self.assertEqual([c['id'] for c in accounts.active()], ['miss'])

    def test_registry_round_trip(self):
        registry.upsert_donor({'id': 'yt:abc', 'url': 'https://youtu.be/abc', 'kind': 'carousel', 'lang': 'ru',
                               'views': 10})
        registry.set_donor('yt:abc', status='picked', tools=['Claude', 'n8n'], score=7.5)
        registry.upsert_donor({'id': 'yt:abc', 'url': 'https://youtu.be/abc', 'kind': 'carousel', 'views': 20})
        d = registry.get_donor('yt:abc')
        self.assertEqual((d['status'], d['views'], d['tools']), ('picked', 20, ['Claude', 'n8n']))
        self.assertFalse(registry.donor_used('yt:abc'))
        registry.add_release({'id': '20261013-miss-carousel', 'date': '2026-10-13', 'account': 'miss',
                              'kind': 'carousel', 'slot_at': '2026-10-13T09:00:00+00:00',
                              'start_at': '2026-10-13T06:00:00+00:00', 'donor_id': 'yt:abc'})
        self.assertTrue(registry.donor_used('yt:abc'))
        registry.set_release('20261013-miss-carousel', state='produced', out={'slides': ['a.mp4']})
        r = registry.releases(date='2026-10-13', states=('produced',))[0]
        self.assertEqual(r['out'], {'slides': ['a.mp4']})
        with self.assertRaises(ValueError):
            registry.set_release(r['id'], state='nonsense')
        pid = registry.add_publication(r['id'], 'miss', 'instagram', 'carousel')
        self.assertEqual(pid, registry.add_publication(r['id'], 'miss', 'instagram', 'carousel'))
        registry.set_publication(pid, state='published', permalink='https://x')
        self.assertEqual(registry.publications(states='published')[0]['permalink'], 'https://x')
        eid = registry.emit('published', 'Вышло', account='miss', link='https://x')
        self.assertEqual(registry.events(unnotified=True)[0]['data'], {'link': 'https://x'})
        registry.mark_notified([eid])
        self.assertEqual(registry.events(unnotified=True), [])
        registry.kv_set('k', {'a': 1})
        self.assertEqual(registry.kv_get('k'), {'a': 1})

    def test_transaction_rolls_back(self):
        conn = registry.connect()
        with self.assertRaises(RuntimeError):
            with registry.tx(conn):
                registry.emit('x', 'y', conn=conn)
                raise RuntimeError
        self.assertEqual(registry.events(conn=conn), [])

    def test_fake_platform(self):
        import os
        os.environ['NET_FAKE_PLATFORMS'] = '1'
        ig = platforms.get('instagram')
        r = ig.publish('carousel', {'items': []}, {'id': 'miss'})
        self.assertTrue(r['ok'])
        os.environ['NET_FAKE_FAIL'] = 'instagram:carousel'
        self.assertTrue(ig.publish('carousel', {}, {'id': 'miss'})['retryable'])

    def test_lock(self):
        with common.lock('tick') as first:
            with common.lock('tick') as second:
                self.assertTrue(first)
                self.assertFalse(second)


if __name__ == '__main__':
    unittest.main()
