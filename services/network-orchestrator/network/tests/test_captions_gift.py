"""Captions of a video whose ending asks for the gift's word (owner 2026-10-21); fake Codex, no external calls."""
import copy

from network import captions, common
from network.tests import util

LINE = 'Напиши «титан» в комментариях — пришлю ссылку на игру, промт и шаги.'


class GiftCaptions(util.NetTest):
    def setUp(self):
        super().setUp()
        self.card = self.account(hashtags=['#нейросети'])
        self.calls = []

    def fake_ai(self, tag, prompt, schema):
        self.calls.append((tag, prompt))
        return copy.deepcopy({
            'caption-reels': {'hook': ['Claude собрал игру за час.'], 'body': ['Это браузерная игра.', 'Играть можно с друзьями.'],
                              'hashtags': ['#Claude', '#игры', '#ии', '#геймдев']},
            'caption-shorts': {'title': 'Claude собрал игру за час', 'body': ['Это браузерная игра.', 'Играть можно с друзьями.'],
                               'links': [], 'hashtags': ['#Claude', '#ии', '#игры'], 'tags': ['Claude']}}[tag])

    def video(self, word='титан', swap_word='титан', gift=True, spoken=LINE):
        job = common.OBR_JOBS / 'video-test'
        common.write_text(job / 'script' / 'narration.txt', 'Claude собрал игру за час.\n' + spoken)
        common.write_json(job / 'gift' / 'plan.json', {'type': 'game', 'word': word, 'title': 'Игра',
                                                        'promise': 'Пришлю ссылку на игру, промт и шаги'})
        common.write_json(job / 'reviews' / 'script.json', {'decision': 'PASS',
                                                            'cta_swap': {'word': swap_word, 'line': LINE}})
        if gift:
            common.write_text(job / 'out' / 'gift.md', 'Игра.\n\n1. [Игра](https://example.com) — играть\nАбзац.\n')
        return {'id': '20261021-miss-video', 'kind': 'video', 'account': 'miss', 'slot_at': common.iso(),
                'out': {'job': str(job), 'script': str(job / 'script' / 'narration.txt')}}

    def test_reels_end_with_the_ending_line_and_give_the_word(self):
        item = captions.build(self.video(), self.card)['instagram:reels']
        self.assertEqual(item['word'], 'титан')
        self.assertEqual(item['caption'].count(LINE), 1)
        self.assertNotIn(captions.REELS_CTA, item['caption'])
        self.assertIn(LINE, self.calls[0][1])

    def test_voice_without_the_swap_keeps_telegram(self):
        item = captions.build(self.video(swap_word='другое', spoken='Игра уже доступна.'), self.card)['instagram:reels']
        self.assertIsNone(item['word'])
        self.assertEqual(item['caption'].count(captions.REELS_CTA), 1)

    def test_spoken_word_with_checked_gift_overrides_stale_review(self):
        item = captions.build(self.video(swap_word='другое'), self.card)['instagram:reels']
        self.assertEqual(item['word'], 'титан')
        self.assertEqual(item['caption'].count(LINE), 1)
        self.assertNotIn(captions.REELS_CTA, item['caption'])

    def test_missing_promised_gift_blocks_publication(self):
        with self.assertRaisesRegex(ValueError, 'нет готового подарка'):
            captions.build(self.video(gift=False), self.card)
        self.assertEqual(self.calls, [])

    def test_no_checked_gift_keeps_telegram(self):
        item = captions.build(self.video(gift=False, spoken='Игра уже доступна.'), self.card)['instagram:reels']
        self.assertIsNone(item['word'])
        self.assertEqual(item['caption'].count(captions.REELS_CTA), 1)
