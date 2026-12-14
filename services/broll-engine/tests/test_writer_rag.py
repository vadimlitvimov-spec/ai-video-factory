"""Offline checks for writer memory. Uses temporary files and a stub in place of turns()."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import run_gpt as runner
import writer_rag as rag


class MemoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = 'net-20261215-miss-video-2'
        self.d = self.root / 'jobs' / self.slug
        (self.d / 'agent').mkdir(parents=True)
        self.prompt = self.root / 'prompt'
        self.prompt.write_text('Продолжение заказа')
        self.job = dict(account='miss', mode='own-broll-v1', slug=self.slug, pipeline='lite',
                        created_at='2026-12-14T05:10:00+00:00', script_agent=True, broll_skill=True)
        (self.d / 'job.json').write_text(json.dumps(self.job))
        self.enterContext(patch.object(runner, 'JOBS', self.root / 'jobs'))
        self.enterContext(patch.object(rag, 'ROOT', self.root))
        self.enterContext(patch.object(rag, 'NETWORK', self.root))
        self.enterContext(patch.object(rag, 'INDEX', self.root / 'test.sqlite'))
        self.db = sqlite3.connect(self.root / 'registry.sqlite')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE releases(id, account, topic, donor_id, kind, state, order_mode, order_slug);
            CREATE TABLE channel_media(media_id, platform, product, publication_id, published_at);
            CREATE TABLE publications(id, release_id);
            CREATE TABLE channel_media_snapshots(media_id, at, age_hours, metrics);
            INSERT INTO releases VALUES('old','miss','Тема ролика','ig:a','video','published',NULL,NULL);
            INSERT INTO channel_media VALUES(1,'instagram','REELS',1,'2026-12-01');
            INSERT INTO publications VALUES(1,'old');
            INSERT INTO channel_media_snapshots VALUES(1,1,24.9,'{"reach":501,"skip_rate":25}'),
                (1,2,23.9,'{"reach":500,"skip_rate":40}'),(1,3,33,'{"reach":800,"skip_rate":10}');
        """)
        self.db.execute("INSERT INTO releases VALUES('target','miss','Новая тема','ig:b','video',"
                        "'starting','own-broll',?)", (self.slug,))
        self.db.commit()

    def test_read_only_one_sample_nearest_day(self):
        with rag.closing(rag.history()) as db:
            rows = db.execute(rag.HISTORY).fetchall()
            self.assertEqual([(r['id'], r['reach'], r['skip']) for r in rows], [('old', 500, 40)])
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('DELETE FROM releases')

    def test_only_new_network_video(self):
        self.assertEqual(rag.current(self.db, self.slug)['topic'], 'Новая тема')
        self.assertIsNone(rag.current(self.db, '../' + self.slug))
        for change in (dict(studio_graphics=True), dict(created_at='2026-12-01'), dict(slug='wrong'),
                       dict(pipeline='trial'), dict(account='another'), dict(script_agent=False)):
            (self.d / 'job.json').write_text(json.dumps(self.job | change))
            self.assertIsNone(rag.current(self.db, self.slug))
        (self.d / 'job.json').write_text(json.dumps(self.job))
        self.db.execute("UPDATE releases SET state='ready'")
        self.assertIsNone(rag.current(self.db, self.slug))

    def test_same_account_only_and_no_tiny_samples(self):
        group = [dict(id=i, account='a', published_at=i+1, skip=60, reach=200) for i in range(12)]
        group[3]['skip'] = 40
        group[4].update(skip=12, reach=99)
        group[7].update(skip=30, account='b')
        group[9].update(skip=51)
        self.assertEqual(list(rag.shortlist(group)), [(group[3], 20)])

    def test_no_self_no_variants_and_at_most_two(self):
        import numpy as np
        rows = [dict(id=i, donor_id=donor, topic='Экономия лимита ' + str(i), skip=35, reach=500)
                for i, donor in enumerate(['ig:a#v2','ig:b','ig:b#v3','ig:c','ig:d'])]
        vec = np.array([1., 0.])
        known = {r['topic']: vec for r in rows}
        with patch.object(rag, 'shortlist', return_value=[(r, 12) for r in rows]), \
                patch.object(rag, 'opening', side_effect=lambda i: str(i)):
            hits = rag.retrieve(rows, known, vec, 'Экономия лимита', 'ig:a#v5')
            self.assertEqual([x['id'] for x in hits], [1, 3])
            self.assertEqual(rag.retrieve(rows, known, -vec, 'Экономия лимита'), [])
            self.assertEqual(rag.retrieve(rows, known, vec*.7, 'Создание презентаций в Claude'), [])

    def test_extract_only_short_safe_speech(self):
        folder = self.root / 'releases' / 'abc'
        folder.mkdir(parents=True)
        self.assertEqual(rag.opening('abc'), '')
        text = 'Лимит кончается посреди задачи? Проверь эти настройки.'
        path = folder / 'caption-agent.json'
        for first, expected in [(text, text), ('Сейчас покажу тебе, как это работает.', ''),
                                ('Подпишись на мой канал прямо сейчас.', '')]:
            path.write_text(json.dumps({'material': {'speech': first + ' ' + 'Слова ролика. '*18}}))
            self.assertEqual(rag.opening('abc'), expected)
        self.assertEqual(rag.prompt([]), '')

    def test_fallback(self):
        for exc in [OSError(), subprocess.TimeoutExpired('embedding', 6), subprocess.CalledProcessError(1, 'rag')]:
            with patch.object(runner.subprocess, 'run', side_effect=exc):
                self.assertEqual(runner.writer_examples(self.slug, self.d), '')
        with patch.object(runner.subprocess, 'run') as sub:
            self.assertEqual(runner.writer_examples('manual-test', self.d), '')
            sub.assert_not_called()

    def test_new_only_never_resume(self):
        block = rag.prompt([{'opening': 'Пример текста.'}])
        for kind, started in [('new', False), ('resume', False), ('resume', True), ('new', True)]:
            with patch.object(runner, 'turns', return_value=(0, None, {}, 'log', 'done')) as turns, \
                    patch.object(runner, 'finish', return_value=0), \
                    patch.object(runner, 'started', side_effect=lambda a, role: started and role != runner.PRODUCER), \
                    patch.object(runner, 'writer_examples', return_value=block) as helper:
                runner.run(self.slug, kind, self.prompt, only_script=True, prepare=lambda *_: True)
                expected = int(kind == 'new' and not started)
                self.assertEqual(helper.call_count, expected)
                msg = turns.call_args.args[3]
                self.assertEqual(msg.count(block), expected)
                self.assertEqual('Продолжение заказа' in msg, kind == 'resume')
                if expected:
                    self.assertLess(msg.index(block), msg.index('Напиши сценарий'))


if __name__ == '__main__':
    unittest.main()
