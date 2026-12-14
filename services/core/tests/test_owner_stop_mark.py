"""Owner 2026-12-01 «Да, почини»: a start or «Продолжить» moves the owner's stop mark aside, so that a laptop crash during
the next run is a reboot for the order repairer, not an order the owner stopped. Run: PYTHONPATH=/opt/video-factory-own-broll/tools:/opt/video-factory/app
python3 -B -m unittest test_owner_stop_mark (as factory, from /opt/video-factory/tests)."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import launcher
import order_repair

MARK = {'finished': '2026-11-30T23:32:31Z', 'exit': None, 'stopped_by': 'owner'}


class OwnerStopMarkTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.agent = self.root / 'video' / 'agent'
        self.agent.mkdir(parents=True)
        (self.root / 'video' / 'job.json').write_text(json.dumps({'slug': 'video', 'engine_profile': 'skill-claude'}))

    def mark(self, info=MARK):
        (self.agent / 'last-exit.json').write_text(json.dumps(info))

    def start(self):
        with patch.object(launcher, 'JOBS', self.root), patch.object(launcher, 'write_factory'), \
             patch.object(launcher.subprocess, 'run') as run:
            launcher.start_unit('video', 'resume', 'continue')
        return run

    def test_start_moves_the_owner_stop_aside(self):
        self.mark()
        run = self.start()
        self.assertFalse((self.agent / 'last-exit.json').exists())
        aside = self.agent / 'last-exit.owner-stop-20261130T233231Z.json'
        self.assertEqual(json.loads(aside.read_text()), MARK)
        run.assert_called_once()

    def test_failure_and_done_marks_stay(self):
        for info in ({'exit': 1, 'error': 'voice: не дождались', 'finished': '2026-11-30T22:07:48+00:00'}, {'exit': 0}):
            self.mark(info)
            self.start()
            self.assertEqual(json.loads((self.agent / 'last-exit.json').read_text()), info)
        self.assertEqual(list(self.agent.glob('last-exit.owner-stop-*')), [])

    def test_no_mark_starts_as_before(self):
        self.start()
        self.assertEqual(list(self.agent.glob('last-exit*')), [])

    def test_two_stops_keep_both_marks(self):
        self.mark()
        self.start()
        self.mark()
        self.start()
        self.assertEqual(len(list(self.agent.glob('last-exit.owner-stop-*.json'))), 2)
        self.assertFalse((self.agent / 'last-exit.json').exists())

    def test_broken_mark_is_left_alone(self):
        (self.agent / 'last-exit.json').write_text('{not json')
        self.start()
        self.assertEqual((self.agent / 'last-exit.json').read_text(), '{not json')

    def test_repairer_sees_a_reboot_once_the_mark_is_gone(self):
        events = [{'at': '2026-11-30T23:51:10+00:00', 'step': 'lite', 'stage': 'stage', 'name': 'graphics'}]
        reading = {'exit': dict(MARK), 'events': events, 'last_at': order_repair.parse_ts(events[0]['at'])}
        boot = order_repair.parse_ts('2026-12-01T00:10:00+00:00')
        self.assertIsNone(order_repair.killed(reading, boot))                       # the night of 01.12: left lying
        self.assertEqual(order_repair.killed(dict(reading, exit={}), boot), 'reboot')   # now: «Продолжить» after a reboot


if __name__ == '__main__':
    unittest.main()
