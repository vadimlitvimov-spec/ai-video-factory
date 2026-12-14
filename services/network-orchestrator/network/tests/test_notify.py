"""Offline Telegram delivery and Moscow morning summary against the real registry."""
import contextlib
import html
import io
import json
import os
import re
import urllib.error
from unittest import mock

from network import common, notify, registry
from network.tests import util


class Notify(util.NetTest):
    def setUp(self):
        super().setUp()
        self.request = mock.Mock(return_value={'ok': True})
        patcher = mock.patch.object(notify, '_request', self.request)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sleep = mock.Mock()
        patcher = mock.patch.object(notify.time, 'sleep', self.sleep)
        patcher.start()
        self.addCleanup(patcher.stop)

    def telegram(self):
        common.write_json(common.SECRETS / 'telegram.json', {'chat_id': 123})
        common.write_text(common.TELEGRAM_TOKEN, 'fake-token-only\n')

    def texts(self):
        return [call.args[1]['text'] for call in self.request.call_args_list]

    def release(self, rid, day='2026-10-12', kind='carousel', account='miss', **fields):
        registry.add_release({'id': rid, 'date': day, 'account': account, 'kind': kind,
                              'slot_at': common.iso(common.at_msk(day, '12:00' if kind == 'carousel' else '18:00')),
                              'start_at': common.iso(common.at_msk(day, '05:00')), **fields})

    def test_send_escapes_html_and_sets_telegram_options(self):
        self.telegram()
        text = 'ИИ & <b>инструменты</b> > "кавычки"'
        self.assertTrue(notify.send(text, silent=True))
        token, payload = self.request.call_args.args
        self.assertEqual(token, 'fake-token-only')
        self.assertEqual(payload, {'chat_id': 123, 'text': html.escape(text, quote=False),
                                  'parse_mode': 'HTML', 'disable_web_page_preview': True,
                                  'disable_notification': True})

    def test_long_messages_preserve_lines_and_entities(self):
        self.telegram()
        text = 'a' * 3000 + '\n' + 'b' * 3000 + '\n' + '<&>' * 1700 + '\nконец'
        self.assertTrue(notify.send(text))
        parts = self.texts()
        self.assertEqual(parts[0], 'a' * 3000 + '\n')
        self.assertGreater(len(parts), 3)
        self.assertTrue(all(len(part) <= 4000 for part in parts))
        self.assertEqual(''.join(html.unescape(part) for part in parts), text)
        for part in parts:
            self.assertNotIn('&', re.sub(r'&(amp|lt|gt);', '', part))

    def test_emoji_long_messages_respect_utf16_limit(self):
        self.telegram()
        text = '❗😀' * 2100
        self.assertTrue(notify.send(text))
        self.assertTrue(all(len(part.encode('utf-16-le')) // 2 <= 4000 for part in self.texts()))
        self.assertEqual(''.join(self.texts()), text)

    def test_bad_retry_after_uses_backoff(self):
        self.telegram()
        for value in ('bad', 'inf', 'nan', -1):
            self.request.reset_mock()
            self.sleep.reset_mock()
            self.request.side_effect = [{'ok': False, 'error_code': 429,
                                         'parameters': {'retry_after': value}}, {'ok': True}]
            self.assertTrue(notify.send('Проверка'))
            self.sleep.assert_called_once_with(1)

    def test_429_honours_retry_after(self):
        self.telegram()
        self.request.side_effect = [{'ok': False, 'error_code': 429, 'parameters': {'retry_after': 7}},
                                    {'ok': True}]
        self.assertTrue(notify.send('Лимит'))
        self.sleep.assert_called_once_with(7)
        self.assertEqual(self.request.call_count, 2)

    def test_network_and_server_errors_retry_three_attempts(self):
        self.telegram()
        self.request.side_effect = [urllib.error.URLError('fake URL with secret'),
                                    {'ok': False, 'error_code': 503}, {'ok': True}]
        self.assertTrue(notify.send('Сбой'))
        self.assertEqual(self.request.call_count, 3)
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [1, 2])

    def test_retry_exhaustion_does_not_print_token(self):
        self.telegram()
        self.request.side_effect = OSError('fake-token-only')
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            self.assertFalse(notify.send('Не доставлено'))
        self.assertEqual(self.request.call_count, 3)
        self.assertEqual(output.getvalue(), '')
        self.assertFalse((common.LOGS / 'telegram-dry.log').exists())

    def test_429_exhaustion_has_no_extra_sleep(self):
        self.telegram()
        self.request.return_value = {'ok': False, 'error_code': 429, 'parameters': {'retry_after': 2}}
        self.assertFalse(notify.send('Лимит'))
        self.assertEqual(self.request.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_permanent_rejection_is_not_retried(self):
        self.telegram()
        self.request.return_value = {'ok': False, 'error_code': 403, 'description': 'fake-token-only'}
        self.assertFalse(notify.send('Проверка'))
        self.assertEqual(self.request.call_count, 1)
        self.sleep.assert_not_called()

    def test_partial_chunk_failure_returns_false(self):
        self.telegram()
        self.request.side_effect = [{'ok': True}, {'ok': False, 'error_code': 400}]
        self.assertFalse(notify.send('a' * 3000 + '\n' + 'b' * 3000))
        self.assertEqual(self.request.call_count, 2)

    def test_missing_chat_leaves_all_events_unnotified(self):
        registry.emit('failure', 'Сбой', level='error')
        registry.emit('published', 'Вышло')
        self.assertFalse(notify.send('Проверка'))
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(len(registry.events(unnotified=True)), 2)
        self.request.assert_not_called()

    def test_invalid_chat_or_missing_token_is_safe(self):
        for data in ({}, {'chat_id': True}, {'chat_id': 0}, [], {'chat_id': '123'}):
            common.write_json(common.SECRETS / 'telegram.json', data)
            self.assertFalse(notify.send('Проверка'))
        common.write_json(common.SECRETS / 'telegram.json', {'chat_id': 123})
        self.assertFalse(notify.send('Проверка'))
        self.request.assert_not_called()

    def test_grouping_info_and_moscow_time(self):
        self.telegram()
        self.account()
        self.account(id='other', nick='second_ai', status='live')
        registry.emit('order_failed', 'Первый <сбой>', level='error', account='miss')
        registry.emit('order_stuck', 'Завис', level='warn', account='other')
        registry.emit('disk_low', 'Мало места', level='warn')
        registry.emit('order_late', 'Опоздание', level='warn', account='miss')
        registry.emit('published', 'Только сводка', account='miss')
        self.assertEqual(notify.flush(), 4)
        self.assertEqual(self.request.call_count, 1)
        text = html.unescape(self.texts()[0])
        self.assertEqual(text.count('@demo_creator'), 1)
        self.assertLess(text.index('Опоздание'), text.index('@second_ai'))
        self.assertIn('❗ Первый <сбой> — 13.10 06:00', text)
        self.assertIn('⚠️ Завис', text)
        self.assertIn('Система', text)
        self.assertNotIn('Только сводка', text)
        self.assertEqual(registry.events(unnotified=True), [])
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(self.request.call_count, 1)

    def test_info_only_is_marked_without_send(self):
        self.telegram()
        registry.emit('published', 'Вышло')
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(registry.events(unnotified=True), [])
        self.request.assert_not_called()

    def test_dedup_coalesces_queue_and_persists_across_flushes(self):
        self.telegram()
        registry.emit('disk_low', 'Старые цифры', level='warn', dedup='disk')
        registry.emit('disk_low', 'Новые цифры', level='warn', dedup='disk')
        self.assertEqual(notify.flush(), 2)
        self.assertNotIn('Старые цифры', self.texts()[0])
        self.assertIn('Новые цифры', self.texts()[0])
        registry.emit('disk_low', 'Ещё меньше', level='warn', dedup='disk')
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(len(registry.events(unnotified=True)), 1)
        common.set_now('2026-10-13T08:59:59+00:00')
        self.assertEqual(notify.flush(), 0)
        common.set_now('2026-10-13T09:00:00+00:00')
        self.assertEqual(notify.flush(), 1)
        self.assertEqual(self.request.call_count, 2)
        self.assertEqual(registry.events(unnotified=True), [])

    def test_held_order_failed_repeat_is_dropped_once_release_recovers(self):
        # owner 2026-12-01: a repeat held 6 h arrived after the video had already gone out
        self.telegram()
        self.release('r1', kind='video', state='failed')
        registry.emit('order_failed', 'Ролик: первая остановка', level='error', release_id='r1', dedup='order_failed:r1')
        self.assertEqual(notify.flush(), 1)
        registry.emit('order_failed', 'Ролик: вторая остановка', level='error', release_id='r1', dedup='order_failed:r1')
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(len(registry.events(unnotified=True)), 1)   # still failed: held, not dropped
        registry.set_release('r1', state='published')
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(registry.events(unnotified=True), [])
        common.set_now('2026-10-13T09:00:00+00:00')
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(self.request.call_count, 1)
        self.assertEqual(len(registry.events(kind='order_failed')), 2)  # the row stays for the panel

    def test_held_order_failed_repeat_of_removed_release_is_dropped(self):
        self.telegram()
        registry.kv_set('notify:dedup:order_failed:gone', common.iso())
        registry.emit('order_failed', 'Ролик: снят с плана', level='error', release_id='gone', dedup='order_failed:gone')
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(registry.events(unnotified=True), [])
        self.request.assert_not_called()

    def test_held_order_failed_repeat_still_goes_while_release_failed(self):
        self.telegram()
        self.release('r1', kind='video', state='failed')
        registry.emit('order_failed', 'Ролик: первая остановка', level='error', release_id='r1', dedup='order_failed:r1')
        self.assertEqual(notify.flush(), 1)
        registry.emit('order_failed', 'Ролик: вторая остановка', level='error', release_id='r1', dedup='order_failed:r1')
        common.set_now('2026-10-13T09:00:00+00:00')
        self.assertEqual(notify.flush(), 1)
        self.assertIn('вторая остановка', self.texts()[1])

    def test_first_order_failed_alert_is_not_checked_against_release(self):
        self.telegram()
        self.release('r1', kind='video', state='producing')
        registry.emit('order_failed', 'Ролик: остановка', level='error', release_id='r1', dedup='order_failed:r1')
        self.assertEqual(notify.flush(), 1)
        self.assertIn('Ролик: остановка', self.texts()[0])

    def test_dedup_uses_config_and_delivery_time_not_event_time(self):
        self.telegram()
        common.write_json(common.CONFIG_FILE, {'notify_dedup_hours': 2})
        common.set_now('2026-10-12T01:00:00+00:00')
        registry.emit('warn', 'Старое событие', level='warn', dedup='key')
        common.set_now(self.now)
        self.assertEqual(notify.flush(), 1)
        registry.emit('warn', 'Новое событие', level='warn', dedup='key')
        common.set_now('2026-10-13T04:59:59+00:00')
        self.assertEqual(notify.flush(), 0)
        common.set_now('2026-10-13T05:00:00+00:00')
        self.assertEqual(notify.flush(now=common.now()), 1)

    def test_failed_delivery_keeps_alerts_and_dedup_unsaved(self):
        self.telegram()
        registry.emit('error', 'Ошибка', level='error', dedup='key')
        registry.emit('info', 'В сводку')
        self.request.return_value = {'ok': False, 'error_code': 403}
        self.assertEqual(notify.flush(), 0)
        self.assertEqual(len(registry.events(unnotified=True)), 1)
        self.assertIsNone(registry.kv_get('notify:dedup:key'))
        self.request.return_value = {'ok': True}
        self.assertEqual(notify.flush(), 1)

    def test_more_than_500_events_are_not_lost(self):
        self.telegram()
        with registry.tx() as conn:
            for _ in range(510):
                registry.emit('warn', 'Одинаковый сбой', level='warn', dedup='one', conn=conn)
        self.assertEqual(notify.flush(), 510)
        self.assertEqual(registry.events(unnotified=True), [])
        self.assertEqual(self.request.call_count, 1)

    def test_dry_run_logs_without_token_and_keeps_registry(self):
        self.telegram()
        common.TELEGRAM_TOKEN.unlink()
        os.environ['NET_DRY_RUN'] = '1'
        registry.emit('warn', 'Не отправлять <это>', level='warn', dedup='key')
        registry.emit('info', 'Информация')
        self.assertEqual(notify.flush(), 0)
        self.assertTrue(notify.send('Второй тест', silent=True))
        self.request.assert_not_called()
        log = (common.LOGS / 'telegram-dry.log').read_text(encoding='utf-8')
        self.assertIn('Не отправлять <это>', log)
        self.assertIn('Второй тест', log)
        self.assertNotIn('fake-token-only', log)
        self.assertEqual(len(log.splitlines()), 2)
        self.assertEqual(len(registry.events(unnotified=True)), 2)
        self.assertIsNone(registry.kv_get('notify:dedup:key'))
        os.environ.pop('NET_DRY_RUN')
        common.write_text(common.TELEGRAM_TOKEN, 'fake-token-only')
        self.assertEqual(notify.flush(), 1)

    def test_http_boundary_uses_only_send_message_and_handles_429(self):
        # Override setUp's fake with the real boundary, but mock urlopen.
        boundary = self._real_request
        error = urllib.error.HTTPError('https://fake.invalid', 429, 'limit', {},
                                       io.BytesIO(b'{"ok":false,"parameters":{"retry_after":9}}'))
        with mock.patch.object(notify.urllib.request, 'urlopen', side_effect=error) as opener:
            result = boundary('fake-token-only', {'chat_id': 123, 'text': 'Тест'})
        self.assertEqual(result['error_code'], 429)
        self.assertEqual(result['parameters']['retry_after'], 9)
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.telegram.org/botfake-token-only/sendMessage')
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(json.loads(request.data)['text'], 'Тест')

    _real_request = staticmethod(notify._request)

    def test_summary_figures_links_failures_plan_and_resources(self):
        self.account()
        self.account(id='other', nick='second_ai', status='live')
        self.release('published', state='published', topic='Тема')
        self.release('video', kind='video', state='published', topic='Видео')
        self.release('failed', account='other', state='failed', error='Не прошёл проверку')
        self.release('skipped', account='other', kind='video', state='skipped', error='Нет донора')
        self.release('held', state='held', topic='Готовая тема')
        self.release('today-carousel', day='2026-10-13', topic='Claude')
        self.release('today-video', day='2026-10-13', kind='video', topic='n8n')
        for rid, platform, fmt, link in [('published', 'instagram', 'carousel', 'https://ig.invalid/1'),
                                        ('video', 'instagram', 'reels', 'https://ig.invalid/2'),
                                        ('video', 'youtube', 'shorts', 'https://yt.invalid/3')]:
            registry.add_publication(rid, 'miss', platform, fmt, state='published', permalink=link,
                                     published_at='2026-10-12T15:00:00+00:00')
        registry.add_publication('video', 'miss', 'instagram', 'carousel', state='failed', error='API отказал')
        common.write_json(common.STATE / 'limits.json', {
            'codex': {'ok': True, 'used_percent': 86, 'resets_at': '2026-10-19T00:00:00+00:00'},
            'disk': {'free_gb': 12.5, 'used_percent': 93}})
        common.write_json(common.STATE / 'providers.json', {
            'heygen': {'ok': True, 'remaining': 123, 'days_left': 12.3},
            'elevenlabs': {'ok': True, 'remaining': 50000, 'limit': 100000}})
        text = notify.summary()
        for fragment in ('Сводка за 12.10', 'план на 13.10', 'Вышло публикаций: 3',
                         '@demo_creator · Instagram: 2', '@demo_creator · YouTube: 1',
                         'https://ig.invalid/1', 'https://ig.invalid/2', 'https://yt.invalid/3',
                         'Не вышло: 3', 'API отказал', 'Не прошёл проверку', 'Нет донора',
                         'Готово, но не выложено (нет доступа): 1', 'Готовая тема',
                         'На сегодня: карусели — 1, ролики — 1', '12:00 · карусель: Claude',
                         '18:00 · ролик: n8n', 'ChatGPT за неделю: 86 %', 'сброс 19.10 03:00 МСК',
                         'HeyGen: 123 кредитов (на 12.3 дн.)', 'ElevenLabs: 50000 из 100000 символов',
                         'Диск: свободно 12.5 ГБ, занято 93 %'):
            self.assertIn(fragment, text)
        self.request.assert_not_called()
        self.assertEqual(notify.summary('2026-10-13'), text)

    def test_summary_uses_publication_day_in_moscow_and_held_backlog(self):
        self.account()
        self.release('older', day='2026-10-10', state='published')
        self.release('held-old', day='2026-10-10', state='held')
        for idx, stamp in enumerate(('2026-10-11T20:59:59+00:00', '2026-10-11T21:00:00+00:00',
                                     '2026-10-12T20:59:59+00:00', '2026-10-12T21:00:00+00:00')):
            rid = f'older-{idx}'
            self.release(rid, day='2026-10-10', state='published')
            registry.add_publication(rid, 'miss', 'instagram', 'carousel', state='published',
                                     permalink=f'https://example.invalid/{idx}', published_at=stamp)
        text = notify.summary()
        self.assertIn('Вышло публикаций: 2', text)
        self.assertIn('https://example.invalid/1', text)
        self.assertIn('https://example.invalid/2', text)
        self.assertNotIn('https://example.invalid/0', text)
        self.assertNotIn('https://example.invalid/3', text)
        self.assertIn('Готово, но не выложено (нет доступа): 1', text)

    def test_empty_summary_and_unavailable_provider_figures(self):
        common.write_json(common.STATE / 'providers.json', {'heygen': {'ok': False, 'remaining': 0}})
        text = notify.summary()
        for fragment in ('Вышло публикаций: 0', 'Не вышло: 0', 'На сегодня: карусели — 0, ролики — 0',
                         'План ещё не составлен', 'ChatGPT за неделю: нет данных',
                         'HeyGen: нет данных', 'ElevenLabs: нет данных', 'Диск: нет данных'):
            self.assertIn(fragment, text)
        self.request.assert_not_called()

    def test_summary_autodm_funnel(self):
        stats = self.tmp / 'dm-stats.json'
        common.write_json(common.CONFIG_FILE, {'dm_stats_file': str(stats)})
        self.assertNotIn('Автодирект', notify.summary())
        now = common.now().timestamp()
        common.write_json(stats, {'generated_at': now, 'contacts': {'total': 4, 'got_gift': 3, 'bot_users': 2}, 'last_24h': [
            {'keyword': 'скиллы', 'post_url': 'https://www.instagram.com/p/X/', 'comments': 5, 'dm_words': 1,
             'tapped': 4, 'asked_follow': 2, 'got_links': 3, 'clicked': 2}]})
        text = notify.summary()
        for fragment in ('Автодирект за сутки: написали слово 6, нажали кнопку 4, просили подписаться 2, '
                         'получили материалы 3, перешли по ссылкам 2',
                         '«скиллы»: 6 → нажали 4 → получили 3 https://www.instagram.com/p/X/',
                         'Контактов в базе: 4, в Телеграм-боте: 2'):
            self.assertIn(fragment, text)
        common.write_json(stats, {'generated_at': now, 'last_24h': [
            {'keyword': 'скиллы', 'comments': 3, 'tapped': 3, 'bot_link': 3, 'bot_started': 2, 'bot_delivered': 1}]})
        text = notify.summary()
        self.assertIn('нажали кнопку 3, открыли бота 2, получили материалы 1', text)
        self.assertIn('«скиллы»: 3 → нажали 3 → бот 2 → получили 1', text)
        common.write_json(stats, {'generated_at': now - 2 * 86400, 'last_24h': []})
        self.assertIn('статистика не обновлялась больше суток', notify.summary())
        common.write_json(stats, {'generated_at': now, 'last_24h': []})
        self.assertIn('кодовое слово никто не писал', notify.summary())

    def test_cli_flush_summary_test_and_usage(self):
        self.telegram()
        for args, expected in (([], 0), (['summary'], 0), (['test'], 0), (['unknown'], 2)):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(notify.main(args), expected)
            self.assertIsInstance(json.loads(output.getvalue()), dict)
            self.assertNotIn('fake-token-only', output.getvalue())
        self.assertEqual(self.request.call_count, 2)
        self.request.return_value = {'ok': False, 'error_code': 403}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(notify.main(['test']), 1)
