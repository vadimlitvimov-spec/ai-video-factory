"""The start/stop switch (owner 2026-10-14: «кнопку система запущена/остановлена»)."""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest import mock

from network import cli, common, producer, publisher, registry
from network.tests import util


class Switch(util.NetTest):
    def release(self, state='planned', **extra):
        row = {'id': '20261013-miss-carousel', 'date': '2026-10-13', 'account': 'miss', 'kind': 'carousel',
               'slot_at': '2026-10-13T09:00:00+00:00', 'start_at': '2026-10-13T02:00:00+00:00',
               'donor_id': 'yt:abc', 'state': state, 'order_mode': 'carousel', **extra}
        registry.add_release(row)
        return row['id']

    def cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(list(argv))
        return code, json.loads(out.getvalue())

    def test_default_is_running_and_cli_switches(self):
        self.assertTrue(common.running())
        code, data = self.cli('system', 'stop')
        self.assertEqual((code, data['running'], data['by']), (0, False, 'net'))
        self.assertFalse(common.running())
        self.assertEqual(self.cli('system')[1]['running'], False)
        self.cli('system', 'start')
        self.assertTrue(common.running())

    def test_stopped_skips_donors_plan_and_autoreply(self):
        common.set_running(False, 'test')
        for argv in (['donors', 'collect'], ['donors', 'screen'], ['plan'], ['autoreply']):
            code, data = self.cli(*argv)
            self.assertEqual(code, 0, argv)
            self.assertIn('остановлена', data['skipped'])

    def test_stopped_producer_starts_nothing(self):
        self.account()
        self.release()
        common.set_running(False, 'test')
        with mock.patch.object(producer, '_start') as start:
            result = producer.tick()
        start.assert_not_called()
        self.assertTrue(result['stopped'])
        self.assertEqual(registry.get_release('20261013-miss-carousel')['state'], 'planned')
        common.set_running(True, 'test')
        with mock.patch.object(producer, '_start') as start:
            producer.tick()
        start.assert_called_once()

    def test_stopped_publisher_prepares_but_does_not_publish(self):
        self.account()
        self.release(state='ready', prepared={'instagram:carousel': {'items': [], 'caption': 'x'}})
        common.set_running(False, 'test')
        with mock.patch.object(publisher, '_publish') as publish:
            result = publisher.tick(common.parse('2026-10-13T09:05:00+00:00'))
        publish.assert_not_called()
        self.assertTrue(result['stopped'])

    def test_panel_store_switch(self):
        import sys
        from pathlib import Path
        # controlroom sits next to network in the build repo; installed, it is the panel's /opt/video-factory/app.
        for root in (common.CODE.parent / 'core' / 'app', common.CODE, Path('/opt/video-factory/app')):
            if (root / 'controlroom').is_dir():
                if str(root) not in sys.path:
                    sys.path.insert(0, str(root))
                    self.addCleanup(sys.path.remove, str(root))
                break
        from controlroom.network.store import NetworkStore
        store = NetworkStore()
        self.assertTrue(store.system()['running'])
        state = store.set_system(False)
        self.assertEqual((state['running'], state['by']), (False, 'panel'))
        self.assertIsNotNone(state['changed_at_msk'])
        self.assertFalse(store.overview()['system']['running'])
        self.assertTrue(os.path.isfile(common.CONTROL / 'system.json'))


if __name__ == '__main__':
    unittest.main()
