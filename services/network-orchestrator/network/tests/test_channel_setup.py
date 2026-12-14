"""Fresh self-hosted registration. Network access is mocked at the provider boundary."""
import contextlib
import io
import json
import os
import stat
import urllib.parse
from unittest.mock import patch

from network import accounts, auth, cli, common, tg_channel
from network.tests.util import NetTest


class ChannelSetup(NetTest):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {
            'YOUTUBE_CLIENT_ID': 'example-desktop-client',
            'YOUTUBE_CLIENT_SECRET': 'fake-google-private',
            'YOUTUBE_REDIRECT_URI': '',
            'INSTAGRAM_CLIENT_ID': 'example-meta-client',
            'INSTAGRAM_CLIENT_SECRET': 'fake-meta-private',
            'INSTAGRAM_REDIRECT_URI': 'https://localhost/',
            'NET_TG_CHANNEL_ID': '-1001234567890',
        }))
        self.http = self.enterContext(patch.object(auth, '_request', side_effect=AssertionError('unexpected HTTP')))
        self.enterContext(patch.object(auth.sys.stdin, 'isatty', return_value=True))
        self.prompt = self.enterContext(patch.object(auth.getpass, 'getpass', return_value=''))

    def invoke(self, *args, ok=True):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = cli.main(list(args))
        raw = stream.getvalue()
        self.assertEqual(code == 0, ok, raw)
        for hidden in ('fake-google-private', 'fake-meta-private', 'fake-private-access',
                       'fake-private-refresh', 'fake-temporary-code', 'example-secret-telegram-'):
            self.assertNotIn(hidden, raw)
        return json.loads(raw)

    def test_create_update_and_validate_without_disturbing_other_cards(self):
        self.invoke('accounts', 'init-pilot')
        before = accounts.get('miss')
        self.invoke('accounts', 'upsert', 'studio', '--nick', '@my_channel', '--title', 'Мой канал')
        card = accounts.get('studio')
        self.assertEqual(card['nick'], 'my_channel')
        self.assertEqual(card['schedule'], {})
        self.assertEqual(accounts.formats(card, 'video'), [])
        self.invoke('accounts', 'upsert', 'studio', '--video-time', '16:05', '--voice-id', 'speaker_01')
        updated = accounts.get('studio')
        self.assertEqual(updated['title'], 'Мой канал')
        self.assertEqual(updated['voice_id'], 'speaker_01')
        self.assertEqual(updated['schedule'], {'video': '16:05'})
        self.assertEqual(self.invoke('accounts', 'validate')['total'], 2)
        self.assertEqual(before, accounts.get('miss'))
        original = common.ACCOUNTS_FILE.read_bytes()
        for args in (('--nick', 'space invalid'), ('--video-time', '44:00'), ('--secret', 'fake-private-access')):
            self.invoke('accounts', 'upsert', 'studio', *args, ok=False)
        self.invoke('accounts', 'link', 'studio', 'youtube', ok=False)
        self.assertEqual(original, common.ACCOUNTS_FILE.read_bytes())

    def test_damaged_file_is_not_overwritten(self):
        common.write_text(common.ACCOUNTS_FILE, '{broken')
        self.invoke('accounts', 'upsert', 'studio', '--nick', 'demo', ok=False)
        self.assertEqual(common.ACCOUNTS_FILE.read_text(), '{broken')

    def test_youtube_flow_and_pending_posts_cannot_switch_channels(self):
        self.invoke('accounts', 'upsert', 'studio', '--nick', 'example')
        for channel_id in ('one', 'two'):
            url = self.invoke('auth', 'youtube-url', 'studio')['url']
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            self.assertEqual(query['redirect_uri'], ['http://127.0.0.1:49197/'])
            self.assertEqual(query['client_id'], ['example-desktop-client'])
            self.prompt.return_value = query['redirect_uri'][0] + '?code=fake-temporary-code&state=' + query['state'][0]
            self.http.side_effect = [
                {'access_token': 'fake-private-access', 'refresh_token': 'fake-private-refresh',
                 'expires_in': 3600, 'scope': ' '.join(auth.YOUTUBE_SCOPES)},
                {'items': [{'id': channel_id, 'snippet': {'title': 'Личный канал'}}]},
            ]
            self.invoke('auth', 'youtube-code', 'studio', '--prompt', ok=channel_id == 'one')
            self.assertEqual(auth.token('youtube', 'studio')['channel_id'], 'one')
            if channel_id == 'one':
                self.assertEqual(accounts.formats(accounts.get('studio'), 'video'), [])
                self.invoke('accounts', 'link', 'studio', 'youtube')
        card = accounts.get('studio')
        self.assertEqual(card['platforms']['youtube']['channel_id'], 'one')
        self.assertEqual(accounts.formats(card, 'video'), [('youtube', 'shorts')])
        self.assertNotIn('private', common.ACCOUNTS_FILE.read_text())

    def test_instagram_and_dry_run(self):
        self.invoke('accounts', 'upsert', 'studio', '--nick', 'example')
        url = self.invoke('auth', 'instagram-url', 'studio', '--api', 'instagram')['url']
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertEqual(query['client_id'], ['example-meta-client'])
        self.prompt.return_value = query['redirect_uri'][0] + '?code=fake-temporary-code&state=' + query['state'][0]
        with patch.dict(os.environ, NET_DRY_RUN='1'):
            self.invoke('auth', 'instagram-code', 'studio', '--prompt', ok=False)
        self.prompt.assert_not_called()
        self.http.assert_not_called()
        self.http.side_effect = [
            {'access_token': 'fake-short', 'permissions': list(auth.INSTAGRAM_SCOPES)},
            {'access_token': 'fake-private-access', 'expires_in': 6000},
            {'user_id': 'example-user', 'username': 'example'},
        ]
        self.invoke('auth', 'instagram-code', 'studio', '--prompt')
        self.invoke('accounts', 'link', 'studio', 'instagram')
        self.assertEqual(accounts.get('studio')['platforms']['instagram']['user_id'], 'example-user')
        self.assertNotIn('private', common.ACCOUNTS_FILE.read_text())

    def test_file_takes_precedence_and_placeholder_is_rejected(self):
        with patch.dict(os.environ, YOUTUBE_CLIENT_SECRET='your_google_oauth_client_secret'):
            self.invoke('auth', 'youtube-url', 'studio', ok=False)
        common.write_json(common.SECRETS / 'google-client.json', {'installed': {'client_id': 'file-id'}})
        self.assertEqual(auth._google_client()['client_id'], 'file-id')
        common.write_json(common.SECRETS / 'instagram-app.json', {})
        with self.assertRaises(auth.AuthError):
            auth._instagram_app()

    def test_telegram_stays_local_until_enabled(self):
        value = '123456789:' + 'example-secret-telegram-' + '0' * 10
        self.prompt.return_value = value
        self.invoke('auth', 'telegram-token', '--prompt')
        self.assertEqual(stat.S_IMODE(common.TELEGRAM_TOKEN.stat().st_mode), 0o600)
        self.invoke('auth', 'telegram-token', '--prompt', ok=False)
        self.prompt.assert_called_once()
        with patch.object(tg_channel, '_api', side_effect=AssertionError('unexpected HTTP')):
            self.assertEqual(tg_channel.settings()['chat_id'], -1001234567890)
            self.assertEqual(tg_channel.channel_token(), value)
            with patch.dict(os.environ, NET_DRY_RUN='1'):
                self.assertEqual(tg_channel.channel_token(), 'dry')
            with patch.dict(os.environ, NET_TG_CHANNEL_ID=''):
                with self.assertRaises(RuntimeError):
                    tg_channel.channel_token()
            common.write_json(common.CONFIG_FILE, {'channel': {'chat_id': -1002345678901}})
            self.assertEqual(tg_channel.settings()['chat_id'], -1002345678901)
