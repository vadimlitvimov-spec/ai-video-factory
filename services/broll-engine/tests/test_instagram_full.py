"""Only temporary databases. These tests never access the phone or live registry."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import graphics_archive as arc
import instagram_curves as ig


class FullReels(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(arc,'STORE',root))
        self.enterContext(patch.object(arc,'NET',root))
        self.reg = sqlite3.connect(root / 'registry.sqlite')
        self.addCleanup(self.reg.close)
        self.reg.executescript("""
            CREATE TABLE releases(id,account,state,kind,order_mode,order_slug,donor_id);
            CREATE TABLE publications(id,account,release_id,remote_id,format,state,platform,permalink,word);
            CREATE TABLE channel_media(account,media_id,publication_id,platform,media_type,product,
                  permalink,duration,published_at,deleted_at,metrics,caption);
            CREATE TABLE trial_reels(account,remote_id,state,word);
            CREATE TABLE channel_state(account,platform,profile);
        """)
        for a,name in [('a','demo_creator_1'),('b','demo_creator_2'),('x','unlisted')]:
            self.reg.execute("INSERT INTO channel_state VALUES(?, 'instagram', ?)",
                             (a,json.dumps(dict(username=name))))
        self.post(1)
        self.post(2,hours=9,reach=25)
        self.post(3,trial=True)
        self.post(4,legacy=True,word=None)
        self.post(5,'b',hours=100)
        self.post(6,'x')
        self.post(7,deleted=True)
        self.reg.commit()

    def post(self,i,account='a',trial=False,legacy=False,deleted=False,hours=110,reach=4000,word='test'):
        published=(ig.now()-timedelta(hours=hours)).isoformat()
        media=str(i)
        url='https://www.instagram.com/reel/'+self.code(i)+'/'
        if trial:
            self.reg.execute("INSERT INTO trial_reels VALUES(?,?,'published',?)",(account,media,word))
        else:
            slug=('selftest-' if legacy else 'net-video-')+str(i)
            self.reg.execute("INSERT INTO releases VALUES(?,?,'published','video','own-broll',?,'ref')",
                             (str(i),account,slug))
            self.reg.execute("INSERT INTO publications VALUES(?,?,?,?,'reels','published','instagram',?,?)",
                             (i,account,str(i),media,url,word))
        self.reg.execute("""INSERT INTO channel_media VALUES(?,?,?,'instagram','VIDEO','REELS',?,40.5,?,?,?,?)""",
                         (account,media,None if trial else i,url,published,published if deleted else None,
                          json.dumps(dict(views=5000,reach=reach)),'  Первое   слово\nдругая строка'))

    @staticmethod
    def code(i):
        return f'AbcDEf{i:05}'

    def measurement(self,i):
        return dict(account='demo_creator_1',shortcode=self.code(i),last=40,views=5000,
                    viewers=None,measured_at=ig.now().isoformat(),values=[100]+[10]*40)

    def test_account_order_unfiltered_and_metadata(self):
        tasks=ig.all_reels()
        self.assertEqual(len(tasks),5)
        self.assertEqual([x['account'] for x in tasks],['demo_creator_1']*4+['demo_creator_2'])
        self.assertEqual(tasks[0]['shortcode'],self.code(2))
        self.assertEqual(tasks[0]['caption_start'],'Первое слово')
        self.assertTrue(all('published_at' in x for x in tasks))
        trial=next(x for x in tasks if x['trial'])
        self.assertEqual(trial['shortcode'],self.code(3))
        self.assertEqual(next(x for x in tasks if x['shortcode']==self.code(4))['word'],'')
        self.assertEqual({x['shortcode'] for x in ig.queue(50)},{self.code(1),self.code(5)})

    def test_complete_reel_including_low_sample_is_skipped(self):
        result=ig.ingest([self.measurement(i) for i in [1,2,3,4]])
        self.assertEqual(result['updated'],4)
        self.assertEqual([x['shortcode'] for x in ig.all_reels()],[self.code(5)])
        self.assertEqual(ig.ingest([self.measurement(3)])['received'],1)
        self.assertEqual(len(ig.measured(ig.full_catalog())),4)
        self.assertEqual(set(ig.measured()),{'net-video-1','net-video-2'})
        self.assertFalse(ig.eligible(ig.measured(ig.full_catalog())['trial:3']))
        with sqlite3.connect(ig.path()) as db:
            db.execute("UPDATE curves SET points='[100]' WHERE media_id='3'")
        self.assertIn(self.code(3),[x['shortcode'] for x in ig.all_reels()])

    def test_wrong_owner_wrong_length_deleted_and_ambiguous_never_imported(self):
        for rec in (dict(self.measurement(3),account='demo_creator_2'),
                    dict(self.measurement(3),last=41),self.measurement(7)):
            with self.assertRaises(ValueError):
                ig.ingest([rec])
        self.reg.execute("INSERT INTO channel_media SELECT * FROM channel_media WHERE media_id='3'")
        self.reg.commit()
        self.assertNotIn(self.code(3),ig.full_catalog())
        with self.assertRaises(ValueError):
            ig.ingest([self.measurement(3)])

    def test_verified_shorter_axis_round_trip(self):
        self.reg.execute("UPDATE channel_media SET duration=38.04 WHERE media_id='1'")
        self.reg.commit()
        rec=dict(self.measurement(1),last=37,values=[100]+[10]*36+[0.5],axis_verified=True)
        for override in [dict(axis_verified=False),dict(axis_verified=1),dict(axis_verified='true'),
                         dict(last=36,values=[100]*37),dict(last=39,values=[100]*40),
                         dict(last=37.0),dict(values=[100]*39)]:
            with self.assertRaises(ValueError):
                ig.ingest([dict(rec,**override)])
        plain=dict(rec)
        del plain['axis_verified']
        with self.assertRaises(ValueError):
            ig.ingest([plain])
        self.assertEqual(ig.ingest([rec])['points'],38)
        item=ig.measured()['net-video-1']
        self.assertEqual(item['duration'],38.04)
        self.assertEqual(item['values'],[1.]+[.1]*36+[.005])
        self.assertNotIn(self.code(1),[x['shortcode'] for x in ig.all_reels()])
        self.assertNotIn(self.code(1),[x['shortcode'] for x in ig.queue(50)])
        # A truncated old series without a verified end must still be rejected.
        with sqlite3.connect(ig.path()) as db:
            db.execute("UPDATE curves SET points=?",(json.dumps(rec['values']),))
        self.assertIn(self.code(1),[x['shortcode'] for x in ig.all_reels()])

    def test_verified_axis_limit_and_standard_format(self):
        rec=dict(self.measurement(1),last=37,values=[100]*38,axis_verified=True)
        for length in (38.04,38.35):
            self.assertEqual(ig.verified_axis(rec,dict(duration=length,last=38)),rec['values'])
        for length in (38.3501,38.5,38.99):
            with self.assertRaises(ValueError):
                ig.verified_axis(rec,dict(duration=length,last=38))
        ig.ingest([dict(self.measurement(1),axis_verified=True)])
        with sqlite3.connect(ig.path()) as db:
            self.assertIsInstance(json.loads(db.execute('SELECT points FROM curves').fetchone()[0]),list)

    def test_prior_measurement_reappears_only_if_corrupt(self):
        ig.ingest([self.measurement(1)])
        self.assertNotIn(self.code(1),[x['shortcode'] for x in ig.all_reels()])
        with sqlite3.connect(ig.path()) as db:
            db.execute("UPDATE curves SET points='broken'")
        self.assertIn(self.code(1),[x['shortcode'] for x in ig.all_reels()])


if __name__ == '__main__':
    unittest.main()
