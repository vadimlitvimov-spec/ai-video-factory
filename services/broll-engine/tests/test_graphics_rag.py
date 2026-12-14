"""Offline graphics-memory regression tests. No agents, releases or live registry writes."""
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import graphics_archive as arc
import graphics_rag as gr
import lite


def item(src='src',drop=.7,**mods):
    return dict(dict(account='a',donor=src,age=80,duration=40,engaged=510,
                     values=[1.05]*35+[drop*1.05]*65),**mods)


def fragment(topic, delta, style='kinetic'):
    return dict(style=style, donor=topic, tags=['flow'], phase='body',
                outcome='high' if delta>=3 else 'low',delta=delta)


class Retention(unittest.TestCase):
    def test_comparable_only(self):
        peers=[item(str(i)) for i in range(15)]
        bad=[item('x',account='other'),item('y',age=15),item('z',duration=52),
             item('src'),item('tiny',engaged=50)]
        scene=dict(start=12,stop=16,words='фраза',idea='действие')
        hit=gr.grade(scene,item(drop=.91),peers+bad)
        self.assertAlmostEqual(hit['delta'],21)
        self.assertEqual(hit['outcome'],'high')
        self.assertEqual(hit['peers'],15)
        self.assertIsNone(gr.grade(scene,item(),peers[1:]+bad))
        self.assertEqual(gr.grade(scene,item(drop=.52),peers)['outcome'],'low')
        self.assertIsNone(gr.grade(dict(scene,idea='CTA'),item(),peers))
        self.assertIsNone(gr.grade(dict(scene,start=0,stop=3.5),item(),peers))

    def test_replays_and_noise(self):
        self.assertEqual(gr.ratio(item(drop=1.6),10,16),1)
        p=item()
        p['values'][39]=20
        self.assertAlmostEqual(gr.ratio(p,10,16),.7)
        self.assertIsNone(gr.ratio(item(engaged=55),10,16))

    def test_same_source_is_one_vote(self):
        a,b,c = fragment('a',7),fragment('b',4),fragment('c',-1)
        self.assertEqual(gr.repeated([a,a,b]),[])
        self.assertEqual(gr.repeated([a,b,c]),[a,b])
        self.assertEqual(gr.repeated([a,b,c], 'b'),[])
        self.assertEqual(gr.repeated([a,b,fragment('c',5,style='crab')]),[])

    def test_malformed_curve(self):
        points=[dict(elapsed_ratio=i/100,watch_ratio=.6) for i in range(1,101)]
        self.assertIsNone(gr.curve(dict(points=json.dumps(points[:-1]))))
        points[5]['elapsed_ratio']=.5
        self.assertIsNone(gr.curve(dict(points=json.dumps(points))))


class Files(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.slug='net-20261215-miss-video-2'
        for module,attr,path in [(arc,'BASE',self.root),(arc,'ROOT',self.root),(arc,'NET',self.root),
                                 (arc,'STORE',self.root),(arc,'FRAMES',self.root/'frames'),
                                 (lite,'MODE',self.root),(lite,'JOBS',self.root/'jobs')]:
            self.enterContext(patch.object(module,attr,path))
        self.d=self.root/'jobs'/self.slug
        (self.d/'delivery').mkdir(parents=True)
        arc.FRAMES.mkdir()
        self.job=dict(slug=self.slug,mode='own-broll-v1',account='miss',pipeline='lite',
                      broll_skill=True,kinetic_graphics=True,created_at='2026-12-14T05:30:01+00:00')
        (self.d/'job.json').write_text(json.dumps(self.job))

    def test_match_kinetic_to_words_without_double_speed(self):
        (self.root/'public/audio').mkdir(parents=True)
        (self.root/'public/audio/words_frames.txt').write_text(
            '  30..  50 ( 1.00s)  Жёлтый\n  51.. 90 ( 1.70s)  свет!\n')
        board=[dict(phrase='желтый свет',frame=60,idea='Лампа'),
               dict(phrase='другие слова',frame=65),dict(phrase='свет',frame=330)]
        (self.root/'storyboard.json').write_text(json.dumps(board))
        self.assertEqual(list(arc.kinetic(self.root)),[(1.,3.,'Жёлтый свет!','Лампа')])

    def test_crab_uses_actual_speed(self):
        (self.root/'words.txt').write_text('0\t2.4\t3.9\tСвет\n1\t5.0\t5.8\tгорит\n')
        (self.root/'раскадровка.md').write_text('## Сцена 2. Предмет (2,20 – 4,40 с)\n## Итог 0.00–10.00 с\n')
        row,=list(arc.crab(self.root,1.1))
        self.assertEqual(row[:3],(2,4,'Свет'))

    def test_never_use_replaced_or_private_edit(self):
        row=dict(slug=self.slug,account='a',donor='src',duration=40,speech=arc.speech_hash('слова'),sha='abc')
        meta=item(rid='x',public=True)
        (self.root/'releases/x').mkdir(parents=True)
        (self.root/'releases/x/caption-agent.json').write_text('{"material":{"speech":"слова"}}')
        path=self.d/'delivery/review.json'
        path.write_text('{"speed":{"sha256":"abc"}}')
        self.assertTrue(gr.confirmed(row,meta))
        self.assertFalse(gr.confirmed(row,dict(meta,public=False)))
        self.assertFalse(gr.confirmed(row,dict(meta,duration=60)))
        self.assertFalse(gr.confirmed(dict(row,sha='other'),meta))

    def test_guard_live_job(self):
        with sqlite3.connect(self.root/'registry.sqlite') as db:
            db.execute('CREATE TABLE releases(order_slug,id,account,donor_id,state,kind,order_mode)')
            db.execute("INSERT INTO releases VALUES(?,'x','miss','ig:x#v2','producing','video','own-broll')",(self.slug,))
        self.assertEqual(gr.target(self.slug,'kinetic'),'ig:x')
        self.assertIsNone(gr.target(self.slug,'crab'))
        self.assertIsNone(gr.target('../bad','kinetic'))
        with sqlite3.connect(self.root/'registry.sqlite') as db:
            db.execute("UPDATE releases SET state='published'")
        self.assertIsNone(gr.target(self.slug,'kinetic'))
        with arc.closing(arc.registry()) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM releases")

    def test_limit_two_exclude_duplicates_and_other_style(self):
        import numpy as np
        eyes=np.eye(4,384,dtype='<f4')
        pool=[]
        for i,src in enumerate(['a','a','b','c']):
            key=hashlib.sha256(bytes([i])).hexdigest()
            (arc.FRAMES/(key+'.jpg')).write_bytes(bytes([i]))
            pool.append(dict(fragment(src,4),vec=eyes[i].tobytes(),frame=key,num=i,slug=src))
        def pick(style,vec):
            return gr.choose(pool,list(vec),style,['тест']*4)
        self.assertEqual([x['slug'] for x in pick('kinetic',eyes)],['a','b'])
        self.assertFalse(pick('crab',eyes))
        self.assertFalse(pick('kinetic',-eyes))

    def test_safe_failure_and_resume(self):
        run=lite.Run(self.slug)
        with patch.object(lite.subprocess,'run',side_effect=subprocess.TimeoutExpired('rag',9)) as sub:
            self.assertIsNone(lite.graphics_memory(run,'skill-kinetic','задание'))
            sub.assert_called_once()
            (run.logs/'skill-kinetic-1.jsonl').touch()
            self.assertIsNone(lite.graphics_memory(run,'skill-kinetic','продолжение'))
            self.assertIsNone(lite.graphics_memory(run,'director','другой агент'))
            sub.assert_called_once()
        with patch.object(lite.subprocess,'run',return_value=SimpleNamespace(stdout='[]')):
            self.assertIsNone(lite.graphics_memory(run,'skill','проверка'))


if __name__ == '__main__':
    unittest.main()
