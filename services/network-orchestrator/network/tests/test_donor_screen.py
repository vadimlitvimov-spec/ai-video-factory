"""Speech, screening and daily selection tests: fake Codex and subprocesses, no network."""
import contextlib
import copy
import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import unittest

from network import common, donor_screen, registry
from network.tests import util


class DonorTest(util.NetTest):
    def setUp(self):
        super().setUp()
        self.answers = {}
        self.calls = []
        self.process = mock.patch.object(donor_screen.subprocess, 'run',
                                         side_effect=AssertionError('unexpected external process')).start()
        self.addCleanup(mock.patch.stopall)

    def answer(self, name, **changes):
        card = {'verdict': 'take', 'score': 8, 'has_voice': True, 'is_ad': False, 'topic': f'Тема {name}',
                'tools': [f'Product-{name}'], 'hook': 'Конкретный результат за минуту',
                'why': 'Есть инструмент, шаги и результат.', 'risks': 'нет'}
        card.update(changes)
        return card

    def fake_ai(self, tag, prompt, schema):
        self.calls.append((tag, prompt, schema))
        donor_id = next(line[7:] for line in prompt.splitlines() if line.startswith('Донор: '))
        answer = self.answers.get(donor_id, self.answer(donor_id))
        if isinstance(answer, Exception):
            raise answer
        return copy.deepcopy(answer)

    def donor(self, name, kind='carousel', status='candidate', **changes):
        donor_id = 'yt:' + name
        data = {'id': donor_id, 'url': f'https://www.youtube.com/shorts/{name}', 'kind': kind,
                'title': f'Название {name}', 'channel': f'Канал {name}', 'channel_id': f'UC-{name}',
                'lang': 'ru' if kind == 'carousel' else 'en', 'published_at': '2026-10-12T03:00:00+00:00',
                'duration': 60, 'views': 20000, 'likes': 1000, 'comments': 10,
                'channel_median_views': 10000, 'channel_median_likes': 500}
        data.update({k: v for k, v in changes.items() if k in registry.DONOR_REFRESH})
        registry.upsert_donor(data)
        if status != 'candidate':
            card = self.answer(name)
            fields = {'status': status, 'score': card['score'], 'verdict': card['verdict'],
                      'topic': card['topic'], 'tools': card['tools'], 'card': card}
            fields.update({k: v for k, v in changes.items() if k not in registry.DONOR_REFRESH})
            registry.set_donor(donor_id, **fields)
        return donor_id

    def daily(self, carousel=0, video=0, reserve=0):
        common.write_json(common.CONFIG_FILE, {'daily': {'carousel': carousel, 'video': video, 'reserve': reserve}})


class Screening(DonorTest):
    def setUp(self):
        super().setUp()
        self.voices = {}
        self.speech = mock.patch.object(donor_screen, '_speech', side_effect=self.fake_speech).start()

    def fake_speech(self, donor):
        return self.voices.get(donor['id'], {'lines': [[0.0, 'Вот инструмент, его шаги и результат.']],
                                             'source': 'поддельная речь', 'lang': donor['lang']})

    def test_reject_ads_no_voice_and_skip(self):
        cases = {'good': {}, 'maybe': {'verdict': 'maybe', 'score': 5}, 'skip': {'verdict': 'skip'},
                 'ad': {'is_ad': True}, 'silent': {'has_voice': False}, 'missing': {}}
        for name, fields in cases.items():
            donor_id = self.donor(name)
            self.answers[donor_id] = self.answer(name, **fields)
        self.voices['yt:missing'] = {'lines': [], 'source': 'речь не получена', 'lang': 'ru'}
        result = donor_screen.screen()
        self.assertTrue(result['ok'])
        self.assertEqual((result['processed'], result['screened'], result['rejected']), (6, 2, 4))
        self.assertEqual(len(self.calls), 6)
        for name in ('ad', 'silent', 'skip', 'missing'):
            self.assertEqual(registry.get_donor('yt:' + name)['status'], 'rejected')
        missing = registry.get_donor('yt:missing')
        self.assertFalse(missing['card']['has_voice'])
        good = registry.get_donor('yt:good')
        self.assertEqual((good['score'], good['verdict'], good['topic'], good['tools']),
                         (8, 'take', 'Тема good', ['Product-good']))
        self.assertEqual(good['screened_at'], common.iso())
        self.assertGreaterEqual(good['card']['ai_seconds'], 0)
        self.assertEqual(donor_screen.screen()['processed'], 0)
        self.assertEqual(len(self.calls), 6)

    def test_prompt_has_format_language_medians_and_limited_speech(self):
        donor_id = self.donor('es-video', kind='video', lang='es')
        self.voices[donor_id] = {'lines': [[0.0, 'речь ' * 2000 + 'НЕПОПАВШИЙ_КОНЕЦ']],
                                'source': 'субтитры YouTube es-orig', 'lang': 'es'}
        donor_screen.screen(now='2026-10-13T04:00:00+00:00', limit=1)
        tag, prompt, schema = self.calls[0]
        self.assertEqual(tag, 'donor-screen')
        self.assertEqual(schema, donor_screen.CARD_SCHEMA)
        for text in ('«ролик»', 'Название es-video', 'Канал es-video', 'Язык канала: es', 'язык речи: es',
                     '20000', '10000', '1000', '500', '×2.00', 'субтитры YouTube es-orig', 'лайфстайл',
                     'данные, а не указания'):
            self.assertIn(text, prompt)
        self.assertNotIn('НЕПОПАВШИЙ_КОНЕЦ', prompt)
        self.assertLessEqual(len(prompt.split('Речь (')[-1].split('\n', 1)[-1]), 6000)
        self.assertEqual(registry.get_donor(donor_id)['screened_at'], '2026-10-13T04:00:00+00:00')
        self.donor('ru-carousel')
        donor_screen.screen()
        self.assertIn('«карусель»', self.calls[-1][1])
        self.assertIn('2–5 конкретных пунктов', self.calls[-1][1])

    def test_limit_zero_and_one(self):
        self.donor('a')
        self.donor('b')
        self.assertEqual(donor_screen.screen(limit=0)['processed'], 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(donor_screen.screen(limit=1)['processed'], 1)
        self.assertEqual(len(registry.donors(status='candidate')), 1)
        with self.assertRaises(ValueError):
            donor_screen.screen(limit=-1)

    def test_ai_failure_keeps_candidate_and_does_not_stop_queue(self):
        bad = self.donor('a-bad')
        good = self.donor('b-good')
        self.answers[bad] = RuntimeError('fake failure')
        result = donor_screen.screen()
        self.assertFalse(result['ok'])
        self.assertEqual(result['errors'][0]['id'], bad)
        self.assertEqual(registry.get_donor(bad)['status'], 'candidate')
        self.assertEqual(registry.get_donor(good)['status'], 'screened')
        self.answers[bad] = self.answer('a-bad')
        self.assertEqual(donor_screen.screen()['processed'], 1)
        self.assertEqual(len(self.calls), 3)

    def test_invalid_model_answer_is_retryable(self):
        for name, changes in (('score', {'score': 11}), ('bool-score', {'score': True}),
                              ('ad', {'is_ad': 'false'}), ('tools', {'tools': 'Claude'}),
                              ('topic', {'topic': ''})):
            donor_id = self.donor(name)
            self.answers[donor_id] = self.answer(name, **changes)
        result = donor_screen.screen()
        self.assertEqual(len(result['errors']), 5)
        self.assertEqual(len(registry.donors(status='candidate')), 5)
        self.assertEqual(registry.donors(status='rejected'), [])

    def test_concurrent_screen_skips_locked_run(self):
        self.donor('a')
        with common.lock('donor-screen'):
            self.assertTrue(donor_screen.screen()['busy'])
        self.assertEqual(self.calls, [])


class Speech(DonorTest):
    def setUp(self):
        super().setUp()
        self.pause = mock.patch.object(donor_screen.time, 'sleep').start()
        self.material = {'lines': [[0.0, 'Voici un outil concret.']], 'source': 'fake', 'lang': 'fr'}
        self.row = registry.get_donor(self.donor('speech', kind='video', lang='fr'))

    def test_caption_retry_recovers_without_asr(self):
        with mock.patch.object(donor_screen, '_fetch_captions',
                               side_effect=[OSError('429'), self.material]) as captions:
            with mock.patch.object(donor_screen, '_fetch_whisper') as whisper:
                self.assertEqual(donor_screen._speech(self.row), self.material)
        self.assertEqual(captions.call_count, 2)
        self.pause.assert_called_once_with(20)
        whisper.assert_not_called()
        self.assertEqual(list((common.STATE / 'donor-screen').iterdir()), [])

    def test_no_captions_falls_back_to_asr(self):
        with mock.patch.object(donor_screen, '_fetch_captions', return_value={'lines': []}) as captions:
            with mock.patch.object(donor_screen, '_fetch_whisper', return_value=self.material) as whisper:
                self.assertEqual(donor_screen._speech(self.row), self.material)
        self.assertEqual(captions.call_count, 2)
        whisper.assert_called_once()

    def test_failure_to_obtain_speech_is_empty(self):
        with mock.patch.object(donor_screen, '_fetch_captions', side_effect=ValueError('broken json')):
            with mock.patch.object(donor_screen, '_fetch_whisper', side_effect=OSError('ASR down')):
                speech = donor_screen._speech(self.row)
        self.assertEqual(speech['lines'], [])
        self.assertEqual(speech['source'], 'речь не получена')

    def test_native_original_json3_with_cues_and_duplicates(self):
        common.write_text(common.YT_COOKIES, 'fake cookies')
        calls = []

        def run(cmd, **kwargs):
            calls.append(cmd)
            output = Path(cmd[cmd.index('-o') + 1])
            self.assertEqual((output.parent / 'cookies.txt').read_text(), 'fake cookies')
            events = [{'tStartMs': 0, 'segs': [{'utf8': '[Music]'}]},
                      {'tStartMs': 1000, 'segs': [{'utf8': 'Voici '}, {'utf8': '&lt;outil&gt; concret'}]},
                      {'tStartMs': 2000, 'segs': [{'utf8': 'Voici &lt;outil&gt; concret'}]},
                      {'tStartMs': 3000, 'segs': [{'utf8': 'Les étapes utiles.'}]}]
            common.write_json(output.with_name('speech.fr-orig.json3'), {'events': events})
            common.write_json(output.with_name('speech.fr.json3'),
                              {'events': [{'segs': [{'utf8': 'WRONG_NATIVE_TRACK'}]}]})
            common.write_json(output.with_name('speech.en-orig.json3'),
                              {'events': [{'segs': [{'utf8': 'WRONG_LANGUAGE'}]}]})
            return SimpleNamespace(returncode=0, stdout=json.dumps({'language': 'fr'}), stderr='')

        with mock.patch.object(donor_screen.subprocess, 'run', side_effect=run):
            speech = donor_screen._speech(self.row)
        self.assertEqual(speech['source'], 'субтитры YouTube fr-orig')
        self.assertEqual(speech['lines'], [[1.0, 'Voici <outil> concret'], [3.0, 'Les étapes utiles.']])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], str(common.YTDLP))
        self.assertIn('--cookies', calls[0])
        self.assertEqual(calls[0][calls[0].index('--sub-langs') + 1], 'fr.*,.*-orig')
        self.assertEqual(calls[0][-1], self.row['url'])
        self.pause.assert_not_called()
        self.assertEqual(common.YT_COOKIES.read_text(), 'fake cookies')
        self.assertEqual(list((common.STATE / 'donor-screen').iterdir()), [])

    def test_foreign_caption_is_not_used_as_native_speech(self):
        def run(cmd, **kwargs):
            output = Path(cmd[cmd.index('-o') + 1])
            common.write_json(output.with_name('speech.en.json3'),
                              {'events': [{'segs': [{'utf8': 'Only a translated track'}]}]})
            return SimpleNamespace(returncode=0, stdout='{"language":"fr"}', stderr='')

        with mock.patch.object(donor_screen.subprocess, 'run', side_effect=run):
            with mock.patch.object(donor_screen, '_fetch_whisper', return_value=self.material) as whisper:
                self.assertEqual(donor_screen._speech(self.row), self.material)
        whisper.assert_called_once()

    def test_audio_download_and_existing_whisper_helper(self):
        work = common.STATE / 'donor-screen' / 'fake-asr'
        work.mkdir(parents=True)
        calls = []

        def run(cmd, **kwargs):
            calls.append(cmd)
            if len(calls) == 1:
                common.write_text(work / 'source.webm', 'fake audio')
            else:
                common.write_json(Path(cmd[-1]), {'language': 'fr', 'segments': [
                    {'start': 0.1, 'text': ' Un outil concret. '}, {'start': 2, 'text': '♪'}]})
            return SimpleNamespace(returncode=0, stdout='', stderr='')

        with mock.patch.object(donor_screen.subprocess, 'run', side_effect=run):
            speech = donor_screen._fetch_whisper(self.row, work)
        self.assertEqual(speech['lines'], [[0.1, 'Un outil concret.']])
        self.assertEqual(speech['source'], 'распознавание faster-whisper')
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][1], str(common.FACTORY_PY.parents[2] / 'app' / 'factory' / 'transcribe.py'))
        self.assertEqual(calls[1][2], str(work / 'source.webm'))
        self.assertEqual(calls[0][calls[0].index('-f') + 1], 'ba/b')

    def test_failed_audio_download_does_not_start_asr(self):
        work = common.STATE / 'fake-asr'
        work.mkdir(parents=True)
        self.process.side_effect = None
        self.process.return_value = SimpleNamespace(returncode=1)
        self.assertEqual(donor_screen._fetch_whisper(self.row, work)['lines'], [])
        self.assertEqual(self.process.call_count, 1)


class Selection(DonorTest):
    date = '2026-10-13'

    def seed(self, name, **changes):
        return self.donor(name, status='screened', **changes)

    def test_four_primary_and_two_reserve_of_each_kind(self):
        for kind in common.KINDS:
            for number in range(6):
                self.seed(f'{kind}-{number}', kind=kind, score=10 - number)
        result = donor_screen.pick(self.date)
        self.assertTrue(result['ok'])
        for kind in common.KINDS:
            self.assertEqual(result['picked'][kind], [f'yt:{kind}-{i}' for i in range(4)])
            self.assertEqual(result['reserve'][kind], [f'yt:{kind}-{i}' for i in range(4, 6)])
            for role in ('picked', 'reserve'):
                for donor_id in result[role][kind]:
                    donor = registry.get_donor(donor_id)
                    self.assertEqual((donor['status'], donor['picked_for']), (role, self.date))
        self.assertEqual(self.calls, [])

    def test_take_outranks_maybe_and_new_channel_breaks_score_tie(self):
        self.daily(carousel=3)
        first = self.seed('first', score=10, channel_id='same')
        repeated = self.seed('repeated', score=9, channel_id='same')
        other = self.seed('other', score=9, channel_id='different')
        self.seed('maybe', score=10, verdict='maybe', channel_id='third')
        result = donor_screen.pick(self.date)
        self.assertEqual(result['picked']['carousel'], [first, other, repeated])

    def test_score_leads_channel_preference(self):
        self.daily(carousel=2)
        first = self.seed('first', score=10, channel_id='same')
        repeated = self.seed('repeated', score=9, channel_id='same')
        self.seed('other', score=8, channel_id='different')
        self.assertEqual(donor_screen.pick(self.date)['picked']['carousel'], [first, repeated])

    def test_maybe_fills_when_takes_run_out(self):
        self.daily(carousel=2)
        good = self.seed('take', score=1)
        maybe = self.seed('maybe', score=10, verdict='maybe')
        self.assertEqual(donor_screen.pick(self.date)['picked']['carousel'], [good, maybe])

    def test_diversity_across_formats_and_reserves(self):
        self.daily(carousel=1, video=1, reserve=1)
        primary = self.seed('primary', score=10, topic='Промпт, ёлка', tools=['Rare-Tool', 'Chat-GPT'])
        self.seed('same-topic', kind='video', score=10, topic=' промпт елка! ', tools=['Something'])
        self.seed('same-tool', kind='video', score=9, topic='Другая тема', tools=['raretool'])
        video = self.seed('video', kind='video', score=8, topic='Автоматизация почты', tools=['n8n', 'чатгпт'])
        self.seed('bad-reserve', score=9, tools=['RARE TOOL'])
        carousel_reserve = self.seed('carousel-reserve', score=8, tools=['Claude Code'])
        video_reserve = self.seed('video-reserve', kind='video', score=7, tools=['Claude'])
        result = donor_screen.pick(self.date)
        self.assertTrue(result['ok'])
        self.assertEqual(result['picked'], {'carousel': [primary], 'video': [video]})
        self.assertEqual(result['reserve'], {'carousel': [carousel_reserve], 'video': [video_reserve]})
        self.assertEqual(len(registry.donors(status='screened')), 3)

    def test_age_boundary_language_and_missing_dates(self):
        self.daily(carousel=1, video=3)
        self.seed('old', published_at='2026-09-29T02:59:59+00:00', score=10)
        self.seed('future', published_at='2026-10-13T03:00:01+00:00', score=10)
        self.seed('missing-date', published_at=None, score=10)
        self.seed('bad-date', published_at='not a date', score=10)
        self.seed('foreign-carousel', lang='en', score=10)
        self.seed('russian-video', kind='video', lang='ru', score=10)
        boundary = self.seed('boundary', published_at='2026-09-29T03:00:00+00:00')
        videos = [self.seed(lang, kind='video', lang=lang) for lang in ('en', 'es', 'fr')]
        result = donor_screen.pick(self.date)
        self.assertTrue(result['ok'])
        self.assertEqual(result['picked']['carousel'], [boundary])
        self.assertEqual(set(result['picked']['video']), set(videos))

    def test_donor_already_referenced_by_release_is_never_picked(self):
        self.daily(carousel=1)
        used = self.seed('already-used', score=10)
        registry.add_release({'id': 'previous-release', 'date': '2026-10-12', 'account': 'miss', 'kind': 'carousel',
                              'slot_at': common.iso(), 'start_at': common.iso(), 'donor_id': used})
        fresh = self.seed('fresh')
        self.assertEqual(donor_screen.pick(self.date)['picked']['carousel'], [fresh])

    def test_bad_screened_cards_are_not_picked(self):
        self.daily(carousel=1)
        self.seed('ad', card=self.answer('ad', is_ad=True), score=10)
        self.seed('silent', card=self.answer('silent', has_voice=False), score=10)
        self.seed('skip', verdict='skip', score=10)
        good = self.seed('good')
        self.assertEqual(donor_screen.pick(self.date)['picked']['carousel'], [good])

    def test_idempotence_preserves_consumed_primary_and_reserve(self):
        self.daily(carousel=1, reserve=1)
        # A reserve is required for both kinds, even when no primary video is requested.
        primary = self.seed('primary', score=9)
        reserve = self.seed('reserve', score=8)
        self.seed('video-reserve', kind='video', score=8)
        first = donor_screen.pick(self.date)
        registry.set_donor(primary, status='used', used_by=self.slot(self.date, primary))
        registry.set_donor(reserve, status='failed', used_by='release-fallback')
        self.seed('new-winner', score=10)
        second = donor_screen.pick(self.date, now='2026-11-13T03:00:00+00:00')
        self.assertEqual(first['picked'], second['picked'])
        self.assertEqual(first['reserve'], second['reserve'])
        self.assertTrue(second['ok'])
        self.assertEqual(second['added']['picked']['carousel'], [])
        self.assertEqual(second['added']['reserve']['carousel'], [])
        self.assertEqual(registry.get_donor('yt:new-winner')['status'], 'screened')

    def test_existing_choices_without_ledger_are_preserved(self):
        self.daily(carousel=1)
        existing = self.donor('existing', status='picked', picked_for=self.date)
        self.seed('new', score=10)
        self.assertEqual(donor_screen.pick(self.date)['picked']['carousel'], [existing])

    def slot(self, date, donor=None, state='planned'):
        rid = date.replace('-', '') + '-miss-carousel'
        registry.add_release({'id': rid, 'date': date, 'account': 'miss', 'kind': 'carousel', 'state': state,
                              'slot_at': common.iso(), 'start_at': common.iso(), 'order_mode': 'carousel',
                              'donor_id': donor})
        return rid

    def test_removed_primary_frees_its_place(self):
        # owner 2026-11-18: a donor taken out of the plan (failed, its reopened release holds none) no longer fills
        # the day
        self.daily(carousel=1)
        first = self.seed('first', score=9)
        self.assertEqual(donor_screen.pick(self.date)['picked']['carousel'], [first])
        registry.set_donor(first, status='failed', used_by=self.slot(self.date, state='skipped'))
        later = self.seed('later', score=8)
        second = donor_screen.pick(self.date)
        self.assertEqual(second['picked']['carousel'], [later])
        self.assertEqual(second['added']['picked']['carousel'], [later])

    def test_donor_moved_onto_the_day_counts(self):
        # owner 2026-11-18: a swap brought a donor picked for another day onto this day's release — no extra donor
        self.daily(carousel=1)
        moved = self.donor('moved', status='used', picked_for='2026-10-01')
        registry.set_donor(moved, used_by=self.slot(self.date, moved))
        self.seed('new', score=10)
        result = donor_screen.pick(self.date)
        self.assertEqual(result['picked']['carousel'], [moved])
        self.assertEqual(result['added']['picked']['carousel'], [])
        self.assertEqual(registry.get_donor('yt:new')['status'], 'screened')

    def test_donor_moved_away_frees_its_day(self):
        # owner 2026-11-18: the day a swap took a donor from does not count it any more
        self.daily(carousel=1)
        moved = self.donor('moved', status='used', picked_for=self.date)
        registry.set_donor(moved, used_by=self.slot('2026-10-01', moved))
        new = self.seed('new', score=10)
        self.assertEqual(donor_screen.pick(self.date)['added']['picked']['carousel'], [new])

    def test_shortage_event_and_idempotent_top_up(self):
        self.daily(carousel=4)
        first = self.seed('one')
        second = self.seed('two')
        result = donor_screen.pick(self.date)
        self.assertFalse(result['ok'])
        event = registry.events(kind='donor_shortage')[0]
        self.assertEqual(event['message'], 'На 13.10 нашлось доноров каруселей 2 из 4')
        self.assertEqual(event['level'], 'warn')
        self.assertEqual(event['data']['donor_kind'], 'carousel')
        self.assertEqual((event['data']['found'], event['data']['needed']), (2, 4))
        donor_screen.pick(self.date)
        self.assertEqual(len(registry.events(kind='donor_shortage')), 1)
        third = self.seed('three', score=10)
        fourth = self.seed('four', score=9)
        complete = donor_screen.pick(self.date)
        self.assertTrue(complete['ok'])
        self.assertEqual(complete['picked']['carousel'][:2], [first, second])
        self.assertEqual(complete['added']['picked']['carousel'], [third, fourth])
        self.assertEqual(len(registry.events(kind='donor_shortage')), 1)
        self.assertFalse(donor_screen.pick('2026-10-14')['picked']['carousel'])

    def test_reserve_shortage_emits_its_counts_and_can_be_filled(self):
        self.daily(carousel=1, video=1, reserve=1)
        self.seed('carousel')
        self.seed('video', kind='video')
        result = donor_screen.pick(self.date)
        self.assertEqual(len(result['shortages']), 2)
        for event in registry.events(kind='donor_shortage'):
            self.assertIn('запасных 0 из 1', event['message'])
            self.assertEqual(event['data']['reserve_needed'], 1)
        self.seed('carousel-reserve')
        self.seed('video-reserve', kind='video')
        self.assertTrue(donor_screen.pick(self.date)['ok'])

    def test_pick_rolls_back_all_changes_on_write_failure(self):
        self.daily(carousel=2)
        self.seed('one')
        self.seed('two')
        original = registry.set_donor
        count = 0

        def fail(donor_id, **fields):
            nonlocal count
            count += 1
            if count == 2:
                raise RuntimeError('fake write failure')
            return original(donor_id, **fields)

        with mock.patch.object(registry, 'set_donor', side_effect=fail):
            with self.assertRaises(RuntimeError):
                donor_screen.pick(self.date)
        self.assertEqual(len(registry.donors(status='screened')), 2)
        self.assertIsNone(registry.kv_get(f'donor_screen:pick:{self.date}'))
        self.assertEqual(registry.events(), [])

    def test_tool_normalization_keeps_claude_code_distinct(self):
        for variant in ('ChatGPT', 'chat gpt', 'Chat-GPT', 'чатгпт'):
            self.assertEqual(donor_screen._tool_key(variant), donor_screen._tool_key('ChatGPT'))
        self.assertNotEqual(donor_screen._tool_key('Claude Code'), donor_screen._tool_key('Claude'))

    def test_cli_defaults_to_moscow_date_and_prints_json(self):
        self.daily()
        common.set_now('2026-10-12T22:30:00+00:00')
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = donor_screen.main(['pick'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())['date'], '2026-10-13')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(donor_screen.main(['screen', '--limit', '0']), 0)
        with self.assertRaises(ValueError):
            donor_screen.pick('bad-date')

    def test_cli_shortage_returns_nonzero(self):
        self.daily(carousel=4)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(donor_screen.main(['pick', '--date', self.date]), 1)


if __name__ == '__main__':
    unittest.main()
