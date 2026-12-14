"""No live credentials or provider requests. Exercise the real CLI and local attempt ledger."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
from unittest.mock import patch

from network import accounts, auth, cli, common, platforms
from network.tests.util import NetTest


class PublishLocal(NetTest):
    def setUp(self):
        super().setUp()
        self.slug = 'local-6be16964-43d6-4f02-a4ce-298d87fe6931'
        self.folder = common.OBR_JOBS / self.slug
        self.video = self.folder / 'delivery' / 'final.mp4'
        self.job = {'slug': self.slug, 'account': None, 'engine_profile': 'local', 'local_format': 'video',
                    'request': {}}
        common.write_json(self.folder / 'job.json', self.job)
        common.write_json(self.folder / 'status.json', {'state': 'completed'})
        common.write_json(self.video.parent / 'review.json', {'video_sha256': hashlib.sha256(b'movie').hexdigest()})
        self.video.write_bytes(b'movie')
        card = self.account(id='studio')
        card['platforms']['youtube'].update(enabled=True, channel_id='UCexample')
        card['platforms']['instagram'].update(enabled=True, user_id='12345')
        accounts.save([card])
        auth.save_token('youtube', 'studio', {'channel_id': 'UCexample', 'access_token': 'private-example'})
        auth.save_token('instagram', 'studio', {'user_id': '12345', 'api': 'facebook', 'access_token': 'private-example'})
        self.provider = self.enterContext(patch.object(platforms, 'get'))
        self.adapter = self.provider.return_value
        self.adapter.check_access.return_value = {'ok': True}
        self.adapter.publish.return_value = {'ok': True, 'remote_id': 'example', 'receipt': {'url': 'private-example'}}

    def invoke(self, *extra, platform='youtube', account='studio', slug=None, ok=True):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = cli.main(['publish-local', slug or self.slug, account, platform, '--title', 'Название', *extra])
        raw = stream.getvalue()
        self.assertNotIn('private-example', raw)
        self.assertEqual(code == 0, ok, raw)
        return json.loads(raw)

    def test_list_filters_trashed_without_contacting_providers(self):
        def slugs():
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(cli.main(['publish-local', 'list']), 0)
            return [job['slug'] for job in json.loads(stream.getvalue())['jobs']]
        self.assertEqual(slugs(), [self.slug])
        common.write_json(common.OBR_JOBS.parent / 'trash' / (self.slug + '.json'), {})
        self.assertEqual(slugs(), [])
        self.provider.assert_not_called()

    def test_preview_offline_and_both_gates_required(self):
        self.assertTrue(self.invoke()['dry_run'])
        self.invoke('--confirm', ok=False)
        with patch.dict(os.environ, NET_DRY_RUN='1'):
            self.invoke('--confirm', ok=False)
        with patch.dict(os.environ, NET_DRY_RUN='0'):
            self.assertTrue(self.invoke()['dry_run'])
            self.invoke('--conf', ok=False)
            common.set_running(False, 'test')
            self.invoke('--confirm', ok=False)
            common.set_running(True, 'test')
            self.invoke('--confirm', '--description', '#test ' * 31, platform='instagram', ok=False)
            with patch.dict(os.environ, NET_FAKE_PLATFORMS='1'):
                self.invoke('--confirm', ok=False)
        self.provider.assert_not_called()

    @patch.dict(os.environ, NET_DRY_RUN='0')
    def test_single_account_single_attempt_per_platform(self):
        def send(fmt, item, card, dry_run):
            self.assertFalse(dry_run)
            self.assertEqual(card['id'], 'studio')
            self.assertEqual(Path(item['video']).read_bytes(), b'movie')
            self.assertNotEqual(Path(item['video']), self.video)
            if fmt == 'shorts':
                self.assertEqual(item['privacy_status'], 'public')
                self.assertTrue(item['contains_synthetic_media'])
            else:
                self.assertEqual(fmt, 'reels')
                self.assertEqual(item['caption'], 'Название\n\nТекст')
            return {'ok': True, 'remote_id': fmt, 'receipt': {'token': 'private-example'}}
        self.adapter.publish.side_effect = send
        self.assertEqual(self.invoke('--confirm')['remote_id'], 'shorts')
        self.assertTrue(self.invoke('--confirm', '--description', 'Другой текст')['reused'])
        self.account(id='other')
        self.invoke('--confirm', account='other', platform='instagram', ok=False)
        self.assertEqual(self.invoke('--description', 'Текст', '--confirm', platform='instagram')['remote_id'], 'reels')
        self.assertEqual(self.adapter.publish.call_count, 2)

    @patch.dict(os.environ, NET_DRY_RUN='0')
    def test_unconfirmed_upload_is_never_retried(self):
        self.adapter.publish.side_effect = TimeoutError('private-example')
        self.assertIn('заблокирован', self.invoke('--confirm', ok=False)['error'])
        self.assertIn('заблокирован', self.invoke('--confirm', ok=False)['error'])
        self.adapter.publish.assert_called_once()

    @patch.dict(os.environ, NET_DRY_RUN='0')
    def test_wrong_channel_or_unverified_access_never_sends(self):
        self.adapter.check_access.return_value = {'ok': False}
        self.invoke('--confirm', ok=False)
        auth.save_token('youtube', 'studio', {'channel_id': 'UCother'})
        self.adapter.check_access.return_value = {'ok': True}
        self.invoke('--confirm', ok=False)
        auth.save_token('instagram', 'studio', {'user_id': '12345', 'api': 'instagram'})
        self.invoke('--confirm', platform='instagram', ok=False)
        self.adapter.check_access.assert_called_once()
        self.adapter.publish.assert_not_called()

    @patch.dict(os.environ, NET_DRY_RUN='0')
    def test_refuse_tampering_incomplete_removed_and_wrong_owner(self):
        self.invoke('--confirm', slug='../' + self.slug, ok=False)
        trash = common.OBR_JOBS.parent / 'trash' / (self.slug + '.json')
        common.write_json(trash, {})
        self.invoke('--confirm', ok=False)
        trash.unlink()
        common.write_json(self.folder / 'status.json', {'state': 'running'})
        self.invoke('--confirm', ok=False)
        common.write_json(self.folder / 'status.json', {'state': 'completed'})
        for data in ({'account': 'other'}, {'request': {'account': 'other'}}):
            common.write_json(self.folder / 'job.json', dict(self.job, **data))
            self.invoke('--confirm', ok=False)
        common.write_json(self.folder / 'job.json', self.job)
        self.video.write_bytes(b'changed')
        self.invoke('--confirm', ok=False)
        self.video.unlink()
        original = self.tmp / 'outside.mp4'
        original.write_bytes(b'movie')
        self.video.symlink_to(original)
        self.invoke('--confirm', ok=False)
        self.provider.assert_not_called()
