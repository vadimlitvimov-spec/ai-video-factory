"""The caption agent (owner 2026-10-23): checks, the fix round, the fallback to the old captions; fake Codex."""
import copy
import re

from network import caption_agent, captions, common, registry
from network.tests import util

LINE = 'Напиши «титан» в комментариях — пришлю ссылку на игру и промт.'
NARRATION = ('Claude собрал браузерную игру за час. В игре гонки, где ты сам придумываешь транспорт. '
             'Описываешь машину словами, и Claude рисует её прямо на трассе. Играть можно с друзьями по ссылке. '
             'Уже 120 тысяч заездов.\n' + LINE)
FIRST = 'Напиши «титан» в комменты и я пришлю тебе ссылку на игру и промт.'  # owner 27.10, as Zhilnikov
CAPTION = (FIRST + '\n\nClaude теперь собирает браузерную игру за час, и в неё сразу можно играть.\n\n'
           'Это гонки, где транспорт придумываешь ты сам. Описываешь машину словами, а Claude рисует её прямо '
           'на трассе.\n\nИграть можно с друзьями: достаточно отправить им ссылку на заезд.\n\n'
           'Заездов уже 120 тысяч, и в каждом своя машина, которую кто-то придумал за минуту.\n\n'
           'По сути, это конструктор, где правила пишешь ты, а рисует Claude.\n\n'
           '🔥 Напиши «титан» — пришлю игру и промт для своей машины.')
YOUTUBE = {'title': 'Claude собрал браузерную игру за час: гонки, где транспорт придумываешь ты',
           'description': ('Claude собирает браузерную игру за час. Это гонки, где транспорт придумываешь ты сам: '
                           'описываешь машину словами, и Claude рисует её прямо на трассе. Играть можно с друзьями '
                           'по ссылке, а заездов уже 120 тысяч — и в каждом своя машина.'),
           'hashtags': ['Shorts', 'Claude', 'игры'], 'tags': ['Claude', 'игра']}
GOOD = {'instagram': {'caption': CAPTION}, 'youtube': YOUTUBE}


class CaptionAgent(util.NetTest):
    def setUp(self):
        super().setUp()
        self.card = self.account()
        self.calls = []
        self.answers = {'caption-agent': GOOD, 'caption-agent-fix': GOOD}
        common.write_json(common.CONFIG_FILE, {'caption_agent': True})

    def fake_ai(self, tag, prompt, schema):
        self.calls.append((tag, prompt))
        old = {'caption-reels': {'hook': ['Claude собрал игру.'], 'body': ['Это гонки.', 'Играть можно с друзьями.'],
                                 'hashtags': ['#Claude', '#игры', '#ии', '#геймдев']},
               'caption-shorts': {'title': 'Claude собрал игру', 'body': ['Это гонки.', 'Играть можно с друзьями.'],
                                  'links': [], 'hashtags': ['#Claude', '#ии', '#игры'], 'tags': ['Claude']}}
        return copy.deepcopy({**old, **self.answers}[tag])

    def video(self, gift=True):
        job = common.OBR_JOBS / 'video-test'
        common.write_text(job / 'script' / 'narration.txt', NARRATION if gift else NARRATION.removesuffix(LINE))
        common.write_text(job / 'script' / 'sources.md', '| Игра | https://example.com/game | «race» |\n')
        if gift:
            common.write_json(job / 'gift' / 'plan.json', {'type': 'game', 'word': 'титан', 'title': 'Игра',
                                                            'promise': 'Пришлю ссылку на игру и промт'})
            common.write_json(job / 'reviews' / 'script.json', {'cta_swap': {'word': 'титан', 'line': LINE}})
            common.write_text(job / 'out' / 'gift.md', '1. [Игра](https://example.com/game) — играть\n')
        return {'id': '20261023-miss-video', 'kind': 'video', 'account': 'miss', 'slot_at': common.iso(),
                'out': {'job': str(job), 'script': str(job / 'script' / 'narration.txt')}}

    def carousel(self):
        job = common.CAROUSEL_JOBS / 'carousel-test'
        common.write_json(job / 'slides.json', {'slides': [
            {'type': 'cover', 'lines': [{'t': '5 наборов для Claude', 'k': 'big'}], 'see': 'Фото героини'},
            {'type': 'item', 'kicker': 'Первый набор', 'body': ['Пишет <b>тексты</b> для рекламы.']},
            {'type': 'cta', 'kicker': 'Забрать?', 'word': 'маркетинг', 'promise': 'Пришлю ссылки на все 5 наборов'}]})
        common.write_text(job / 'out' / 'caption.md', 'Старая подпись. Пиши «маркетинг» в комментариях.\n')
        return {'id': '20261023-miss-carousel', 'kind': 'carousel', 'account': 'miss', 'slot_at': common.iso(),
                'out': {'job': str(job), 'caption': str(job / 'out' / 'caption.md'), 'word': 'маркетинг'}}

    def test_good_answer_goes_out_once_with_word_and_shorts_tag_without_links(self):
        result = captions.build(self.video(), self.card)
        self.assertEqual([tag for tag, _ in self.calls], ['caption-agent'])
        reels, shorts = result['instagram:reels'], result['youtube:shorts']
        self.assertEqual(reels['word'], 'титан')
        self.assertTrue(reels['caption'].startswith(FIRST))
        self.assertNotIn(captions.REELS_CTA, reels['caption'])
        self.assertNotIn('#shorts', shorts['title'].lower())
        self.assertNotIn('https://', shorts['description'])
        self.assertNotIn('Инструменты из ролика', shorts['description'])
        self.assertEqual(shorts['description'].splitlines()[-1], '#Shorts #Claude #игры')
        self.assertIn(LINE, self.calls[0][1])
        self.assertTrue((common.RELEASES / '20261023-miss-video' / 'caption-agent.json').is_file())

    def test_missing_word_in_first_line_gets_one_fix_round(self):
        broken = copy.deepcopy(GOOD)
        broken['instagram']['caption'] = CAPTION.replace(FIRST + '\n\n', '')
        self.answers['caption-agent'] = broken
        result = captions.build(self.video(), self.card)
        self.assertEqual([tag for tag, _ in self.calls], ['caption-agent', 'caption-agent-fix'])
        self.assertIn('WORD_FIRST', self.calls[1][1])
        self.assertTrue(result['instagram:reels']['caption'].startswith(FIRST))

    def test_invented_number_twice_falls_back_to_old_captions(self):
        wrong = copy.deepcopy(GOOD)
        wrong['instagram']['caption'] = CAPTION.replace('120 тысяч', '500 тысяч')
        self.answers = {'caption-agent': wrong, 'caption-agent-fix': wrong}
        result = captions.build(self.video(), self.card)
        self.assertEqual([tag for tag, _ in self.calls],
                         ['caption-agent', 'caption-agent-fix', 'caption-reels', 'caption-shorts'])
        self.assertIn(LINE, result['instagram:reels']['caption'])
        events = registry.events(kind='caption_agent_failed')
        self.assertEqual(len(events), 1)
        self.assertIn('FACT_NUMBER', events[0]['message'])

    def test_no_word_gets_telegram_and_an_invented_word_is_fatal(self):
        plain = copy.deepcopy(GOOD)
        plain['instagram']['caption'] = '\n\n'.join(CAPTION.split('\n\n')[1:-1])
        self.answers = {'caption-agent': plain, 'caption-agent-fix': plain}
        reels = captions.build(self.video(gift=False), self.card)['instagram:reels']
        self.assertIsNone(reels['word'])
        self.assertTrue(reels['caption'].endswith(captions.REELS_CTA))
        found, facts = caption_agent.material(self.video(gift=False))
        errors, _ = caption_agent.check(found, GOOD, facts)
        self.assertTrue(any(e.startswith('WORD_INVENTED') for e in errors))

    def test_carousel_word_from_the_ending_slide(self):
        caption = ('Напиши «маркетинг» в комментариях — пришлю ссылки на все 5 наборов.\n\n'
                   'Claude может работать маркетологом, если дать ему пять наборов.\n\n'
                   'Первый пишет тексты для рекламы.\n\nПо сути, это отдел маркетинга.\n\n'
                   'Напиши «маркетинг» — пришлю все пять.')
        self.answers = {'caption-agent': {'instagram': {'caption': caption}},
                        'caption-agent-fix': {'instagram': {'caption': caption}}}
        result = captions.build(self.carousel(), self.card)
        self.assertEqual(list(result), ['instagram:carousel'])
        self.assertEqual(result['instagram:carousel']['word'], 'маркетинг')
        self.assertTrue(result['instagram:carousel']['caption'].startswith('Напиши «маркетинг»'))
        given = self.calls[0][1].split('## Материал')[1]
        self.assertNotIn('Фото героини', given)
        self.assertNotIn('<b>', given)

    def test_copied_phrase_from_the_references_is_an_error(self):
        sample = (caption_agent.ROLE / 'zh-instagram.md').read_text(encoding='utf-8')
        paragraph = [p for p in sample.split('\n\n')[3:] if len(caption_agent._words(p)) > 10
                     and '«' not in p][0]
        found = {'kind': 'carousel', 'word': ''}
        errors, _ = caption_agent.check(found, {'instagram': {'caption': paragraph}}, paragraph)
        self.assertTrue(any(e.startswith('COPY') for e in errors), errors)

    def test_switch_off_keeps_the_old_captions(self):
        common.write_json(common.CONFIG_FILE, {'caption_agent': False})
        captions.build(self.video(), self.card)
        self.assertEqual([tag for tag, _ in self.calls], ['caption-reels', 'caption-shorts'])

    def test_bad_hashtag_is_a_warning_and_never_goes_out(self):
        found, facts = caption_agent.material(self.video())
        answer = copy.deepcopy(GOOD)
        answer['youtube']['hashtags'] = ['Claude', 'ИИ-агенты', '#shorts']
        _, warnings = caption_agent.check(found, answer, facts)
        self.assertTrue(any(w.startswith('HASHTAG') for w in warnings), warnings)
        description = caption_agent.compose(found, answer, self.card)['youtube:shorts']['description']
        self.assertEqual(description.splitlines()[-1], '#Shorts #Claude')

    def test_brand_in_russian_letters_is_an_error(self):
        found, facts = caption_agent.material(self.video())
        answer = copy.deepcopy(GOOD)
        answer['instagram']['caption'] = CAPTION.replace('а Claude рисует', 'а Клод рисует')
        errors, _ = caption_agent.check(found, answer, facts)
        self.assertTrue(any(e.startswith('TRANSLIT') for e in errors), errors)

    def test_male_past_about_herself_is_an_error(self):
        found, facts = caption_agent.material(self.video())
        answer = copy.deepcopy(GOOD)
        answer['instagram']['caption'] = CAPTION.replace('Играть можно', 'Я сам проверил: играть можно')
        errors, _ = caption_agent.check(found, answer, facts)
        self.assertTrue(any(e.startswith('GENDER') for e in errors), errors)
        self.assertFalse(re.search(r'FACT_', ' '.join(caption_agent.check(found, GOOD, facts)[0])))

    def test_word_in_shorts_names_the_heros_bot(self):
        """Owner 2026-12-06: with a code word the Shorts description sends viewers to the hero's bot, not the channel."""
        found, _ = caption_agent.material(self.video())
        card = dict(self.card, telegram='https://t.me/+channel', telegram_bot='https://t.me/hero_bot')
        result = caption_agent.compose(dict(found, word='проекты'), copy.deepcopy(GOOD), card)
        parts = result['youtube:shorts']['description'].split('\n\n')
        self.assertIn('Напиши «проекты» боту в Телеграме: https://t.me/hero_bot', parts)
        self.assertNotIn('t.me/+channel', result['youtube:shorts']['description'])
        result = caption_agent.compose(dict(found, word=''), copy.deepcopy(GOOD), card)
        self.assertIn('Полный разбор — в Телеграме: https://t.me/+channel',
                      result['youtube:shorts']['description'].split('\n\n'))
