"""Unit tests for YouTube long-video post pipeline (tg_youtube, tg_hot YouTube mode, channel_bot routing)."""
import json
import os
import sys
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

from network import channel_bot, tg_hot, tg_youtube as yt


class YouTubeUnitTests(unittest.TestCase):
    def setUp(self):
        from network import common
        self.enterContext(patch.object(common, 'FACTORY_PY', Path(sys.executable)))

    def test_parse_youtube_urls(self):
        cases = [
            ('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s', 'dQw4w9WgXcQ', False),
            ('https://m.youtube.com/watch?feature=share&v=abc_DEF-123', 'abc_DEF-123', False),
            ('https://youtu.be/abc_DEF-123?si=xyz123', 'abc_DEF-123', False),
            ('https://www.youtube.com/live/1234567890a?si=1', '1234567890a', False),
            ('https://www.youtube.com/shorts/1234567890a', '1234567890a', True),
        ]
        for url, vid, is_sh in cases:
            got = yt.parse_youtube_url(url)
            self.assertIsNotNone(got, url)
            self.assertEqual(got['video_id'], vid)
            self.assertEqual(got['url'], f'https://www.youtube.com/watch?v={vid}')
            self.assertEqual(got['is_shorts'], is_sh)

        for bad in (
            'https://www.youtube.com/@GitHubRadar',
            'https://www.youtube.com/playlist?list=PL12345',
            'https://x.com/user/status/1234567890',
            'https://github.com/anthropics/skills',
        ):
            self.assertIsNone(yt.parse_youtube_url(bad), bad)

    def test_extract_and_strip_note(self):
        msg = 'Посмотри вот это https://youtu.be/abc_DEF-123?si=99 — вытащи только сервисы и промпты'
        hit = yt.extract_youtube_url(msg)
        self.assertEqual(hit['video_id'], 'abc_DEF-123')
        note = yt.strip_owner_note(msg)
        self.assertIn('вытащи только сервисы', note)
        self.assertNotIn('youtu.be', note)

    def test_extract_useful_links_filters_promo_and_normalizes_github(self):
        desc = '\n'.join([
            'Таймкоды: 00:00 старт',
            'Мой телеграм канал: https://t.me/someblogger',
            'Поддержать на бусти: https://boosty.to/someone',
            'Спонсор выпуска (промокод AI20): https://sponsor-vpn.example.com/deal?utm_source=yt',
            'Главный репозиторий: https://github.com/anthropics/skills/tree/main/demo',
            'Инструмент из ролика: https://cooltool.ai/app?utm_source=youtube&ref=abc&plan=free',
            'Демо в X: https://x.com/someone/status/1234567890123456789',
            'Профиль X: https://x.com/someone',
        ])
        useful, x_links = yt.extract_useful_links(desc)
        self.assertEqual(useful[0], 'https://github.com/anthropics/skills')
        self.assertIn('https://cooltool.ai/app?plan=free', useful)
        self.assertFalse(any('t.me' in u or 'boosty' in u or 'sponsor-vpn' in u for u in useful))
        self.assertEqual(x_links, ['https://x.com/someone/status/1234567890123456789'])

    def test_vtt_and_json3_dedup_and_grouping(self):
        with tempfile.TemporaryDirectory() as tmp:
            vtt = Path(tmp) / 'a.vtt'
            vtt.write_text(
                'WEBVTT\n\n'
                '00:00:01.000 --> 00:00:03.000\nПривет сегодня покажу\n\n'
                '00:00:03.000 --> 00:00:05.000\nПривет сегодня покажу классный инструмент\n\n'
                '00:00:05.500 --> 00:00:08.000\nпокажу классный инструмент для дизайна\n\n'
                '00:00:40.000 --> 00:00:43.000\n[Музыка]\n\n'
                '00:00:45.000 --> 00:00:48.000\nВот второй шаг работы\n',
                encoding='utf-8',
            )
            lines = yt._parse_vtt(vtt)
            self.assertEqual(len(lines), 3)
            self.assertEqual(lines[0][1], 'Привет сегодня покажу классный инструмент')
            self.assertEqual(lines[1][1], 'для дизайна')
            self.assertEqual(lines[2][1], 'Вот второй шаг работы')
            grouped = yt.format_transcript(lines, block_sec=30)
            self.assertIn('[00:01]', grouped)
            self.assertIn('[00:45]', grouped)

            j3 = Path(tmp) / 'b.json3'
            j3.write_text(json.dumps({
                'events': [
                    {'tStartMs': 2000, 'segs': [{'utf8': 'Первая фраза'}]},
                    {'tStartMs': 2500, 'segs': [{'utf8': 'Первая фраза'}]},
                    {'tStartMs': 65000, 'segs': [{'utf8': 'Вторая минута'}]},
                ]
            }), encoding='utf-8')
            jlines = yt._parse_json3(j3)
            self.assertEqual(len(jlines), 2)
            self.assertIn('[01:05] Вторая минута', yt.format_transcript(jlines, block_sec=30))

    def test_condense_if_long_splits_over_limit(self):
        short_info = {'title': 'T', 'transcript': '[00:00] короткий текст'}
        self.assertEqual(yt.condense_if_long(short_info, lambda p, t: 'SHOULD_NOT_CALL'), short_info['transcript'])

        # Build > RAW_TRANSCRIPT_LIMIT transcript
        big_lines = [f'[{yt.fmt_ts(i * 30)}] ' + ('слово ' * 35) for i in range(300)]
        big_info = {'title': 'Big', 'transcript': '\n'.join(big_lines)}
        calls = []

        def fake_ask(prompt, tag):
            calls.append((tag, len(prompt)))
            return f'выжимка {tag}'

        digest = yt.condense_if_long(big_info, fake_ask)
        self.assertGreaterEqual(len(calls), 2)
        self.assertIn('Часть 1/', digest)
        self.assertIn('выжимка yt-chunk-1', digest)

    def test_tg_hot_check_youtube_rules(self):
        post = {'id': '20261207-0100', 'story': {'youtube': True, 'title': 'Тест', 'kind': 'tool'}}
        runs = {'material': 'В речи сказали двадцать пять минут и инструмент CoolTool.', 'links': ['https://cooltool.ai']}

        good_text = (
            '**Как собирать единый дизайн сайта через нейросеть без каши из стилей** 👀\n\n'
            'Обычная проблема при генерации макетов: каждый следующий экран выглядит так, будто его делал другой '
            'дизайнер. Рабочая связка решает это через фиксацию правил стиля до начала генерации и проверку каждого '
            'экрана по чек-листу.\n\n'
            'Суть такая:\n'
            '- Сначала собираем 3 чистых примера с нужной сеткой, цветами и шрифтами, и только '
            'потом просим макет.\n'
            '- Просим [CoolTool](https://cooltool.ai) выписать палитру, отступы '
            'и радиусы в короткую памятку и прикладываем её к каждому новому запросу.\n'
            '- Делаем сначала первый экран, правим детали, и лишь затем достраиваем '
            'остальные секции (на всё уходит 10–20 минут).\n'
            '- Для быстрой правки за 25 секунд просим модель сравнить новый экран со старым и назвать три отличия.\n\n'
            'Короткий шаблон запроса:\n'
            '```\nПомоги мне вытащить палитру — и правила отступов с этого макета в 5 коротких пунктов.\n```\n\n'
            'На выходе макеты перестают разваливаться уже со второго экрана 😎'
        )
        self.assertGreaterEqual(len(good_text), 750)
        self.assertLessEqual(len(good_text), 1650)
        self.assertEqual(tg_hot.check(post, runs, {'text': good_text}), [])

        # Meta-leak & first-person outside prompt block must be caught
        bad_text = good_text.replace('Рабочая связка', 'В этом видео автор ролика показал, что я проверил связку')
        errs = tg_hot.check(post, runs, {'text': bad_text})
        self.assertTrue(any('отсылку к видео' in e for e in errs), errs)
        self.assertTrue(any('первое лицо' in e for e in errs), errs)

        # Unapproved URL must be caught
        bad_url = good_text.replace('https://cooltool.ai', 'https://evil-invented.example')
        errs2 = tg_hot.check(post, runs, {'text': bad_url})
        self.assertTrue(any('не из разрешённых' in e for e in errs2), errs2)

    def test_channel_bot_detect_youtube_routing(self):
        # Direct YouTube link -> detected
        m1 = {'text': 'https://www.youtube.com/watch?v=abc_DEF-123 вытащи промпты'}
        r1 = channel_bot._detect_youtube_request(m1)
        self.assertIsNotNone(r1)
        self.assertEqual(r1['video_id'], 'abc_DEF-123')
        self.assertEqual(r1['note'], 'вытащи промпты')

        # Forwarded rich TG post mentioning a YouTube link -> stays normal TG repost (None)
        m2 = {
            'text': 'Вышел крутой пост в чужом канале про кучу разных обновлений и нейросетей, вот ссылка на ролик https://youtu.be/abc_DEF-123',
            'forward_origin': {'type': 'channel', 'chat': {'title': 'Чужой канал'}},
        }
        self.assertIsNone(channel_bot._detect_youtube_request(m2))

        # Forwarded bare YouTube link -> detected as YouTube
        m3 = {
            'text': 'https://youtu.be/abc_DEF-123',
            'forward_origin': {'type': 'user'},
        }
        self.assertIsNotNone(channel_bot._detect_youtube_request(m3))

        # X link -> NOT YouTube
        m4 = {'text': 'https://x.com/karpathy/status/1234567890'}
        self.assertIsNone(channel_bot._detect_youtube_request(m4))

    def test_visual_youtube_never_clips_source_video_and_ranks_non_cjk_x_first(self):
        # Verify _visual_youtube no longer slices YouTube itself (owner 07.12)
        import inspect
        src = inspect.getsource(tg_hot._visual_youtube)
        self.assertNotIn('cut_clip', src)
        self.assertNotIn('grab_frames', src)
        self.assertIn('_search_x_media', src)
        self.assertIn('_page_videos', src)
        self.assertIn('_choose_best_net_video', src)

    def test_video_comparison_sheet_builds_labeled_image(self):
        import subprocess
        from network import common
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            cands = []
            for k in range(3):
                strip = p / f's{k}.jpg'
                subprocess.run(
                    [str(common.FACTORY_PY), '-c',
                     f'from PIL import Image; Image.new("RGB", (900, 200), ({30*k+40}, 90, 160)).save("{strip}")'],
                    check=True,
                )
                cands.append({'strip': strip, 'label': f'#{k+1} (X · ♥{100*(k+1)} · 20с)'})
            out = tg_hot._build_video_comparison_sheet(cands, p / 'cmp.jpg')
            self.assertIsNotNone(out)
            self.assertTrue(out.is_file() and out.stat().st_size > 5000)

    def test_build_contact_sheet(self):
        import subprocess
        from network import common
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            frames = []
            for k in range(3):
                img = p / f'f{k}.jpg'
                subprocess.run(
                    [str(common.FACTORY_PY), '-c',
                     f'from PIL import Image; Image.new("RGB", (640, 360), ({40*k+20}, 80, 140)).save("{img}")'],
                    check=True,
                )
                frames.append({'sec': 30 * (k + 1), 'path': img})
            sheet = yt.build_contact_sheet(frames, p / 'sheet.jpg')
            self.assertIsNotNone(sheet)
            self.assertTrue(sheet.is_file() and sheet.stat().st_size > 5000)


    def test_tg_hot_check_anti_ai_rules(self):
        post = {'id': '20261210-0100', 'story': {'youtube': False, 'title': 'Тест', 'kind': 'repo'}}
        runs = {'material': 'На GitHub 11к звёзд, инструмент CoolTool работает на Windows и macOS за 10–20 секунд.', 'links': ['https://cooltool.ai']}

        clean = (
            '**На гитхабе 11к звёзд собрал CoolTool под Windows и macOS** 💻\n\n'
            'Суть такая:\n'
            '- Программа запускает всё в отдельной среде, а не на вашем компе.\n'
            '- Настройки подстраиваются сами (уходит 10–20 секунд).\n\n'
            'Пробуем [тут](https://cooltool.ai) 👌'
        )
        self.assertEqual(tg_hot.check(post, runs, {'text': clean}), [])

        # Em-dash caught
        errs_dash = tg_hot.check(post, runs, {'text': clean.replace(', а не', ' — а не')})
        self.assertTrue(any('длинные тире' in e for e in errs_dash), errs_dash)

        # Bold list labels caught
        bold_list = (
            'На гитхабе 11к звёзд собрал CoolTool 💻\n\n'
            '- **Изоляция.** Работает отдельно.\n'
            '- **Скорость.** Запускается быстро.\n\n'
            'Пробуем [тут](https://cooltool.ai) 👌'
        )
        errs_bold = tg_hot.check(post, runs, {'text': bold_list})
        self.assertTrue(any('жирные ярлычки' in e for e in errs_bold), errs_bold)

        # AI contrast & cliché caught
        errs_ctr = tg_hot.check(post, runs, {'text': clean.replace('Суть такая:', 'Дело не только в скорости, это настоящий прорыв:')})
        self.assertTrue(any('ИИ-шаблон' in e for e in errs_ctr), errs_ctr)
        self.assertTrue(any('рекламный штамп' in e for e in errs_ctr), errs_ctr)

    def test_channel_cover_github_apple_card(self):
        import subprocess
        from network import common
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            shot = p / 'shot.png'
            card = p / 'card.png'
            out = p / 'cover.jpg'
            subprocess.run(
                [str(common.FACTORY_PY), '-c',
                 f'from PIL import Image; Image.new("RGB", (2560, 1600), (245, 247, 250)).save("{shot}"); '
                 f'Image.new("RGB", (1024, 1024), (220, 130, 70)).save("{card}")'],
                check=True,
            )
            spec = p / 'github_card.json'
            spec.write_text(json.dumps({'github_card': True, 'shot': str(shot), 'card': str(card)}), encoding='utf-8')
            cover = common.CODE / 'network' / 'channel_cover.py'
            r = subprocess.run([str(common.FACTORY_PY), str(cover), str(spec), str(out)],
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(out.is_file() and out.stat().st_size > 15000)

if __name__ == '__main__':
    unittest.main()
