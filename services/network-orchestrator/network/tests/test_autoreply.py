"""Offline Instagram comments, cursor, reply retries and rolling-rate checks."""
import contextlib
import datetime as dt
import io
import json
import os
import types
import urllib.error
from unittest import mock

from network import autoreply, common, registry
from network.tests.util import NetTest

REAL_REQUEST = autoreply._request


class Autoreply(NetTest):
    def setUp(self):
        super().setUp()
        self.card = self.account()
        self.card['platforms']['instagram'].update(enabled=True, user_id='ig-miss', username='demo_creator')
        self.account(platforms=self.card['platforms'])
        self.calls = []
        self.pages = {}
        self.private_failures = {}
        self.public_failures = {}
        self.auth_calls = []
        self.token_records = {}
        self.auth = types.ModuleType('network.auth')
        self.auth.token = self.fake_token
        patcher = mock.patch.dict('sys.modules', {'network.auth': self.auth})
        patcher.start()
        self.addCleanup(patcher.stop)
        # Also replace a real auth module already imported by another test suite.
        patcher = mock.patch('network.auth', self.auth, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(autoreply, '_request', side_effect=self.api)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_token(self, platform, account_id):
        self.auth_calls.append((platform, account_id))
        return self.token_records.get(account_id, {
            'access_token': 'fake-access-secret', 'user_id': 'ig-' + account_id,
        })

    def facebook(self, account='miss', **changes):
        self.token_records[account] = {
            'api': 'facebook', 'api_version': 'v25.0', 'user_id': 'ig-' + account,
            'page_id': 'page-' + account, 'access_token': 'fake-user-secret-' + account,
            'page_access_token': 'fake-page-secret-' + account, **changes,
        }

    def api(self, method, path, token, *, params=None, payload=None, api='instagram', api_version=None):
        self.calls.append({'method': method, 'path': path, 'token': token, 'params': params, 'payload': payload,
                           'api': api, 'api_version': api_version})
        if method == 'GET':
            page = self.pages.get((path, (params or {}).get('after')), {'data': []})
            if isinstance(page, Exception):
                raise page
            return page
        if path.endswith('/messages'):
            cid = payload['recipient']['comment_id']
            failures = self.private_failures.get(cid, 0)
            if failures:
                self.private_failures[cid] = failures - 1
                raise autoreply.APIError('fake private error')
            return {'recipient_id': 'viewer-' + cid, 'message_id': 'dm-' + cid}
        if path.endswith('/replies'):
            cid = path.removesuffix('/replies')
            failures = self.public_failures.get(cid, 0)
            if failures:
                self.public_failures[cid] = failures - 1
                raise autoreply.APIError('fake public error')
            return {'id': 'public-' + cid}
        raise AssertionError(path)

    def publication(self, suffix='one', published_at=None, account='miss', platform='instagram',
                    state='published', word='скиллы', gift=None, mode='carousel'):
        rid = '20261013-' + account + '-' + suffix
        slug = 'net-' + rid
        registry.add_release({'id': rid, 'date': '2026-10-13', 'account': account, 'kind': 'carousel',
                              'slot_at': self.now, 'start_at': self.now, 'state': 'published',
                              'order_mode': mode, 'order_slug': slug})
        root = common.CAROUSEL_JOBS if mode == 'carousel' else common.OBR_JOBS
        common.write_text(root / slug / 'out' / 'gift.md',
                          gift if gift is not None else '# Подарок\n[Инструмент](https://example.test/tool?x=1&y=2)\n'
                                                        'https://example.test/docs#start\nЛишний текст подарка.')
        return registry.add_publication(rid, account, platform, 'carousel', state=state,
                                        published_at=published_at or common.iso(common.now() - dt.timedelta(hours=1)),
                                        remote_id='media-' + suffix, word=word)

    def comment(self, cid, text='Скиллы', when=None, **extra):
        return {'id': cid, 'text': text,
                'timestamp': when or common.iso(common.now() - dt.timedelta(minutes=1)),
                'from': {'id': 'viewer-' + cid, 'username': 'reader'}, **extra}

    def page(self, comments, suffix='one', after=None, **extra):
        self.pages[('media-' + suffix + '/comments', after)] = {'data': comments, **extra}

    def posts(self, ending='/messages'):
        return [call for call in self.calls if call['method'] == 'POST' and call['path'].endswith(ending)]

    def cursor(self, pid):
        return registry.kv_get(f'autoreply:cursor:{pid}', {})

    def row(self, cid):
        conn = registry.connect()
        try:
            return conn.execute('SELECT * FROM replies WHERE comment_id=?', (cid,)).fetchone()
        finally:
            conn.close()

    def configure(self, **changes):
        common.write_json(common.CONFIG_FILE, changes)

    def test_facebook_private_public_pagination_and_exactly_once(self):
        self.facebook()
        self.configure(instagram_api_version='v24.0')
        pid = self.publication()
        self.page([], paging={'next': 'https://graph.facebook.com/v25.0/media-one/comments?after=two',
                              'cursors': {'after': 'two'}})
        self.page([self.comment('c2', text='антискиллы'),
                   self.comment('own', user='ig-miss')],
                  after='two', paging={'next': 'https://untrusted.test/?after=three&access_token=fake-leaked'})
        self.page([self.comment('c1')], after='three')
        result = autoreply.run_once()
        self.assertEqual((result['sent'], result['public'], result['skipped']), (1, 1, 1))
        gets = [call for call in self.calls if call['method'] == 'GET']
        self.assertEqual([call['params'].get('after') for call in gets], [None, 'two', 'three'])
        for call in gets:
            self.assertEqual(call['path'], 'media-one/comments')
            self.assertEqual(call['params']['fields'], autoreply.FIELDS)
            self.assertEqual(call['params']['limit'], 50)
            self.assertNotIn('since', call['params'])
            self.assertNotIn('access_token', call['params'])
            self.assertEqual(call['token'], 'fake-user-secret-miss')
        private, public = self.posts()[0], self.posts('/replies')[0]
        self.assertEqual(private['path'], 'page-miss/messages')
        self.assertEqual(private['token'], 'fake-page-secret-miss')
        self.assertEqual(private['payload'], {
            'recipient': {'comment_id': 'c1'},
            'message': {'text': 'Привет! Лови ссылки ✨\nhttps://example.test/tool?x=1&y=2\n'
                                'https://example.test/docs#start'},
        })
        self.assertEqual(public['path'], 'c1/replies')
        self.assertEqual(public['token'], 'fake-user-secret-miss')
        self.assertEqual(public['payload'], {'message': autoreply.PUBLIC_TEXT})
        self.assertTrue(all(call['api'] == 'facebook' and call['api_version'] == 'v25.0'
                            for call in self.calls))
        autoreply.run_once()
        self.assertEqual((len(self.posts()), len(self.posts('/replies'))), (1, 1))
        self.assertEqual(self.cursor(pid)['pending'], {})

    def test_facebook_private_and_public_retry_with_failed_poll(self):
        self.facebook()
        pid = self.publication()
        self.page([self.comment('c1')])
        self.private_failures['c1'] = 1
        self.public_failures['c1'] = 1
        self.assertEqual(autoreply.run_once()['failed'], 1)
        self.pages[('media-one/comments', None)] = autoreply.APIError('offline')
        second = autoreply.run_once()
        self.assertEqual((second['sent'], second['public'], second['failed']), (1, 0, 2))
        self.page([])
        third = autoreply.run_once()
        self.assertEqual((third['sent'], third['public']), (0, 1))
        self.assertEqual((len(self.posts()), len(self.posts('/replies'))), (2, 2))
        self.assertEqual(self.cursor(pid)['pending'], {})
        self.assertTrue(all(call['token'] == 'fake-page-secret-miss' for call in self.posts()))
        self.assertTrue(all(call['token'] == 'fake-user-secret-miss' for call in self.posts('/replies')))

    def test_facebook_requires_page_id_and_page_token_before_http(self):
        pid = self.publication()
        self.page([self.comment('c1')])
        for field in ('page_id', 'page_access_token', 'access_token'):
            for value in (None, ''):
                with self.subTest(field=field, value=value):
                    self.facebook(**{field: value})
                    self.assertEqual(autoreply.run_once()['failed'], 1)
                    self.assertEqual(self.calls, [])
                    self.assertEqual(self.cursor(pid), {})
                    self.assertFalse(registry.replied('c1'))
        self.assertEqual(len(registry.events(kind='autoreply_failed')), 1)
        self.facebook()
        self.assertEqual(autoreply.run_once()['sent'], 1)

    def test_facebook_rate_deferral_and_seven_day_expiry(self):
        self.facebook()
        self.configure(autoreply_public=False, autoreply_per_minute=1)
        pid = self.publication()
        self.page([self.comment('c1'), self.comment('c2', when=common.iso(common.now() - dt.timedelta(days=7))),
                   self.comment('expired', when=common.iso(common.now() - dt.timedelta(days=7, seconds=1)))])
        self.assertEqual(autoreply.run_once()['sent'], 1)
        self.assertEqual(self.posts()[0]['payload']['recipient']['comment_id'], 'c2')
        self.assertEqual(set(self.cursor(pid)['pending']), {'c1'})
        self.page([])
        self.assertEqual(autoreply.run_once()['sent'], 0)
        common.set_now(common.now() + dt.timedelta(minutes=1))
        self.assertEqual(autoreply.run_once()['sent'], 1)
        self.assertEqual(self.cursor(pid)['pending'], {})
        self.assertEqual(len(self.posts('/replies')), 0)
        self.assertFalse(registry.replied('expired'))

    def test_facebook_and_instagram_accounts_route_independently(self):
        self.facebook()
        other = self.account(id='other')
        other['platforms']['instagram'].update(enabled=True, user_id='ig-other')
        self.account(id='other', platforms=other['platforms'])
        self.token_records['other'] = {
            'api': 'instagram', 'api_version': 'v24.0', 'user_id': 'ig-other', 'access_token': 'fake-other-secret',
        }
        self.publication('one', account='miss')
        self.publication('two', account='other')
        self.page([self.comment('c1')], suffix='one')
        self.page([self.comment('c2')], suffix='two')
        self.assertEqual(autoreply.run_once()['sent'], 2)
        by_path = {call['path']: call for call in self.posts()}
        self.assertEqual(set(by_path), {'page-miss/messages', 'ig-other/messages'})
        self.assertEqual((by_path['page-miss/messages']['api'], by_path['page-miss/messages']['token'],
                          by_path['page-miss/messages']['api_version']),
                         ('facebook', 'fake-page-secret-miss', 'v25.0'))
        self.assertEqual((by_path['ig-other/messages']['api'], by_path['ig-other/messages']['token'],
                          by_path['ig-other/messages']['api_version']),
                         ('instagram', 'fake-other-secret', 'v24.0'))

    def test_existing_auth_instagram_login_alias_is_preserved(self):
        self.token_records['miss'] = {'api': 'instagram_login', 'access_token': 'fake-ig-secret',
                                      'user_id': 'ig-miss'}
        self.publication()
        self.page([self.comment('c1')])
        self.assertEqual(autoreply.run_once()['sent'], 1)
        self.assertEqual(self.posts()[0]['path'], 'ig-miss/messages')
        self.assertTrue(all(call['api'] == 'instagram' and call['token'] == 'fake-ig-secret'
                            for call in self.calls))

    def test_invalid_api_or_version_fails_before_polling(self):
        pid = self.publication()
        for changes in ({'api': 'https://untrusted.test'}, {'api_version': 'v25.0/../../other'}):
            with self.subTest(changes=changes):
                self.facebook(**changes)
                self.assertEqual(autoreply.run_once()['failed'], 1)
                self.assertEqual(self.calls, [])
                self.assertEqual(self.cursor(pid), {})

    def test_facebook_dry_run_skips_auth_http_and_reply_state(self):
        self.facebook()
        self.test_dry_run_only_journals_without_auth_network_or_cursor_changes()

    def test_keyword_cases(self):
        cases = [
            ('Скиллы', 'скиллы', True), ('скилы', 'скиллы', True),
            ('"скиллы"', 'скиллы', True), ('«скиллы»', 'скиллы', True),
            ('скиллы!', 'скиллы', True), ('хочу скиллы', 'скиллы', True),
            ('скиллыыы', 'скиллы', False), ('скиллыы', 'скиллы', True),
            ('скилл', 'скиллы', True), ('скилла', 'скиллы', True),
            ('скидлы', 'скиллы', True), ('сикллы', 'скиллы', False),
            ('антискиллы', 'скиллы', False), ('скиллышка', 'скиллы', False),
            ('скиллы123', 'скиллы', False), ('_скиллы_', 'скиллы', False),
            ('лески', 'ски', False), ('ски!', 'ски', True),
            ('ЛЁД', 'лед', True), ('ежики', 'ёжики', True),
            ('инстумент', 'инструмент', True), ('инструммент', 'инструмент', True),
            ('скиллы', '', False), ('123', '123', False), ('скиллы', 'два слова', False),
        ]
        for text, word, expected in cases:
            with self.subTest(text=text, word=word):
                self.assertEqual(autoreply.matches_word(text, word), expected)

    def test_private_public_and_exactly_once(self):
        pid = self.publication()
        self.page([self.comment('c1')])
        result = autoreply.run_once()
        self.assertEqual((result['sent'], result['public']), (1, 1))
        post = self.posts()[0]
        self.assertEqual(post['path'], 'ig-miss/messages')
        self.assertEqual(post['payload'], {
            'recipient': {'comment_id': 'c1'},
            'message': {'text': 'Привет! Лови ссылки ✨\nhttps://example.test/tool?x=1&y=2\n'
                                'https://example.test/docs#start'},
        })
        self.assertEqual(self.posts('/replies')[0]['payload'], {'message': 'Отправила в директ ✨'})
        self.assertEqual(self.auth_calls, [('instagram', 'miss')])
        self.assertTrue(registry.replied('c1'))
        self.assertEqual(self.row('c1')['status'], 'sent')
        autoreply.run_once()
        self.assertEqual(len(self.posts()), 1)
        self.assertEqual(len(self.posts('/replies')), 1)
        self.assertEqual(self.cursor(pid)['pending'], {})

    def test_public_can_be_disabled(self):
        self.configure(autoreply_public=False)
        self.publication()
        self.page([self.comment('c1')])
        self.assertEqual(autoreply.run_once()['sent'], 1)
        self.assertEqual(self.posts('/replies'), [])

    def test_pagination_uses_after_only_and_handles_empty_page(self):
        self.publication()
        self.page([self.comment('c1')], paging={
            'cursors': {'after': 'page-two'},
            'next': 'https://graph.instagram.com/v25.0/media-one/comments?after=page-two&access_token=leaky',
        })
        self.page([], after='page-two', paging={
            'next': 'https://graph.instagram.com/v25.0/media-one/comments?after=page-three&access_token=leaky',
        })
        self.page([self.comment('c2')], after='page-three')
        result = autoreply.run_once()
        self.assertEqual(result['sent'], 2)
        gets = [call for call in self.calls if call['method'] == 'GET']
        self.assertEqual([call['params'].get('after') for call in gets], [None, 'page-two', 'page-three'])
        self.assertTrue(all(call['params']['limit'] == 50 for call in gets))
        self.assertTrue(all('since' not in call['params'] and 'access_token' not in call['params'] for call in gets))
        self.assertTrue(all(call['path'] == 'media-one/comments' for call in gets))

    def test_cursor_equal_timestamp_and_stops_at_older_page(self):
        pid = self.publication()
        boundary = common.iso(common.now() - dt.timedelta(minutes=2))
        self.page([self.comment('c1', when=boundary)])
        autoreply.run_once()
        self.assertEqual(self.cursor(pid)['timestamp'], boundary)
        self.assertEqual(self.cursor(pid)['ids'], ['c1'])
        self.page([self.comment('c2', when=boundary), self.comment('c1', when=boundary)],
                  paging={'next': 'https://graph.instagram.com/?after=two', 'cursors': {'after': 'two'}})
        self.page([self.comment('old', when=common.iso(common.now() - dt.timedelta(minutes=3)))],
                  after='two', paging={'next': 'https://graph.instagram.com/?after=never'})
        self.pages[('media-one/comments', 'never')] = AssertionError('old page must stop pagination')
        result = autoreply.run_once()
        self.assertEqual(result['sent'], 1)
        self.assertEqual(self.cursor(pid)['ids'], ['c1', 'c2'])
        self.assertFalse(registry.replied('old'))

    def test_failed_page_does_not_commit_cursor_or_send_partial_results(self):
        pid = self.publication()
        self.page([self.comment('c1')], paging={'next': 'https://graph.instagram.com/?after=two'})
        self.pages[('media-one/comments', 'two')] = autoreply.APIError('offline')
        result = autoreply.run_once()
        self.assertEqual(result['failed'], 1)
        self.assertNotIn('timestamp', self.cursor(pid))
        self.assertEqual(self.posts(), [])
        self.page([self.comment('c2')], after='two')
        self.assertEqual(autoreply.run_once()['sent'], 2)

    def test_repeated_cursor_is_a_poll_failure(self):
        pid = self.publication()
        self.page([self.comment('c1')], paging={'next': 'https://graph.instagram.com/?after=two'})
        self.page([], after='two', paging={'next': 'https://graph.instagram.com/?after=two'})
        self.assertEqual(autoreply.run_once()['failed'], 1)
        self.assertEqual(self.posts(), [])
        self.assertNotIn('timestamp', self.cursor(pid))

    def test_own_comments_by_id_user_and_username(self):
        self.publication()
        self.page([
            self.comment('own-id', **{'from': {'id': 'ig-miss', 'username': 'old-name'}}),
            self.comment('own-user', user={'id': 'ig-miss'}),
            self.comment('own-name', **{'from': {'username': 'DEMO_CREATOR'}}),
            self.comment('own-top', username='demo_creator'),
            self.comment('other'),
        ])
        result = autoreply.run_once()
        self.assertEqual((result['sent'], result['skipped']), (1, 4))
        self.assertEqual(self.posts()[0]['payload']['recipient']['comment_id'], 'other')

    def test_seven_day_publication_window_and_filters(self):
        cutoff = common.iso(common.now() - dt.timedelta(days=7))
        self.publication('boundary', published_at=cutoff)
        self.publication('old', published_at=common.iso(common.now() - dt.timedelta(days=7, seconds=1)))
        self.publication('future', published_at=common.iso(common.now() + dt.timedelta(seconds=1)))
        self.publication('youtube', platform='youtube')
        self.publication('failed', state='failed')
        self.publication('no-word', word=None)
        self.page([self.comment('accepted', when=cutoff)], suffix='boundary')
        self.assertEqual(autoreply.run_once()['sent'], 1)
        self.assertEqual([call['path'] for call in self.calls if call['method'] == 'GET'], ['media-boundary/comments'])

    def test_first_poll_includes_comments_before_publication_receipt(self):
        self.publication()
        self.page([self.comment('early', when=common.iso(common.now() - dt.timedelta(hours=1, seconds=5)))])
        self.assertEqual(autoreply.run_once()['sent'], 1)

    def test_explicit_now_controls_publication_selection(self):
        self.publication(published_at=common.iso(common.now() + dt.timedelta(hours=1)))
        self.page([self.comment('c1')])
        self.assertEqual(autoreply.run_once()['publications'], 0)
        self.assertEqual(autoreply.run_once(now=common.now() + dt.timedelta(hours=2))['sent'], 1)

    def test_pending_comment_expiry(self):
        pid = self.publication()
        registry.kv_set(f'autoreply:cursor:{pid}', {'pending': {
            'expired': self.comment('expired', when=common.iso(common.now() - dt.timedelta(days=7, seconds=1))),
        }})
        self.assertEqual(autoreply.run_once()['skipped'], 1)
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.cursor(pid)['pending'], {})
        self.assertEqual(registry.events(kind='autoreply_failed')[0]['data']['comment_id'], 'expired')

    def test_gift_without_links_warns_once_per_release(self):
        pid = self.publication(gift='# Подарок\nТолько текст')
        self.page([self.comment('c1')])
        autoreply.run_once()
        autoreply.run_once()
        self.assertEqual(self.calls, [])
        self.assertFalse(registry.replied('c1'))
        self.assertEqual(self.cursor(pid), {})
        events = registry.events(kind='autoreply_failed')
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['level'], 'warn')
        self.assertIn('нет ссылок', events[0]['message'])

    def test_missing_gift_can_be_restored_without_losing_comments(self):
        pid = self.publication()
        release = registry.get_release(registry.get_publication(pid)['release_id'])
        path = common.CAROUSEL_JOBS / release['order_slug'] / 'out' / 'gift.md'
        path.unlink()
        self.page([self.comment('c1')])
        autoreply.run_once()
        common.write_text(path, 'https://example.test/restored')
        self.assertEqual(autoreply.run_once()['sent'], 1)

    def test_gift_deduplicates_preserves_query_and_balanced_parentheses(self):
        pid = self.publication(gift='[A](https://example.test/a_(b)?a=%2F&b=2#x)\n'
                                    '<https://example.test/a_(b)?a=%2F&b=2#x>\n'
                                    'Подпись https://example.test/end.')
        release = registry.get_release(registry.get_publication(pid)['release_id'])
        self.assertEqual(autoreply._gift_message(release),
                         'Привет! Лови ссылки ✨\nhttps://example.test/a_(b)?a=%2F&b=2#x\nhttps://example.test/end')

    def test_gift_limit_counts_utf8_bytes_and_never_cuts_url(self):
        self.publication(gift='https://example.test/' + 'я' * 500)
        self.page([self.comment('c1')])
        self.assertEqual(autoreply.run_once()['failed'], 1)
        self.assertEqual(self.posts(), [])
        self.assertIn('1000 байт', registry.events(kind='autoreply_failed')[0]['message'])

    def test_gift_rejects_path_traversal(self):
        pid = self.publication()
        release = registry.get_release(registry.get_publication(pid)['release_id'])
        registry.set_release(release['id'], order_slug='../outside')
        autoreply.run_once()
        self.assertEqual(self.calls, [])
        self.assertIn('слаг', registry.events(kind='autoreply_failed')[0]['message'])

    def test_private_failure_retries_from_queue_after_cursor_has_moved(self):
        pid = self.publication()
        self.private_failures['c1'] = 1
        self.page([self.comment('c1')])
        first = autoreply.run_once()
        self.assertEqual(first['failed'], 1)
        self.assertTrue(registry.replied('c1'))
        self.assertEqual(self.row('c1')['status'], 'failed')
        self.assertIn('c1', self.cursor(pid)['pending'])
        self.page([])
        second = autoreply.run_once()
        self.assertEqual((second['sent'], second['public']), (1, 1))
        self.assertEqual(len(self.posts()), 2)
        self.assertEqual(self.cursor(pid)['pending'], {})

    def test_three_private_failures_warn_once_and_stop(self):
        pid = self.publication()
        self.private_failures['c1'] = 9
        self.page([self.comment('c1')])
        for unused in range(5):
            autoreply.run_once()
        self.assertEqual(len(self.posts()), 3)
        self.assertEqual(self.posts('/replies'), [])
        self.assertEqual(self.row('c1')['status'], 'failed')
        self.assertEqual(json.loads(self.row('c1')['note'])['private'], 3)
        self.assertEqual(len(registry.events(kind='autoreply_failed')), 1)
        self.assertEqual(self.cursor(pid)['pending'], {})

    def test_public_failure_retries_without_resending_private(self):
        pid = self.publication()
        self.public_failures['c1'] = 1
        self.page([self.comment('c1')])
        autoreply.run_once()
        self.assertEqual(self.row('c1')['status'], 'failed')
        self.page([])
        result = autoreply.run_once()
        self.assertEqual((result['sent'], result['public']), (0, 1))
        self.assertEqual(len(self.posts()), 1)
        self.assertEqual(len(self.posts('/replies')), 2)
        self.assertEqual(self.cursor(pid)['pending'], {})

    def test_three_public_failures_warn_without_resending_private(self):
        self.publication()
        self.public_failures['c1'] = 9
        self.page([self.comment('c1')])
        for unused in range(5):
            autoreply.run_once()
        self.assertEqual(len(self.posts()), 1)
        self.assertEqual(len(self.posts('/replies')), 3)
        self.assertEqual(registry.events(kind='autoreply_failed')[0]['data']['phase'], 'public')

    def test_api_error_payload_and_missing_message_id_are_failed(self):
        pid = self.publication()
        self.page([self.comment('c1')])
        original_api = self.api
        replies = iter([{'error': {'code': 190}}, {'recipient_id': 'viewer-c1'},
                        {'message_id': 'dm-c1'}])

        def broken_api(method, path, token, **kwargs):
            if method == 'POST' and path.endswith('/messages'):
                return next(replies)
            return original_api(method, path, token, **kwargs)

        with mock.patch.object(autoreply, '_request', side_effect=broken_api):
            self.assertEqual(autoreply.run_once()['failed'], 1)
            self.assertEqual(autoreply.run_once()['failed'], 1)
            self.assertEqual(self.row('c1')['status'], 'failed')
            self.assertEqual(autoreply.run_once()['sent'], 1)
        self.assertEqual(self.cursor(pid)['pending'], {})

    def test_no_access_warns_without_polling_or_consuming_cursor(self):
        pid = self.publication()
        with mock.patch.object(self.auth, 'token', return_value=None):
            autoreply.run_once()
            autoreply.run_once()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.cursor(pid), {})
        self.assertEqual(len(registry.events(kind='autoreply_failed')), 1)

    def test_legacy_sent_reply_is_never_sent_again(self):
        self.publication()
        registry.add_reply('c1', 'instagram', 'sent', note='old success')
        self.page([self.comment('c1')])
        autoreply.run_once()
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.posts('/replies'), [])

    def test_rate_budget_persists_and_deferred_work_is_not_lost(self):
        self.configure(autoreply_public=False)
        pid = self.publication()
        self.page([self.comment(f'c{index:02d}') for index in range(14)])
        self.assertEqual(autoreply.run_once()['sent'], 12)
        self.assertEqual(len(self.cursor(pid)['pending']), 2)
        self.page([])
        self.assertEqual(autoreply.run_once()['sent'], 0)
        common.set_now(common.now() + dt.timedelta(seconds=59))
        self.assertEqual(autoreply.run_once()['sent'], 0)
        common.set_now(common.now() + dt.timedelta(seconds=1))
        self.assertEqual(autoreply.run_once()['sent'], 2)
        self.assertEqual(self.cursor(pid)['pending'], {})
        self.assertEqual(len(self.posts()), 14)

    def test_public_and_failed_posts_share_budget_across_publications(self):
        self.configure(autoreply_per_minute=2)
        self.publication('one')
        self.publication('two')
        self.private_failures['c1'] = 1
        self.page([self.comment('c1')], suffix='one')
        self.page([self.comment('c2')], suffix='two')
        first = autoreply.run_once()
        self.assertEqual((first['failed'], first['sent'], first['public']), (1, 1, 0))
        self.assertEqual(len([call for call in self.calls if call['method'] == 'POST']), 2)
        common.set_now(common.now() + dt.timedelta(minutes=1))
        second = autoreply.run_once()
        self.assertEqual((second['sent'], second['public']), (1, 1))
        self.assertEqual(len(self.posts()), 3)
        common.set_now(common.now() + dt.timedelta(minutes=1))
        self.assertEqual(autoreply.run_once()['public'], 1)
        self.assertEqual(len(self.posts()), 3)

    def test_rate_budget_is_separate_for_each_account(self):
        self.configure(autoreply_public=False, autoreply_per_minute=1)
        self.account(id='other', platforms=self.card['platforms'])
        self.publication('one', account='miss')
        self.publication('two', account='other')
        self.page([self.comment('c1')], suffix='one')
        self.page([self.comment('c2')], suffix='two')
        self.assertEqual(autoreply.run_once()['sent'], 2)
        self.assertEqual(self.auth_calls, [('instagram', 'miss'), ('instagram', 'other')])

    def test_rate_config_cannot_exceed_meta_safe_cap(self):
        self.configure(autoreply_public=False, autoreply_per_minute=1000)
        self.publication()
        self.page([self.comment(f'c{index}') for index in range(13)])
        self.assertEqual(autoreply.run_once()['sent'], 12)

    def test_slow_poll_charges_actual_send_time(self):
        self.configure(autoreply_public=False, autoreply_per_minute=2)
        self.publication()
        self.page([self.comment('c1'), self.comment('c2')])
        start = common.now()
        original_api = self.api

        def slow_api(method, path, token, **kwargs):
            if method == 'GET':
                common.set_now(start + dt.timedelta(seconds=50))
            return original_api(method, path, token, **kwargs)

        with mock.patch.object(autoreply, '_request', side_effect=slow_api):
            self.assertEqual(autoreply.run_once()['sent'], 2)
        common.set_now(start + dt.timedelta(seconds=60))
        self.page([self.comment('c3')])
        self.assertEqual(autoreply.run_once()['sent'], 0)
        common.set_now(start + dt.timedelta(seconds=110))
        self.assertEqual(autoreply.run_once()['sent'], 1)

    def test_poll_failure_warning_after_three_and_queue_still_retries(self):
        pid = self.publication()
        self.private_failures['c1'] = 1
        self.page([self.comment('c1')])
        autoreply.run_once()
        self.pages[('media-one/comments', None)] = autoreply.APIError('offline')
        self.assertEqual(autoreply.run_once()['sent'], 1)
        autoreply.run_once()
        self.assertEqual(registry.events(kind='autoreply_failed'), [])
        autoreply.run_once()
        autoreply.run_once()
        self.assertEqual(len(registry.events(kind='autoreply_failed')), 1)
        self.assertEqual(self.cursor(pid)['pending'], {})

    def test_dry_run_only_journals_without_auth_network_or_cursor_changes(self):
        pid = self.publication()
        initial = {'timestamp': self.now, 'ids': ['old'], 'pending': {}}
        registry.kv_set(f'autoreply:cursor:{pid}', initial)
        self.page([self.comment('c1')])
        with mock.patch.dict(os.environ, {'NET_DRY_RUN': '1'}):
            self.assertEqual(autoreply.run_once()['dry_run'], 1)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.auth_calls, [])
        self.assertEqual(self.cursor(pid), initial)
        self.assertFalse(registry.replied('c1'))
        self.assertEqual(registry.events()[0]['kind'], 'autoreply_dry_run')

    def test_cli_dry_run_outputs_json_and_restores_environment(self):
        self.publication()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(autoreply.main(['--dry-run']), 0)
        self.assertEqual(json.loads(output.getvalue())['dry_run'], 1)
        self.assertNotIn('NET_DRY_RUN', os.environ)
        self.assertEqual(self.calls, [])

    def test_lock_prevents_parallel_polling(self):
        self.publication()
        with common.lock('autoreply'):
            self.assertTrue(autoreply.run_once()['locked'])
        self.assertEqual(self.calls, [])

    def test_facebook_http_boundary_uses_facebook_host_for_all_endpoints(self):
        self.configure(instagram_api_version='v24.0')
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'{"id":"ok","message_id":"ok"}'
        cases = [
            ('GET', 'media-one/comments', 'fake-user-secret',
             {'params': {'fields': autoreply.FIELDS, 'limit': 50, 'after': 'two'}}),
            ('POST', 'page-miss/messages', 'fake-page-secret',
             {'payload': {'recipient': {'comment_id': 'c1'}, 'message': {'text': 'Привет'}}}),
            ('POST', 'c1/replies', 'fake-user-secret', {'payload': {'message': autoreply.PUBLIC_TEXT}}),
        ]
        with mock.patch.object(urllib.request, 'urlopen', return_value=response) as opened:
            for method, path, token, kwargs in cases:
                with self.subTest(path=path):
                    REAL_REQUEST(method, path, token, api='facebook', api_version='v25.0', **kwargs)
                    request = opened.call_args.args[0]
                    self.assertEqual(request.full_url.split('?')[0], 'https://graph.facebook.com/v25.0/' + path)
                    self.assertEqual(request.get_method(), method)
                    self.assertEqual(request.get_header('Authorization'), 'Bearer ' + token)
                    self.assertNotIn(token, request.full_url)
                    if method == 'POST':
                        self.assertEqual(json.loads(request.data), kwargs['payload'])
                    else:
                        self.assertIn('after=two', request.full_url)
                        self.assertIn('limit=50', request.full_url)

    def test_facebook_http_boundary_rejects_bad_route_and_dry_run(self):
        with mock.patch.object(urllib.request, 'urlopen') as opened:
            for kwargs in ({'api': 'https://untrusted.test'},
                           {'api': 'facebook', 'api_version': 'v25.0/../../other'}):
                with self.subTest(kwargs=kwargs), self.assertRaises(autoreply.APIError):
                    REAL_REQUEST('GET', 'media/comments', 'fake-secret', **kwargs)
            with mock.patch.dict(os.environ, {'NET_DRY_RUN': '1'}), self.assertRaises(autoreply.APIError):
                REAL_REQUEST('POST', 'page-miss/messages', 'fake-page-secret', api='facebook',
                             payload={'recipient': {'comment_id': 'c1'}, 'message': {'text': 'Привет'}})
            opened.assert_not_called()

    def test_http_boundary_safe_headers_payload_errors_and_dry_run(self):
        # Exercise the real boundary with urlopen replaced; no network is reachable.
        self.publication()
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'{"message_id":"ok"}'
        request_function = REAL_REQUEST
        with mock.patch.object(urllib.request, 'urlopen', return_value=response) as opened:
            result = request_function('POST', '/ig-miss/messages', 'fake-secret', payload={'message': {'text': 'Привет'}})
            self.assertEqual(result['message_id'], 'ok')
            request = opened.call_args.args[0]
            self.assertEqual(request.full_url, 'https://graph.instagram.com/v25.0/ig-miss/messages')
            self.assertEqual(request.get_header('Authorization'), 'Bearer fake-secret')
            self.assertNotIn('fake-secret', request.full_url)
            self.assertEqual(json.loads(request.data)['message']['text'], 'Привет')
            self.assertEqual(opened.call_args.kwargs['timeout'], 30)
        error = urllib.error.HTTPError('https://fake/?access_token=fake-secret', 429, 'fake-secret', {}, None)
        with mock.patch.object(urllib.request, 'urlopen', side_effect=error):
            with self.assertRaises(autoreply.APIError) as raised:
                request_function('GET', 'media/comments', 'fake-secret')
            self.assertEqual(str(raised.exception), 'Instagram HTTP 429')
        with mock.patch.dict(os.environ, {'NET_DRY_RUN': '1'}), mock.patch.object(urllib.request, 'urlopen') as opened:
            with self.assertRaises(autoreply.APIError):
                request_function('GET', 'media/comments', 'fake-secret')
            opened.assert_not_called()

