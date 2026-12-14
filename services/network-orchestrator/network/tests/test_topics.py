"""Topic rules, published history and actual job text; no network or real Codex."""
import datetime as dt
from unittest import mock

from network import ai, common, registry, topics
from network.tests import util


class Topics(util.NetTest):
    def setUp(self):
        super().setUp()
        self.ai_calls = []
        self.answer = {'topic': 'Автоматизация задач', 'tools': ['ChatGPT', 'чатгпт', 'Claude Code']}

    def fake_ai(self, tag, prompt, schema):
        self.ai_calls.append((tag, prompt, schema))
        self.assertEqual(tag, 'topics-record')
        self.assertEqual(schema['required'], ['topic', 'tools'])
        self.assertFalse(schema['additionalProperties'])
        return self.answer

    def donor(self, donor_id='yt:sample', **changes):
        registry.upsert_donor({'id': donor_id, 'url': 'https://youtu.be/sample', 'kind': 'carousel'})
        registry.set_donor(donor_id, topic='5 плагинов для работы', tools=['ChatGPT', 'Claude'], **changes)
        return registry.get_donor(donor_id)

    def release(self, date='2026-10-13', kind='carousel', account='miss',
                state='published', topic='5 плагинов для работы', tools=None, **changes):
        row = {
            'id': date.replace('-', '') + '-' + account + '-' + kind,
            'date': date, 'account': account, 'kind': kind, 'state': state,
            'slot_at': common.iso(common.at_msk(date, '12:00' if kind == 'carousel' else '18:00')),
            'start_at': common.iso(common.at_msk(date, '05:00')),
            'topic': topic, 'tools': ['ChatGPT', 'Claude'] if tools is None else tools,
        }
        row.update(changes)
        registry.add_release(row)
        return row

    def test_normalization_at_least_fifteen_pairs(self):
        pairs = [
            ('ChatGPT', 'chat gpt'), ('ChatGPT', 'Chat-GPT'), ('ChatGPT', 'чатгпт'),
            ('ChatGPT', 'Чат Джи Пи Ти'), ('ChatGPT', 'chat.gpt'),
            ('Claude', 'Клод'), ('Claude Code', 'Клод Код'), ('Claude Code', 'claude-code'),
            ('Gemini', 'Джемини'), ('Midjourney', 'Миджорни'), ('Cursor', 'Курсор'),
            ('Copilot', 'Копайлот'), ('Perplexity', 'Перплексити'), ('Notion', 'Ноушен'),
            ('Runway', 'Ранвэй'), ('ElevenLabs', 'Элевен Лабс'), ('DeepSeek', 'Дипсик'),
            ('Stable Diffusion', 'Стейбл диффьюжн'), ('Kling', 'Клинг'), ('Veo', 'Вео'),
            ('Suno', 'Суно'), ('Ёлка. AI', 'елка-ai'), ('n8n', 'N 8 N'),
            ('Ｆｏｏ.AI', 'foo ai'), ('New-Tool 2.5', 'new tool 2 5'),
        ]
        for left, right in pairs:
            with self.subTest(left=left, right=right):
                self.assertEqual(topics.normalize_tool(left), topics.normalize_tool(right))
        self.assertEqual(topics.normalize_tool('чатгпт'), 'chatgpt')
        self.assertNotEqual(topics.normalize_tool('Claude'), topics.normalize_tool('Claude Code'))
        self.assertEqual(topics.normalize_tool(' .-- '), '')

    def test_day_conflict_with_normalized_topic_and_tool(self):
        self.release(state='planned', topic='5 ПЛАГИНОВ: для работы', tools=['Chat-GPT'])
        reasons = topics.conflicts('miss', '2026-10-13', 'video',
                                   '7 плагинов для работы', ['чатгпт', 'Cursor'])
        self.assertEqual(len(reasons), 1)
        self.assertIn('ту же тему', reasons[0])
        self.assertIn('chatgpt', reasons[0])

    def test_topic_overlap_threshold_and_stop_words(self):
        self.release(state='producing', topic='Генерация видео для рекламы', tools=['Claude'])
        self.assertTrue(topics.conflicts('miss', '2026-10-13', 'video',
                                        'Быстрая генерация видео', ['Claude']))
        self.assertEqual(topics.conflicts('miss', '2026-10-13', 'video',
                                         'Генерация кода для работы', ['Claude']), [])
        self.assertEqual(topics.conflicts('miss', '2026-10-13', 'video', '5 для', ['Claude']), [])

    def test_day_allows_different_tools_or_topics_or_same_kind(self):
        self.release(state='ready', tools=['Claude'])
        for kind, topic, tools in [
            ('video', '5 плагинов для работы', ['Claude Code']),
            ('video', 'Создание видео', ['Claude']),
            ('carousel', '5 плагинов для работы', ['Claude']),
            ('video', '5 плагинов для работы', []),
        ]:
            with self.subTest(kind=kind, topic=topic, tools=tools):
                self.assertEqual(topics.conflicts('miss', '2026-10-13', kind, topic, tools), [])

    def test_day_ignores_other_account_day_and_failed_or_skipped(self):
        self.release(account='other', state='planned')
        self.release(date='2026-10-14', state='planned')
        self.release(state='failed')
        self.release(kind='video', state='skipped')
        self.assertEqual(topics.conflicts('miss', '2026-10-13', 'video',
                                         '5 плагинов для работы', ['Claude']), [])

    def test_day_falls_back_to_donor_when_topic_is_blank(self):
        donor = self.donor()
        self.release(state='planned', topic='', tools=[], donor_id=donor['id'])
        self.assertTrue(topics.conflicts('miss', '2026-10-13', 'video',
                                        donor['topic'], ['чатгпт']))

    def test_final_release_data_overrides_donor(self):
        donor = self.donor()
        self.release(state='planned', topic='Создание музыки', tools=['Suno'], donor_id=donor['id'])
        self.assertEqual(topics.conflicts('miss', '2026-10-13', 'video',
                                         donor['topic'], ['ChatGPT']), [])

    def test_fourteen_day_boundary_and_normalized_unordered_set(self):
        self.release(date='2026-09-29', tools=['Claude Code', 'ChatGPT'])
        self.release(date='2026-09-28', kind='video', tools=['Claude Code', 'ChatGPT'])
        reasons = topics.conflicts('miss', '2026-10-13', 'video', 'Другая тема',
                                   ['чатгпт', 'Клод Код', 'chat gpt'])
        self.assertEqual(len(reasons), 1)
        self.assertIn('2026-09-29', reasons[0])
        self.assertIn('14 дней', reasons[0])

    def test_fourteen_day_check_requires_exact_nonempty_set(self):
        self.release(date='2026-10-12')
        for tools in [[], ['ChatGPT'], ['ChatGPT', 'Claude', 'Cursor']]:
            self.assertEqual(topics.conflicts('miss', '2026-10-13', 'video', 'Другая тема', tools), [])
        self.assertTrue(topics.conflicts('miss', '2026-10-13', 'carousel', 'Другая тема',
                                        ['Клод', 'chat gpt']))

    def test_fourteen_days_past_account_releases_that_still_go_out(self):
        for date, state in [('2026-10-01', 'failed'), ('2026-10-02', 'skipped')]:
            self.release(date=date, state=state)
        self.release(date='2026-10-12', account='other')
        self.release(date='2026-10-13', kind='video')
        self.release(date='2026-10-14')
        self.assertEqual(topics.conflicts('miss', '2026-10-13', 'video',
                                         'Несвязанная тема', ['Claude', 'ChatGPT']), [])
        # owner 2026-10-23, the week ahead: an earlier day planned or held counts like a published one
        for date, state in [('2026-10-03', 'held'), ('2026-10-04', 'planned')]:
            self.release(date=date, state=state)
        self.assertEqual(len(topics.conflicts('miss', '2026-10-13', 'video',
                                              'Несвязанная тема', ['Claude', 'ChatGPT'])), 2)

    def test_same_tool_spelled_differently_repeats_within_two_weeks(self):
        # owner 05.11: «тема то может быть одна, инструменты/плагины, методы разные должны быть» — Dasha 30.10 / 02.11
        self.release(date='2026-10-30', kind='video', topic='Бесплатные модели в Claude Code через FreeLLMAPI после '
                     'исчерпания лимита', tools=['Claude Code', 'FreeLLMAPI'])
        reasons = topics.conflicts('miss', '2026-11-02', 'video', 'Объединение бесплатных ИИ-моделей через freelm с '
                                   'автоматическим обходом лимитов', ['freelm'])
        self.assertEqual(len(reasons), 1)
        self.assertIn('Инструмент freelm', reasons[0])
        self.assertEqual(topics.conflicts('other', '2026-11-02', 'video', 'Объединение через freelm', ['freelm']), [])
        self.assertEqual(topics.conflicts('miss', '2026-11-14', 'video', 'Объединение через freelm', ['freelm']), [])
        # the week ahead: a later planned day counts too
        self.assertTrue(topics.conflicts('miss', '2026-10-28', 'video', 'Ещё раз про freelm', ['freelm']))

    def test_same_subject_with_other_tools_is_fine_same_method_is_not(self):
        self.release(date='2026-10-31', kind='video', topic='Четыре инструмента для экономии лимита Claude Code',
                     tools=['Ponytail', 'RTK', 'Graphify', 'OmniRoute'])
        self.release(date='2026-10-30', kind='video', topic='Бесплатные модели в Claude Code через FreeLLMAPI после '
                     'исчерпания лимита', tools=['Claude Code', 'FreeLLMAPI'])
        self.assertEqual(topics.conflicts('miss', '2026-11-04', 'video', 'Пять дополнений для памяти и экономии '
                                          'токенов в Claude Code', ['Claude-Mem', 'Headroom']), [])
        reasons = topics.conflicts('miss', '2026-11-04', 'video', 'Переключение Claude Code на бесплатные модели '
                                   'через OpenRouter после исчерпания лимитов', ['OpenRouter'])
        self.assertEqual(len(reasons), 1)
        self.assertIn('Тот же способ', reasons[0])
        self.assertTrue(topics.conflicts('miss', '2026-11-04', 'video', 'Graphify строит граф проекта',
                                         ['Graphify']))

    def test_both_conflict_rules_can_return_reasons(self):
        self.release(state='planned')
        self.release(date='2026-10-12')
        reasons = topics.conflicts('miss', '2026-10-13', 'video',
                                   '5 плагинов для работы', ['Claude', 'ChatGPT'])
        self.assertEqual(len(reasons), 2)

    def test_connection_is_forwarded_and_remains_open(self):
        donor = self.donor()
        self.release(state='planned', topic='', tools=[], donor_id=donor['id'])
        conn = registry.connect()
        try:
            with mock.patch.object(registry, 'connect', side_effect=AssertionError('new connection')):
                self.assertTrue(topics.conflicts('miss', '2026-10-13', 'video',
                                                donor['topic'], donor['tools'], conn=conn))
                topics.history_for_writer('miss', conn=conn)
                topics.brief({'id': 'miss', 'nick': 'test'}, 'video', donor, '2026-10-13', conn=conn)
            self.assertEqual(conn.execute('SELECT 1 AS value').fetchone()['value'], 1)
        finally:
            conn.close()

    def test_history_newest_first_published_only_and_thirty_days(self):
        common.set_now('2026-10-12T22:30:00+00:00')  # October 13 in Moscow
        self.release(date='2026-09-14', topic='Граница истории')
        self.release(date='2026-09-13', topic='Слишком старое')
        self.release(date='2026-10-12', topic='Вчера')
        self.release(date='2026-10-13', kind='carousel', topic='Утро', tools=['Claude Code'])
        self.release(date='2026-10-13', kind='video', topic='Вечер', tools=['Cursor'])
        self.release(date='2026-10-11', state='planned', topic='Не вышло')
        self.release(date='2026-10-14', topic='Будущее')
        self.release(date='2026-10-10', account='other', topic='Чужое')
        text = topics.history_for_writer('miss')
        self.assertIn('Уже выходило на аккаунте', text)
        self.assertIn('2026-09-14', text)
        self.assertIn('Claude Code', text)
        self.assertIn('ролик', text)
        self.assertLess(text.index('Вечер'), text.index('Утро'))
        self.assertLess(text.index('Утро'), text.index('Вчера'))
        for absent in ['Слишком старое', 'Не вышло', 'Будущее', 'Чужое']:
            self.assertNotIn(absent, text)
        self.assertNotIn('Вчера', topics.history_for_writer('miss', days=1))

    def test_history_fallback_empty_and_size_limit(self):
        self.assertIn('выпусков нет', topics.history_for_writer('miss'))
        self.assertIn('выпусков нет', topics.history_for_writer('miss', days=0))
        donor = self.donor()
        self.release(topic='', tools=[], donor_id=donor['id'])
        self.assertIn(donor['topic'], topics.history_for_writer('miss'))
        self.assertIn('ChatGPT', topics.history_for_writer('miss'))
        for day in range(1, 13):
            self.release(date=f'2026-10-{day:02d}', topic=f'Старая тема {day} ' + 'текст ' * 130)
        text = topics.history_for_writer('miss')
        self.assertLessEqual(len(text), 2500)
        self.assertIn('История сокращена', text)
        self.assertIn(donor['topic'], text)

    def test_brief_contains_account_donor_other_format_history_and_rule(self):
        account = self.account()
        donor = self.donor()
        self.release(kind='video', state='producing', topic='Разбор Cursor', tools=['Cursor'])
        self.release(date='2026-10-12', topic='Автоматизация с n8n', tools=['n8n'])
        self.release(state='planned', topic='Свой формат')
        text = topics.brief(account, 'carousel', donor, '2026-10-13')
        for required in ['@demo_creator', 'карусель', donor['url'], donor['topic'], 'ChatGPT',
                         'Другой формат', 'Разбор Cursor', 'Cursor', 'Уже выходило',
                         'Автоматизация с n8n', 'Тема может повторять историю аккаунта',
                         'инструменты, плагины и способ — другие', '14 дней']:
            self.assertIn(required, text)
        self.assertNotIn('Свой формат', text)

    def test_brief_without_other_release_or_history(self):
        text = topics.brief(self.account(), 'video', {'url': 'https://youtu.be/x'}, '2026-10-13')
        self.assertIn('ролик', text)
        self.assertIn('Других выпусков пока нет', text)
        self.assertIn('За этот период выпусков нет', text)

    def assert_brief_rules(self, text):
        for required in [
            '## Другой формат в этот день — не повторять',
            'Тема может повторять историю аккаунта, но инструменты, плагины и способ — другие.',
            'В другом формате в этот день не повторяй тему с общими инструментами. '
            'Тот же набор инструментов нельзя повторять в течение 14 дней.',
        ]:
            self.assertIn(required, text)
        self.assertLessEqual(len(text), 2800)

    def test_brief_long_history_drops_oldest_before_details_for_both_kinds(self):
        account = self.account()
        donor = self.donor()
        for day in range(29):
            date = (dt.date(2026, 9, 14) + dt.timedelta(days=day)).isoformat()
            self.release(date=date, topic=f'История {day:02d} ' + 'подробность ' * 14)
        for kind in ('carousel', 'video'):
            self.release(kind=kind, state='planned', topic='Второй формат дня', tools=['Cursor'])
        full_history = topics.history_for_writer(account['id'])
        history_rows = [line for line in full_history.splitlines() if line.startswith('- ')]
        self.assertGreater(len(history_rows), 1)
        for kind in ('carousel', 'video'):
            with self.subTest(kind=kind):
                text = topics.brief(account, kind, donor, '2026-10-13')
                self.assert_brief_rules(text)
                for required in [donor['url'], donor['topic'], 'ChatGPT, Claude',
                                 'Второй формат дня. Инструменты: Cursor.', 'История сокращена.']:
                    self.assertIn(required, text)
                retained = [line for line in history_rows if line in text]
                self.assertTrue(retained)
                self.assertEqual(retained, history_rows[:len(retained)])
                self.assertLess(len(retained), len(history_rows))

    def test_brief_huge_details_keep_other_format_and_rules_for_both_kinds(self):
        account = self.account()
        donor = {'url': 'https://youtu.be/' + 'u' * 5000,
                 'topic': 'Донор ' * 1000, 'tools': ['Инструмент ' * 1000]}
        self.release(date='2026-10-12', topic='Убираем историю первой')
        for kind in ('carousel', 'video'):
            self.release(kind=kind, state='planned', topic='Подробности ' * 1000,
                         tools=['Длинное имя ' * 1000])
        for kind in ('carousel', 'video'):
            with self.subTest(kind=kind):
                text = topics.brief(account, kind, donor, '2026-10-13')
                self.assert_brief_rules(text)
                other = 'ролик' if kind == 'carousel' else 'карусель'
                self.assertIn(f'- 2026-10-13 — {other}: ', text)
                for label in ['Аккаунт:', 'Формат:', 'Донор:', 'Тема донора:',
                              'Инструменты из оценки:', '## Уже выходило на аккаунте']:
                    self.assertIn(label, text)
                self.assertNotIn('Убираем историю первой', text)
                self.assertIn('История сокращена.', text)
                self.assertIn('…', text)

    def test_brief_exact_limit_and_one_character_over_for_both_kinds(self):
        account = self.account()
        for kind in ('carousel', 'video'):
            with self.subTest(kind=kind):
                donor = {'url': 'https://youtu.be/x', 'topic': 'Т', 'tools': ['Cursor']}
                base = topics.brief(account, kind, donor, '2026-10-13')
                donor['topic'] = 'Т' * (2800 - len(base) + 1)
                text = topics.brief(account, kind, donor, '2026-10-13')
                self.assert_brief_rules(text)
                self.assertEqual(len(text), 2800)
                self.assertIn(donor['topic'], text)
                self.assertNotIn('…', text)
                donor['topic'] += 'Т'
                text = topics.brief(account, kind, donor, '2026-10-13')
                self.assert_brief_rules(text)
                self.assertEqual(len(text), 2800)
                self.assertIn('…', text)
                self.assertIn('Других выпусков пока нет.', text)
                self.assertIn('За этот период выпусков нет.', text)

    def test_record_carousel_uses_final_slide_text(self):
        release = {'kind': 'carousel', 'order_slug': 'test-slides'}
        common.write_json(common.CAROUSEL_JOBS / release['order_slug'] / 'slides.json', {
            'slides': [
                {'lines': [{'t': 'Текст обложки', 'k': 'big'}], 'aside': 'Подпись'},
                {'kicker': 'ChatGPT', 'accent': 'Автоматизация', 'body': ['<b>Текст тела</b>'],
                 'content': 'Claude Code', 'see': 'DIRECTION_ONLY', 'logo': 'LOGO_ONLY',
                 'card': {'sample': 'SAMPLE_ONLY'}},
            ],
        })
        result = topics.record_from_job(release)
        self.assertEqual(result, {'topic': 'Автоматизация задач', 'tools': ['ChatGPT', 'Claude Code']})
        prompt = self.ai_calls[0][1]
        for required in ['Текст обложки', 'Подпись', 'ChatGPT', 'Текст тела', 'Claude Code']:
            self.assertIn(required, prompt)
        for absent in ['<b>', 'DIRECTION_ONLY', 'LOGO_ONLY', 'SAMPLE_ONLY']:
            self.assertNotIn(absent, prompt)

    def test_record_video_uses_title_and_spoken_beats_not_alternatives(self):
        release = {'kind': 'video', 'order_slug': 'test-video'}
        common.write_json(common.OBR_JOBS / release['order_slug'] / 'script' / 'script.json', {
            'title': 'Заголовок ролика',
            'beats': [{'spoken_text': 'Окончательная реплика про Claude Code',
                       'visual_idea': 'VISUAL_ONLY', 'source_refs': [{'what': 'SOURCE_ONLY'}]}],
            'hook_options': [{'text': 'UNUSED_HOOK'}], 'pronunciations': [{'word': 'UNUSED_WORD'}],
        })
        self.assertEqual(topics.record_from_job(release)['tools'], ['ChatGPT', 'Claude Code'])
        prompt = self.ai_calls[0][1]
        self.assertIn('Заголовок ролика', prompt)
        self.assertIn('Окончательная реплика', prompt)
        for absent in ['VISUAL_ONLY', 'SOURCE_ONLY', 'UNUSED_HOOK', 'UNUSED_WORD']:
            self.assertNotIn(absent, prompt)

    def test_record_missing_invalid_or_empty_files_falls_back_without_ai(self):
        donor = self.donor()
        for kind, slug, filename, content in [
            ('carousel', 'missing', 'slides.json', None),
            ('carousel', 'invalid', 'slides.json', '{not json'),
            ('carousel', 'empty', 'slides.json', '{"slides": []}'),
            ('video', 'missing-video', 'script/script.json', None),
        ]:
            with self.subTest(slug=slug):
                base = common.CAROUSEL_JOBS if kind == 'carousel' else common.OBR_JOBS
                if content is not None:
                    common.write_text(base / slug / filename, content)
                result = topics.record_from_job({'kind': kind, 'order_slug': slug, 'donor_id': donor['id']})
                self.assertEqual(result, {'topic': donor['topic'], 'tools': donor['tools']})
        self.assertEqual(self.ai_calls, [])
        self.assertEqual(topics.record_from_job({'kind': 'video'}), {'topic': '', 'tools': []})

    def test_record_valid_empty_tools_and_bad_ai_response(self):
        release = {'kind': 'video', 'order_slug': 'test'}
        common.write_json(common.OBR_JOBS / 'test' / 'script' / 'script.json',
                          {'beats': [{'spoken_text': 'Общий совет'}]})
        self.answer = {'topic': ' Общий   совет ', 'tools': []}
        self.assertEqual(topics.record_from_job(release), {'topic': 'Общий совет', 'tools': []})
        self.answer = {'topic': 'Совет', 'tools': 'ChatGPT'}
        with self.assertRaises(ValueError):
            topics.record_from_job(release)
        with mock.patch.object(ai, 'ask', side_effect=RuntimeError('Codex failed')):
            with self.assertRaises(RuntimeError):
                topics.record_from_job(release)

    def test_record_rejects_path_escape(self):
        for slug in ['../outside', '/tmp/order', 'nested/order', '..']:
            with self.subTest(slug=slug), self.assertRaises(ValueError):
                topics.record_from_job({'kind': 'carousel', 'order_slug': slug})
