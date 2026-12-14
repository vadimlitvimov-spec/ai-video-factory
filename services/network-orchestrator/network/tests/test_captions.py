"""Captions from temporary mode orders and fake Codex; no external calls."""
import copy
import re
import unittest

from network import captions, common, registry
from network.tests import util


class Captions(util.NetTest):
    def setUp(self):
        super().setUp()
        self.card = self.account(hashtags=['#нейросети', '#Claude', '#ииинструменты'])
        self.calls = []
        self.responses = {
            'caption-reels': {
                'hook': ['Claude помогает разобрать документы.'],
                'body': ['Загрузи файл и задай вопрос.', 'Ответ опирается на текст документа.'],
                'hashtags': ['#Claude', '#документы', '#ии', '#автоматизация'],
            },
            'caption-shorts': {
                'title': 'Как разобрать документы в Claude',
                'body': ['Загрузи документ в Claude.', 'Задай вопросы по его содержимому.'],
                'links': [],
                'hashtags': ['#Claude', '#ии', '#документы'],
                'tags': ['Claude', 'разбор документов', 'нейросети'],
            },
        }

    def fake_ai(self, tag, prompt, schema):
        self.assertIn(tag, self.responses)
        self.assertEqual(schema['type'], 'object')
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(set(schema['required']), set(schema['properties']))
        self.calls.append((tag, prompt, schema))
        return copy.deepcopy(self.responses[tag])

    def carousel(self, text, slug='carousel-test', **out):
        job = common.CAROUSEL_JOBS / slug
        path = common.write_text(job / 'out' / 'caption.md', text)
        return {'id': slug, 'kind': 'carousel', 'account': 'miss',
                'slot_at': common.iso(), 'order_slug': slug,
                'out': {'job': str(job), 'caption': str(path), **out}}

    def video(self, sources=None, script_json=False):
        job = common.OBR_JOBS / 'video-test'
        script = job / 'script' / ('script.json' if script_json else 'narration.txt')
        if script_json:
            common.write_json(script, {'title': 'Неиспользованный заголовок',
                                      'hook_options': [{'text': 'Неиспользованный вариант'}],
                                      'beats': [{'id': 'hook', 'spoken_text': 'Claude разбирает документы.'},
                                                {'id': 'main', 'spoken_text': 'Загрузи файл и задай вопрос.'}]})
        else:
            common.write_text(script, 'Claude разбирает документы.\nЗагрузи файл и задай вопрос.')
        if sources is not None:
            common.write_text(job / 'script' / 'sources.md', sources)
        return {'id': '20261013-miss-video', 'kind': 'video', 'account': 'miss',
                'slot_at': common.iso(), 'out': {'job': str(job), 'script': str(script)}}

    def instagram(self, text, card=None, **out):
        return captions.build(self.carousel(text, **out), card or self.card)['instagram:carousel']

    def shorts(self, sources=None):
        return captions.build(self.video(sources), self.card)['youtube:shorts']

    def test_carousel_keeps_writer_text_and_hashtags_without_duplicates(self):
        text = 'Крючок.\n\nРаскрытие.\n\nПиши «скиллы» в комментариях — пришлю ссылки.\n\n#Нейросети #Claude\n'
        item = self.instagram(text)
        self.assertTrue(item['caption'].startswith(text))
        self.assertEqual(item['word'], 'скиллы')
        tags = re.findall(r'#\w+', item['caption'])
        self.assertEqual(tags, ['#Нейросети', '#Claude', '#ииинструменты'])
        self.assertEqual(self.calls, [])

    def test_no_change_preserves_whitespace(self):
        text = '\nКрючок.\n\nПиши «гайд» в комментариях.\n\n#Claude  \n'
        self.assertEqual(self.instagram(text, self.account(hashtags=[]))['caption'], text)

    def test_account_tags_normalize_and_deduplicate(self):
        card = self.account(hashtags=['Claude', '#CLAUDE', 'ии', '#ИИ', '#файл'])
        self.assertEqual(self.instagram('Текст. #Claude', card)['caption'],
                         'Текст. #Claude\n\n#ии #файл')

    def test_word_from_writer_takes_precedence(self):
        self.assertEqual(self.instagram('Пиши «текст» в комментариях.', word='слайды')['word'], 'слайды')

    def test_word_quote_variants_and_last_cta(self):
        for phrase, expected in [('Пиши «Код»', 'Код'), ('НАПИШИ "гайд"', 'гайд'),
                                 ('Напиши “файл”', 'файл'), ("Пиши 'сайт'", 'сайт'),
                                 ('Пиши «первое». Напиши «второе».', 'второе')]:
            with self.subTest(phrase=phrase):
                self.assertEqual(self.instagram(phrase)['word'], expected)
        self.assertIsNone(self.instagram('Подпишись на аккаунт.')['word'])

    def test_hashtag_count_cuts_from_end(self):
        text = 'Текст остаётся.\n\n' + ' '.join('#тег' + str(i) for i in range(35))
        item = self.instagram(text, self.account(hashtags=['#последний']))
        self.assertEqual(re.findall(r'#\w+', item['caption']), ['#тег' + str(i) for i in range(30)])
        self.assertTrue(item['caption'].startswith('Текст остаётся.\n\n'))

    def test_length_trims_tags_not_prose(self):
        prose = 'я' * 2185
        item = self.instagram(prose + '\n\n#короткий #оченьдлинныйтег',
                              self.account(hashtags=['#ещётег']))
        self.assertLessEqual(len(item['caption']), 2200)
        self.assertTrue(item['caption'].startswith(prose))
        self.assertNotIn('#оченьдлинныйтег', item['caption'])
        self.assertNotIn('#ещётег', item['caption'])

    def test_exact_instagram_boundary_and_overlong_prose(self):
        self.assertEqual(self.instagram('я' * 2200)['caption'], 'я' * 2200)
        for text in ['я' * 2201, 'я' * 2201 + '\n\n#ии']:
            with self.subTest(text_len=len(text)):
                with self.assertRaisesRegex(ValueError, '2201.*2200'):
                    self.instagram(text)

    def test_mentions_boundary_and_email_is_not_a_mention(self):
        text = ' '.join('@user' + str(i) for i in range(20)) + ' почта info@example.org'
        self.assertIn(text, self.instagram(text)['caption'])
        with self.assertRaisesRegex(ValueError, '21 упоминаний.*20'):
            self.instagram(text + ' @extra')

    def test_relative_and_fallback_order_paths(self):
        release = self.carousel('Пиши «код» в комментариях.')
        release['out'] = {'caption': 'out/caption.md'}
        self.assertEqual(captions.build(release, self.card)['instagram:carousel']['word'], 'код')
        release['out']['job'] = release['order_slug']
        self.assertEqual(captions.build(release, self.card)['instagram:carousel']['word'], 'код')

    def test_reels_has_fixed_cta_and_no_word(self):
        result = captions.build(self.video(), self.card)
        self.assertEqual(set(result), {'instagram:reels', 'youtube:shorts'})
        item = result['instagram:reels']
        self.assertEqual(item['caption'].count(captions.REELS_CTA), 1)
        self.assertIsNone(item['word'])
        self.assertLessEqual(len(item['caption']), 2200)
        self.assertIn('#ииинструменты', item['caption'])
        self.assertEqual([call[0] for call in self.calls], ['caption-reels', 'caption-shorts'])
        self.assertIn('Claude разбирает документы.', self.calls[0][1])

    def test_video_telegram_cta_with_link_null_and_legacy_card(self):
        telegram = 'https://t.me/example_channel'
        tool = 'https://claude.ai'
        self.responses['caption-shorts']['links'] = [tool]
        release = self.video('Инструмент: ' + tool)
        body = '\n'.join(self.responses['caption-shorts']['body'])
        hashtags = ' '.join(self.responses['caption-shorts']['hashtags'])
        cta = 'Полный разбор — в Телеграме, ссылка в шапке профиля'
        for value in (telegram, None, 'missing'):
            with self.subTest(telegram=value):
                card = copy.deepcopy(self.card)
                if value == 'missing':
                    card.pop('telegram', None)
                else:
                    card['telegram'] = value
                result = captions.build(release, card)
                reels = result['instagram:reels']
                self.assertEqual(reels['caption'].count(cta), 1)
                self.assertNotIn('Подпишись', reels['caption'])
                self.assertNotIn(telegram, reels['caption'])
                self.assertIsNone(reels['word'])
                expected = [body]
                if value == telegram:
                    expected.append('Полный разбор — в Телеграме: ' + telegram)
                expected.extend(['Инструменты из ролика:\n' + tool, hashtags])
                self.assertEqual(result['youtube:shorts']['description'], '\n\n'.join(expected))
                if value != telegram:
                    self.assertNotIn('Телеграм', result['youtube:shorts']['description'])
                self.assertIn(cta, self.calls[-2][1])
                self.assertIn('Не добавляй призыв', self.calls[-1][1])

    def test_shorts_telegram_link_without_tool_links(self):
        self.card['telegram'] = 'https://t.me/another_channel/'
        item = self.shorts()
        self.assertEqual(item['description'].split('\n\n'), [
            '\n'.join(self.responses['caption-shorts']['body']),
            'Полный разбор — в Телеграме: https://t.me/another_channel/',
            ' '.join(self.responses['caption-shorts']['hashtags']),
        ])

    def test_reels_applies_instagram_limits(self):
        self.responses['caption-reels']['body'] = ['я' * 2201, 'Вторая строка.']
        with self.assertRaisesRegex(ValueError, 'максимум 2200'):
            captions.build(self.video(), self.card)

    def test_reels_uses_latest_three_available_captions_of_same_account(self):
        for day in range(1, 7):
            common.set_now(f'2026-10-0{day}T03:00:00+00:00')
            release = self.carousel('Голос' + str(day), slug='history-' + str(day))
            registry.add_release({**release, 'date': f'2026-10-0{day}', 'start_at': common.iso(),
                                  'state': 'published', 'account': 'other' if day == 6 else 'miss'})
        missing = self.carousel('Потерянный', slug='missing')
        registry.add_release({**missing, 'date': '2026-10-07',
                              'slot_at': '2026-10-07T03:00:00+00:00', 'start_at': common.iso(),
                              'state': 'produced', 'out': {'job': str(common.CAROUSEL_JOBS / 'absent')}})
        future = self.carousel('Будущий', slug='future')
        registry.add_release({**future, 'date': '2026-10-20',
                              'slot_at': '2026-10-20T03:00:00+00:00', 'start_at': common.iso(),
                              'state': 'published'})
        common.set_now(self.now)
        captions.build(self.video(), self.card)
        prompt = self.calls[0][1]
        for number in (5, 4, 3):
            self.assertIn('Голос' + str(number), prompt)
        for number in (1, 2, 6):
            self.assertNotIn('Голос' + str(number), prompt)
        self.assertNotIn('Будущий', prompt)
        self.assertLess(prompt.index('Голос5'), prompt.index('Голос4'))

    def test_json_script_uses_final_spoken_beats(self):
        captions.build(self.video(script_json=True), self.card)
        self.assertIn('Claude разбирает документы.\nЗагрузи файл и задай вопрос.', self.calls[0][1])
        self.assertNotIn('Неиспользованный', self.calls[0][1])

    def test_short_title_suffix_and_boundaries(self):
        self.assertTrue(self.shorts()['title'].endswith(' #shorts'))
        for size in (92, 93, 100, 125):
            self.responses['caption-shorts']['title'] = 'я' * size
            title = self.shorts()['title']
            self.assertLessEqual(len(title), 100)
            self.assertEqual(title.endswith(' #shorts'), size <= 92)
        self.responses['caption-shorts']['title'] = 'Claude разбирает файлы #SHORTS'
        self.assertEqual(self.shorts()['title'], 'Claude разбирает файлы #shorts')

    def test_caps_clickbait_rejected_and_original_brand_kept(self):
        self.responses['caption-shorts']['title'] = 'ВЕСЬ РАЗБОР В ОДНОМ РОЛИКЕ'
        with self.assertRaisesRegex(ValueError, 'капсом'):
            self.shorts()
        self.responses['caption-shorts']['title'] = 'Как LTX-2.5 создаёт видео'
        self.assertIn('LTX-2.5', self.shorts()['title'])

    def test_description_links_are_frozen_https_deduplicated_and_at_most_five(self):
        urls = ['https://tool.example/' + str(i) for i in range(7)]
        sources = ('Донор https://www.youtube.com/watch?v=donor\n'
                   '[Инструмент](' + urls[0] + ')\n' + '\n'.join(urls[1:])
                   + '\nhttp://insecure.example\nhttps://user:pass@tool.example/private')
        self.responses['caption-shorts']['links'] = [
            urls[0], urls[0], 'http://insecure.example', 'https://invented.example',
            'https://user:pass@tool.example/private', *urls[1:]]
        item = self.shorts(sources)
        found = re.findall(r'https?://\S+', item['description'])
        self.assertEqual(found, urls[:5])
        self.assertIn('Инструменты из ролика:', item['description'])
        self.assertNotIn('youtube.com', item['description'])
        self.assertEqual(item['tags'], ['Claude', 'разбор документов', 'нейросети'])

    def test_no_links_means_no_section(self):
        for sources in (None, 'Ссылок нет.', 'Только http://tool.example'):
            with self.subTest(sources=sources):
                description = self.shorts(sources)['description']
                self.assertNotIn('Инструменты', description)
                self.assertNotIn('http', description)
                self.assertEqual(len(re.findall(r'#\w+', description)), 3)

    def test_link_in_final_script_is_available(self):
        release = self.video()
        common.write_text(common.OBR_JOBS / 'video-test' / 'script' / 'narration.txt',
                          'Claude разбирает файлы.\nСайт https://claude.ai.')
        self.responses['caption-shorts']['links'] = ['https://claude.ai']
        item = captions.build(release, self.card)['youtube:shorts']
        self.assertIn('https://claude.ai', item['description'])

    def test_bad_generated_fields_fail_with_clear_reason(self):
        changes = [('caption-reels', 'hook', []), ('caption-reels', 'body', ['Одна строка']),
                   ('caption-reels', 'hashtags', ['#ии'] * 4),
                   ('caption-shorts', 'body', ['Ссылка https://invented.example', 'Суть.']),
                   ('caption-shorts', 'tags', ['тег'] * 11),
                   ('caption-shorts', 'title', ''), ('caption-shorts', 'title', '#shorts'),
                   ('caption-shorts', 'links', 'https://tool.example')]
        initial = copy.deepcopy(self.responses)
        for tag, key, value in changes:
            with self.subTest(tag=tag, key=key):
                self.responses = copy.deepcopy(initial)
                self.responses[tag][key] = value
                with self.assertRaises(ValueError):
                    captions.build(self.video(), self.card)

    def test_missing_empty_and_malformed_orders_fail(self):
        with self.assertRaisesRegex(ValueError, 'вид выпуска'):
            captions.build({'kind': 'unknown'}, self.card)
        with self.assertRaisesRegex(ValueError, 'нет пути заказа'):
            captions.build({'kind': 'carousel'}, self.card)
        release = self.carousel('Текст')
        release['out']['caption'] = 'missing.md'
        with self.assertRaisesRegex(ValueError, 'не удалось прочитать'):
            captions.build(release, self.card)
        with self.assertRaisesRegex(ValueError, 'пустой файл'):
            self.instagram('  \n')
        release = self.video(script_json=True)
        common.write_text(common.OBR_JOBS / 'video-test' / 'script' / 'script.json', '{}')
        with self.assertRaisesRegex(ValueError, 'spoken_text'):
            captions.build(release, self.card)


    def test_shorts_with_a_word_name_the_heros_bot(self):
        """Owner 2026-12-06 («пишут не в бота а в личку канала»): a Short asking for a word links the hero's bot."""
        import json
        import tempfile
        from pathlib import Path
        from unittest import mock
        card = copy.deepcopy(self.card)
        card['telegram'] = 'https://t.me/+channel'
        card['platforms'] = {'instagram': {'user_id': '178'}}
        channel = 'Полный разбор — в Телеграме: https://t.me/+channel'
        with tempfile.TemporaryDirectory() as tmp:
            service = Path(tmp) / 'config.json'
            service.write_text(json.dumps({'accounts': [{'id': '999', 'tg': {'username': 'other_bot'}},
                                                        {'id': '178', 'tg': {'username': '@hero_bot'}}]}), 'utf-8')
            with mock.patch.object(captions.common, 'config', return_value={'dm_service_config': str(service)}):
                self.assertEqual(captions.youtube_telegram_line(card, 'проекты'),
                                 'Напиши «проекты» боту в Телеграме: https://t.me/hero_bot')
                self.assertEqual(captions.youtube_telegram_line(card, None), channel)
                card['platforms']['instagram']['user_id'] = '555'
                self.assertEqual(captions.youtube_telegram_line(card, 'проекты'), channel)
            card['platforms']['instagram']['user_id'] = '178'
            with mock.patch.object(captions.common, 'config',
                                   return_value={'dm_service_config': str(Path(tmp) / 'missing.json')}):
                self.assertEqual(captions.youtube_telegram_line(card, 'проекты'), channel)
        with mock.patch.object(captions.common, 'config', return_value={'youtube_gift_bot': 'https://t.me/shared_bot',
                                                                         'dm_service_config': '/nonexistent'}):
            self.assertEqual(captions.youtube_telegram_line(card, 'проекты'),
                             'Напиши «проекты» боту в Телеграме: https://t.me/shared_bot')  # owner 06.12: one bot
            self.assertEqual(captions.youtube_telegram_line(card, None), channel)
        card['telegram_bot'] = 'https://t.me/manual_bot'
        self.assertEqual(captions.youtube_telegram_line(card, 'слово'),
                         'Напиши «слово» боту в Телеграме: https://t.me/manual_bot')
        card.pop('telegram')
        self.assertIsNone(captions.youtube_telegram_line(card, None))

if __name__ == '__main__':
    unittest.main()
