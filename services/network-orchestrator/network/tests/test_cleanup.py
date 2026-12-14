"""Cleanup safety with fake published orders; no systemd, network or real jobs."""
import contextlib
import datetime as dt
import io
import json
from pathlib import Path
import subprocess
from unittest import mock

from network import cleanup, common, registry
from network.tests import util


class Cleanup(util.NetTest):
    def setUp(self):
        super().setUp()
        self.systemd = mock.patch.object(
            cleanup.subprocess, 'run', return_value=subprocess.CompletedProcess([], 3, 'inactive\n', ''))
        self.run = self.systemd.start()
        self.addCleanup(self.systemd.stop)

    def release(self, kind='carousel', state='published', age=3, slug=None, rid=None):
        rid = rid or f'20261010-miss-{kind}'
        slug = slug or 'net-' + rid
        mode = 'carousel' if kind == 'carousel' else 'own-broll'
        registry.add_release({'id': rid, 'date': '2026-10-10', 'account': 'miss', 'kind': kind,
                              'state': state, 'slot_at': common.iso(), 'start_at': common.iso(),
                              'order_mode': mode, 'order_slug': slug})
        stamp = common.iso(common.now() - dt.timedelta(days=age))
        pub = registry.add_publication(rid, 'miss', 'instagram',
                                       'carousel' if kind == 'carousel' else 'reels',
                                       state='published', published_at=stamp, remote_id='fake-id',
                                       receipt={'ok': True}, word='подарок')
        base = common.CAROUSEL_JOBS if kind == 'carousel' else common.OBR_JOBS
        root = base / slug
        root.mkdir(parents=True, exist_ok=True)
        return rid, root, pub

    def files(self, root, paths):
        for name in paths:
            common.write_text(root / name, '1234567890')
        return [root / name for name in paths]

    def assert_kept(self, paths):
        for path in paths:
            self.assertEqual(path.read_text(), '1234567890', str(path))

    def test_carousel_removes_heavy_files_and_keeps_archive(self):
        rid, root, pub = self.release()
        keep = self.files(root, ['job.json', 'log.jsonl', 'slides.json', 'caption.md', 'report.md',
                                 'notes/gift.md', 'notes/network-brief.md', 'out/caption.md',
                                 'out/gift.md', 'out/slide-01.png', 'out/all-slides.jpg',
                                 'review/checks.json', 'media/insert.json', 'shots/page.json',
                                 'donor/speech.txt', 'donor/meta.json', 'agent/run.jsonl'])
        removed = self.files(root, ['out/slide-01.mp4', 'out/preview-all.mp4', 'build/s01/photo.png',
                                    'build/s01/index.html', 'review/preview/frame.png',
                                    'review/slide-01/frame.png', 'review/.stills-s01/frame.png',
                                    'shots/logo.png', 'media/insert.jpg', 'donor/frames/frame.jpg'])
        release_root = common.RELEASES / rid
        removed += self.files(release_root, ['media/instagram/slide.mp4', 'media/cover.jpg'])
        keep += self.files(release_root, ['receipt.json', 'caption.md', 'brief.md'])
        registry.add_stats(pub, {'views': 25}, age_hours=72)
        registry.add_reply('comment', 'instagram', 'sent', publication_id=pub)
        before = registry.get_publication(pub)
        planned = cleanup.plan()
        self.assertEqual(len(planned), 1)
        self.assertEqual(planned[0]['bytes'], 10 * len(removed))
        self.assertEqual({f['path'] for f in planned[0]['files']}, {str(p) for p in removed})
        self.assertTrue(all(p.exists() for p in removed))
        self.assertIsNone(registry.get_publication(pub)['cleaned_at'])
        self.run.assert_not_called()
        result = cleanup.apply()
        self.assertEqual(result, {'releases': 1, 'files': len(removed),
                                  'freed_gb': round(10 * len(removed) / 1024 ** 3, 6)})
        self.assertTrue(all(not p.exists() for p in removed))
        self.assertFalse((root / 'build').exists())
        self.assertFalse((release_root / 'media').exists())
        self.assert_kept(keep)
        after = registry.get_publication(pub)
        self.assertEqual(after['cleaned_at'], common.iso())
        for key in ('state', 'remote_id', 'receipt', 'word', 'published_at'):
            self.assertEqual(before[key], after[key])
        self.assertEqual(registry.stats(pub)[0]['metrics'], {'views': 25})
        self.assertTrue(registry.replied('comment'))
        self.assertEqual(registry.get_release(rid)['state'], 'published')
        self.assertEqual(registry.events(kind='cleanup_done')[0]['level'], 'info')
        self.assertEqual(cleanup.plan(), [])
        self.assertEqual(cleanup.apply(), {'releases': 0, 'files': 0, 'freed_gb': 0.0})

    def test_video_media_and_launcher_keep(self):
        rid, root, pub = self.release(kind='video')
        keep = self.files(root, ['job.json', 'log.jsonl', 'script/script.md', 'script/timing.json',
                                 'paid/voice.json', 'paid/avatar.json', 'paid/avatar/call.json',
                                 'delivery/review.json', 'delivery/report.md', 'agent/last-exit.json',
                                 'voice/alignment.json', 'voice/words.txt', 'avatar/request.json',
                                 'source/transcript.txt', 'source/metadata.json', 'review/checks.json',
                                 'qa/summary.json'])
        removed = self.files(root, ['renders/video.mp4', 'broll/renders/broll.mp4',
                                    'broll/assets/photo.png', 'broll/index.html', 'final/candidate.mp4',
                                    'final/cache/avatar/color.mkv', 'avatar/avatar-original.mp4',
                                    'voice/narration.mp3', 'voice/narration.wav', 'delivery/final.mp4',
                                    'delivery/final-x1.15.mp4', 'source/donor.mp4',
                                    'review/frames/frame.png', 'qa/sheet.jpg'])
        removed += self.files(common.RELEASES / rid, ['media/final.mp4'])
        result = cleanup.apply()
        self.assertEqual(result['releases'], 1)
        self.assertEqual(result['files'], len(removed))
        self.assertTrue(all(not p.exists() for p in removed))
        self.assert_kept(keep)
        self.assertIsNotNone(registry.get_publication(pub)['cleaned_at'])
        self.assertEqual(self.run.call_args.args[0],
                         ['systemctl', 'is-active', 'own-broll-net-' + rid])

    def test_recent_unpublished_and_foreign_never_clean(self):
        cases = [('recent', 'published', 1, None), ('held', 'held', 3, None),
                 ('failed', 'failed', 3, None), ('produced', 'produced', 3, None),
                 ('foreign', 'published', 3, 'ordinary-order')]
        kept = []
        for label, state, age, slug in cases:
            rid, root, pub = self.release(state=state, age=age, slug=slug, rid='release-' + label)
            kept += self.files(root, ['out/slide-01.mp4'])
            kept += self.files(common.RELEASES / rid, ['media/slide.mp4'])
        self.assertEqual(cleanup.plan(), [])
        self.assertEqual(cleanup.apply()['releases'], 0)
        self.assert_kept(kept)
        self.run.assert_not_called()

    def test_unresolved_publications_and_failed_never_clean(self):
        rid, root, pub = self.release(kind='video')
        media = self.files(root, ['delivery/final.mp4'])
        second = registry.add_publication(rid, 'miss', 'youtube', 'shorts')
        for state, attempts, next_try in [('pending', 0, None), ('publishing', 1, None),
                                          ('failed', 1, common.iso()), ('failed', 3, common.iso()),
                                          ('failed', 1, None), ('failed', 3, None)]:
            with self.subTest(state=state, attempts=attempts, next_try=next_try):
                registry.set_publication(second, state=state, attempts=attempts, next_try_at=next_try)
                self.assertEqual(cleanup.plan(), [])
                self.assertEqual(cleanup.apply()['releases'], 0)
                self.assert_kept(media)
        registry.set_publication(second, state='skipped', next_try_at=None)
        self.assertEqual(cleanup.apply()['releases'], 1)
        self.assertEqual(registry.get_publication(second)['cleaned_at'], common.iso())

    def test_skipped_is_resolved_but_failed_blocks_cleanup(self):
        rid, root, pub = self.release(kind='video')
        second = registry.add_publication(rid, 'miss', 'youtube', 'shorts', state='skipped')
        self.assertEqual(len(cleanup.plan()), 1)
        registry.set_publication(second, state='failed', attempts=1, next_try_at=common.iso())
        self.assertEqual(cleanup.plan(), [])
        # Owner 2026-12-07: even a final failed publication (next_try_at=None) keeps media until resolved
        registry.set_publication(second, next_try_at=None)
        self.assertEqual(cleanup.plan(), [])

    def test_shared_order_slug_blocks_cleanup_while_another_release_needs_it(self):
        rid1, root, pub1 = self.release(kind='video', rid='20261010-miss-video', slug='net-shared-order')
        media = self.files(root, ['delivery/final.mp4'])
        rid2 = '20261015-miss-video'
        registry.add_release({'id': rid2, 'date': '2026-10-15', 'account': 'miss', 'kind': 'video',
                              'state': 'ready', 'slot_at': common.iso(), 'start_at': common.iso(),
                              'order_mode': 'own-broll', 'order_slug': 'net-shared-order'})
        self.assertEqual(cleanup.plan(), [])
        self.assertEqual(cleanup.apply()['releases'], 0)
        self.assert_kept(media)
        # Published too recently -> still blocked
        registry.set_release(rid2, state='published')
        pub2 = registry.add_publication(rid2, 'miss', 'instagram', 'reels', state='published',
                                        published_at=common.iso(common.now() - dt.timedelta(days=1)))
        self.assertEqual(cleanup.plan(), [])
        # Failed second platform on other release -> still blocked
        pub2_yt = registry.add_publication(rid2, 'miss', 'youtube', 'shorts', state='failed',
                                           attempts=1, next_try_at=None)
        registry.set_publication(pub2, published_at=common.iso(common.now() - dt.timedelta(days=3)))
        self.assertEqual(cleanup.plan(), [])
        # Once the other release is fully done and past cutoff, both are eligible
        registry.set_publication(pub2_yt, state='skipped')
        self.assertEqual({x['release_id'] for x in cleanup.plan()}, {rid1, rid2})

    def test_future_slot_never_cleans(self):
        rid, root, pub = self.release(kind='video')
        registry.set_release(rid, slot_at=common.iso(common.now() + dt.timedelta(hours=1)))
        self.assertEqual(cleanup.plan(), [])
        self.assertEqual(cleanup.apply()['releases'], 0)

    def test_latest_publication_and_strict_age_boundary(self):
        rid, root, pub = self.release(kind='video')
        second = registry.add_publication(rid, 'miss', 'youtube', 'shorts', state='published',
                                         published_at=common.iso(common.now() - dt.timedelta(days=1)))
        self.assertEqual(cleanup.plan(), [])
        boundary = common.now() - dt.timedelta(days=2)
        registry.set_publication(second, published_at=common.iso(boundary))
        self.assertEqual(cleanup.plan(), [])
        registry.set_publication(second, published_at=common.iso(boundary - dt.timedelta(seconds=1)))
        self.assertEqual(len(cleanup.plan()), 1)
        common.write_json(common.CONFIG_FILE, {'cleanup_after_days': 4})
        self.assertEqual(cleanup.plan(), [])
        self.assertEqual(len(cleanup.plan(common.now() + dt.timedelta(days=3))), 1)

    def test_missing_and_invalid_publication_times(self):
        rid, root, pub = self.release()
        for stamp in (None, '', 'broken'):
            registry.set_publication(pub, published_at=stamp)
            self.assertEqual(cleanup.plan(), [])
        registry.set_publication(pub, state='skipped')
        self.assertEqual(cleanup.plan(), [])

    def test_no_publications_never_clean(self):
        registry.add_release({'id': 'empty-release', 'date': '2026-10-10', 'account': 'miss',
                              'kind': 'carousel', 'state': 'published', 'slot_at': common.iso(),
                              'start_at': common.iso(), 'order_mode': 'carousel', 'order_slug': 'net-empty'})
        self.assertEqual(cleanup.plan(), [])

    def test_links_outside_and_inside_are_never_followed(self):
        rid, root, pub = self.release()
        outside = self.tmp / 'outside'
        target = self.files(outside, ['movie.mp4', 'nested/photo.png'])
        (root / 'build').mkdir()
        (root / 'build' / 'external').symlink_to(outside, target_is_directory=True)
        (root / 'out').mkdir()
        (root / 'out' / 'link.mp4').symlink_to(target[0])
        (root / 'out' / 'broken.mp4').symlink_to(outside / 'missing.mp4')
        keep = self.files(root, ['notes/private.mp4'])
        (root / 'out' / 'internal.mp4').symlink_to(keep[0])
        (root / 'shots').symlink_to(outside, target_is_directory=True)
        media = common.RELEASES / rid / 'media'
        media.parent.mkdir(parents=True)
        media.symlink_to(outside, target_is_directory=True)
        self.files(root, ['build/own.png'])
        planned = cleanup.plan()
        self.assertEqual([f['path'] for f in planned[0]['files']], [str(root / 'build/own.png')])
        self.assertEqual(cleanup.apply()['files'], 1)
        self.assert_kept(target + keep)
        self.assertTrue((root / 'build/external').is_symlink())
        self.assertTrue((root / 'out/link.mp4').is_symlink())
        self.assertTrue(media.is_symlink())

    def test_order_or_release_root_symlink_blocks_whole_release(self):
        rid, root, pub = self.release()
        root.rmdir()
        outside = self.tmp / 'outside'
        kept = self.files(outside, ['out/slide.mp4'])
        root.symlink_to(outside, target_is_directory=True)
        self.assertEqual(cleanup.plan(), [])
        self.assertEqual(cleanup.apply()['releases'], 0)
        root.unlink()
        root.mkdir()
        self.files(root, ['out/slide.mp4'])
        common.RELEASES.mkdir(parents=True)
        (common.RELEASES / rid).symlink_to(outside, target_is_directory=True)
        self.assertEqual(cleanup.plan(), [])
        self.assert_kept(kept)

    def test_bad_slug_id_and_unknown_mode_block_cleanup(self):
        rid, root, pub = self.release()
        for slug in ('net-../outside', 'net-order/../../outside', '/net-absolute', 'net-', 'net-..'):
            registry.set_release(rid, order_slug=slug)
            self.assertEqual(cleanup.plan(), [])
        registry.set_release(rid, order_slug=root.name, order_mode='other')
        self.assertEqual(cleanup.plan(), [])
        release = registry.get_release(rid)
        release.update(id='../outside', order_mode='carousel')
        self.assertIsNone(cleanup._roots(release))

    def test_active_or_unavailable_unit_is_skipped(self):
        rid, root, pub = self.release()
        kept = self.files(root, ['out/slide.mp4'])
        for state in ('active', 'activating', 'reloading', 'deactivating'):
            self.run.return_value = subprocess.CompletedProcess([], 0, state + '\n', '')
            self.assertEqual(cleanup.apply()['releases'], 0)
        self.run.return_value = subprocess.CompletedProcess([], 1, '', 'unavailable')
        self.assertEqual(cleanup.apply()['releases'], 0)
        self.run.side_effect = FileNotFoundError()
        self.assertEqual(cleanup.apply()['releases'], 0)
        self.run.side_effect = subprocess.TimeoutExpired('systemctl', 10)
        self.assertEqual(cleanup.apply()['releases'], 0)
        self.assertIsNone(registry.get_publication(pub)['cleaned_at'])
        self.assert_kept(kept)
        self.run.side_effect = None
        self.run.return_value = subprocess.CompletedProcess([], 4, 'unknown\n', '')
        self.assertEqual(cleanup.apply()['releases'], 1)

    def test_replaced_parent_after_check_cannot_delete_external_file(self):
        rid, root, pub = self.release()
        path = self.files(root, ['out/movie.mp4'])[0]
        external = self.files(self.tmp / 'external', ['movie.mp4'])[0]
        real_safe = cleanup._safe

        def swapped(order, candidate):
            safe = real_safe(order, candidate)
            if candidate == path:
                path.unlink()
                path.parent.rmdir()
                path.parent.symlink_to(external.parent, target_is_directory=True)
            return safe

        with mock.patch.object(cleanup, '_safe', side_effect=swapped):
            self.assertEqual(cleanup._remove(root, path), (0, 0))
        self.assert_kept([external])

    def test_deletion_error_is_retryable_and_other_release_continues(self):
        rid, root, pub = self.release()
        media = self.files(root, ['out/a.mp4', 'out/b.mp4'])
        second, other, other_pub = self.release(rid='second-release')
        self.files(other, ['out/a.mp4'])
        original = cleanup._remove

        def fail(order, path, directory=False):
            if path == media[1]:
                raise PermissionError('fake')
            return original(order, path, directory)

        with mock.patch.object(cleanup, '_remove', side_effect=fail):
            summary = cleanup.apply()
        self.assertEqual((summary['releases'], summary['files']), (1, 2))
        self.assertIsNone(registry.get_publication(pub)['cleaned_at'])
        self.assertIsNotNone(registry.get_publication(other_pub)['cleaned_at'])
        self.assertEqual(len(registry.events(kind='cleanup_done')[0]['data']['errors']), 1)
        self.assertEqual(cleanup.apply()['files'], 1)
        self.assertEqual(cleanup.plan(), [])

    def test_locks_and_cli_preview(self):
        rid, root, pub = self.release()
        kept = self.files(root, ['out/movie.mp4'])
        for name in ('cleanup', 'tick'):
            with common.lock(name):
                self.assertEqual(cleanup.apply()['releases'], 0)
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(cleanup.main([]), 0)
        self.assertEqual(json.loads(stream.getvalue())[0]['release_id'], rid)
        self.assert_kept(kept)
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(cleanup.main(['--apply']), 0)
        self.assertEqual(json.loads(stream.getvalue())['releases'], 1)

    def test_apply_rechecks_registry_after_planning(self):
        rid, root, pub = self.release()
        kept = self.files(root, ['out/movie.mp4'])
        original = cleanup.plan

        def changed(clock):
            result = original(clock)
            registry.set_publication(pub, state='pending')
            return result

        with mock.patch.object(cleanup, 'plan', side_effect=changed):
            self.assertEqual(cleanup.apply()['releases'], 0)
        self.assert_kept(kept)
        self.assertIsNone(registry.get_publication(pub)['cleaned_at'])
        self.run.assert_not_called()

    def test_missing_media_can_be_marked_without_touching_text(self):
        rid, root, pub = self.release()
        keep = self.files(root, ['job.json', 'out/gift.md'])
        self.assertEqual(cleanup.plan()[0]['files'], [])
        self.assertEqual(cleanup.apply(), {'releases': 1, 'files': 0, 'freed_gb': 0.0})
        self.assert_kept(keep)
        self.assertEqual(cleanup.plan(), [])

    def test_explicit_clock_sets_cleaned_at_and_partial_markers(self):
        rid, root, pub = self.release(kind='video', age=1)
        second = registry.add_publication(rid, 'miss', 'youtube', 'shorts', state='skipped',
                                         cleaned_at=common.iso())
        future = common.now() + dt.timedelta(days=3)
        self.assertEqual(cleanup.apply(future)['releases'], 1)
        self.assertEqual(registry.get_publication(pub)['cleaned_at'], common.iso(future))
        self.assertEqual(registry.get_publication(second)['cleaned_at'], common.iso(future))
        self.assertEqual(cleanup.plan(future), [])


if __name__ == '__main__':
    import unittest
    unittest.main()
