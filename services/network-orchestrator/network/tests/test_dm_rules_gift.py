"""dm_rules: the gift agent's title of the material (owner 2026-10-21); no network requests."""
from network import common, dm_rules
from network.tests import util

GIFT = ('Игра в стиле Minecraft — ссылка поиграть, промт и шаги.\n\n'
        '1. [Titan Siege](https://attack-on-titancraft.netlify.app) — играть в браузере\nАбзац.\n')


class GiftTitle(util.NetTest):
    def setUp(self):
        super().setUp()
        self.job = common.OBR_JOBS / 'video-1'
        common.write_text(self.job / 'out' / 'gift.md', GIFT)
        self.release = {'id': '20261021-miss-video', 'order_mode': 'own-broll', 'order_slug': 'video-1'}

    def test_title_from_the_gift_plan(self):
        common.write_json(self.job / 'gift' / 'plan.json', {'title': 'Игра «Атака титанов» из Claude Code'})
        self.assertEqual(dm_rules._plan_title(self.release), 'Игра «Атака титанов» из Claude Code')

    def test_no_plan_no_title(self):
        self.assertEqual(dm_rules._plan_title(self.release), '')

    def test_register_takes_the_plan_title(self):
        rules_file, service = self.tmp / 'dm' / 'network-rules.json', self.tmp / 'dm' / 'config.json'
        common.write_json(common.CONFIG_FILE, {'dm_rules_file': str(rules_file), 'dm_service_config': str(service)})
        common.write_json(service, {'enabled': True, 'accounts': [{'id': '178', 'username': 'demo_account', 'rules': []}]})
        common.write_json(self.job / 'gift' / 'plan.json', {'title': 'Игра из Claude Code'})
        card = self.account()
        card['platforms']['instagram'].update(user_id='178', username='demo_account', enabled=True)
        publication = {'id': 9, 'word': 'титан', 'remote_id': '777', 'permalink': 'https://www.instagram.com/reel/X/'}
        self.assertTrue(dm_rules.register(publication, self.release, card)['ok'])
        rule = common.read_json(rules_file)['rules'][0]
        self.assertEqual((rule['title'], rule['keyword']), ('Игра из Claude Code', 'титан'))
