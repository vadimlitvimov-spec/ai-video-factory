"""Offline OAuth tests: fake HTTP, fixed clock, private storage and safe output."""
import base64
import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import stat
import urllib.error
import urllib.parse
from unittest.mock import patch

from network import accounts, auth, common, registry
from network.tests import util


class Auth(util.NetTest):
    def setUp(self):
        super().setUp()
        self.account()
        common.write_json(common.SECRETS / 'instagram-app.json', {
            'app_id': 'fake-ig-id', 'app_secret': 'fake-ig-secret', 'redirect_uri': 'https://localhost/',
        })
        common.write_json(common.SECRETS / 'google-client.json', {'installed': {
            'client_id': 'fake-google-id', 'client_secret': 'fake-google-secret',
            'auth_uri': auth.GOOGLE_AUTHORIZE, 'token_uri': auth.GOOGLE_TOKEN,
            'redirect_uris': ['http://localhost'],
        }})
        self.http = patch.object(auth, '_request', side_effect=AssertionError('Unexpected HTTP'))
        self.request = self.http.start()
        self.addCleanup(self.http.stop)

    def cli(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = auth.main(args)
        return code, json.loads(stream.getvalue()), stream.getvalue()

    def url(self, platform='instagram', account='miss', api='instagram'):
        args = (platform + '-url', account)
        if platform == 'instagram':
            args += ('--api', api)
        code, result, _ = self.cli(*args)
        self.assertEqual(code, 0, result)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(result['url']).query)
        return query

    def callback(self, query, code='fake-code'):
        return query['redirect_uri'][0] + '?' + urllib.parse.urlencode({
            'code': code, 'state': query['state'][0],
        }) + '#_'

    def ig(self, *, days=10, age=40):
        data = {'access_token': 'fake-instagram-access-ABCD', 'user_id': 'fake-user-id',
                'username': 'fake_name', 'scopes': list(auth.INSTAGRAM_SCOPES),
                'issued_at': common.iso(common.now() - dt.timedelta(days=age)),
                'expires_at': common.iso(common.now() + dt.timedelta(days=days))}
        auth.save_token('instagram', 'miss', data)
        return data

    def yt(self, *, seconds=60, refresh_seconds=None, account='miss'):
        data = {'access_token': 'fake-youtube-access-WXYZ', 'refresh_token': 'fake-refresh-secret-QRST',
                'channel_id': 'fake-channel', 'client_id': 'fake-google-id',
                'scopes': list(auth.YOUTUBE_SCOPES),
                'expires_at': common.iso(common.now() + dt.timedelta(seconds=seconds))}
        if refresh_seconds is not None:
            data['refresh_expires_at'] = common.iso(common.now() + dt.timedelta(seconds=refresh_seconds))
        auth.save_token('youtube', account, data)
        return data

    def youtube_response(self, **changes):
        return {'access_token': 'fake-new-access-EFGH', 'expires_in': 3600,
                'refresh_token': 'fake-new-refresh-IJKL', 'token_type': 'Bearer',
                'scope': ' '.join(auth.YOUTUBE_SCOPES), **changes}

    def test_instagram_url_scopes_state_and_config_permissions(self):
        query = self.url()
        self.assertEqual(set(query['scope'][0].split(',')), set(auth.INSTAGRAM_SCOPES))
        self.assertEqual(query['client_id'], ['fake-ig-id'])
        self.assertEqual(query['redirect_uri'], ['https://localhost/'])
        self.assertGreaterEqual(len(query['state'][0]), 40)
        pending = registry.kv_get('auth:state:instagram:miss')
        self.assertEqual(pending['expires_at'], common.iso(common.now() + dt.timedelta(minutes=30)))
        self.assertEqual(pending['state_sha256'], hashlib.sha256(query['state'][0].encode()).hexdigest())
        self.assertEqual(stat.S_IMODE((common.SECRETS / 'instagram-app.json').stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(common.SECRETS.stat().st_mode), 0o700)
        self.request.assert_not_called()

    def test_instagram_exchange_wrapped_response_and_profile_id(self):
        query = self.url()
        self.request.side_effect = [
            {'data': [{'access_token': 'fake-short-token', 'user_id': 'fake-app-scoped-id',
                       'permissions': ','.join(auth.INSTAGRAM_SCOPES)}]},
            {'access_token': 'fake-long-access-MNOP', 'expires_in': 60 * 86400, 'token_type': 'bearer'},
            {'data': [{'user_id': 'fake-professional-id', 'username': 'creator_fake'}]},
        ]
        code, output, raw = self.cli('instagram-code', 'miss', self.callback(query, 'fake-code+with/slash'))
        self.assertEqual(code, 0, output)
        saved = auth.token('instagram', 'miss')
        self.assertEqual(saved['api'], 'instagram')
        self.assertEqual(saved['user_id'], 'fake-professional-id')
        self.assertEqual(saved['username'], 'creator_fake')
        self.assertEqual(saved['expires_at'], common.iso(common.now() + dt.timedelta(days=60)))
        self.assertEqual(output['user_id'], saved['user_id'])
        self.assertTrue(output['card_update']['platforms']['instagram']['enabled'])
        self.assertEqual(self.request.call_args_list[0].kwargs['data']['code'], 'fake-code+with/slash')
        self.assertEqual(self.request.call_args_list[0].args, ('POST', auth.IG_CODE))
        self.assertEqual(self.request.call_args_list[1].kwargs['params']['grant_type'], 'ig_exchange_token')
        self.assertEqual(self.request.call_args_list[2].kwargs['params']['fields'], 'user_id,username')
        self.assertNotIn(saved['access_token'], raw)
        self.assertNotIn('fake-short-token', raw)
        self.assertIsNone(registry.kv_get('auth:state:instagram:miss'))
        self.assertFalse(accounts.get('miss')['platforms']['instagram']['enabled'])

    def test_bare_code_requires_returned_state_and_strips_meta_suffix(self):
        query = self.url()
        code, result, _ = self.cli('instagram-code', 'miss', 'fake-code#_')
        self.assertEqual(code, 1)
        self.assertIn('state', result['error'])
        self.request.assert_not_called()
        self.request.side_effect = [
            {'access_token': 'fake-short', 'permissions': list(auth.INSTAGRAM_SCOPES)},
            {'access_token': 'fake-long', 'expires_in': 5184000},
            {'user_id': 'fake-ig-user', 'username': 'fake_creator'},
        ]
        code, result, _ = self.cli('instagram-code', 'miss', 'fake-code#_', '--state', query['state'][0])
        self.assertEqual(code, 0, result)
        self.assertEqual(self.request.call_args_list[0].kwargs['data']['code'], 'fake-code')

    def test_state_mismatch_expiry_replay_and_wrong_redirect_block_http(self):
        query = self.url()
        bad = self.callback(query).replace(query['state'][0], 'forged-state')
        self.assertEqual(self.cli('instagram-code', 'miss', bad)[0], 1)
        self.assertEqual(self.cli('instagram-code', 'other', self.callback(query))[0], 1)
        self.assertEqual(self.cli('instagram-code', 'miss',
                                  self.callback(query).replace('localhost', 'evil.example'))[0], 1)
        repeated = self.callback(query).replace('#_', '&code=duplicate#_')
        self.assertEqual(self.cli('instagram-code', 'miss', repeated)[0], 1)
        common.set_now(common.now() + dt.timedelta(minutes=30))
        self.assertEqual(self.cli('instagram-code', 'miss', self.callback(query))[0], 1)
        self.request.assert_not_called()
        common.set_now(self.now)
        query = self.url()
        self.request.side_effect = auth.AuthError('API недоступен.')
        self.assertEqual(self.cli('instagram-code', 'miss', self.callback(query))[0], 1)
        self.assertEqual(self.cli('instagram-code', 'miss', self.callback(query))[0], 1)
        self.assertEqual(self.request.call_count, 1)

    def test_new_url_replaces_previous_state_and_changed_config_is_rejected(self):
        old = self.url()
        new = self.url()
        self.assertNotEqual(old['state'], new['state'])
        self.assertEqual(self.cli('instagram-code', 'miss', self.callback(old))[0], 1)
        common.write_json(common.SECRETS / 'instagram-app.json', {
            'app_id': 'another-app', 'app_secret': 'fake-secret', 'redirect_uri': 'https://localhost/',
        })
        self.assertEqual(self.cli('instagram-code', 'miss', self.callback(new))[0], 1)
        self.request.assert_not_called()

    def test_youtube_exchange_pkce_offline_and_refresh_expiry(self):
        query = self.url('youtube')
        self.assertEqual(set(query['scope'][0].split()), set(auth.YOUTUBE_SCOPES))
        self.assertEqual(query['access_type'], ['offline'])
        self.assertEqual(query['prompt'], ['consent'])
        pending = registry.kv_get('auth:state:youtube:miss')
        self.assertNotIn('code_verifier', pending)
        private = common.read_json(auth._pkce_path('miss'))
        verifier = private['code_verifier']
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        self.assertEqual(query['code_challenge'], [expected])
        self.assertEqual(query['code_challenge_method'], ['S256'])
        self.assertEqual(stat.S_IMODE(auth._pkce_path('miss').stat().st_mode), 0o600)
        self.request.side_effect = [
            self.youtube_response(refresh_token_expires_in=7 * 86400),
            {'items': [{'id': 'fake-channel-id', 'snippet': {'title': 'Тестовый канал', 'customUrl': '@fake'}}]},
        ]
        code, output, raw = self.cli('youtube-code', 'miss', self.callback(query, '4/fake+code'))
        self.assertEqual(code, 0, output)
        saved = auth.token('youtube', 'miss')
        self.assertEqual(saved['refresh_expires_at'], common.iso(common.now() + dt.timedelta(days=7)))
        self.assertEqual(saved['channel_id'], 'fake-channel-id')
        form = self.request.call_args_list[0].kwargs['data']
        self.assertEqual(form['code_verifier'], verifier)
        self.assertEqual(form['redirect_uri'], query['redirect_uri'][0])
        self.assertEqual(form['grant_type'], 'authorization_code')
        self.assertNotIn(saved['refresh_token'], raw)
        self.assertNotIn(saved['access_token'], raw)
        self.assertNotIn(verifier, raw)
        self.assertFalse(auth._pkce_path('miss').exists())
        self.assertIn('Testing', output['google_note'])
        self.assertFalse(accounts.get('miss')['platforms']['youtube']['enabled'])

    def test_missing_scopes_or_refresh_token_never_overwrite_saved_access(self):
        self.ig()
        old = auth.token('instagram', 'miss')
        query = self.url()
        self.request.side_effect = [{'access_token': 'fake-short', 'permissions': 'instagram_business_basic'}]
        self.assertEqual(self.cli('instagram-code', 'miss', self.callback(query))[0], 1)
        self.assertEqual(auth.token('instagram', 'miss'), old)
        query = self.url('youtube')
        self.request.side_effect = [self.youtube_response(refresh_token=None)]
        self.assertEqual(self.cli('youtube-code', 'miss', self.callback(query))[0], 1)
        self.assertIsNone(auth.token('youtube', 'miss'))

    def test_private_atomic_storage_under_permissive_umask(self):
        original_write = common.write_json
        observed = []

        def check_temp(path, data):
            temp = path.with_name(f'.{path.name}.{os.getpid()}.partial')
            observed.append(stat.S_IMODE(temp.stat().st_mode))
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            return original_write(path, data)

        previous = os.umask(0)
        try:
            with patch.object(common, 'write_json', side_effect=check_temp):
                self.ig()
                self.yt()
        finally:
            os.umask(previous)
        self.assertEqual(observed, [0o600, 0o600])
        for platform in auth.PLATFORMS:
            path = common.SECRETS / platform / 'miss.json'
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertEqual(list(path.parent.glob('*.partial')), [])
        original = auth.token('instagram', 'miss')
        with patch.object(common, 'write_json', side_effect=OSError('fake-storage-error')):
            with self.assertRaises(OSError):
                auth.save_token('instagram', 'miss', {'access_token': 'fake-replacement'})
        self.assertEqual(auth.token('instagram', 'miss'), original)

    def test_account_paths_and_symlinks_are_rejected(self):
        for platform, account in [('other', 'miss'), ('instagram', '../miss'), ('youtube', 'x'),
                                  ('youtube', '/tmp/file'), ('youtube', 'Miss')]:
            with self.assertRaises(auth.AuthError):
                auth.save_token(platform, account, {})
        (common.SECRETS / 'instagram').mkdir()
        destination = common.SECRETS / 'fake-destination.json'
        common.write_json(destination, {'access_token': 'fake-original'})
        (common.SECRETS / 'instagram' / 'miss.json').symlink_to(destination)
        with self.assertRaises(auth.AuthError):
            auth.save_token('instagram', 'miss', {'access_token': 'fake-clobber'})
        self.assertEqual(common.read_json(destination)['access_token'], 'fake-original')

    def test_access_token_refreshes_at_less_than_five_minutes_and_keeps_refresh(self):
        self.yt(seconds=300)
        self.assertEqual(auth.access_token('miss'), 'fake-youtube-access-WXYZ')
        self.request.assert_not_called()
        common.set_now(common.now() + dt.timedelta(seconds=1))
        self.request.side_effect = None
        self.request.return_value = {'access_token': 'fake-refreshed-access', 'expires_in': 3600}
        self.assertEqual(auth.access_token('miss'), 'fake-refreshed-access')
        saved = auth.token('youtube', 'miss')
        self.assertEqual(saved['refresh_token'], 'fake-refresh-secret-QRST')
        self.assertEqual(self.request.call_args.kwargs['data']['grant_type'], 'refresh_token')
        self.assertEqual(auth.access_token('miss'), 'fake-refreshed-access')
        self.assertEqual(self.request.call_count, 1)

    def test_youtube_rotates_refresh_without_losing_channel_and_checks_daily(self):
        self.yt(seconds=99999)
        self.request.side_effect = None
        self.request.return_value = self.youtube_response()
        rows = auth.refresh_all()
        saved = auth.token('youtube', 'miss')
        self.assertEqual(saved['refresh_token'], 'fake-new-refresh-IJKL')
        self.assertEqual(saved['channel_id'], 'fake-channel')
        self.assertTrue(next(r for r in rows if r['platform'] == 'youtube')['refreshed'])
        self.assertEqual(self.request.call_count, 1)

    def test_instagram_refresh_threshold_age_and_supplied_now(self):
        self.ig(days=20, age=40)
        self.request.side_effect = None
        self.request.return_value = {'user_id': 'fake-user-id'}
        auth.refresh_all()
        self.assertEqual(self.request.call_args.args, ('GET', auth.IG_ME))
        self.request.reset_mock()
        later = common.now() + dt.timedelta(seconds=1)
        self.request.return_value = {'access_token': 'fake-extended-instagram', 'expires_in': 60 * 86400}
        auth.refresh_all(later)
        self.assertEqual(auth.token('instagram', 'miss')['expires_at'], common.iso(later + dt.timedelta(days=60)))
        self.assertEqual(self.request.call_args.args, ('GET', auth.IG_REFRESH))
        self.assertEqual(common.iso(), self.now)
        self.request.reset_mock()
        self.ig(days=10, age=1)
        auth.refresh_all()
        self.assertEqual(self.request.call_args.args, ('GET', auth.IG_ME))
        self.request.reset_mock()
        common.set_now(common.now() + dt.timedelta(seconds=1))
        auth.refresh_all()
        self.assertEqual(self.request.call_args.args, ('GET', auth.IG_REFRESH))
        self.assertEqual(self.request.call_count, 1)

    def test_expiring_and_invalid_events_and_safe_cli_refresh(self):
        self.ig(days=6)
        self.yt()
        self.request.side_effect = [auth.AuthError('API недоступен.'),
                                    auth.AuthError('Доступ отозван.', invalid=True)]
        code, output, raw = self.cli('refresh')
        self.assertEqual(code, 1)
        events = registry.events()
        self.assertEqual([(e['kind'], e['level']) for e in events],
                         [('token_expiring', 'warn'), ('token_invalid', 'error')])
        self.assertEqual(events[0]['dedup'], 'token_expiring:instagram:miss')
        self.assertEqual(events[1]['dedup'], 'token_invalid:youtube:miss')
        self.assertIn('net auth youtube-url miss', events[1]['message'])
        combined = raw + json.dumps(events)
        self.assertNotIn('fake-instagram-access-ABCD', combined)
        self.assertNotIn('fake-refresh-secret-QRST', combined)
        self.assertFalse(output['ok'])

    def test_expired_meta_skips_http_and_malformed_dates_do_not_stop_other_accounts(self):
        self.ig(days=-1)
        rows = auth.refresh_all()
        self.assertFalse(rows[0]['ok'])
        self.assertEqual(registry.events()[0]['kind'], 'token_invalid')
        self.request.assert_not_called()
        auth.save_token('instagram', 'miss', {'access_token': 'fake-token', 'expires_at': 'not-a-date'})
        self.yt()
        self.request.side_effect = None
        self.request.return_value = self.youtube_response()
        rows = auth.refresh_all()
        self.assertFalse(rows[0]['ok'])
        self.assertTrue(rows[1]['ok'])

    def test_failed_refresh_write_preserves_old_tokens_and_emits_warning(self):
        old_ig = self.ig(days=6)
        self.yt()
        old_yt = auth.token('youtube', 'miss')
        self.request.side_effect = None
        self.request.return_value = {'access_token': 'fake-new-token', 'expires_in': 60 * 86400}
        with patch.object(common, 'write_json', side_effect=OSError('fake-write-failed')):
            rows = auth.refresh_all()
        self.assertEqual([r['ok'] for r in rows], [False, False])
        self.assertEqual(auth.token('instagram', 'miss'), old_ig)
        self.assertEqual(auth.token('youtube', 'miss'), old_yt)
        # YouTube was refreshed moments ago: its failure is reported only after YOUTUBE_STALE (owner 2026-11-06)
        self.assertEqual([e['kind'] for e in registry.events()], ['token_expiring'])

    def test_known_google_refresh_expiry_warns_and_then_blocks_http(self):
        self.yt(refresh_seconds=2 * 86400)
        self.request.side_effect = None
        self.request.return_value = {'access_token': 'fake-fresh', 'expires_in': 3600}
        auth.refresh_all()
        self.assertEqual(registry.events()[0]['kind'], 'token_expiring')
        self.assertEqual(auth.token('youtube', 'miss')['refresh_expires_at'],
                         common.iso(common.now() + dt.timedelta(days=2)))
        common.set_now(common.now() + dt.timedelta(days=2))
        self.request.reset_mock()
        with self.assertRaises(auth.AuthError):
            auth.access_token('miss')
        self.request.assert_not_called()
        self.assertEqual(registry.events()[-1]['kind'], 'token_invalid')

    def test_status_includes_unconnected_paused_and_orphan_accounts_without_secrets(self):
        ig = self.ig()
        yt = self.yt(account='orphan')
        self.account(id='paused', status='paused')
        code, result, raw = self.cli('status')
        self.assertEqual(code, 0)
        self.assertEqual(len(result['accounts']), 5)
        self.assertNotIn(ig['access_token'], raw)
        self.assertNotIn(yt['refresh_token'], raw)
        self.assertNotIn('fake-ig-secret', raw)
        connected = next(r for r in result['accounts'] if r['platform'] == 'instagram' and r['account'] == 'miss')
        self.assertEqual(connected['last4'], '…ABCD')
        self.assertEqual(connected['expires_msk'], common.msk(ig['expires_at']))
        self.assertIn({'platform': 'youtube', 'account': 'paused', 'exists': False, 'ok': True}, result['accounts'])
        self.request.assert_not_called()

    def test_revoked_fresh_instagram_is_detected_without_early_refresh(self):
        self.ig(days=50, age=10)
        self.request.side_effect = auth.AuthError('Доступ отозван.', invalid=True)
        rows = auth.refresh_all()
        self.assertFalse(rows[0]['ok'])
        self.assertEqual(self.request.call_args.args, ('GET', auth.IG_ME))
        self.assertEqual(registry.events()[0]['kind'], 'token_invalid')

    def test_corrupt_account_does_not_hide_other_status_or_block_access_event(self):
        self.ig()
        path = common.SECRETS / 'instagram' / 'miss.json'
        common.write_text(path, '{bad-json')
        code, result, _ = self.cli('status')
        self.assertEqual(code, 1)
        self.assertEqual(len(result['accounts']), 2)
        self.assertTrue(next(r for r in result['accounts'] if r['platform'] == 'youtube')['ok'])
        self.yt()
        common.write_text(common.SECRETS / 'youtube' / 'miss.json', '{bad-json')
        with self.assertRaises(auth.AuthError):
            auth.access_token('miss')
        self.assertEqual(registry.events()[-1]['kind'], 'token_invalid')
        self.request.assert_not_called()

    def test_config_rejects_web_client_oob_and_untrusted_redirect(self):
        for data in ({'web': {'client_id': 'fake-web-id'}},
                     {'installed': {'client_id': 'fake-id', 'redirect_uris': ['urn:ietf:wg:oauth:2.0:oob']}},
                     {'installed': {'client_id': 'fake-id', 'redirect_uris': ['https://evil.example/']}}):
            common.write_json(common.SECRETS / 'google-client.json', data)
            self.assertEqual(self.cli('youtube-url', 'miss')[0], 1)
        self.request.assert_not_called()

    def facebook_page(self, page_id='101', user_id='201', username='creator_fake'):
        return {'id': page_id, 'name': 'Тестовая страница ' + page_id,
                'access_token': 'fake-page-token-' + page_id,
                'instagram_business_account': {'id': user_id, 'username': username}}

    def facebook_info(self, *, days=60, kind='USER', **changes):
        expiry = int((common.now() + dt.timedelta(days=days)).timestamp()) if days is not None else 0
        return {'data': {'is_valid': True, 'app_id': 'fake-ig-id', 'type': kind,
                         'expires_at': expiry, 'data_access_expires_at': 0,
                         'scopes': list(auth.FACEBOOK_SCOPES), **changes}}

    def facebook_responses(self, pages=None):
        return [
            {'access_token': 'fake-facebook-short', 'expires_in': 3600},
            {'access_token': 'fake-facebook-long', 'expires_in': 60 * 86400},
            self.facebook_info(),
            {'data': [self.facebook_page()] if pages is None else pages},
        ]

    def fb(self, *, days=60, page_days=None, data_days=None):
        data = {'api': 'facebook', 'api_version': 'v25.0', 'access_token': 'fake-facebook-long',
                'page_id': '101', 'page_access_token': 'fake-page-token-101',
                'page_expires_at': common.iso(common.now() + dt.timedelta(days=page_days))
                                   if page_days is not None else None,
                'client_id': 'fake-ig-id', 'user_id': '201', 'username': 'creator_fake',
                'scopes': list(auth.FACEBOOK_SCOPES),
                'expires_at': common.iso(common.now() + dt.timedelta(days=days)) if days is not None else None,
                'data_access_expires_at': common.iso(common.now() + dt.timedelta(days=data_days))
                                          if data_days is not None else None}
        auth.save_token('instagram', 'miss', data)
        return auth.token('instagram', 'miss')

    def test_facebook_default_url_permissions_and_optional_configuration(self):
        code, result, raw = self.cli('instagram-url', 'miss')
        self.assertEqual(code, 0, result)
        self.assertEqual(result['api'], 'facebook')
        uri = urllib.parse.urlsplit(result['url'])
        self.assertEqual(uri.scheme + '://' + uri.netloc + uri.path, auth.FB_AUTHORIZE)
        query = urllib.parse.parse_qs(uri.query)
        expected = {'instagram_basic', 'instagram_content_publish', 'instagram_manage_comments',
                    'instagram_manage_messages', 'instagram_manage_insights', 'pages_show_list',
                    'pages_read_engagement', 'pages_manage_metadata'}
        self.assertEqual(set(query['scope'][0].split(',')), expected)
        self.assertNotIn('business_management', query['scope'][0])
        self.assertEqual(query['response_type'], ['code'])
        self.assertEqual(query['redirect_uri'], [auth.FACEBOOK_REDIRECT])
        self.assertEqual(query['auth_type'], ['rerequest'])
        pending = registry.kv_get('auth:state:instagram:miss')
        self.assertEqual(pending['api'], 'facebook')
        self.assertNotIn(query['state'][0], json.dumps(pending))
        self.assertNotIn('fake-ig-secret', raw)
        common.write_json(common.SECRETS / 'instagram-app.json', {
            'facebook': {'app_id': 'fake-facebook-app', 'app_secret': 'fake-fb-secret', 'config_id': '301'},
            'instagram': {'app_id': 'fake-instagram-app', 'app_secret': 'fake-ig-secret',
                          'redirect_uri': 'https://localhost/'},
        })
        code, result, _ = self.cli('instagram-url', 'miss')
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(result['url']).query)
        self.assertEqual(code, 0, result)
        self.assertEqual(query['client_id'], ['fake-facebook-app'])
        self.assertEqual(query['config_id'], ['301'])
        self.assertEqual(query['override_default_response_type'], ['true'])
        self.assertEqual(query['redirect_uri'], [auth.FACEBOOK_REDIRECT])
        query = self.url()
        self.assertEqual(query['client_id'], ['fake-instagram-app'])
        self.request.assert_not_called()

    def test_facebook_full_exchange_stores_user_and_page_tokens_safely(self):
        query = self.url(api='facebook')
        self.request.side_effect = self.facebook_responses()
        code, result, raw = self.cli('instagram-code', 'miss', self.callback(query, 'fake-fb+code/slash'))
        self.assertEqual(code, 0, result)
        data = auth.token('instagram', 'miss')
        for key, expected in {'api': 'facebook', 'api_version': 'v25.0', 'user_id': '201',
                              'page_id': '101', 'username': 'creator_fake',
                              'page_access_token': 'fake-page-token-101',
                              'access_token': 'fake-facebook-long'}.items():
            self.assertEqual(data[key], expected)
        self.assertEqual(data['expires_at'], common.iso(common.now() + dt.timedelta(days=60)))
        self.assertIsNone(data['page_expires_at'])
        self.assertEqual(set(data['scopes']), set(auth.FACEBOOK_SCOPES))
        self.assertEqual(result['card_update']['platforms']['instagram']['user_id'], '201')
        calls = self.request.call_args_list
        self.assertEqual([c.args for c in calls], [('GET', auth.FB_TOKEN), ('GET', auth.FB_TOKEN),
                                                  ('GET', auth.FB_DEBUG), ('GET', auth.FB_ACCOUNTS)])
        self.assertEqual(calls[0].kwargs['params']['code'], 'fake-fb+code/slash')
        self.assertEqual(calls[0].kwargs['params']['redirect_uri'], query['redirect_uri'][0])
        self.assertEqual(calls[1].kwargs['params']['grant_type'], 'fb_exchange_token')
        self.assertEqual(calls[1].kwargs['params']['fb_exchange_token'], 'fake-facebook-short')
        self.assertEqual(calls[3].kwargs['headers']['Authorization'], 'Bearer fake-facebook-long')
        for secret in ('fake-facebook-long', 'fake-facebook-short', 'fake-page-token-101', 'fake-ig-secret'):
            self.assertNotIn(secret, raw)
        self.assertEqual(stat.S_IMODE((common.SECRETS / 'instagram' / 'miss.json').stat().st_mode), 0o600)
        self.assertIsNone(registry.kv_get('auth:state:instagram:miss'))
        self.assertFalse(auth._selection_path('miss').exists())
        self.assertFalse(accounts.get('miss')['platforms']['instagram']['enabled'])

    def test_facebook_selects_by_username_id_and_explicit_page(self):
        pages = [self.facebook_page(), self.facebook_page('102', '202', 'second_creator')]
        for selector in ('username', 'user_id', 'page'):
            with self.subTest(selector=selector):
                card = self.account()
                card['platforms']['instagram'].update(
                    username='@SECOND_creator' if selector == 'username' else None,
                    user_id='202' if selector == 'user_id' else None)
                accounts.save([card])
                query = self.url(api='facebook')
                self.request.side_effect = self.facebook_responses(pages)
                extra = ('--page', '102') if selector == 'page' else ()
                code, result, _ = self.cli('instagram-code', 'miss', self.callback(query), *extra)
                self.assertEqual(code, 0, result)
                self.assertEqual(auth.token('instagram', 'miss')['page_id'], '102')
                self.assertEqual(auth.token('instagram', 'miss')['user_id'], '202')

    def test_facebook_ambiguous_pages_resume_without_reusing_oauth_code(self):
        self.ig()
        old = auth.token('instagram', 'miss')
        query = self.url(api='facebook')
        pages = [self.facebook_page(), self.facebook_page('102', '202', 'second_creator')]
        self.request.side_effect = self.facebook_responses(pages)
        callback = self.callback(query)
        code, result, raw = self.cli('instagram-code', 'miss', callback)
        self.assertEqual(code, 1)
        self.assertIn('--page', result['error'])
        self.assertEqual([p['page_id'] for p in result['pages']], ['101', '102'])
        self.assertEqual(auth.token('instagram', 'miss'), old)
        path = auth._selection_path('miss')
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertNotIn('fake-page-token', raw)
        self.assertNotIn('fake-facebook-long', raw)
        self.assertNotIn('fake-facebook-long', json.dumps(registry.kv_get('auth:state:instagram:miss')))
        count = self.request.call_count
        self.assertEqual(self.cli('instagram-code', 'miss', callback)[0], 1)
        self.assertEqual(self.cli('instagram-code', 'miss',
                                  callback.replace('fake-code', 'changed-code'), '--page', '102')[0], 1)
        self.assertEqual(self.cli('instagram-code', 'miss',
                                  callback.replace(query['state'][0], 'bad-state'), '--page', '102')[0], 1)
        code, result, _ = self.cli('instagram-code', 'miss', callback, '--page', '999')
        self.assertEqual(code, 1)
        self.assertIn('pages', result)
        code, result, _ = self.cli('instagram-code', 'miss', callback, '--page', '102')
        self.assertEqual(code, 0, result)
        self.assertEqual(auth.token('instagram', 'miss')['page_id'], '102')
        self.assertEqual(self.request.call_count, count)
        self.assertFalse(path.exists())
        self.assertEqual(self.cli('instagram-code', 'miss', callback, '--page', '102')[0], 1)
        self.assertEqual(self.request.call_count, count)

    def test_facebook_page_without_instagram_is_listed_and_never_saved(self):
        query = self.url(api='facebook')
        self.request.side_effect = self.facebook_responses([{'id': '101', 'name': 'Без IG',
                                                            'access_token': 'fake-page-secret'}])
        code, result, raw = self.cli('instagram-code', 'miss', self.callback(query))
        self.assertEqual(code, 1)
        self.assertIn('Привяжите', result['error'])
        self.assertIsNone(result['pages'][0]['user_id'])
        self.assertIsNone(auth.token('instagram', 'miss'))
        self.assertNotIn('fake-page-secret', raw)
        self.request.reset_mock()
        query = self.url(api='facebook')
        self.assertFalse(auth._selection_path('miss').exists())
        pages = [{'id': '101', 'name': 'Без IG'}, self.facebook_page('102', '202')]
        self.request.side_effect = self.facebook_responses(pages)
        code, result, _ = self.cli('instagram-code', 'miss', self.callback(query))
        self.assertEqual(code, 0, result)
        self.assertEqual(result['page_id'], '102')

    def test_facebook_cursor_pagination_and_profile_lookup_stay_on_graph(self):
        query = self.url(api='facebook')
        first = self.facebook_page()
        first['instagram_business_account'].pop('username')
        responses = self.facebook_responses([])
        responses[-1] = {'data': [first], 'paging': {
            'next': 'https://evil.example/?access_token=fake-secret', 'cursors': {'after': 'fake-cursor'}}}
        self.request.side_effect = responses + [
            {'data': [self.facebook_page('102', '202', 'demo_creator')]},
            {'id': '201', 'username': 'creator_fake'},
        ]
        code, result, raw = self.cli('instagram-code', 'miss', self.callback(query))
        self.assertEqual(code, 0, result)
        calls = self.request.call_args_list
        self.assertEqual(calls[4].args, ('GET', auth.FB_ACCOUNTS))
        self.assertEqual(calls[4].kwargs['params']['after'], 'fake-cursor')
        self.assertNotIn('after', calls[3].kwargs['params'])
        self.assertEqual(calls[5].args, ('GET', auth.FB_BASE + '/201'))
        self.assertEqual(result['page_id'], '102')
        self.assertNotIn('evil.example', raw)

    def test_facebook_missing_permissions_and_wrong_app_preserve_old_access(self):
        self.ig()
        old = auth.token('instagram', 'miss')
        for info in (self.facebook_info(scopes=['instagram_basic']),
                     self.facebook_info(app_id='other-app'), self.facebook_info(is_valid=False)):
            query = self.url(api='facebook')
            self.request.side_effect = self.facebook_responses()[:2] + [info]
            code, result, raw = self.cli('instagram-code', 'miss', self.callback(query))
            self.assertEqual(code, 1, result)
            self.assertEqual(auth.token('instagram', 'miss'), old)
            self.assertNotIn('fake-facebook-long', raw)

    def test_facebook_page_selection_expires_and_config_change_blocks_resume(self):
        pages = [self.facebook_page(), self.facebook_page('102', '202', 'second_creator')]
        query = self.url(api='facebook')
        self.request.side_effect = self.facebook_responses(pages)
        self.cli('instagram-code', 'miss', self.callback(query))
        count = self.request.call_count
        common.set_now(common.now() + dt.timedelta(minutes=30))
        code, result, _ = self.cli('instagram-code', 'miss', self.callback(query), '--page', '102')
        self.assertEqual(code, 1)
        self.assertIn('30 минут', result['error'])
        self.assertFalse(auth._selection_path('miss').exists())
        common.set_now(self.now)
        query = self.url(api='facebook')
        self.request.side_effect = self.facebook_responses(pages)
        self.cli('instagram-code', 'miss', self.callback(query))
        count += 4
        common.write_json(common.SECRETS / 'instagram-app.json', {
            'app_id': 'fake-ig-id', 'app_secret': 'fake-ig-secret',
            'redirect_uri': 'https://localhost/', 'config_id': '999',
        })
        code, result, _ = self.cli('instagram-code', 'miss', self.callback(query), '--page', '102')
        self.assertEqual(code, 1)
        self.assertIn('изменились', result['error'])
        self.assertEqual(self.request.call_count, count)

    def test_facebook_refresh_checks_both_tokens_without_extending_them(self):
        original = self.fb()
        self.request.side_effect = [self.facebook_info(),
                                    self.facebook_info(days=None, kind='PAGE', profile_id='101')]
        code, result, raw = self.cli('refresh')
        self.assertEqual(code, 0, result)
        row = next(r for r in result['accounts'] if r['platform'] == 'instagram')
        self.assertFalse(row['refreshed'])
        self.assertEqual(row['api'], 'facebook')
        self.assertEqual(row['page_id'], '101')
        self.assertEqual(auth.token('instagram', 'miss'), original)
        self.assertEqual(registry.events(), [])
        self.assertEqual([c.args for c in self.request.call_args_list],
                         [('GET', auth.FB_DEBUG), ('GET', auth.FB_DEBUG)])
        self.assertEqual([c.kwargs['params']['input_token'] for c in self.request.call_args_list],
                         ['fake-facebook-long', 'fake-page-token-101'])
        self.assertNotIn('fake-page-token-101', raw)
        self.assertNotIn('fake-ig-secret', raw)

    def test_facebook_revoked_user_page_or_permissions_emit_invalid_hint(self):
        cases = ([self.facebook_info(is_valid=False)],
                 [self.facebook_info(), self.facebook_info(is_valid=False, kind='PAGE')],
                 [auth.AuthError('Отозван.', invalid=True)],
                 [self.facebook_info(scopes=['instagram_basic'])],
                 [self.facebook_info(), self.facebook_info(kind='PAGE', profile_id='999')])
        for responses in cases:
            with self.subTest(responses=responses):
                self.fb()
                self.request.reset_mock()
                self.request.side_effect = responses
                rows = auth.refresh_all()
                self.assertFalse(next(r for r in rows if r['platform'] == 'instagram')['ok'])
                event = registry.events()[-1]
                self.assertEqual(event['kind'], 'token_invalid')
                self.assertEqual(event['level'], 'error')
                self.assertEqual(event['dedup'], 'token_invalid:instagram:miss')
                self.assertIn('net auth instagram-url miss', event['message'])
                self.assertNotIn('fake-facebook-long', json.dumps(rows) + json.dumps(event))
                self.assertNotIn('fake-page-token', json.dumps(rows) + json.dumps(event))

    def test_facebook_warns_at_seven_days_even_after_valid_check_and_remote_expiry(self):
        self.fb(days=60)
        self.request.side_effect = [self.facebook_info(days=7), self.facebook_info(days=None, kind='PAGE')]
        rows = auth.refresh_all()
        self.assertTrue(rows[0]['ok'])
        self.assertEqual(auth.token('instagram', 'miss')['expires_at'],
                         common.iso(common.now() + dt.timedelta(days=7)))
        event = registry.events()[-1]
        self.assertEqual((event['kind'], event['level']), ('token_expiring', 'warn'))
        self.assertIn('net auth instagram-url miss', event['message'])
        later = common.now() + dt.timedelta(days=1)
        self.request.side_effect = [self.facebook_info(days=7), self.facebook_info(days=None, kind='PAGE')]
        auth.refresh_all(later)
        self.assertEqual(common.iso(), self.now)

    def test_facebook_unlimited_page_and_data_access_expiry_are_distinct(self):
        self.fb(days=None)
        self.request.side_effect = [self.facebook_info(days=None), self.facebook_info(days=None, kind='PAGE')]
        self.assertTrue(auth.refresh_all()[0]['ok'])
        self.assertEqual(registry.events(), [])
        self.assertIsNone(auth.token('instagram', 'miss')['expires_at'])
        self.request.side_effect = [self.facebook_info(), self.facebook_info(
            days=None, kind='PAGE', data_access_expires_at=int((common.now() + dt.timedelta(days=2)).timestamp()))]
        auth.refresh_all()
        self.assertEqual(registry.events()[-1]['kind'], 'token_expiring')
        self.assertEqual(auth.token('instagram', 'miss')['data_access_expires_at'],
                         common.iso(common.now() + dt.timedelta(days=2)))

    def test_facebook_expired_user_page_and_data_skip_http_and_isolate_youtube(self):
        for fields in ({'days': 0}, {'page_days': -1}, {'data_days': -1}):
            with self.subTest(fields=fields):
                self.fb(**fields)
                self.request.reset_mock()
                self.request.side_effect = AssertionError('Expired credentials must not request HTTP')
                rows = auth.refresh_all()
                self.assertFalse(rows[0]['ok'])
                self.assertEqual(registry.events()[-1]['kind'], 'token_invalid')
                self.request.assert_not_called()
        self.fb()
        self.yt()
        self.request.side_effect = [self.facebook_info(is_valid=False), self.youtube_response()]
        rows = auth.refresh_all()
        self.assertEqual([r['ok'] for r in rows], [False, True])

    def yt_refreshed(self, hours_ago, **kw):
        data = self.yt(**kw)
        data['refreshed_at'] = common.iso(common.now() - dt.timedelta(hours=hours_ago))
        auth.save_token('youtube', 'miss', data)
        return data

    def test_youtube_network_failure_is_not_an_expiry_warning(self):
        # owner 2026-11-06: a laptop outage told the owner to reconnect five healthy channels
        self.yt_refreshed(1)
        self.request.side_effect = auth.AuthError('API временно недоступен; повторите позже.')
        rows = auth.refresh_all()
        self.assertFalse(next(r for r in rows if r['platform'] == 'youtube')['ok'])
        with self.assertRaises(auth.AuthError):
            auth.access_token('miss')
        self.assertEqual(registry.events(), [])
        self.assertEqual(auth.token('youtube', 'miss')['refresh_token'], 'fake-refresh-secret-QRST')

    def test_youtube_refresh_failing_for_hours_warns_honestly(self):
        self.yt_refreshed(13)
        self.request.side_effect = auth.AuthError('API временно недоступен; повторите позже.')
        auth.refresh_all()
        event = registry.events()[-1]
        self.assertEqual((event['kind'], event['level']), ('token_refresh_failing', 'warn'))
        self.assertEqual(event['dedup'], 'token_refresh_failing:youtube:miss')
        self.assertIn('уже 13 ч', event['message'])
        self.assertIn('переподключать канал не нужно', event['message'])
        self.assertNotIn('7 дней', event['message'])

    def test_youtube_known_refresh_expiry_still_warns_on_failure(self):
        self.yt_refreshed(1, refresh_seconds=2 * 86400)
        self.request.side_effect = auth.AuthError('API временно недоступен; повторите позже.')
        auth.refresh_all()
        self.assertEqual([(e['kind'], e['level']) for e in registry.events()], [('token_expiring', 'warn')])

    def test_youtube_revoked_grant_is_still_an_error(self):
        self.yt_refreshed(1)
        self.request.side_effect = auth.AuthError('Доступ отозван или истёк; подключите аккаунт заново.', invalid=True)
        auth.refresh_all()
        self.assertEqual([(e['kind'], e['level']) for e in registry.events()], [('token_invalid', 'error')])

    def test_facebook_transient_failure_near_expiry_warns_without_false_revocation(self):
        self.fb(days=6)
        self.request.side_effect = auth.AuthError('API временно недоступен.')
        rows = auth.refresh_all()
        self.assertFalse(rows[0]['ok'])
        self.assertEqual([(e['kind'], e['level']) for e in registry.events()], [('token_expiring', 'warn')])
        self.assertEqual(auth.token('instagram', 'miss')['access_token'], 'fake-facebook-long')

    def test_facebook_failed_metadata_write_keeps_tokens_and_warns(self):
        original = self.fb(days=6)
        self.request.side_effect = [self.facebook_info(days=5), self.facebook_info(days=None, kind='PAGE')]
        with patch.object(common, 'write_json', side_effect=OSError('fake-write-failed')):
            rows = auth.refresh_all()
        self.assertFalse(rows[0]['ok'])
        self.assertEqual(auth.token('instagram', 'miss'), original)
        self.assertEqual(registry.events()[-1]['kind'], 'token_expiring')

    def test_facebook_new_url_rejects_symlink_folder_before_deleting_selection(self):
        destination = common.SECRETS / 'fake-other-folder'
        destination.mkdir()
        selection = destination / '.oauth-miss.json'
        common.write_json(selection, {'access_token': 'fake-must-remain'})
        (common.SECRETS / 'instagram').symlink_to(destination, target_is_directory=True)
        code, result, _ = self.cli('instagram-url', 'miss')
        self.assertEqual(code, 1)
        self.assertIn('ссылкой', result['error'])
        self.assertTrue(selection.exists())
        self.request.assert_not_called()

    def test_facebook_callback_security_and_cli_flags_block_http(self):
        query = self.url(api='facebook')
        callback = self.callback(query)
        for invalid in (callback.replace(query['state'][0], 'forged-state'),
                        callback.replace('localhost', 'evil.example')):
            self.assertEqual(self.cli('instagram-code', 'miss', invalid)[0], 1)
        for args in (('instagram-url', 'miss', '--api', 'other'),
                     ('instagram-code', 'miss', callback, '--page'),
                     ('instagram-code', 'miss', callback, '--page', '101', '--page', '102'),
                     ('youtube-code', 'miss', 'fake-code', '--page', '101')):
            self.assertEqual(self.cli(*args)[0], 1)
        self.request.assert_not_called()
        query = self.url()
        code, result, _ = self.cli('instagram-code', 'miss', self.callback(query), '--page', '101')
        self.assertEqual(code, 1)
        self.assertIn('Facebook', result['error'])
        self.request.assert_not_called()

    def test_http_boundary_forms_json_errors_and_dry_run_never_leak(self):
        # Exercise urllib itself with fake responses; still no network.
        self.http.stop()
        response = io.BytesIO(json.dumps({'access_token': 'fake-body-access'}).encode())
        with patch.object(auth.urllib.request, 'urlopen', return_value=response) as opener:
            result = auth._request('POST', auth.GOOGLE_TOKEN, data={'code': 'fake+code', 'client_secret': 'fake-secret'})
        self.assertEqual(result['access_token'], 'fake-body-access')
        request = opener.call_args.args[0]
        self.assertEqual(request.get_header('Content-type'), 'application/x-www-form-urlencoded')
        self.assertEqual(urllib.parse.parse_qs(request.data.decode())['code'], ['fake+code'])
        body = {'error': 'invalid_grant', 'error_description': 'fake-refresh-secret echoed in provider body'}
        failure = urllib.error.HTTPError('https://fake.invalid/?access_token=fake-secret', 400,
                                        'fake-secret', {}, io.BytesIO(json.dumps(body).encode()))
        with patch.object(auth.urllib.request, 'urlopen', side_effect=failure):
            with self.assertRaises(auth.AuthError) as caught:
                auth._request('POST', auth.GOOGLE_TOKEN, data={'refresh_token': 'fake-refresh-secret'})
        self.assertTrue(caught.exception.invalid)
        self.assertNotIn('fake-secret', str(caught.exception))
        self.assertNotIn('fake-refresh-secret', str(caught.exception))
        os.environ['NET_DRY_RUN'] = '1'
        with patch.object(auth.urllib.request, 'urlopen') as opener:
            with self.assertRaises(auth.AuthError):
                auth._request('GET', auth.IG_REFRESH, params={'access_token': 'fake-token'})
        opener.assert_not_called()
