"""The network's donors from the donor feed (owner 2026-10-23): sync, quotas, variants, Instagram preparing, CLI."""
import contextlib
import datetime as dt
import io
import json
import sqlite3
import sys
import types
from unittest import mock

from network import ai, cli, common, donor_feed, donor_screen, manual, registry, topics
from network.tests.util import NetTest

ITEMS = '''CREATE TABLE items(key TEXT PRIMARY KEY, platform TEXT, kind TEXT, url TEXT, author TEXT, author_id TEXT,
  lang TEXT, title TEXT, published REAL, views INTEGER, likes INTEGER, comments INTEGER, duration REAL,
  median_views REAL, median_likes REAL, state TEXT, card TEXT, yt_copy TEXT, pid TEXT, day TEXT)'''


class DonorFeed(NetTest):
    date = '2026-10-13'

    def setUp(self):
        super().setUp()
        common.FEED_DB.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(common.FEED_DB))
        conn.execute(ITEMS)
        conn.commit()
        conn.close()
        common.write_json(common.CONFIG_FILE, {'donor_source': 'feed'})
        # owner 21.11: his links are heard — no download in tests unless a test gives the speech
        patcher = mock.patch.object(donor_feed, '_heard_speech', return_value={'lines': [], 'source': None, 'lang': None})
        self.heard_speech = patcher.start()
        self.addCleanup(patcher.stop)

    def item(self, pid, kind='video', platform='yt', verdict='take', total=10, picture='green', state='sent',
             lang='en', age_days=2, topic=None, yt_copy=None, trusted=None, pain=None, pain_line=''):
        card = {'verdict': verdict, 'total': total, 'points': {'task': 2}, 'topic': topic or 'Реклама за минуту в Pomelli',
                'hook': 'Крючок', 'why': 'Почему', 'gift_idea': 'Промпт', **({'trusted': trusted} if trusted else {})}
        if kind == 'video' and picture:
            card['visual'] = {'verdict': picture}
        if pain is not None:   # owner 05.11: the mass pain point
            card['points']['pain'] = pain
            card.update(pain_kind='limits' if pain else 'none', pain_line=pain_line)
        key = f'{platform}:{pid}'
        url = (f'https://www.youtube.com/shorts/{pid}' if platform == 'yt' else
               f"https://www.instagram.com/{'reel' if kind == 'video' else 'p'}/{pid}/")
        conn = sqlite3.connect(str(common.FEED_DB))
        conn.execute('INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                     (key, platform, kind, url, 'Author', 'UC1', lang, f'Title {pid}',
                      common.now().timestamp() - age_days * 86400, 5000, 300, 20, 40, 1000, 50, state,
                      json.dumps(card, ensure_ascii=False), yt_copy, pid, '2026-10-12'))
        conn.commit()
        conn.close()
        return key

    def test_sync_takes_the_feeds_screened_donors_only(self):
        take = self.item('take', total=12)
        maybe = self.item('maybe', verdict='maybe', total=7, picture='yellow')
        carousel = self.item('car', kind='carousel', platform='ig', lang='en', picture=None)
        for pid, kw in (('skip', {'verdict': 'skip'}), ('red', {'picture': 'red'}), ('none', {'picture': 'none'}),
                        ('ru', {'lang': 'ru'}), ('owner-skipped', {'state': 'skipped'}), ('taken', {'state': 'taken'}),
                        ('old', {'age_days': 20})):
            self.item(pid, **kw)
        result = donor_feed.sync(self.date)
        # owner 05.11: no picture rule and Russian donors too («графика не так нужна», «можешь использовать русских»)
        self.assertEqual(result['feed'], 6)
        screened = {d['id']: d for d in registry.donors(status='screened')}
        self.assertEqual(set(screened), {take, maybe, carousel, 'yt:red', 'yt:none', 'yt:ru'})
        self.assertEqual(screened[take]['score'], 12)   # the feed's total (no +1 for a green picture since 05.11)
        self.assertEqual(screened[maybe]['score'], 7)
        self.assertEqual(screened[take]['card']['source'], 'feed')
        self.assertEqual(screened[take]['tools'], ['Pomelli'])

    def test_reel_uses_its_youtube_copy(self):
        reel = self.item('reel', platform='ig', yt_copy='https://www.youtube.com/shorts/copy1')
        donor_feed.sync(self.date)
        donor = registry.get_donor(reel)
        self.assertEqual((donor['url'], donor['platform']), ('https://www.youtube.com/shorts/copy1', 'youtube'))

    def test_owner_skip_drops_and_unplanned_picks_return(self):
        gone = self.item('gone')
        donor_feed.sync(self.date)
        conn = sqlite3.connect(str(common.FEED_DB))
        conn.execute("UPDATE items SET state='skipped' WHERE key=?", (gone,))
        conn.commit()
        conn.close()
        kept = self.item('kept')
        donor_feed.sync(self.date)
        self.assertEqual(registry.get_donor(gone)['status'], 'rejected')
        registry.set_donor(kept, status='picked', picked_for='2026-10-12')
        result = donor_feed.sync(self.date)
        self.assertEqual(result['released'], 1)
        self.assertEqual((registry.get_donor(kept)['status'], registry.get_donor(kept)['picked_for']), ('screened', None))

    def test_quota_follows_the_active_accounts(self):
        self.account(schedule={'carousel': '12:00', 'video': '18:00'})
        for n in range(5):
            self.item(f'v{n}', total=8 + n, topic=f'Тема {n} Tool{n}')
            self.item(f'c{n}', kind='carousel', platform='ig', picture=None, topic=f'Карусель {n} Car{n}')
        fake_bot = types.SimpleNamespace(carousel_donor=mock.Mock(), reel_donor=mock.Mock())
        with mock.patch.dict(sys.modules, {'feed_bot': fake_bot, 'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            result = donor_feed.pick(self.date)
        self.assertEqual(len(result['picked']['video']), 1)
        self.assertEqual(len(result['picked']['carousel']), 1)
        self.assertEqual(len(result['reserve']['video']), 2)
        self.assertEqual(result['picked']['video'], ['yt:v4'])   # the strongest
        self.assertEqual(result['prepare']['prepared'], 3)       # the Instagram carousels: 1 picked + 2 reserve
        self.assertEqual(fake_bot.carousel_donor.call_count, 3)

    def test_failed_preparing_fails_the_donor(self):
        self.account(schedule={'carousel': '12:00'})
        self.item('c1', kind='carousel', platform='ig', picture=None)
        fake_bot = types.SimpleNamespace(carousel_donor=mock.Mock(side_effect=RuntimeError('слайды не скачались')),
                                         reel_donor=mock.Mock())
        with mock.patch.dict(sys.modules, {'feed_bot': fake_bot, 'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            result = donor_feed.pick(self.date)
        self.assertEqual(result['prepare']['failed'], ['ig:c1'])
        self.assertEqual(registry.get_donor('ig:c1')['status'], 'failed')
        self.assertTrue(registry.events(kind='donor_failed'))

    def test_variants_of_strong_used_donors_with_two_accounts(self):
        strong = self.item('strong', total=12)
        weak = self.item('weak', total=8)
        donor_feed.sync(self.date)
        for key, account in ((strong, 'first'), (weak, 'first')):
            registry.set_donor(key, status='used')
            registry.add_release({'id': f'r-{key[3:]}', 'date': '2026-10-12', 'account': account, 'kind': 'video',
                                  'slot_at': '2026-10-12T15:00:00+00:00', 'start_at': '2026-10-12T08:00:00+00:00',
                                  'donor_id': key})
        self.account(id='first')
        self.assertEqual(donor_feed.sync(self.date)['variants'], 0)   # one account: no second one to give it to
        self.account(id='second')
        self.assertEqual(donor_feed.sync(self.date)['variants'], 1)
        twin = registry.get_donor(strong + donor_feed.VARIANT)
        self.assertEqual((twin['status'], twin['url'], twin['card']['variant_of']), ('screened', registry.get_donor(strong)['url'], strong))
        self.assertEqual(twin['score'], 11.5)   # 12 - 0.5 (no +1 for a green picture since 05.11)
        self.assertIsNone(registry.get_donor(weak + donor_feed.VARIANT))
        self.assertEqual(donor_feed.sync(self.date)['variants'], 0)   # once

    def test_brief_of_a_variant_asks_for_another_hook(self):
        self.account(id='first', nick='first_ai')
        second = self.account(id='second', nick='second_ai')
        registry.upsert_donor({'id': 'yt:a', 'url': 'https://youtu.be/a', 'kind': 'video'})
        registry.add_release({'id': 'r1', 'date': '2026-10-12', 'account': 'first', 'kind': 'video',
                              'slot_at': '2026-10-12T15:00:00+00:00', 'start_at': '2026-10-12T08:00:00+00:00',
                              'donor_id': 'yt:a', 'order_slug': 'net-r1'})
        script = common.OBR_JOBS / 'net-r1' / 'script'
        script.mkdir(parents=True)
        common.write_json(script / 'script.json', {'title': 'Заголовок', 'beats': [{'spoken_text': 'Первая фраза ролика.'}]})
        donor = {'id': 'yt:a#v2', 'url': 'https://youtu.be/a', 'topic': 'Тема', 'tools': [],
                 'card': {'variant_of': 'yt:a'}}
        text = topics.brief(second, 'video', donor, self.date)
        self.assertIn('## Вариант донора', text)
        self.assertIn('@first_ai', text)
        self.assertIn('«Первая фраза ролика.»', text)
        self.assertNotIn('Вариант донора', topics.brief(second, 'video', {**donor, 'card': {}}, self.date))

    def test_cli_skips_own_collect_and_screen(self):
        for command in (['donors', 'collect'], ['donors', 'screen']):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(command), 0)
            self.assertIn('ленты', json.loads(out.getvalue())['skipped'])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(['donors', 'pick', '--date', 'bad']), 2)

    def test_manual_link_parsing(self):
        cases = {
            'https://youtube.com/shorts/abcdefghijk?si=1': ('yt:abcdefghijk', 'https://www.youtube.com/shorts/abcdefghijk', 'video'),
            'https://www.youtube.com/watch?v=abcdefghijk&t=3': ('yt:abcdefghijk', 'https://www.youtube.com/shorts/abcdefghijk', 'video'),
            'youtu.be/abcdefghijk': ('yt:abcdefghijk', 'https://www.youtube.com/shorts/abcdefghijk', 'video'),
            'https://www.instagram.com/reel/DeXyZ12_ab/?igsh=1': ('ig:DeXyZ12_ab', 'https://www.instagram.com/reel/DeXyZ12_ab/', 'video'),
            'https://www.instagram.com/someone/p/DeXyZ12_ab/': ('ig:DeXyZ12_ab', 'https://www.instagram.com/p/DeXyZ12_ab/', 'carousel'),
        }
        for url, (key, canonical, kind) in cases.items():
            with self.subTest(url=url):
                got = manual.parse(url)
                self.assertEqual((got['id'], got['url'], got['kind']), (key, canonical, kind))
        self.assertEqual(manual.parse('https://www.instagram.com/p/DeXyZ12_ab/', 'video')['url'],
                         'https://www.instagram.com/reel/DeXyZ12_ab/')
        for bad in ('', 'https://example.com/shorts/abcdefghijk', 'https://youtube.com/shorts/short', 'javascript:alert(1)'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                manual.parse(bad)
        with self.assertRaises(ValueError):
            manual.parse('https://youtu.be/abcdefghijk', 'story')

    def test_manual_add_remove_and_duplicates(self):
        first = manual.add('https://youtu.be/abcdefghijk', note='  Классный   разбор  ')
        self.assertEqual(first['note'], 'Классный разбор')
        with self.assertRaisesRegex(ValueError, 'уже в базе'):
            manual.add('https://www.youtube.com/shorts/abcdefghijk')
        manual.add('https://www.instagram.com/reel/DeXyZ12_ab/')
        self.assertEqual([x['id'] for x in manual.load()], ['yt:abcdefghijk', 'ig:DeXyZ12_ab'])
        self.assertTrue(manual.remove('yt:abcdefghijk'))
        self.assertFalse(manual.remove('yt:abcdefghijk'))
        self.assertEqual([x['id'] for x in manual.load()], ['ig:DeXyZ12_ab'])

    def test_manual_links_go_first_without_check_or_age_limit(self):
        self.account(schedule={'video': '18:00'})
        for n in range(3):
            self.item(f'f{n}', total=13, topic=f'Тема {n} Tool{n}')
        manual.add('https://youtu.be/firstlink01', note='Первая своя')
        manual.add('https://youtu.be/secondlnk02', note='Вторая своя')
        old = {'title': 'Old liked short', 'channel': 'Nick', 'lang': 'en', 'published_at': '2026-07-01T00:00:00+00:00'}
        with mock.patch.object(donor_feed, '_youtube_meta', return_value=old) as fetch, \
                mock.patch.dict(sys.modules, {'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            result = donor_feed.pick(self.date)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(result['picked']['video'], ['yt:firstlink01'])   # the earliest own link, before 13/14 feed
            self.assertEqual(result['reserve']['video'][0], 'yt:secondlnk02')
            donor = registry.get_donor('yt:firstlink01')
            self.assertEqual((donor['verdict'], donor['topic'], donor['card']['source']), ('take', 'Первая своя', 'manual'))
            donor_feed.sync(self.date)
            self.assertEqual(fetch.call_count, 2)   # read once per link
        manual.remove('yt:secondlnk02')
        registry.set_donor('yt:secondlnk02', status='screened', picked_for=None)
        donor_feed.sync(self.date)
        self.assertEqual(registry.get_donor('yt:secondlnk02')['status'], 'rejected')

    def test_donor_over_15_minutes_never_enters_the_pool(self):
        # owner 26.11 «чтобы он другого брал»: a 36:30 link failed its order (obr takes ≤ 900 s)
        self.account(schedule={'video': '18:00'})
        self.item('fine', total=13, topic='Тема Tool1')
        long_feed = self.item('longfeed', total=14, topic='Длинный Tool2')
        conn = sqlite3.connect(str(common.FEED_DB))
        conn.execute('UPDATE items SET duration=? WHERE key=?', (1200, long_feed))
        conn.commit()
        conn.close()
        manual.add('https://youtu.be/longlink001', note='Разбор, не донор')
        with mock.patch.object(donor_feed, '_youtube_meta', return_value={'title': 'Long', 'duration': 2190}), \
                mock.patch.dict(sys.modules, {'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            result = donor_feed.pick(self.date)
        self.assertEqual(result['picked']['video'], ['yt:fine'])
        own = registry.get_donor('yt:longlink001')
        self.assertEqual((own['status'], own['note']), ('rejected', donor_feed.TOO_LONG))
        pool = {d['id'] for d in registry.donors(status=('screened', 'picked', 'reserve'))}
        self.assertNotIn(long_feed, pool)
        self.assertNotIn('yt:longlink001', pool)
        self.assertTrue(donor_feed.too_long(901) and not donor_feed.too_long(900) and not donor_feed.too_long(None))

    def test_manual_link_topic_comes_from_its_speech(self):
        # owner 21.11: the topic was the caption's first line («жду тебя в комментариях»)
        self.account(schedule={'video': '18:00'})
        manual.add('https://www.instagram.com/reel/DeHeard01x/')
        meta = {'title': 'жду тебя в комментариях', 'channel': 'author',
                'ig': {'video_url': 'https://cdn/x.mp4', 'caption': 'жду тебя в комментариях'}}
        self.heard_speech.return_value = {'lines': [[0.0, 'Claude Code сжигает токены, пока не включишь Code Mode'],
                                                    [40.0, 'Напиши в комментариях слово режим']],
                                          'source': 'тест', 'lang': 'ru'}
        calls = []

        def fake(tag, prompt, schema):
            calls.append(tag)
            self.assertIn('Code Mode', prompt)
            self.assertIn('может быть не о том', prompt)
            return {'topic': 'Code Mode в Claude Code экономит лимит', 'tools': ['Code Mode', 'Claude Code', 'Code Mode'],
                    'pain': 2, 'pain_kind': 'limits', 'pain_line': 'Лимит кончается к обеду',
                    'solution_line': 'Включу режим — лимита хватит на день', 'cta_at': 40}

        ai.set_fake(fake)
        with mock.patch.object(donor_feed, '_instagram_meta', return_value=meta), \
                mock.patch.dict(sys.modules, {'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            donor_feed.sync(self.date)
            donor_feed.sync(self.date)
        self.assertEqual(calls, ['donor-heard'])   # heard once
        donor = registry.get_donor('ig:DeHeard01x')
        self.assertEqual(donor['topic'], 'Code Mode в Claude Code экономит лимит')
        self.assertEqual(list(donor['tools']), ['Code Mode', 'Claude Code'])
        self.assertEqual((donor['card']['pain'], donor['card']['cta_at']), (2, 40))
        self.assertIn('Лимит кончается к обеду', topics._pain_line(donor)[0])
        self.assertIn('около 40 с', topics._cta_line(donor)[0])
        self.assertIn('donor_skip', topics._cta_line(donor)[0])

    def test_manual_link_without_speech_keeps_its_title_and_waits(self):
        self.account(schedule={'video': '18:00'})
        manual.add('https://youtu.be/nospeech001', note='')
        with mock.patch.object(donor_feed, '_youtube_meta', return_value={'title': 'Old title'}), \
                mock.patch.dict(sys.modules, {'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            donor_feed.sync(self.date)
            donor_feed.sync(self.date)
            self.assertEqual(self.heard_speech.call_count, 1)   # not again within 6 h
            common.set_now('2026-10-13T12:00:00+00:00')
            donor_feed.sync(self.date)
            self.assertEqual(self.heard_speech.call_count, 2)
        donor = registry.get_donor('yt:nospeech001')
        self.assertEqual((donor['topic'], donor['card']['meta']['heard']['tries']), ('Old title', 2))

    def test_feed_reel_with_stale_url_refreshes_from_apify(self):
        self.account(schedule={'video': '18:00'})
        key = self.item('StaleFeed01', platform='ig')
        donor_feed.sync(self.date)
        registry.set_donor(key, status='picked', picked_for=self.date)
        calls = []
        def fake_reel_donor(it):
            url = json.loads(dict(it).get('extra') or '{}').get('video_url') or 'expired'
            calls.append(url)
            if url == 'expired':
                raise RuntimeError('видео рилса не скачалось: ссылка Apify устарела')
        fake_bot = types.SimpleNamespace(carousel_donor=mock.Mock(), reel_donor=fake_reel_donor)
        fresh = {'ig': {'video_url': 'https://cdn/fresh.mp4', 'cover_url': 'https://cdn/c.jpg'}}
        with mock.patch.object(donor_feed, '_instagram_meta', return_value=fresh), \
                mock.patch.dict(sys.modules, {'feed_bot': fake_bot, 'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            res = donor_feed.prepare(self.date)
        self.assertEqual(res, {'prepared': 1, 'failed': []})
        self.assertEqual(calls, ['expired', 'https://cdn/fresh.mp4'])

    def test_manual_reel_also_in_feed_with_stale_url_uses_fresh_meta(self):
        self.account(schedule={'video': '18:00'})
        self.item('StaleMan01', platform='ig')
        manual.add('https://www.instagram.com/reel/StaleMan01/')
        meta = {'title': 'Reel', 'channel': 'author', 'ig': {'video_url': 'https://cdn/fresh_manual.mp4', 'caption': 'Reel'}}
        calls = []
        def fake_reel_donor(it):
            url = json.loads(dict(it).get('extra') or '{}').get('video_url') or 'old_feed'
            calls.append(url)
            if url == 'old_feed':
                raise RuntimeError('видео рилса не скачалось: ссылка Apify устарела')
        fake_bot = types.SimpleNamespace(carousel_donor=mock.Mock(), reel_donor=fake_reel_donor)
        with mock.patch.object(donor_feed, '_instagram_meta', return_value=meta), \
                mock.patch.dict(sys.modules, {'feed_bot': fake_bot, 'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            res = donor_feed.pick(self.date)
        self.assertEqual(res['prepare']['prepared'], 1)
        self.assertEqual(calls, ['old_feed', 'https://cdn/fresh_manual.mp4'])

    def test_manual_reel_outside_the_feed_is_prepared_from_apify(self):
        self.account(schedule={'video': '18:00'})
        manual.add('https://www.instagram.com/reel/DeXyZ12_ab/')
        meta = {'title': 'Reel', 'channel': 'author', 'ig': {'video_url': 'https://cdn/x.mp4', 'caption': 'Reel'}}
        fake_bot = types.SimpleNamespace(carousel_donor=mock.Mock(), reel_donor=mock.Mock())
        with mock.patch.object(donor_feed, '_instagram_meta', return_value=meta), \
                mock.patch.dict(sys.modules, {'feed_bot': fake_bot, 'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            result = donor_feed.pick(self.date)
        self.assertEqual(result['prepare']['prepared'], 1)
        item = fake_bot.reel_donor.call_args.args[0]
        self.assertEqual((item['pid'], json.loads(item['extra'])['video_url']), ('DeXyZ12_ab', 'https://cdn/x.mp4'))

    def test_deleted_from_the_base_never_reaches_the_network(self):
        kept = self.item('kept', topic='Тема Kept')
        gone = self.item('gone', topic='Тема Gone')
        picked = self.item('picked', topic='Тема Picked')
        donor_feed.sync(self.date)
        registry.set_donor(picked, status='picked', picked_for=self.date)
        manual.add('https://youtu.be/ownlinkAA01')
        with mock.patch.object(donor_feed, '_youtube_meta', return_value={}):
            donor_feed.sync(self.date)
            self.assertEqual(manual.hide([gone, picked, 'yt:ownlinkAA01']), 3)
            result = donor_feed.sync(self.date)
        self.assertEqual(manual.load(), [])
        self.assertEqual({gone, picked, 'yt:ownlinkAA01'}, manual.hidden())
        self.assertEqual(registry.get_donor(kept)['status'], 'screened')
        for key in (gone, picked, 'yt:ownlinkAA01'):
            self.assertEqual((registry.get_donor(key)['status'], registry.get_donor(key)['note']),
                             ('rejected', 'удалён из базы владельцем'), key)
        self.assertGreaterEqual(result['deleted'] + result['dropped'], 2)
        manual.add('https://youtu.be/ownlinkAA01')   # added again: back in the base
        self.assertNotIn('yt:ownlinkAA01', manual.hidden())
        # «Вернуть»: a feed card comes back to the pool, the own link with its note and old place
        manual.hide(['yt:ownlinkAA01'])
        self.assertEqual(manual.hidden_marks()['yt:ownlinkAA01']['entry']['url'], 'https://www.youtube.com/shorts/ownlinkAA01')
        self.assertEqual(manual.restore([gone, 'yt:ownlinkAA01', 'yt:unknown0001']), 2)
        self.assertEqual([x['id'] for x in manual.load()], ['yt:ownlinkAA01'])
        with mock.patch.object(donor_feed, '_youtube_meta', return_value={}):
            donor_feed.sync(self.date)
        self.assertEqual(registry.get_donor(gone)['status'], 'screened')
        self.assertEqual(registry.get_donor('yt:ownlinkAA01')['status'], 'screened')
        common.set_now('2026-12-01T00:00:00+00:00')
        manual.add('https://youtu.be/ownlinkBB02')   # an old mark ages out on the next write
        self.assertEqual(manual.hidden(), set())

    def test_owner_returns_skipped_cards_to_the_pool(self):
        # owner 2026-10-26: «возможность восстановить из пропущенных»
        dup = self.item('dup', state='dup', topic='Повтор Tool1')
        skipped = self.item('skipped', state='skipped', topic='Пропуск Tool2')
        ru = self.item('ru', lang='ru', state='screened', topic='Русский Tool3')
        red = self.item('red', picture='red', topic='Красная картинка Tool4')
        taken = self.item('taken', state='taken', topic='Взял сам Tool5')
        failed = self.item('failed', topic='Сбой Tool6')
        donor_feed.sync(self.date)
        # owner 05.11: a red picture and a Russian donor come in by themselves now
        self.assertEqual({d['id'] for d in registry.donors(status='screened')}, {failed, ru, red})
        registry.set_donor(failed, status='failed', note='убран владельцем из контент-плана')
        self.assertEqual(manual.allow([dup, skipped, ru, red, taken, failed]), 6)
        donor_feed.sync(self.date)
        screened = {d['id']: d for d in registry.donors(status='screened')}
        self.assertEqual(set(screened), {dup, skipped, ru, red, failed})   # the owner's own «В работу» stays his
        self.assertEqual(screened[ru]['card']['restored_at'], manual.restored()[ru])
        self.assertIsNone(screened[failed]['note'])
        with registry.tx() as conn:   # no language rule when picking either
            self.assertTrue(donor_screen._eligible(screened[ru], common.now(), 14, conn, 'feed'))
        # failed again after the return: out until the owner returns it once more
        registry.set_donor(failed, status='failed')
        donor_feed.sync(self.date)
        self.assertEqual(registry.get_donor(failed)['status'], 'failed')
        common.set_now('2026-10-13T04:00:00+00:00')
        manual.allow([failed])
        donor_feed.sync(self.date)
        self.assertEqual(registry.get_donor(failed)['status'], 'screened')
        # a deletion wins over the return; the marks age out like the deletions
        manual.hide([dup])
        donor_feed.sync(self.date)
        self.assertEqual(registry.get_donor(dup)['status'], 'rejected')
        common.set_now('2026-12-01T00:00:00+00:00')
        manual.add('https://youtu.be/ownlinkCC03')
        self.assertEqual(manual.restored(), {})

    def test_feed_donors_wait_for_the_owners_pass(self):
        # owner 2026-10-28: «оценка — прошёл он мою проверку или нет… донор только после моего одобрения»
        common.write_json(common.CONFIG_FILE, {'donor_source': 'feed', 'donor_approval': True})
        first = self.item('first', total=12, topic='Тема First')
        second = self.item('second', total=9, topic='Тема Second')
        manual.add('https://youtu.be/ownlinkDD04')
        with mock.patch.object(donor_feed, '_youtube_meta', return_value={}):
            result = donor_feed.sync(self.date)
            self.assertEqual(result['waiting'], 2)
            self.assertEqual([registry.get_donor(k) for k in (first, second)], [None, None])   # never in the pool
            self.assertEqual(registry.get_donor('yt:ownlinkDD04')['status'], 'screened')   # his own link: no check
            self.assertEqual(manual.approve([first]), 1)
            donor_feed.sync(self.date)
            self.assertEqual(registry.get_donor(first)['status'], 'screened')
            self.assertIsNone(registry.get_donor(second))
            # picked, then the pass taken back: out again; «Не прошёл» after «Прошёл» clears the pass
            registry.set_donor(first, status='picked', picked_for=self.date)
            self.assertEqual(manual.unapprove([first, second]), 1)
            donor_feed.sync(self.date)
            self.assertEqual((registry.get_donor(first)['status'], registry.get_donor(first)['note']),
                             ('rejected', donor_feed.WAITING))
            manual.approve([second])
            manual.hide([second])
            self.assertNotIn(second, manual.approved())
            # «Прошёл» on a card out of the base brings it back; «Вернуть в очередь» passes it as well
            manual.approve([second])
            self.assertNotIn(second, manual.hidden())
            manual.allow([first])
            self.assertIn(first, manual.approved())
            donor_feed.sync(self.date)
            self.assertEqual({registry.get_donor(k)['status'] for k in (first, second)}, {'screened'})
        # without the switch nothing waits
        common.write_json(common.CONFIG_FILE, {'donor_source': 'feed'})
        self.assertIsNone(donor_feed.approved())
        common.set_now('2027-01-15T00:00:00+00:00')
        manual.add('https://youtu.be/ownlinkEE05')   # an old pass ages out on the next write
        self.assertEqual(manual.approved(), {})

    def test_week_takes_only_passed_donors(self):
        self.account(schedule={'video': '18:00'})
        for n in range(4):
            self.item(f'v{n}', total=6 + n, topic=f'Ролик {n} Tool{n}')
        self.week()
        self.assertEqual(len(self.days('video')), 4)   # planned before the rule
        manual.approve(['yt:v0', 'yt:v1'])
        result = self.week(donor_approval=True)
        self.assertEqual(result['freed']['unapproved'], 2)
        self.assertEqual(sorted(self.days('video').values()), ['yt:v0', 'yt:v1'])
        for key in ('yt:v2', 'yt:v3'):
            self.assertEqual(registry.get_donor(key)['note'], donor_feed.WAITING)
        manual.approve(['yt:v3'])
        self.week(donor_approval=True)
        self.assertEqual(sorted(self.days('video').values()), ['yt:v0', 'yt:v1', 'yt:v3'])

    def week(self, start=None, **config):
        common.write_json(common.CONFIG_FILE, {'donor_source': 'feed', 'plan_days': 7, **config})
        fake_bot = types.SimpleNamespace(carousel_donor=mock.Mock(), reel_donor=mock.Mock())
        with mock.patch.dict(sys.modules, {'feed_bot': fake_bot, 'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            return donor_feed.pick(start or self.date)

    def days(self, kind, account=None):
        rows = [r for r in registry.releases(kind=kind, account=account) if r['state'] != 'skipped' or r['donor_id']]
        return {r['date']: r['donor_id'] for r in rows}

    def test_week_lays_out_the_window_ahead(self):
        self.account(schedule={'carousel': '12:00', 'video': '18:00'})
        for n in range(10):
            self.item(f'v{n}', total=4 + n, topic=f'Ролик {n} Tool{n}')
        for n in range(3):
            self.item(f'c{n}', kind='carousel', platform='ig', picture=None, total=6 + n, topic=f'Карусель {n} Car{n}')
        result = self.week()
        self.assertEqual(len(self.days('video')), 7)
        self.assertEqual(self.days('video')['2026-10-13'], 'yt:v9')   # the strongest first
        # 3 Instagram carousels, then the 3 videos the week left (13 donors for 14 slots)
        carousels = self.days('carousel')
        self.assertEqual([carousels[d] for d in sorted(carousels)], ['ig:c2', 'ig:c1', 'ig:c0', 'yt:v2', 'yt:v1', 'yt:v0'])
        self.assertEqual(result['cover']['video'], {'need': 1, 'days': 7, 'short_from': None})
        self.assertEqual(result['cover']['carousel'], {'need': 1, 'days': 6, 'short_from': '2026-10-19'})
        empty = [r for r in registry.releases(kind='carousel') if r['state'] == 'skipped']
        self.assertEqual(len(empty), 1)
        # reserves for today only; the days ahead tell nothing one by one, the week warns once
        self.assertLessEqual({d['picked_for'] for d in registry.donors(status='reserve')}, {'2026-10-13'})
        self.assertEqual(registry.events(kind='donor_shortage'), [])
        self.assertEqual(len(registry.events(kind='donor_week')), 1)
        # the next run keeps the plan; a new carousel fills the empty day
        before = self.days('video')
        self.item('c9', kind='carousel', platform='ig', picture=None, total=7, topic='Карусель новая Car9')
        self.week()
        self.assertEqual(self.days('video'), before)
        self.assertEqual(self.days('carousel')['2026-10-19'], 'ig:c9')

    def test_week_gives_every_donor_to_two_accounts(self):
        self.account(id='first', schedule={'video': '18:00'})
        self.account(id='second', schedule={'video': '18:00'})
        for n in range(4):
            self.item(f'v{n}', total=6 + n, topic=f'Ролик {n} Tool{n}')
        self.week(variant_min_total=0)
        day1 = {r['account']: r['donor_id'] for r in registry.releases(date='2026-10-13')}
        day2 = {r['account']: r['donor_id'] for r in registry.releases(date='2026-10-14')}
        self.assertEqual(sorted(day1.values()), ['yt:v2', 'yt:v3'])
        # the day after, each account gets the other one's donor (another hook in the brief)
        self.assertEqual(day2, {'first': day1['second'] + donor_feed.VARIANT, 'second': day1['first'] + donor_feed.VARIANT})

    def test_deleted_planned_donor_is_replaced(self):
        self.account(schedule={'video': '18:00'})
        for n in range(9):
            self.item(f'v{n}', total=4 + n, topic=f'Ролик {n} Tool{n}')
        self.week()
        gone = self.days('video')['2026-10-15']
        manual.hide([gone])
        result = self.week()
        self.assertEqual(result['freed']['deleted'], 1)
        days = self.days('video')
        self.assertEqual(len(days), 7)
        self.assertNotIn(gone, days.values())
        self.assertEqual(registry.get_donor(gone)['status'], 'rejected')

    def test_past_days_planned_release_gives_the_donor_back(self):
        self.account(schedule={'video': '18:00'})
        self.item('v1', total=12, topic='Ролик Tool1')
        self.week()
        self.assertEqual(self.days('video'), {'2026-10-13': 'yt:v1'})
        common.set_now('2026-10-15T03:00:00+00:00')   # the network was stopped for two days
        result = self.week('2026-10-15')
        self.assertEqual(result['freed']['stale'], 1)
        old = registry.releases(date='2026-10-13')[0]
        self.assertEqual((old['state'], old['donor_id'], old['error']), ('skipped', None, donor_feed.STALE))
        self.assertEqual(self.days('video'), {'2026-10-15': 'yt:v1'})

    def test_cli_lays_out_the_week_while_stopped(self):
        self.account(schedule={'video': '18:00'})
        self.item('v1', total=12, topic='Ролик Tool1')
        common.write_json(common.CONFIG_FILE, {'donor_source': 'feed', 'plan_days': 7})
        common.set_running(False, 'test')
        for command, skipped in ((['plan'], True), (['donors', 'pick'], False)):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), \
                    mock.patch.dict(sys.modules, {'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
                self.assertEqual(cli.main(command), 0)
            self.assertEqual('skipped' in json.loads(out.getvalue()), skipped, command)
        self.assertEqual(self.days('video'), {'2026-10-13': 'yt:v1'})
        self.assertEqual(registry.events(kind='donor_week'), [])   # stopped: the warnings wait

    def test_trusted_channel_needs_no_picture_or_language_rule(self):
        self.account(schedule={'video': '18:00'})
        rinat = self.item('rinat', lang='ru', picture='yellow', state='screened', total=13, topic='Ролик Рината Tool1',
                          trusted='@RinatSuleyman')
        self.item('ru', lang='ru', state='screened', topic='Чужой русский Tool2')
        self.item('red', lang='ru', picture='red', state='screened', total=14, topic='Ролик Рината Tool3',
                  trusted='@RinatSuleyman')   # owner 23.10: its picture he judges himself — a red one comes in
        result = self.week()
        self.assertEqual(result['feed']['feed'], 3)   # owner 05.11: the other Russian donor comes in too
        self.assertEqual(self.days('video')['2026-10-13'], 'yt:red')   # the stronger one, red or not
        self.assertEqual(registry.get_donor(rinat)['card']['trusted'], '@RinatSuleyman')

    def test_pain_donors_take_the_day_first(self):
        # owner 05.11: «в первую очередь темы с массовой болью» — before the trusted channel's share and the score
        self.account(schedule={'video': '18:00'})
        self.item('strong', total=14, topic='Сильный узкий Tool1', trusted='@RinatSuleyman', lang='ru', state='screened')
        pain = self.item('pain', total=9, topic='Лимит кончается Tool2', pain=2, pain_line='Лимит кончается к обеду')
        self.week(trusted_share=1)
        self.assertEqual(self.days('video')['2026-10-13'], pain)
        donor = registry.get_donor(pain)
        self.assertEqual((donor['card']['pain'], donor['card']['pain_line']), (2, 'Лимит кончается к обеду'))
        brief = topics.brief({'id': 'pilot', 'nick': 'pilot'}, 'video', donor, '2026-10-13')
        self.assertIn('Боль зрителя: Лимит кончается к обеду (лимиты, деньги и подписки).', brief)

    def test_pain_goes_to_the_pain_order_accounts(self):
        # owner 05.11: the strongest pain of the day — to the accounts of config pain_order first
        self.account(id='first', schedule={'video': '18:00'})
        self.account(id='second', schedule={'video': '18:00'})
        self.item('plain', total=14, topic='Узкий Tool1')
        pain = self.item('pain', total=9, topic='Лимит Tool2', pain=2)
        self.week(pain_order=['second', 'first'])
        self.assertEqual(self.days('video', account='second')['2026-10-13'], pain)

    def test_week_puts_videos_in_empty_carousel_slots(self):
        self.account(schedule={'carousel': '12:00', 'video': '18:00'})
        for n in range(10):
            self.item(f'v{n}', total=4 + n, topic=f'Ролик {n} Tool{n}')
        self.item('c0', kind='carousel', platform='ig', picture=None, total=8, topic='Карусель Car0')
        for n in range(5):   # 4 go to the even days' videos, one is left
            self.item(f'r{n}', lang='ru', picture='yellow', state='screened', total=5, topic=f'Ролик Рината {n} Rin{n}',
                      trusted='@RinatSuleyman')
        result = self.week()
        self.assertEqual(len(self.days('video')), 7)
        carousels = self.days('carousel')
        self.assertEqual(len(carousels), 7)   # the Instagram one + 6 videos the week left
        self.assertEqual(carousels['2026-10-13'], 'ig:c0')
        self.assertTrue(carousels['2026-10-14'].startswith('yt:r'))   # Russian first: a carousel retells it in Russian
        self.assertEqual(result['as_carousel'], 6)
        self.assertEqual(result['cover']['carousel'], {'need': 1, 'days': 7, 'short_from': None})

    def test_week_alternates_the_trusted_channel_and_the_search(self):
        self.account(schedule={'video': '18:00'})
        for n in range(6):   # the search's «maybe» against the channel's «take»: still half
            self.item(f'v{n}', verdict='maybe', total=8 + n, topic=f'Ролик {n} Tool{n}')
        for n in range(6):
            self.item(f'r{n}', lang='ru', picture='yellow', state='screened', total=6, topic=f'Ролик Рината {n} Rin{n}',
                      trusted='@RinatSuleyman')
        self.week()
        days = self.days('video')
        self.assertEqual([d for d in sorted(days) if days[d].startswith('yt:r')],
                         ['2026-10-13', '2026-10-15', '2026-10-17', '2026-10-19'])   # half — with lower scores too
        self.assertEqual(days['2026-10-14'], 'yt:v5')

    def test_week_takes_all_videos_from_the_trusted_channel_with_full_share(self):
        self.account(schedule={'video': '18:00'})
        for n in range(6):
            self.item(f'v{n}', verdict='maybe', total=8 + n, topic=f'Ролик {n} Tool{n}')
        for n in range(5):
            self.item(f'r{n}', lang='ru', picture='yellow', state='screened', total=6, topic=f'Ролик Рината {n} Rin{n}',
                      trusted='@RinatSuleyman')
        self.week(trusted_share=1)
        days = self.days('video')
        self.assertEqual([d for d in sorted(days) if days[d].startswith('yt:r')],
                         ['2026-10-13', '2026-10-14', '2026-10-15', '2026-10-16', '2026-10-17'])
        self.assertTrue(days['2026-10-18'].startswith('yt:v'))   # the search fills only what the channel lacks
        self.assertTrue(days['2026-10-19'].startswith('yt:v'))

    def test_trusted_pick_stays_a_month(self):
        self.account(schedule={'video': '18:00'})
        old = self.item('old', lang='ru', picture='yellow', state='screened', total=10, topic='Ролик Рината Rin1',
                        trusted='@RinatSuleyman', age_days=25)
        self.item('stale', total=14, topic='Старый поиск Tool9', age_days=20)   # the search's: 14 days
        self.week()
        self.assertEqual(self.days('video'), {'2026-10-13': old})

    def test_a_card_the_bot_marked_taken_comes_back_to_the_pool(self):
        self.account(schedule={'video': '18:00'})
        self.item('v1', total=12, topic='Ролик Tool1', state='net')
        self.week()
        self.assertEqual(self.days('video'), {'2026-10-13': 'yt:v1'})

    def test_own_screening_is_ignored_in_feed_mode(self):
        self.account(schedule={'video': '18:00'})
        registry.upsert_donor({'id': 'yt:own', 'url': 'https://youtu.be/own', 'kind': 'video', 'lang': 'en',
                               'published_at': '2026-10-12T03:00:00+00:00'})
        registry.set_donor('yt:own', status='screened', verdict='take', score=10, topic='Своя тема',
                           card={'has_voice': True, 'is_ad': False})
        self.item('fed', total=8)
        with mock.patch.dict(sys.modules, {'feed': types.SimpleNamespace(COMMON_NAMES=set())}):
            result = donor_feed.pick(self.date)
        self.assertEqual(result['picked']['video'], ['yt:fed'])

    # owner 2026-11-06: «чтобы один донор с его темой мог пойти на все 5 аватаров… в базу доноров в кнопку»
    def five(self, donors=40):
        for name in ('a1', 'a2', 'a3', 'a4', 'a5'):
            self.account(id=name, nick=f'{name}_ai', schedule={'video': '18:00'})
        for n in range(donors):   # short tool names: topics._same_tool reads Tool3 and Tool38 as one tool
            self.item(f'v{n}', total=10 + n % 3, topic=f'Ролик {n} Q{chr(97 + n // 26)}{chr(97 + n % 26)}')
        return self.item('weak', total=4, topic='Слабый, но нужный Weak1')

    def copies_of(self, base):
        return sorted((r['date'], r['account'], r['donor_id']) for r in registry.releases()
                      if r['donor_id'] and donor_feed.base_of(r['donor_id']) == base)

    def test_everywhere_goes_to_every_account_one_a_day(self):
        weak = self.five()
        manual.approve([f'yt:v{n}' for n in range(40)])
        manual.spread([weak])   # passes the owner's check too
        self.week(variants=False, donor_approval=True)
        rows = self.copies_of(weak)
        self.assertEqual([d for d, _, _ in rows], ['2026-10-13', '2026-10-14', '2026-10-15', '2026-10-16', '2026-10-17'])
        self.assertEqual(sorted(a for _, a, _ in rows), ['a1', 'a2', 'a3', 'a4', 'a5'])   # every avatar, once
        self.assertEqual([i for _, _, i in rows], [weak] + [f'{weak}#v{n}' for n in range(2, 6)])
        # the other donors still go to one account (config variants false)
        self.assertEqual([r['donor_id'] for r in registry.releases()
                          if r['donor_id'] and donor_feed.is_copy(r['donor_id']) and not r['donor_id'].startswith(weak)], [])
        last = registry.get_donor(rows[-1][2])
        self.assertTrue(last['card']['everywhere'])
        text = topics.brief({'id': rows[-1][1], 'nick': rows[-1][1]}, 'video', last, rows[-1][0])
        self.assertIn('## Вариант донора', text)
        self.assertIn(f'Этот донор уже взят для @{rows[0][1]}_ai (2026-10-13), @{rows[1][1]}_ai (2026-10-14)', text)
        self.assertEqual(sum(f'@{a}_ai (' in text for _, a, _ in rows[:-1]), 4)

    def test_everywhere_lifts_the_age_rule_for_an_old_hit(self):
        weak = self.five(donors=0)
        self.week(variants=False)   # an ordinary donor: one account
        self.assertEqual(len(self.copies_of(weak)), 1)
        # a month later the owner sends the hit everywhere: its copies are as old as it is
        old = common.now().timestamp() - 30 * 86400
        conn = sqlite3.connect(str(common.FEED_DB))
        conn.execute('UPDATE items SET published=? WHERE key=?', (old, weak))
        conn.commit()
        conn.close()
        registry.set_donor(weak, published_at=common.iso(dt.datetime.fromtimestamp(old, dt.timezone.utc)))
        manual.spread([weak])
        self.week(variants=False)
        self.assertEqual(len(self.copies_of(weak)), 5)

    def test_everywhere_taken_back_empties_the_copies_not_started(self):
        weak = self.five()
        manual.spread([weak])
        self.week(variants=False)
        first = self.copies_of(weak)[0]
        self.assertEqual(len(self.copies_of(weak)), 5)
        manual.unspread([weak])
        result = self.week(variants=False)
        self.assertEqual(result['freed']['unspread'], 4)
        self.assertEqual(self.copies_of(weak), [first])   # the donor's own release stays
        for n in range(2, 6):
            self.assertEqual(registry.get_donor(f'{weak}#v{n}')['note'], donor_feed.UNSPREAD)
        self.assertNotIn('everywhere', registry.get_donor(weak)['card'])
        self.assertEqual(len([r for r in registry.releases() if r['donor_id']]), 35)   # the days took other donors
        registry.set_release(next(r['id'] for r in registry.releases(date=first[0], account=first[1])), state='published')
        manual.spread([weak])   # marked again: the copies come back to the pool, a new day takes the next one
        self.week('2026-10-14', variants=False)
        self.assertEqual([registry.get_donor(f'{weak}#v{n}')['status'] for n in range(2, 6)].count('rejected'), 0)
        self.assertEqual(len(self.copies_of(weak)), 2)

    def test_everywhere_skips_an_account_that_had_the_tool(self):
        weak = self.five()
        registry.add_release({'id': 'old-a3', 'date': '2026-10-10', 'account': 'a3', 'kind': 'video', 'state': 'published',
                              'slot_at': '2026-10-10T15:00:00+00:00', 'start_at': '2026-10-10T08:00:00+00:00',
                              'topic': 'Другое про Weak1', 'tools': ['Weak1']})
        manual.spread([weak])
        self.week(variants=False)
        rows = self.copies_of(weak)
        self.assertEqual(sorted(a for _, a, _ in rows), ['a1', 'a2', 'a4', 'a5'])
        # the copy no account can take waits in the pool, it holds no day's slot
        self.assertEqual(len([r for r in registry.releases(date='2026-10-18') if r['donor_id']]), 5)
