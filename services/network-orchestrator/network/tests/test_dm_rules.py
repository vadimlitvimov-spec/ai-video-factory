"""dm_rules: the code word of a published post goes to the instant DM service; no network requests."""
import copy

from network import autoreply, common, dm_rules
from network.tests import util

GIFT = """# Пять наборов скиллов для Claude
Вот обещанные ссылки. Выбирай набор под свою задачу.

**Humanizer**
Поможет убрать из текста штампы ИИ.
https://github.com/blader/humanizer

**Marketing Skills**
Набор для текстов сайта и рекламы.
https://github.com/coreyhaines31/marketingskills
"""


class DmRules(util.NetTest):
    def setUp(self):
        super().setUp()
        self.rules_file = self.tmp / 'dm' / 'network-rules.json'
        self.service = self.tmp / 'dm' / 'config.json'
        common.write_json(common.CONFIG_FILE, {'dm_rules_file': str(self.rules_file),
                                               'dm_service_config': str(self.service)})
        common.write_json(self.service, {'enabled': True, 'accounts': [{'id': '178', 'username': 'demo_account',
                                                                        'rules': []}]})
        self.gift(GIFT)
        self.release = {'id': '20261017-miss-carousel', 'order_mode': 'carousel', 'order_slug': 'job-1'}
        self.publication = {'id': 7, 'word': 'скиллы', 'remote_id': '555', 'permalink': 'https://www.instagram.com/p/X/'}

    def gift(self, text):
        path = common.CAROUSEL_JOBS / 'job-1' / 'out' / 'gift.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def card(self, user_id='178'):
        card = copy.deepcopy(self.account())
        card['platforms']['instagram'].update(user_id=user_id, username='demo_account', enabled=True)
        return card

    def test_message_is_plain_gift_text(self):
        text = dm_rules.message(self.release)
        self.assertTrue(text.startswith('Привет! 👋\n\nПять наборов скиллов для Claude\n'))
        self.assertIn('Humanizer\nПоможет убрать из текста штампы ИИ.\nhttps://github.com/blader/humanizer', text)
        self.assertNotIn('**', text)
        self.assertNotIn('#', text)

    def test_long_gift_keeps_titles_and_links(self):
        self.gift(GIFT.replace('Поможет убрать из текста штампы ИИ.', 'Очень длинное описание. ' * 60))
        text = dm_rules.message(self.release)
        self.assertLessEqual(len(text), dm_rules.MAX_CHARS)
        self.assertIn('Humanizer\nhttps://github.com/blader/humanizer', text)
        self.assertIn('Marketing Skills\nhttps://github.com/coreyhaines31/marketingskills', text)

    def test_gift_agent_format_gives_named_cards(self):
        gift = ('5 наборов — и все ссылки из карусели.\n\n1. [Humanizer](https://github.com/blader/humanizer) — живой '
                'текст вместо нейросетевого\n\nВставляешь текст.\n\n```\n/plugin install humanizer@humanizer\n```\n')
        self.assertEqual(dm_rules.links(gift), [{'title': 'Humanizer', 'subtitle': 'живой текст вместо нейросетевого',
                                                 'url': 'https://github.com/blader/humanizer'}])

    def test_title_drops_the_hook_tail(self):
        self.assertEqual(dm_rules.title('3 проекта, с которыми ты создашь картинки, — и все ссылки из карусели.\n\n1. x'),
                         '3 проекта, с которыми ты создашь картинки')
        self.assertEqual(dm_rules.title('# Пять наборов\nтекст'), 'Пять наборов')

    def test_gift_without_links_fails(self):
        self.gift('# Подарок\nТолько текст')
        with self.assertRaises(ValueError):
            dm_rules.message(self.release)

    def test_register_adds_and_replaces_rule_for_same_post(self):
        self.assertTrue(dm_rules.register(self.publication, self.release, self.card())['ok'])
        self.assertTrue(dm_rules.register(self.publication, self.release, self.card())['ok'])
        rules = common.read_json(self.rules_file)['rules']
        self.assertEqual(len(rules), 1)
        rule = rules[0]
        self.assertEqual((rule['account_id'], rule['media_id'], rule['keyword']), ('178', '555', 'скиллы'))
        self.assertEqual(rule['post_url'], 'https://www.instagram.com/p/X/')
        self.assertIn('https://github.com/blader/humanizer', rule['reply'])
        self.assertEqual(rule['links'], [
            {'title': 'Humanizer', 'subtitle': 'Поможет убрать из текста штампы ИИ.',
             'url': 'https://github.com/blader/humanizer'},
            {'title': 'Marketing Skills', 'subtitle': 'Набор для текстов сайта и рекламы.',
             'url': 'https://github.com/coreyhaines31/marketingskills'}])
        self.assertEqual(rule['title'], 'Пять наборов скиллов для Claude')
        self.assertEqual(rule['gift'], GIFT.strip())
        self.assertEqual(self.rules_file.stat().st_mode & 0o777, 0o640)

    def test_account_unknown_to_service_is_reported(self):
        outcome = dm_rules.register(self.publication, self.release, self.card(user_id='999'))
        self.assertFalse(outcome['ok'])
        self.assertIn('не подключён к программе автодиректа', outcome['reason'])
        self.assertFalse(self.rules_file.exists())
        self.service.unlink()
        self.assertFalse(dm_rules.register(self.publication, self.release, self.card())['ok'])

    def test_network_autoreply_is_off_for_instagram(self):
        common.write_json(common.CONFIG_FILE, {'autoreply_instagram': False})
        result = autoreply.run_once()
        self.assertIn('off', result)
        self.assertEqual(result['publications'], 0)
