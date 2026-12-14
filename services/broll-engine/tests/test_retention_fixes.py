import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SERVICES = Path(__file__).resolve().parents[2]
BROLL = SERVICES / 'broll-engine'
TOOLS = BROLL / 'tools'
SCRIPTS = BROLL / 'skills/audio-to-broll/scripts'
APP = SERVICES / 'core/app'
NET = SERVICES / 'network-orchestrator'
SCOUT = SERVICES / 'donor-scout/tools'
for p in (TOOLS, SCRIPTS, APP, NET, SCOUT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import codex_cover
import etalon
import obr
import run_gpt
import skill_broll


def _make_job(root: Path, *, account='creator-gamma', created_at='2026-12-05T19:00:00+00:00',
              duration=36.0, voice_id='male'):
    d = root / 'job'
    (d / 'script').mkdir(parents=True, exist_ok=True)
    (d / 'source').mkdir(parents=True, exist_ok=True)
    (d / 'delivery').mkdir(parents=True, exist_ok=True)
    (d / 'job.json').write_text(json.dumps({
        'account': account,
        'created_at': created_at,
        'topic': 'Тест',
        'own_cta': 'А полный разбор выложил у себя в Телеграме.',
        'profile': {'voice': {'voice_id': voice_id}},
    }), encoding='utf-8')
    (d / 'source' / 'probe.json').write_text(json.dumps({'duration': duration}), encoding='utf-8')
    return d


class ScriptStageTests(unittest.TestCase):
    def test_delivery_speed_by_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for acc, want in [('creator-gamma', 1.08), ('creator-delta', 1.08),
                              ('creator-alpha', 1.08), ('creator-beta', 1.08),
                              ('miss', 1.08), ('', 1.15)]:
                d = _make_job(root / (acc or 'manual'), account=acc)
                self.assertEqual(obr.delivery_speed(d), want)

    def test_script_length_v2_vs_legacy_gating(self):
        text_770 = 'а' * 770  # male 16.6 chars/s: /1.15 = 40.3s (legacy <= 45 ok), /1.08 = 43.0s (v2 > 42 fail!)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = _make_job(root / 'old', account='creator-gamma', created_at='2026-12-05T18:30:05+00:00', duration=45.0)
            v2_male = _make_job(root / 'new_m', account='creator-gamma', created_at='2026-12-05T19:00:00+00:00', duration=45.0)
            v2_miss = _make_job(root / 'new_f', account='miss', created_at='2026-12-05T19:00:00+00:00',
                                duration=45.0, voice_id='demo_voice_02')

            res_old = obr.script_length(legacy, text_770)
            self.assertEqual(res_old['delivery_speed'], 1.15)
            self.assertEqual(res_old['ceiling_seconds'], 45.0)
            self.assertLessEqual(res_old['seconds'], res_old['ceiling_seconds'])

            res_v2 = obr.script_length(v2_male, text_770)
            self.assertEqual(res_v2['delivery_speed'], 1.08)
            self.assertEqual(res_v2['ceiling_seconds'], 42.0)
            self.assertGreater(res_v2['seconds'], res_v2['ceiling_seconds'])

            res_miss = obr.script_length(v2_miss, 'а' * 695)  # 695 / 15.6 / 1.08 = 41.25s <= 42.0
            self.assertEqual(res_miss['delivery_speed'], 1.08)
            self.assertEqual(res_miss['ceiling_seconds'], 42.0)
            self.assertLessEqual(res_miss['seconds'], 42.0)

    def test_opening_v2_blocks_cliches_called_and_early_stars(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_ht = {'text': 'УСКОРЬ ДОМАШНИЙ WI-FI', 'accent': 'WI-FI'}

            def run_check(beats, *, title='SuperDesign', created='2026-12-05T19:00:00+00:00', ht=None):
                d = _make_job(root / f'j_{abs(hash(str(beats) + created))}', created_at=created)
                script = {'title': title, 'hook_title': ht or good_ht, 'beats': beats}
                obr.opening_checks(d, script, beats)

            # 1) Legacy pre-cutoff job still passes even with old beat-2 phrasing
            legacy_beats = [
                {'id': 'hook', 'spoken_text': 'Claude теперь рисует экраны сам. Он экономит часы.'},
                {'id': 'mid', 'spoken_text': 'Называется SuperDesign и у него 12 тысяч звёзд.'},
                {'id': 'cta', 'spoken_text': 'Полный разбор в Телеграме.'},
            ]
            run_check(legacy_beats, created='2026-12-05T18:30:05+00:00')

            # 2) V2 rejects clichés in first sentence
            for bad_opener in [
                'Эти 5 бесплатных проектов заменят дизайнера.',
                'На GitHub завирусились 4 проекта для Claude.',
                'Бесплатный скилл для Claude Code экономит лимиты.',
                'Новый бесплатный скилл для Claude экономит время.',
                'Появился новый бесплатный плагин для кода.',
            ]:
                with self.assertRaises(obr.Fail, msg=bad_opener):
                    run_check([
                        {'id': 'hook', 'spoken_text': bad_opener},
                        {'id': 'mid', 'spoken_text': 'Ты перестаёшь тратить часы на ручную правку кнопок.'},
                        {'id': 'cta', 'spoken_text': 'Полный разбор в Телеграме.'},
                    ])

            # 3) V2 rejects "Называется ..." in beat 1 / sentence 2
            with self.assertRaises(obr.Fail):
                run_check([
                    {'id': 'hook', 'spoken_text': 'Claude перестал верстать шаблонные серые экраны.'},
                    {'id': 'mid', 'spoken_text': 'Называется SuperDesign, и это открытое дополнение.'},
                    {'id': 'cta', 'spoken_text': 'Полный разбор в Телеграме.'},
                ])

            # 4) V2 rejects GitHub stars in first ~10s
            with self.assertRaises(obr.Fail):
                run_check([
                    {'id': 'hook', 'spoken_text': 'Claude научился сам проверять каждую кнопку на сайте.'},
                    {'id': 'mid', 'spoken_text': 'У инструмента уже двенадцать тысяч звёзд на GitHub, он открытый.'},
                    {'id': 'cta', 'spoken_text': 'Полный разбор в Телеграме.'},
                ])

            # 5) V2 rejects heavy jargon in first sentence tail
            with self.assertRaises(obr.Fail):
                run_check([
                    {'id': 'hook', 'spoken_text': 'Больше не нужно возиться с настройкой каждого сайта через отдельный терминал.'},
                    {'id': 'mid', 'spoken_text': 'Claude сам находит чужие устройства и блокирует лишние подключения.'},
                    {'id': 'cta', 'spoken_text': 'Полный разбор в Телеграме.'},
                ])

            # 6) V2 accepts real outcome + tool name from title + stars in later beat (>210 chars)
            run_check([
                {'id': 'hook', 'spoken_text': 'Wi-Fi дома тормозит из-за чужих устройств и фоновых загрузок? Claude сам разбирает сеть за минуту.', 'visual_idea': 'router'},
                {'id': 'pain', 'spoken_text': 'Вместо возни с настройками роутера ты видишь каждый лишний телефон и сразу обрубаешь ему доступ к каналу.', 'visual_idea': 'speed'},
                {'id': 'body', 'spoken_text': 'За это отвечает плагин SuperDesign: он работает локально, находит перегрузку и ускоряет отклик вдвое.', 'visual_idea': 'plug'},
                {'id': 'proof', 'spoken_text': 'На GitHub проект уже собрал больше двенадцати тысяч звёзд и ставится одной строкой.', 'visual_idea': 'stars'},
                {'id': 'cta', 'spoken_text': 'Полный разбор в Телеграме.'},
            ], ht={'text': 'УСКОРЬ ДОМАШНИЙ WI-FI', 'accent': 'WI-FI'})

    def test_run_gpt_prompt_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d_male = _make_job(root / 'm', account='creator-gamma', created_at='2026-12-05T19:00:00+00:00', duration=90.0)
            prompt = run_gpt.scriptwriter_prompt('slug-test', d_male, prepared=True)
            self.assertIn('×1.08', prompt)
            self.assertIn('от 25 до 42 с', prompt)
            self.assertIn('≈681–735 знаков', prompt)
            self.assertIn('AGENTS.md, шаг 2', prompt)
            self.assertNotIn('agent-script/ref/shorts.md', prompt)

            d_miss = _make_job(root / 'f', account='miss', created_at='2026-12-05T19:00:00+00:00',
                               duration=45.0, voice_id='demo_voice_02')
            prompt_f = run_gpt.scriptwriter_prompt('slug-miss', d_miss, prepared=True)
            self.assertIn('×1.08', prompt_f)
            self.assertIn('от 25 до 42 с', prompt_f)


class GraphicsStageTests(unittest.TestCase):
    def test_order_md_and_no_presenter_rules(self):
        order_md = (BROLL / 'skills/audio-to-broll/ORDER.md').read_text(encoding='utf-8')
        self.assertIn('Первые 10 секунд ролика (0–3 с и 0–10 с)', order_md)
        self.assertIn('не раньше `10.00 с`', order_md)
        self.assertIn('ПУСТО', order_md)
        self.assertIn('до 10.00 с — НИ ОДНОГО окна', skill_broll.NO_PRESENTER_RULES)

    def test_etalon_early_window_gating(self):
        with tempfile.TemporaryDirectory() as tmp:
            studio = Path(tmp) / 'studio'
            vdir = studio / 'videos' / 'test-slug'
            vdir.mkdir(parents=True)
            old_env = os.environ.get('BROLL_STUDIO')
            os.environ['BROLL_STUDIO'] = str(studio)
            try:
                etalon.init('test-slug')
                ep = vdir / 'разбор-эталона.md'
                txt = ep.read_text(encoding='utf-8')
                idx = 0
                filled = []
                for ln in txt.splitlines():
                    if ln.startswith('Вижу:'):
                        idx += 1
                        filled.append(f'Вижу: Уникальное подробное описание сцены номер {idx} в кадре с движением камеры')
                    else:
                        filled.append(ln)
                txt2 = '\n'.join(filled)
                txt2 = txt2.replace(etalon.HOW_HINT, 'А' * 310).replace(etalon.TAKE_HINT, 'Б' * 160)
                ep.write_text(txt2, encoding='utf-8')

                bad_sb = (
                    '# Раскадровка\n\n## Проверка ролика\n\n'
                    '| Сцена | Секунды | Тип | Окно |\n|---|---|---|---|\n'
                    '| S1. Хук | `0.00 – 4.50` | сценка | — |\n'
                    '| S2. Сайт | `4.50 – 9.80` | **окно** | `github.com/a/b` |\n'
                )
                (vdir / 'раскадровка.md').write_text(bad_sb, encoding='utf-8')

                # Pre-v2 (no .opening_v2 marker) passes cleanly without breaking running orders
                self.assertEqual(etalon.check('test-slug'), 0)

                # Post-v2 (with .opening_v2 marker) rejects window before 10.0 s
                (vdir / '.opening_v2').write_text('1\n', encoding='utf-8')
                self.assertEqual(etalon.check('test-slug'), 1)

                # Moving first window to >= 10.00 s passes
                good_sb = bad_sb.replace('`4.50 – 9.80`', '`10.20 – 14.50`')
                (vdir / 'раскадровка.md').write_text(good_sb, encoding='utf-8')
                self.assertEqual(etalon.check('test-slug'), 0)
            finally:
                if old_env is None:
                    os.environ.pop('BROLL_STUDIO', None)
                else:
                    os.environ['BROLL_STUDIO'] = old_env


class CoverStageTests(unittest.TestCase):
    def test_validate_headline_rejects_homoglyphs_stamps_generic_dupes(self):
        ok_bad, reason_bad = codex_cover.validate_headline(
            ['В CLAUDE', 'CAM ПИШЕТ'], accent='CLAUDE', source_text='Claude пишет код сам',
        )
        self.assertFalse(ok_bad)
        self.assertIn('гомоглиф', reason_bad)

        ok_good, _ = codex_cover.validate_headline(
            ['CLAUDE', 'ПИШЕТ КОД', 'САМ'], accent='CLAUDE', source_text='Claude пишет код сам',
        )
        self.assertTrue(ok_good)

        ok_stamp, _ = codex_cover.validate_headline(
            ['ПРОКАЧАЙ CLAUDE', 'ЗА МИНУТУ'], accent='CLAUDE', source_text='Claude быстрее',
        )
        self.assertFalse(ok_stamp)

        ok_gen, _ = codex_cover.validate_headline(
            ['5 БЕСПЛАТНЫХ', 'ИНСТРУМЕНТОВ'], accent='5 БЕСПЛАТНЫХ', source_text='5 бесплатных инструментов',
        )
        self.assertFalse(ok_gen)

        ok_dup, reason_dup = codex_cover.validate_headline(
            ['5 БЕСПЛАТНЫХ', 'ИНСТРУМЕНТОВ', 'ДЛЯ ТРЕЙДИНГА'],
            accent='ТРЕЙДИНГА',
            recent=['5 БЕСПЛАТНЫХ\nИНСТРУМЕНТОВ\nДЛЯ ТРЕЙДИНГА'],
        )
        self.assertFalse(ok_dup)
        self.assertIn('повтор', reason_dup)

    def test_ocr_strict_homoglyph_comparison(self):
        expected = ['CLAUDE', 'УСКОРИЛ WI-FI', 'САМ']
        self.assertFalse(codex_cover.ocr_matches_headline(expected, ['CLAUDE', 'УСКОРИЛ WI-FI', 'CAM'])[0])
        self.assertFalse(codex_cover.ocr_matches_headline(expected, ['CLAUDE', 'УСКОРИТ WI-FI', 'САМ'])[0])
        self.assertTrue(codex_cover.ocr_matches_headline(expected, ['CLAUDE', 'УСКОРИЛ WIFI', 'САМ'])[0])

    def test_pick_headline_and_draw_flow(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / 'net-20261206-miss-video-99'
            (job / 'script').mkdir(parents=True)
            (job / 'delivery').mkdir(parents=True)
            (job / 'job.json').write_text(json.dumps({'account': 'miss', 'topic': 'Ускорение Wi-Fi'}), encoding='utf-8')
            (job / 'script' / 'narration.txt').write_text('Claude ускоряет домашний Wi-Fi вдвое.', encoding='utf-8')
            (job / 'script' / 'script.json').write_text(json.dumps({'title': 'Claude Wi-Fi'}), encoding='utf-8')

            out = root / 'out'
            bad_cands = json.dumps({'candidates': [
                {'lines': ['В CLAUDE CAM', 'УСКОРЯЕТ WI-FI'], 'accent': 'CLAUDE'},
                {'lines': ['ПРОКАЧАЙ СВОЙ', 'WI-FI ДОМА'], 'accent': 'WI-FI'},
                {'lines': ['5 БЕСПЛАТНЫХ', 'ИНСТРУМЕНТОВ'], 'accent': '5 БЕСПЛАТНЫХ'},
            ]}, ensure_ascii=False)
            good_cands = json.dumps({'candidates': [
                {'lines': ['CLAUDE УСКОРИЛ', 'WI-FI ВДВОЕ'], 'accent': 'ВДВОЕ'},
            ]}, ensure_ascii=False)

            calls = []

            def fake_agy(d, expected_lines=(), accent='', accent_word=''):
                calls.append(('draw', list(expected_lines), accent_word))
                png = d / 'out' / 'cover.png'
                Image.new('RGB', (1024, 1536), (251, 243, 238)).save(png, 'PNG')
                return png, '\n'.join(expected_lines), 'gemini-4-neon-medium'

            with mock.patch.object(codex_cover, '_agy_call', side_effect=[
                ({'status': 'SUCCESS', 'response': bad_cands}, {}, 'gemini-4-neon-medium'),
                ({'status': 'SUCCESS', 'response': good_cands}, {}, 'gemini-4-neon-medium'),
            ]), mock.patch.object(codex_cover, 'recent_headlines', return_value=[]), \
                 mock.patch.object(codex_cover, '_agy', side_effect=fake_agy), \
                 mock.patch.object(codex_cover, 'settings', return_value={'engine':'agy'}), \
                 mock.patch.object(codex_cover, 'WORK', root / 'cover-work'), \
                 mock.patch('claude_run.settings', return_value={'accounts': [{'name': 'agy-acc-1', 'home': str(root)}]}), \
                 mock.patch('agy_run.has_login', return_value=True):
                res = codex_cover.draw(job, out)

            self.assertTrue(res['ok'], res)
            self.assertEqual(calls[0][1], ['CLAUDE УСКОРИЛ', 'WI-FI ВДВОЕ'])
            self.assertEqual((out / 'headline.txt').read_text(encoding='utf-8'), 'CLAUDE УСКОРИЛ\nWI-FI ВДВОЕ')

    def test_agy_ocr_triggers_repair_on_homoglyph_and_rejects_unfixed(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = root / 'work'
            (d / 'out').mkdir(parents=True)
            (d / 'crab.png').write_bytes(b'')
            (d / 'crab-laptop.png').write_bytes(b'')
            (d / 'hero.png').write_bytes(b'')
            (d / 'prompt.md').write_text('head\nbody', encoding='utf-8')
            raw_pic = root / 'gen1.png'
            fixed_pic = root / 'gen2.png'
            Image.new('RGB', (1024, 1536), (251, 243, 238)).save(raw_pic, 'PNG')
            Image.new('RGB', (1024, 1536), (251, 243, 238)).save(fixed_pic, 'PNG')

            expected = ['CLAUDE УСКОРИЛ', 'WI-FI САМ']

            # Case 1: OCR fails with Latin CAM -> _agy_fix_image runs -> second OCR succeeds
            with mock.patch.object(codex_cover, '_agy_call', return_value=({'status': 'SUCCESS'}, {}, 'gemini-4-neon-medium')), \
                 mock.patch.object(codex_cover, '_extract_agy_image', return_value=d / 'out' / 'cover.png'), \
                 mock.patch.object(codex_cover, 'verify_cover_crop', side_effect=[
                     (False, ['CLAUDE УСКОРИЛ', 'WI-FI CAM'], 'homoglyph'),
                     (True, ['CLAUDE УСКОРИЛ', 'WI-FI САМ'], 'ok'),
                 ]), \
                 mock.patch.object(codex_cover, '_agy_fix_image', return_value=(fixed_pic, 'gemini-4-neon-medium')) as fix_mock, \
                 mock.patch('claude_run.settings', return_value={'accounts': [{'name': 'agy-acc-1', 'home': str(root)}]}), \
                 mock.patch('agy_run.has_login', return_value=True):
                (d / 'out' / 'cover.png').write_bytes(raw_pic.read_bytes())
                png, headline, _ = codex_cover._agy(d, expected_lines=expected, accent='orange', accent_word='САМ')
                self.assertIsNotNone(png)
                self.assertEqual(headline, 'CLAUDE УСКОРИЛ\nWI-FI САМ')
                self.assertEqual(fix_mock.call_count, 1)

            # Case 2: Second OCR still fails -> _agy rejects the broken cover
            with mock.patch.object(codex_cover, '_agy_call', return_value=({'status': 'SUCCESS'}, {}, 'gemini-4-neon-medium')), \
                 mock.patch.object(codex_cover, '_extract_agy_image', return_value=d / 'out' / 'cover.png'), \
                 mock.patch.object(codex_cover, 'verify_cover_crop', side_effect=[
                     (False, ['CLAUDE УСКОРИЛ', 'WI-FI CAM'], 'homoglyph'),
                     (False, ['CLAUDE УСКОРИЛ', 'WI-FI CAM'], 'still homoglyph'),
                 ]), \
                 mock.patch.object(codex_cover, '_agy_fix_image', return_value=(fixed_pic, 'gemini-4-neon-medium')), \
                 mock.patch('claude_run.settings', return_value={'accounts': [{'name': 'agy-acc-1', 'home': str(root)}]}), \
                 mock.patch('agy_run.has_login', return_value=True):
                png2, _, _ = codex_cover._agy(d, expected_lines=expected, accent='orange', accent_word='САМ')
                self.assertIsNone(png2)
                self.assertIn('OCR брак', (d / 'run.err').read_text(encoding='utf-8'))


class ScoutBugfixTest(unittest.TestCase):
    def test_feed_checked_dict_has_pain_and_interest_key(self):
        txt = (SCOUT / 'feed.py').read_text(encoding='utf-8')
        self.assertIn("'без боли и интереса': 0", txt)
        self.assertIn("checked['без боли и интереса'] += 1", txt)


if __name__ == '__main__':
    unittest.main(verbosity=2)
