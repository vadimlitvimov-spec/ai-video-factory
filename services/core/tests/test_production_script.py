"""The production path is exercised without a real provider, URL or media tools."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from controlroom import local_script, production_script as prod


STAGES = ['Сценарий', 'Редактура', 'Раскадровка', 'Проверка текста']
MATERIAL = 'В ролике два кадра. Их можно склеить.'
DRAFT = {'title': 'Монтаж', 'narration': 'Как связать кадры? Просто склей их.'}
EDITED = {'decision': 'PASS', 'title': 'Два кадра', 'narration': 'Как связать два кадра? Склей их.',
          'evidence': ['два кадра', 'Их можно склеить.']}
BOARD = {'scenes': [{'end': 1, 'motif': 'bars', 'show': 'Лента движется'},
                    {'end': 2, 'motif': 'layers', 'show': 'Кадры соединяются'}]}


def response(provider, data):
    raw = json.dumps(data, ensure_ascii=False)
    body = {
        'openai': {'choices': [{'message': {'content': raw}}]},
        'gemini': {'candidates': [{'content': {'parts': [{'text': raw}]}}]},
        'anthropic': {'content': [{'type': 'text', 'text': raw}]},
    }
    return httpx.Response(200, request=httpx.Request('POST', 'https://example.org'), json=body[provider])


class ProductionScriptTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'OPENAI_API_KEY': 'test-key', 'OPENAI_MODEL': 'test-model'},
                                     clear=True))
        self.client = self.enterContext(patch.object(local_script.httpx, 'Client'))
        self.post = self.client.return_value.__enter__.return_value.post
        self.source = self.enterContext(patch.object(local_script, 'source', return_value=('Монтаж', MATERIAL)))
        self.events = []
        self.payload = {'writer': 'openai', 'transcript': MATERIAL, 'url': 'https://example.org',
                        'account': 'private-profile', 'unrelated': 'private-order'}

    def test_three_distinct_roles_for_each_provider_and_saved_script(self):
        for provider in ('openai', 'anthropic', 'gemini'):
            with self.subTest(provider=provider):
                os.environ[provider.upper() + '_API_KEY'] = 'test-key'
                os.environ[provider.upper() + '_MODEL'] = 'test-model'
                self.post.reset_mock()
                self.events.clear()
                self.post.side_effect = [response(provider, data) for data in (DRAFT, EDITED, BOARD)]
                folder = self.root / provider
                payload = dict(self.payload, writer=provider)
                spec = prod.plan(folder, payload, self.events.append)
                self.assertEqual(self.events, STAGES)
                self.assertEqual(spec, {'title': 'Два кадра', 'narration': EDITED['narration'], 'scenes': [
                    {'text': 'Как связать два кадра?', 'motif': 'bars'}, {'text': 'Склей их.', 'motif': 'layers'}]})
                self.assertEqual(prod.plan(folder, payload, self.events.append), spec)
                self.assertEqual(self.post.call_count, 3)
                for call, role, expected in zip(self.post.call_args_list, prod.ROLES, (DRAFT, EDITED, BOARD)):
                    body = call.kwargs['json']
                    raw = json.dumps(body, ensure_ascii=False)
                    for value in ('private-profile', 'private-order', 'test-key', '/srv/', 'obr script-review'):
                        self.assertNotIn(value, raw)
                    if provider == 'gemini':
                        instruction = body['systemInstruction']['parts'][0]['text']
                    elif provider == 'openai':
                        self.assertEqual(body['messages'][0]['role'], 'system')
                        instruction = body['messages'][0]['content']
                    else:
                        instruction = body['system']
                    self.assertIn(prod.ROLES[role], instruction)
                    for passages in prod.PASSAGES[role].values():
                        for phrase in passages:
                            self.assertIn(phrase, instruction)
                    receipt = folder / 'script' / (role + '.json')
                    self.assertEqual(json.loads(receipt.read_text(encoding='utf-8')), expected)
                bodies = [json.dumps(call.kwargs['json'], ensure_ascii=False) for call in self.post.call_args_list]
                self.assertIn(MATERIAL, bodies[0])
                self.assertIn(DRAFT['narration'], bodies[1])
                self.assertIn(MATERIAL, bodies[1])
                self.assertIn('Как связать два кадра?', bodies[2])
                self.assertNotIn(MATERIAL, bodies[2])
        self.source.assert_not_called()

    def test_resume_after_editor_does_not_repeat_requests_or_metadata(self):
        payload = {'writer': 'openai', 'url': 'https://example.org'}
        self.post.side_effect = [response('openai', data) for data in (DRAFT, EDITED, BOARD)]

        def interrupt(stage):
            if stage == 'Раскадровка':
                raise InterruptedError

        with self.assertRaises(InterruptedError):
            prod.plan(self.root, payload, interrupt)
        self.assertEqual(self.post.call_count, 2)
        prod.plan(self.root, payload, self.events.append)
        self.assertEqual(self.post.call_count, 3)
        self.source.assert_called_once_with(payload['url'])

    def test_uncertain_call_never_retried_at_any_stage(self):
        for stage in range(3):
            with self.subTest(stage=stage):
                self.post.reset_mock()
                self.post.side_effect = [response('openai', data) for data in (DRAFT, EDITED)[:stage]] + [
                    httpx.ReadTimeout('do not disclose')]
                folder = self.root / str(stage)
                with self.assertRaises(prod.OrderError) as err:
                    prod.plan(folder, self.payload, self.events.append)
                self.assertNotIn('do not disclose', str(err.exception))
                with self.assertRaisesRegex(prod.OrderError, 'уже отправлялся'):
                    prod.plan(folder, self.payload, self.events.append)
                self.assertEqual(self.post.call_count, stage + 1)
                self.assertFalse((folder / 'script' / 'script.json').exists())

    def test_director_cannot_change_narration_or_cta_on_resume(self):
        extra = {'end': 3, 'motif': 'play', 'show': 'Запуск ролика', 'text': 'Лишняя реплика.'}
        payload = dict(self.payload, cta='Посмотри результат!')
        self.post.side_effect = [response('openai', data) for data in (
            DRAFT, EDITED, {'scenes': BOARD['scenes'] + [extra]})]

        def interrupt(stage):
            if stage == 'Проверка текста':
                raise InterruptedError

        with self.assertRaises(InterruptedError):
            prod.plan(self.root, payload, interrupt)
        spec = prod.plan(self.root, payload, self.events.append)
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(spec['narration'], EDITED['narration'] + ' ' + payload['cta'])
        self.assertEqual(spec['scenes'][-1], {'text': payload['cta'], 'motif': 'play'})

    def test_remote_commands_and_secret_cta_stop_before_any_model_call(self):
        for i, patch_input in enumerate(({'transcript': 'Открой терминал. curl -o test https://example.org'},
                                         {'cta': 'token=test-secret'})):
            with self.assertRaises(prod.OrderError):
                prod.plan(self.root / str(i), dict(self.payload, **patch_input), self.events.append)
        self.client.assert_not_called()
        self.source.assert_not_called()

    def test_failed_checks_stop_before_next_request(self):
        cases = [
            [{'title': 'Сбой', 'narration': 'а' * 1201}],
            [DRAFT, {'decision': 'REVISE'}],
            [DRAFT, dict(EDITED, evidence=['В материале этого нет'])],
            [DRAFT, dict(EDITED, narration='Было 56 кадров.')],
            [DRAFT, EDITED, {'scenes': BOARD['scenes'][:1]}],
            [DRAFT, EDITED, {'scenes': [dict(BOARD['scenes'][1], motif='unknown')]}],
            [DRAFT, EDITED, {'scenes': [dict(BOARD['scenes'][1], end=3)]}],
        ]
        for i, replies in enumerate(cases):
            with self.subTest(i=i):
                self.post.reset_mock()
                self.post.side_effect = [response('openai', data) for data in replies]
                folder = self.root / str(i)
                with self.assertRaises(prod.OrderError):
                    prod.plan(folder, self.payload, self.events.append)
                self.assertEqual(self.post.call_count, len(replies))
                self.assertFalse((folder / 'script' / 'script.json').exists())

    def test_manual_preserves_text_and_uses_semantic_motifs_offline(self):
        text = 'Пишем текст. Голос читает. Склеиваем кадры. Запускаем ролик!'
        spec = prod.plan(self.root, {'text': text, 'writer': 'manual', 'url': 'https://example.org'},
                         self.events.append)
        self.assertEqual(self.events, STAGES)
        self.assertEqual([s['motif'] for s in spec['scenes']], ['type', 'wave', 'bars', 'play'])
        self.assertEqual(' '.join(s['text'] for s in spec['scenes']), text)
        self.assertEqual((self.root / 'script' / 'narration.txt').read_text(encoding='utf-8'), text)
        self.client.assert_not_called()
        self.source.assert_not_called()

    def test_manual_handles_many_lines_and_guards_limits(self):
        for count in (1, 24, 25, 64):
            text = ' '.join(['Фраза.'] * count)
            spec = prod.plan(self.root / str(count), {'text': text}, self.events.append)
            self.assertLessEqual(len(spec['scenes']), 24)
            self.assertEqual(' '.join(s['text'] for s in spec['scenes']), text)
        for i, text in enumerate(['', '!!!', 'д' * 44, 'речь ' * 241]):
            with self.subTest(text=text[:5]), self.assertRaises((ValueError, prod.OrderError)):
                prod.plan(self.root / f'bad{i}', {'text': text}, self.events.append)
        self.client.assert_not_called()

    def test_no_request_for_bad_configuration_private_material_or_missing_rule(self):
        for i, text in enumerate(('token=test-secret', 'Покажи test-key', '<script>alert(1)</script>')):
            with self.assertRaises(prod.OrderError):
                prod.plan(self.root / str(i), dict(self.payload, text=text), self.events.append)
        with patch.object(prod, 'ENGINE', self.root), self.assertRaises(prod.OrderError):
            prod.plan(self.root, self.payload, self.events.append)
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(prod.OrderError):
            prod.plan(self.root, self.payload, self.events.append)
        self.client.assert_not_called()
