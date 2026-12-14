"""Exercise net against the installed modules and temporary mode executables.

Owner 2026-10-12, second pass: every operational command returns JSON; retain
worker exit codes, use fake Codex and platforms, never contact live services.
After the shared merge: Facebook Login is the default; also check explicit Instagram Login.
"""
import contextlib
import datetime as dt
import io
import json
import os
import shutil
import socket
import subprocess
import urllib.parse
import urllib.request
from unittest.mock import patch

from network import (
    accounts, auth, autoreply, cli, common, donor_collect, donor_screen,
    monitors, notify, producer, provider_credits, registry, stats,
)
from network.tests import util


DAY = '2026-10-13'


class IntegrationCLI(util.NetTest):
    def setUp(self):
        self.addCleanup(common.reload)
        self.enterContext(patch.dict(os.environ))
        super().setUp()
        self.attempts = []
        self.ai_calls = []
        os.environ.update(NET_DRY_RUN='1', NET_FAKE_PLATFORMS='1',
                          PYTHONPATH=str(common.CODE), NET_NOW=common.iso())
        binaries = common.DATA / 'fake-bins'
        shutil.copytree(common.CODE / 'network/tests/fixtures/producer', binaries)
        for name in ('carousel.py', 'own_broll.py'):
            (binaries / name).chmod(0o755)
        os.environ['NET_CAROUSEL_BIN'] = str(binaries / 'carousel.py')
        os.environ['NET_OBR_BIN'] = str(binaries / 'own_broll.py')
        common.reload()
        common.write_json(common.STATE / 'producer-fixture.json', {
            'carousel': {'state': 'producing'}, 'video': {'state': 'producing'},
        })
        common.write_json(common.CONFIG_FILE, {
            'donor_channels': [
                {'url': 'https://www.youtube.com/@CLICarousel', 'lang': 'ru', 'kind': 'carousel'},
                {'url': 'https://www.youtube.com/@CLIVideo', 'lang': 'en', 'kind': 'video'},
            ],
            'daily': {'carousel': 1, 'video': 1, 'reserve': 0},
        })
        common.write_json(common.SECRETS / 'telegram.json', {'chat_id': 123456})
        self.real_run = subprocess.run
        self.enterContext(patch.object(subprocess, 'run', side_effect=self.command))
        self.enterContext(patch.object(urllib.request, 'urlopen', side_effect=self.blocked))
        self.enterContext(patch.object(urllib.request.OpenerDirector, 'open', side_effect=self.blocked))
        self.enterContext(patch.object(socket, 'create_connection', side_effect=self.blocked))
        self.enterContext(patch.object(socket.socket, 'connect', side_effect=self.blocked))
        self.channel = self.enterContext(patch.object(
            donor_collect, '_fetch_channel', side_effect=self.fetch_channel))
        self.speech = self.enterContext(patch.object(
            donor_screen, '_fetch_captions', side_effect=self.fetch_speech))
        self.enterContext(patch.object(donor_screen, '_fetch_whisper', side_effect=self.blocked))
        self.enterContext(patch.object(producer, '_unit_active', return_value=False))
        self.enterContext(patch.object(monitors, 'systemctl', return_value=''))
        self.enterContext(patch.object(monitors, 'df', return_value=(
            f'1B-blocks Avail Use%\n{200 * 1024 ** 3} {99 * 1024 ** 3} 48%\n')))
        self.enterContext(patch.object(monitors, 'rate_limits', return_value=[{
            'limit_id': 'codex', 'window': 'secondary', 'used_percent': 86,
            'window_minutes': 10080, 'resets_at': '2026-10-20T00:00:00+00:00',
        }]))
        self.heygen = self.enterContext(patch.object(
            provider_credits, 'heygen_whoami', return_value={'remaining_credits': 100}))
        # owner 2026-11-11 «Подписки»: provider_credits._gpt reads the live codex-*/auth.json — none here
        self.enterContext(patch.object(provider_credits, 'CODEX_ROOT', self.tmp / 'codex'))
        self.telegram = self.enterContext(patch.object(notify, '_request', side_effect=self.blocked))
        self.auth_http = self.enterContext(patch.object(auth, '_request', side_effect=self.blocked))
        self.stats_http = self.enterContext(patch.object(stats, '_request', side_effect=self.blocked))
        self.comments_http = self.enterContext(patch.object(autoreply, '_request', side_effect=self.blocked))

    def tearDown(self):
        try:
            self.assertEqual(self.attempts, [], 'Unexpected external calls')
        finally:
            super().tearDown()

    def blocked(self, *args, **kwargs):
        self.attempts.append('unexpected external call')
        raise AssertionError('Unexpected external call')

    def command(self, args, **kwargs):
        if isinstance(args, (str, bytes)) or kwargs.get('shell') or str(args[0]) not in (
                str(common.CAROUSEL_BIN), str(common.OBR_BIN)):
            return self.blocked()
        return self.real_run(args, **kwargs)

    def clock(self, time):
        common.set_now(common.at_msk(DAY, time))
        os.environ['NET_NOW'] = common.iso()

    def fetch_channel(self, handle, channel_id=None):
        carousel = handle == '@CLICarousel'
        video_id = 'clic0000001' if carousel else 'cliv0000001'
        return {'channel_id': 'UC' + ('c' if carousel else 'v') * 22, 'entries': [{
            'id': video_id, 'title': 'PDF: NotebookLM' if carousel else 'Монтаж: Runway',
            'duration': 60, 'view_count': 1000, 'like_count': 100,
            'comment_count': 5, 'upload_date': '20261012',
        }]}

    def fetch_speech(self, donor, work):
        tool = 'NotebookLM' if donor['kind'] == 'carousel' else 'Runway'
        return {'lines': [[0, 'Практический разбор ' + tool]],
                'source': 'fake captions', 'lang': donor['lang']}

    def fake_ai(self, tag, prompt, schema):
        self.ai_calls.append(tag)
        if tag != 'donor-screen':
            raise AssertionError('Unexpected Codex call: ' + tag)
        carousel = 'yt:clic0000001' in prompt
        return {'verdict': 'take', 'score': 9, 'has_voice': True, 'is_ad': False,
                'topic': 'Сводки PDF' if carousel else 'Монтаж видео',
                'tools': ['NotebookLM' if carousel else 'Runway'], 'hook': 'Понятные шаги',
                'why': 'Практический инструмент', 'risks': 'нет'}

    def invoke(self, argv, expected=0):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = cli.main(argv)
        self.assertIs(type(code), int)
        self.assertEqual(code, expected, (argv, output.getvalue(), errors.getvalue()))
        self.assertEqual(errors.getvalue(), '', argv)
        value = json.loads(output.getvalue())
        self.assertIsInstance(value, (dict, list), argv)
        return value

    def prepare_plan(self, date_args=()):
        self.invoke(['accounts', 'init-pilot'])
        self.assertEqual(self.invoke(['donors', 'collect'])['candidates'], 2)
        self.assertEqual(self.invoke(['donors', 'screen'])['screened'], 2)
        picked = self.invoke(['donors', 'pick', *date_args])
        self.assertEqual(picked['date'], DAY)
        self.assertEqual(picked['picked'], {
            'carousel': ['yt:clic0000001'], 'video': ['yt:cliv0000001'],
        })
        planned = self.invoke(['plan', *date_args])
        self.assertEqual((planned['planned'], planned['skipped']), (2, 0))
        return planned

    def test_operational_commands_use_real_modules_and_mode_binaries(self):
        self.assertTrue(self.invoke(['accounts', 'init-pilot'])['created'])
        self.assertFalse(self.invoke(['accounts', 'init-pilot'])['created'])
        self.assertTrue(self.invoke(['accounts', 'validate'])['ok'])
        self.assertEqual(len(self.invoke(['accounts', 'list'])['accounts']), 1)
        self.assertEqual(self.invoke(['accounts', 'show', 'miss'])['id'], 'miss')
        planned = self.prepare_plan()
        self.assertEqual(self.ai_calls, ['donor-screen', 'donor-screen'])
        self.assertEqual(self.channel.call_count, 2)
        self.assertEqual(self.speech.call_count, 2)
        self.assertEqual(len(registry.donors(status='used')), 2)
        self.assertEqual(len(common.read_json(common.PLANS / (DAY + '.json'))), 2)

        self.clock('11:00')
        tick = self.invoke(['tick'])
        self.assertTrue(tick['ok'])
        self.assertEqual(tick['producer']['result']['started'], 2)
        self.assertTrue(tick['publisher']['ok'])
        for release in planned['releases']:
            fresh = registry.get_release(release['id'])
            self.assertEqual(fresh['state'], 'producing')
            self.assertEqual(fresh['order_slug'], 'net-' + release['id'])
        commands = [json.loads(line) for line in
                    (common.STATE / 'producer-commands.jsonl').read_text().splitlines()]
        by_kind = {command['kind']: command for command in commands}
        self.assertEqual(set(by_kind), {'carousel', 'video'})
        for kind, command in by_kind.items():
            release_id = f'20261013-miss-{kind}'
            slug = 'net-' + release_id
            url = registry.get_donor('yt:clic0000001' if kind == 'carousel' else 'yt:cliv0000001')['url']
            brief = common.RELEASES / release_id / 'brief.md'
            expected = (['start', url, slug, '--account', 'miss', '--brief-file', str(brief)]
                        if kind == 'carousel' else
                        ['start', '--url', url, '--slug', slug, '--account', 'miss', '--notes-stdin',
                         '--engine', 'gpt'])
            self.assertEqual(command['args'], expected)
            if kind == 'carousel':
                self.assertIn('@demo_creator', brief.read_text())
            else:   # owner 2026-11-24: a video order gets no network brief
                self.assertFalse(brief.exists())
            self.assertEqual(command['stdin'], '')
        self.assertEqual(self.invoke(['tick'])['producer']['result']['started'], 0)

        common.write_json(common.VOICE_BRIDGE / 'catalog.json', {'checked_at': common.iso()})
        common.write_json(common.VOICE_BRIDGE / 'subscription.json', {
            'status': 'ok', 'character_count': 100, 'character_limit': 10000,
            'reported_at': common.iso(),
        })
        monitor = self.invoke(['monitor'])
        self.assertTrue(monitor['monitors']['codex']['ok'])
        self.assertEqual(monitor['monitors']['codex']['used_percent'], 86)
        self.assertTrue(monitor['provider_credits']['heygen']['ok'])
        self.assertTrue(monitor['provider_credits']['voice_worker']['ok'])
        self.assertEqual(common.read_json(common.STATE / 'limits.json'), monitor['monitors'])
        self.assertEqual(common.read_json(common.STATE / 'providers.json'), monitor['provider_credits'])
        self.heygen.assert_called_once()

        self.assertEqual(self.invoke(['notify'])['notified'], 0)
        self.assertEqual(len(registry.events(kind='limit_high')), 1)
        self.assertIsNone(registry.events(kind='limit_high')[0]['notified_at'])
        self.assertTrue(self.invoke(['notify', 'summary'])['sent'])
        self.assertTrue(self.invoke(['notify', 'test'])['sent'])
        self.assertTrue((common.LOGS / 'telegram-dry.log').is_file())
        self.telegram.assert_not_called()
        self.assertEqual(self.invoke(['cleanup']), [])
        self.assertEqual(self.invoke(['cleanup', '--apply'])['freed_gb'], 0)
        self.assertEqual(self.invoke(['autoreply', '--dry-run'])['sent'], 0)
        self.assertEqual(self.invoke(['autoreply'])['sent'], 0)
        self.assertEqual(os.environ['NET_DRY_RUN'], '1')
        self.assertEqual(self.invoke(['stats'])['snapshots'], 0)
        self.assertIsInstance(self.invoke(['stats', 'report'])['report'], str)
        self.assertTrue(self.invoke(['auth', 'status'])['ok'])
        self.assertTrue(self.invoke(['auth', 'refresh'])['ok'])
        self.auth_http.assert_not_called()
        status = self.invoke(['status'])
        self.assertEqual(status['releases']['by_state'], {'producing': 2})
        self.assertEqual(status['publications']['total'], 0)
        self.assertEqual(status['limits'], monitor['monitors'])

    def test_dated_pick_plan_and_screen_limit(self):
        self.invoke(['accounts', 'init-pilot'])
        self.invoke(['donors', 'collect'])
        self.assertEqual(self.invoke(['donors', 'screen', '--limit', '1'])['processed'], 1)
        self.assertEqual(self.invoke(['donors', 'screen'])['processed'], 1)
        picked = self.invoke(['donors', 'pick', '--date', DAY])
        self.assertEqual(picked['date'], DAY)
        self.assertEqual(self.invoke(['plan', '--date', DAY])['planned'], 2)
        self.assertEqual(self.invoke(['plan', '--date', DAY])['planned'], 2)

    def test_real_worker_failures_keep_exit_codes_and_json(self):
        self.channel.side_effect = donor_collect.FetchError('Поддельный отказ YouTube')
        self.assertFalse(self.invoke(['donors', 'collect'], 1)['ok'])
        self.assertFalse(self.invoke(['donors', 'pick'], 1)['ok'])
        self.assertFalse(self.invoke(['plan', '--date', 'invalid'], 2)['ok'])
        self.assertFalse(self.invoke(['accounts', 'validate'], 1)['ok'])
        self.assertFalse(self.invoke(['accounts', 'show', 'missing'], 1)['ok'])
        self.assertEqual(self.invoke(['notify', 'other'], 2)['error'],
                         'Использование: net notify [summary|test]')
        self.assertIn('error', self.invoke(['stats', 'other'], 2))
        self.assertFalse(self.invoke(['auth', 'other'], 1)['ok'])
        with patch.object(notify, 'send', return_value=False):
            self.assertFalse(self.invoke(['notify', 'summary'], 1)['sent'])
            self.assertFalse(self.invoke(['notify', 'test'], 1)['sent'])

    def test_argparse_errors_and_help_are_json(self):
        cases = (
            ['donors', 'screen', '--limit', '-1'],
            ['donors', 'pick', '--date'],
            ['plan', '--unknown', 'fake-sensitive'],
            ['cleanup', '--unknown'],
            ['autoreply', '--unknown'],
        )
        for argv in cases:
            with self.subTest(argv=argv):
                result = self.invoke(argv, 2)
                self.assertFalse(result['ok'])
                self.assertNotIn('fake-sensitive', json.dumps(result))
        for argv in (['donors', 'screen', '--help'], ['donors', 'pick', '--help'],
                     ['plan', '--help'], ['cleanup', '--help'],
                     ['autoreply', '--help'], ['monitor', '--help']):
            with self.subTest(argv=argv):
                self.assertIn('net ', self.invoke(argv)['usage'])

    def test_monitor_rejects_arguments_before_probing(self):
        with patch.object(monitors, 'run') as run:
            self.assertFalse(self.invoke(['monitor', 'extra'], 2)['ok'])
        run.assert_not_called()
        self.heygen.assert_not_called()

    def test_collect_retains_its_subcommand_and_rejects_options(self):
        with patch.object(donor_collect, 'main', wraps=donor_collect.main) as main:
            self.invoke(['donors', 'collect'])
        main.assert_called_once_with(['collect'])
        self.assertFalse(self.invoke(['donors', 'collect', '--limit', '1'], 2)['ok'])

    def test_oauth_commands_with_fake_http_and_temporary_credentials(self):
        self.invoke(['accounts', 'init-pilot'])
        common.write_json(common.SECRETS / 'instagram-app.json', {
            'app_id': 'fake-app', 'app_secret': 'fake-secret',
            'redirect_uri': 'https://localhost/',
        })
        common.write_json(common.SECRETS / 'google-client.json', {'installed': {
            'client_id': 'fake-client', 'client_secret': 'fake-secret',
            'auth_uri': auth.GOOGLE_AUTHORIZE, 'token_uri': auth.GOOGLE_TOKEN,
            'redirect_uris': ['http://localhost'],
        }})
        facebook_user = {'data': {
            'is_valid': True, 'app_id': 'fake-app', 'type': 'USER',
            'expires_at': int((common.now() + dt.timedelta(days=60)).timestamp()),
            'data_access_expires_at': 0, 'scopes': list(auth.FACEBOOK_SCOPES),
        }}
        facebook_page = {'data': {
            **facebook_user['data'], 'type': 'PAGE', 'profile_id': '101', 'expires_at': 0,
        }}
        for api in ('facebook', 'instagram'):
            with self.subTest(api=api):
                for platform in ('instagram', 'youtube'):
                    self.auth_http.reset_mock()
                    argv = ['auth', platform + '-url', 'miss']
                    if platform == 'instagram' and api == 'instagram':
                        argv += ['--api', 'instagram']
                    authorized = self.invoke(argv)
                    self.auth_http.assert_not_called()
                    uri = urllib.parse.urlsplit(authorized['url'])
                    query = urllib.parse.parse_qs(uri.query)
                    callback = query['redirect_uri'][0] + '?' + urllib.parse.urlencode({
                        'code': 'fake-code', 'state': query['state'][0],
                    })
                    if platform == 'instagram' and api == 'facebook':
                        self.assertEqual(authorized['api'], 'facebook')
                        self.assertEqual(uri.scheme + '://' + uri.netloc + uri.path, auth.FB_AUTHORIZE)
                        self.auth_http.side_effect = [
                            {'access_token': 'fake-facebook-short', 'expires_in': 3600},
                            {'access_token': 'fake-facebook-long', 'expires_in': 60 * 86400},
                            facebook_user,
                            {'data': [{
                                'id': '101', 'name': 'Fake Page', 'access_token': 'fake-page-token',
                                'instagram_business_account': {
                                    'id': '201', 'username': 'demo_creator',
                                },
                            }]},
                        ]
                        endpoints = [('GET', auth.FB_TOKEN), ('GET', auth.FB_TOKEN),
                                     ('GET', auth.FB_DEBUG), ('GET', auth.FB_ACCOUNTS)]
                    elif platform == 'instagram':
                        self.assertEqual(authorized['api'], 'instagram')
                        self.assertEqual(uri.scheme + '://' + uri.netloc + uri.path, auth.IG_AUTHORIZE)
                        self.auth_http.side_effect = [
                            {'access_token': 'fake-short', 'permissions': list(auth.INSTAGRAM_SCOPES)},
                            {'access_token': 'fake-long-ABCD', 'expires_in': 60 * 86400},
                            {'user_id': 'fake-user', 'username': 'fake_creator'},
                        ]
                        endpoints = [('POST', auth.IG_CODE), ('GET', auth.IG_LONG), ('GET', auth.IG_ME)]
                    else:
                        self.auth_http.side_effect = [
                            {'access_token': 'fake-access-WXYZ', 'refresh_token': 'fake-refresh',
                             'expires_in': 3600, 'scope': ' '.join(auth.YOUTUBE_SCOPES)},
                            {'items': [{'id': 'fake-channel',
                                        'snippet': {'title': 'Fake', 'customUrl': '@fake'}}]},
                        ]
                        endpoints = [('POST', auth.GOOGLE_TOKEN), ('GET', auth.YOUTUBE_CHANNELS)]
                    connected = self.invoke(['auth', platform + '-code', 'miss', callback])
                    self.assertTrue(connected['ok'])
                    self.assertTrue(connected['card_update']['platforms'][platform]['enabled'])
                    self.assertEqual([call.args for call in self.auth_http.call_args_list], endpoints)
                    if platform == 'instagram':
                        self.assertEqual(connected['api'], api)
                        self.assertEqual(auth.token('instagram', 'miss')['api'], api)
                        if api == 'facebook':
                            self.assertEqual(connected['page_id'], '101')
                            self.assertEqual(connected['user_id'], '201')
                            self.assertEqual(auth.token('instagram', 'miss')['page_access_token'],
                                             'fake-page-token')
                            self.assertEqual(self.auth_http.call_args_list[1].kwargs['params']['grant_type'],
                                             'fb_exchange_token')
                            self.assertEqual(self.auth_http.call_args_list[2].kwargs['params']['input_token'],
                                             'fake-facebook-long')
                self.assertEqual(len(self.invoke(['auth', 'status'])['accounts']), 2)
                self.auth_http.reset_mock()
                if api == 'facebook':
                    responses = [facebook_user, facebook_page]
                    endpoints = [('GET', auth.FB_DEBUG), ('GET', auth.FB_DEBUG)]
                else:
                    responses = [{'user_id': 'fake-user'}]
                    endpoints = [('GET', auth.IG_ME)]
                self.auth_http.side_effect = responses + [
                    {'access_token': 'fake-refreshed', 'expires_in': 3600},
                ]
                refreshed = self.invoke(['auth', 'refresh'])
                self.assertTrue(refreshed['ok'])
                self.assertEqual([call.args for call in self.auth_http.call_args_list],
                                 endpoints + [('POST', auth.GOOGLE_TOKEN)])
                if api == 'facebook':
                    self.assertEqual([call.kwargs['params']['input_token']
                                      for call in self.auth_http.call_args_list[:-1]],
                                     ['fake-facebook-long', 'fake-page-token'])
                self.assertEqual(self.auth_http.call_args.kwargs['data']['grant_type'], 'refresh_token')
                self.assertTrue(next(row for row in refreshed['accounts']
                                     if row['platform'] == 'youtube')['refreshed'])
                self.assertFalse(next(row for row in refreshed['accounts']
                                      if row['platform'] == 'instagram')['refreshed'])
                youtube_token = auth.token('youtube', 'miss')
                self.assertEqual(youtube_token['access_token'], 'fake-refreshed')
                self.assertEqual(youtube_token['refresh_token'], 'fake-refresh')
                self.assertEqual(youtube_token['expires_at'],
                                 common.iso(common.now() + dt.timedelta(hours=1)))

    def test_stats_failure_is_json_with_nonzero_code(self):
        self.invoke(['accounts', 'init-pilot'])
        auth.save_token('instagram', 'miss', {'access_token': 'fake-access', 'api': 'instagram'})
        pid = registry.add_publication('fake-release', 'miss', 'instagram', 'carousel',
                                       state='published', remote_id='fake-media',
                                       published_at=common.iso(common.now() - dt.timedelta(hours=1)))
        self.stats_http.side_effect = ValueError('Поддельный отказ API')
        with patch.dict(os.environ, {'NET_DRY_RUN': '0'}):
            result = self.invoke(['stats'], 1)
        self.assertTrue(result['errors'])
        self.assertEqual(registry.stats(pid), [])
