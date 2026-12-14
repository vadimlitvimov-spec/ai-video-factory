"""Owner 2026-10-28: the channel mode — the crab's week of posts, made by agents, out only after «Одобрить»."""
import datetime as dt
import os
from unittest import mock

from network import common, registry, tg_channel
from network.tests.util import NetTest

FILLER = ('Самая частая причина плохого ответа — ИИ угадывал, что ты имел в виду. Не давай ему угадывать: допиши в '
          'конце запроса одну строку, и он сначала спросит про цель и формат.')
GPT = 'Здравствуйте! Можно сдать отчёт в пятницу вместо среды? Заболел ребёнок, нужно побыть с ним.'
CLAUDE = 'Добрый день! У меня заболел ребёнок, пару дней буду с ним. Можно перенести отчёт со среды на пятницу?'
# the two-a-day grid of the first version: every rubric kind has a slot
TWO_A_DAY = {'mon': [['10:00', 'find'], ['19:00', 'trick']], 'tue': [['10:00', 'prompt'], ['19:00', 'poll']],
             'wed': [['10:00', 'lab'], ['19:00', 'trick']], 'thu': [['10:00', 'free'], ['19:00', 'poll']],
             'fri': [['10:00', 'counted'], ['19:00', 'trick']], 'sat': [['10:00', 'battle'], ['19:00', 'battle_result']],
             'sun': [['10:00', 'week'], ['19:00', 'next_week']]}


class Channel(NetTest):
    def setUp(self):
        super().setUp()
        os.environ['NET_CHANNEL_NO_COVER'] = '1'
        os.environ['NET_CHANNEL_FAKE_CLAUDE'] = CLAUDE
        os.environ['NET_DRY_RUN'] = '1'
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ('NET_CHANNEL_NO_COVER', 'NET_CHANNEL_FAKE_CLAUDE')])
        common.write_json(common.CONFIG_FILE, {'channel': {'schedule': TWO_A_DAY}})
        self.calls = []

    def fake_ai(self, tag, prompt, schema):
        self.calls.append(tag)
        if tag == 'channel-scout':
            return {'topic': 'Уточняющие вопросы', 'angle': 'короткий приём', 'hook': 'А что, так можно было?',
                    'facts': [{'fact': 'Модель может сначала задать вопросы', 'source': 'цифры цеха'}], 'journal_ids': [],
                    'battle_task': 'Напиши начальнику, что прошу перенести отчёт со среды на пятницу.',
                    'test_template': '', 'test_filled': '', 'poll_question': '', 'poll_options': []}
        if tag == 'channel-battle-gpt':
            return GPT
        if tag == 'channel-critic':
            return {'verdict': 'ok', 'issues': []}
        if '«Битва»' in prompt:
            text = '\n'.join(['**⚔️ Битва: кто лучше отпросит тебя у начальника**', '',
                              'Одна задача — две нейросети. Запрос один и тот же, в чистом окне.', '',
                              '**🅰️ GPT-6.1 Sol:**', '> ' + GPT, '', '**🅱️ Claude Opus 5.5:**', '> ' + CLAUDE, '',
                              'Что заметил краб: первый короче, второй сразу закрывает страх начальника. Краб воздержится: '
                              'у него клешни и нет начальника.', '', 'Голосуй в опросе под постом, итоги — сегодня в 19:00.'])
            return {'text': text, 'cover_title': 'Отпроситься у начальника', 'cover_mark': 'начальника',
                    'crab_face': 'angry', 'crab_prop': 'sword', 'poll_question': '', 'poll_options': []}
        return {'text': '**💡 А что, так можно было?**\n\n' + FILLER, 'cover_title': '', 'cover_mark': '',
                'crab_face': 'happy', 'crab_prop': '', 'poll_question': '', 'poll_options': []}

    def post_of(self, rubric):
        tg_channel.plan()
        return next(p for p in tg_channel.posts() if p['rubric'] == rubric)

    def test_plan_lays_out_two_posts_a_day_for_a_week(self):
        made = tg_channel.plan()
        self.assertEqual(made, 14)
        self.assertEqual(tg_channel.plan(), 0)
        ids = [p['id'] for p in tg_channel.posts()]
        self.assertEqual(len(ids), len(set(ids)))
        first = tg_channel.posts()[0]
        self.assertEqual((first['state'], first['time']), ('planned', '10:00'))

    def test_one_a_day_drops_the_evening_slots_but_keeps_the_owners_post(self):
        tg_channel.plan()
        morning = next(p for p in tg_channel.posts() if p['time'] == '10:00' and p['rubric'] == 'free')
        morning.update(rubric='lab', state='ready', version=2, text='**Пост владельца**')  # put in by hand
        tg_channel.save(morning)
        # The default has no time slots. Supply the one-post schedule explicitly.
        one_a_day = {day: slots[:1] for day, slots in TWO_A_DAY.items()}
        common.write_json(common.CONFIG_FILE, {'channel': {'schedule': one_a_day}})
        tg_channel.plan()
        live = [p for p in tg_channel.posts() if not p.get('dropped')]
        self.assertEqual({p['time'] for p in live}, {'10:00'})
        self.assertEqual(len(live), 7)
        self.assertEqual((tg_channel.load(morning['id'])['state'], tg_channel.load(morning['id'])['rubric']), ('ready', 'lab'))
        self.assertIn('1 пост в день, в 10:00 МСК', tg_channel.view()['schedule_text'])

    def test_short_post_goes_out_only_after_approval(self):
        post = self.post_of('trick')
        made = tg_channel.produce(only=post['id'])
        self.assertEqual((made['state'], made['version']), ('ready', 1), made.get('error'))
        slot = common.parse(made['slot_at'])
        common.set_now(slot + dt.timedelta(minutes=1))
        self.assertEqual(tg_channel.publish_due()['waiting'], 1)
        self.assertTrue(tg_channel.load(post['id'])['warned'])
        self.assertTrue(any(e['kind'] == 'channel_awaiting' for e in registry.events()))
        tg_channel.approve(post['id'], 1)
        self.assertEqual(tg_channel.publish_due()['published'], 1)
        self.assertEqual(tg_channel.load(post['id'])['state'], 'published')

    def test_late_unapproved_post_is_skipped(self):
        post = self.post_of('trick')
        tg_channel.produce(only=post['id'])
        common.set_now(common.parse(post['slot_at']) + dt.timedelta(hours=7))
        self.assertGreaterEqual(tg_channel.publish_due()['skipped'], 1)
        self.assertEqual((tg_channel.load(post['id'])['state'], tg_channel.load(post['id'])['error']),
                         ('skipped', 'Не одобрен вовремя'))

    def test_battle_runs_both_models_and_adds_a_poll(self):
        post = self.post_of('battle')
        made = tg_channel.produce(only=post['id'])
        self.assertEqual(made['state'], 'ready', made.get('error'))
        self.assertEqual((made['runs']['battle_a'], made['runs']['battle_b']), (GPT, CLAUDE))
        self.assertEqual(len(made['poll']['options']), 2)
        self.assertIn('channel-battle-gpt', self.calls)

    def test_battle_becomes_a_prompt_when_claude_has_no_sign_in(self):
        os.environ['NET_CHANNEL_FAKE_CLAUDE'] = 'off'
        post = self.post_of('battle')
        made = tg_channel.produce(only=post['id'])
        self.assertEqual(made['rubric_used'], 'prompt')
        self.assertNotIn('channel-battle-gpt', self.calls)
        self.assertTrue(any(e['kind'] == 'channel_claude' for e in registry.events()))

    def test_checks_catch_invented_numbers_comments_and_dead_titles(self):
        post = self.post_of('find')
        spec = tg_channel.RUBRICS['find']
        brief = {'facts': [{'fact': 'у проекта 63 тысячи звёзд', 'source': 'https://github.com/upstash/context7'}]}
        draft = {'text': 'Context7 — инструмент. ' + 'Пиши в комментариях, у проекта 75 тысяч звёзд. ' * 20,
                 'cover_title': 'Context7', 'cover_mark': ''}
        codes = {c for c, _ in tg_channel.check(post, spec, brief, {}, draft)}
        self.assertTrue({'TITLE', 'BANNED', 'NUMBER'} <= codes, codes)
        good = {'text': '**Нашли заплатку для старого кода**\n\n' + 'У проекта 63 тысячи звёзд, и это не случайно. ' * 18,
                'cover_title': 'Заплатка для кода', 'cover_mark': 'кода'}
        self.assertEqual(tg_channel.check(post, spec, brief, {}, good), [])

    def test_open_comments_and_only_the_channels_reactions(self):
        tg_channel._set_state(chat={'at': common.iso(), 'comments': True, 'reactions': ['👍', '🔥', '🤯']})
        post = self.post_of('find')
        spec, brief = tg_channel.RUBRICS['find'], {'facts': []}
        text = '**Нашли заплатку для старого кода**\n\n' + 'Без цифр, зато честно и по делу. ' * 22
        ok = {'text': text + '\n\nОбсудим в комментариях? Ставь 🔥, если пригодится.', 'cover_title': 'Заплатка', 'cover_mark': ''}
        self.assertEqual(tg_channel.check(post, spec, brief, {}, ok), [])
        bad = {'text': text + '\n\nСтавь 🫠, если узнал себя.', 'cover_title': 'Заплатка', 'cover_mark': ''}
        self.assertEqual([c for c, _ in tg_channel.check(post, spec, brief, {}, bad)], ['REACTION'])

    def test_rewrite_and_new_topic_requests_requeue_the_post(self):
        post = self.post_of('trick')
        tg_channel.produce(only=post['id'])
        tg_channel.rewrite(post['id'], 1, 'короче и смешнее')
        self.assertEqual(tg_channel.apply_requests()['rewrite'], 1)
        again = tg_channel.load(post['id'])
        self.assertEqual((again['state'], again['wish']), ('planned', 'короче и смешнее'))
        self.assertEqual(tg_channel.apply_requests()['rewrite'], 0)  # applied once
        with self.assertRaises(ValueError):
            tg_channel.approve(post['id'], 1)  # not ready any more

    def test_story_goes_to_the_journal_and_lab_falls_back_without_one(self):
        tg_channel.add_story('Агент-проверяющий остановил шесть роликов за ночь, откатили к прежней версии.')
        tg_channel.apply_requests()
        self.assertEqual(len(tg_channel.journal()), 1)
        self.assertEqual(tg_channel.view()['journal']['unused'], 1)

    def test_a_post_with_a_cover_goes_as_a_photo_with_its_caption(self):
        calls = []
        api = mock.patch.object(tg_channel, '_api', side_effect=lambda token, method, payload: calls.append(
            (method, payload)) or {'ok': True, 'result': {'message_id': len(calls)}})
        url = mock.patch.object(tg_channel, 'cover_url', return_value='https://media.example/cover-v1.jpg')
        with api, url:
            short = {'id': '20261030-1000', 'rubric': 'counted', 'has_cover': True, 'text': '**Коротко**\n\nТекст.'}
            tg_channel._send('t', -1, short)
            self.assertEqual([m for m, _ in calls], ['sendPhoto'])
            self.assertEqual(calls[0][1]['caption'], '<b>Коротко</b>\n\nТекст.')
            calls.clear()
            tg_channel._send('t', -1, {**short, 'text': '**Длинно**\n\n' + 'слово ' * 300})
            self.assertEqual([m for m, _ in calls], ['sendPhoto', 'sendMessage'])
            self.assertNotIn('caption', calls[0][1])

    def test_telegram_html(self):
        text = '**Заголовок <тест>**\n\n> цитата\n> вторая\n```\ncode & more\n```\nобычный `x`'
        self.assertEqual(tg_channel.to_html(text),
                         '<b>Заголовок &lt;тест&gt;</b>\n\n<blockquote>цитата\nвторая</blockquote>\n'
                         '<pre>code &amp; more</pre>\nобычный <code>x</code>')
