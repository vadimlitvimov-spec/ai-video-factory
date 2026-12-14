"""Tests use only synthetic curves, an isolated archive and a mock graphics request."""
import json
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import graphics_archive as arc
import graphics_rag as gr
import instagram_curves as ig
import lite


def item(donor='original', drop=.48, **extra):
    return dict(dict(account='a',donor=donor,age=98,platform='instagram',duration=40,
                     sample=5000,values=[1]+[.5]*14+[drop]*26),**extra)


def candidate(src, outcome='high', platform='instagram'):
    return dict(slug=src,num=1,platform=platform,donor=src,tags=['demo'],style='kinetic',
                phase='body',delta={'low':-7,'high':7,'typical':0}[outcome],outcome=outcome)


class InstagramGrade(unittest.TestCase):
    def setUp(self):
        self.peers = [item('src'+str(i),.35) for i in range(15)]
        self.scene = dict(start=10.3,stop=16.7,words='Счётчик',idea='демо')

    def test_native_time_and_precision(self):
        grade = gr.grade(self.scene,item(),self.peers)
        self.assertEqual((grade['a'],grade['b']),(11,16))
        self.assertAlmostEqual(grade['delta'],26)
        self.assertEqual(grade['outcome'],'high')
        self.assertEqual(gr.grade(self.scene,item(drop=.16),self.peers)['outcome'],'low')
        self.assertEqual(gr.reel_ratio(item(drop=.51),11,16)[0],1)
        self.assertIsNone(gr.reel_ratio(item(sample=180),11,16))
        self.assertIsNone(gr.grade(dict(self.scene,idea='CTA'),item(),self.peers))
        peers = [item(str(i),values=[1]+[.1]*14+[.08]*26) for i in range(15)]
        tiny = item(values=[1]+[.1]*14+[.09]*26)
        self.assertEqual(gr.grade(self.scene,tiny,peers)['outcome'],'typical')

    def test_no_cross_platform_or_duplicate_votes(self):
        peers = self.peers[1:]+[item('src1'),item('foreign',account='z'),item('other',platform='youtube'),
                 item('short',duration=34),item('new',age=71),item('small',sample=120),item()]
        self.assertIsNone(gr.grade(self.scene,item(),peers))

    def test_priority_conflicts_and_negative_examples(self):
        a,b,c = [candidate(i) for i in 'abc']
        yt = [candidate(i,platform='youtube') for i in 'xyz']
        self.assertEqual(gr.preferred([a,b,c],yt),([a,b,c],yt))
        self.assertEqual(gr.preferred([a,b],yt),([],yt))
        self.assertEqual(gr.preferred([candidate('x','low')],yt),([],yt[1:]))
        self.assertEqual(gr.preferred([candidate(k,'low') for k in 'abc'],yt),([],[]))
        self.assertEqual(gr.preferred([a,b,c],yt,'a'),([],yt))
        with patch.object(gr,'vectors',return_value=[]), patch.object(gr,'choose',side_effect=[[a],yt]) as pick:
            self.assertEqual(gr.suggest(None,[a],yt,'kinetic',['пример']),[a])
            self.assertEqual(pick.call_count,1)
        with patch.object(gr,'vectors',return_value=[]), patch.object(gr,'choose',side_effect=[[],yt[:1]]):
            self.assertEqual(gr.suggest(None,[b],yt,'kinetic',['пример']),yt[:1])

class InstagramImport(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(arc,'STORE',self.root))
        self.rec=dict(account='demo_creator_1',shortcode='DgtkERQSh0X',last=41,views=2000,viewers=1800,
                      measured_at=ig.now().isoformat(),values=[100]+[15]*40+[.5])
        self.listing=dict(account='internal',handle='demo_creator_1',slug='net-test-001',media_id='q',
                          published=ig.now()-timedelta(days=5),last=41,duration=41.51,rid='id',
                          donor_id='src#v2',reach=1750,word='test',views=2000)
        self.catalog={self.rec['shortcode']:self.listing}
        self.enterContext(patch.object(ig,'catalog',return_value=self.catalog))
        # A miss checks older releases too. Keep this identity test off the user's database.
        self.enterContext(patch.object(ig,'full_catalog',return_value=self.catalog))

    def test_strict_complete_identity(self):
        for change in (dict(last=42),dict(values=[100]*41),dict(values=[100]+[float('nan')]*41),
                       dict(values=[99]*42),dict(account='demo_creator_2'),dict(viewers=2001),
                       dict(shortcode='x'),dict(measured_at='2026-01-01')):
            with self.assertRaises(ValueError):
                ig.ingest([dict(self.rec,**change)])
        self.assertFalse(ig.path().exists())

    def test_import_idempotence_deleted_excluded_and_queue(self):
        self.assertEqual(len(ig.queue(1)),1)
        self.assertEqual(ig.ingest([self.rec])['updated'],1)
        self.assertEqual(ig.ingest([self.rec])['updated'],0)
        self.assertEqual(ig.queue(1),[])
        item=next(iter(ig.measured().values()))
        self.assertEqual(item['values'][-1],.005)
        self.assertEqual(item['sample'],1750)
        self.assertEqual(item['donor'],'src')
        self.assertTrue(ig.eligible(item))
        self.assertFalse(ig.eligible(dict(item,age=20)))
        self.assertFalse(ig.eligible(dict(item,sample=299)))
        self.catalog.clear()
        self.assertEqual(ig.measured(),{})

    def test_points_with_absolute_time_and_stale(self):
        ig.ingest([self.rec])
        older=dict(self.rec,measured_at=(ig.now()-timedelta(hours=1)).isoformat(),values=[100]*42)
        self.assertEqual(ig.ingest([older])['updated'],0)
        self.assertEqual(next(iter(ig.measured().values()))['values'][-1],.005)
        self.listing['media_id']='replacement'
        self.assertFalse(ig.measured())

    def test_live_prompt_labels(self):
        self.enterContext(patch.object(lite,'MODE',self.root))
        self.enterContext(patch.object(lite,'JOBS',self.root))
        frames=self.root/'graphics-rag'/'frames'
        frames.mkdir(parents=True)
        frame='a'*64
        (frames/(frame+'.jpg')).write_bytes(b'x'*1150)
        slug='net-test-001'
        run=SimpleNamespace(slug=slug,d=self.root/slug,logs=self.root,
                            load=lambda *a:{'created_at':'2026-12-15T00:00:00+00:00'},log=lambda *a,**kw:None)
        for platform in ('instagram','youtube'):
            row=dict(platform=platform,frame=frame,cue='проверка',slug='net-test-old',num=1)
            with patch.object(lite.subprocess,'run',return_value=SimpleNamespace(stdout=json.dumps([row]))), \
                 patch.object(lite.claude_run,'stdin',side_effect=lambda s,p:s):
                note=lite.graphics_memory(run,'skill-kinetic','задание')
                self.assertIn('удержание Instagram' if platform=='instagram' else 'удержанию YouTube',note)
                self.assertNotIn('YouTube' if platform=='instagram' else 'удержание Instagram',note)


if __name__=='__main__':
    unittest.main()
