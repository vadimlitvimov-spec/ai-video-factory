"""Local ffmpeg fixtures exercise preparation; no platform calls or real orders."""
import json
import os
import shutil
import struct
import subprocess
from pathlib import Path
from unittest.mock import patch

from network import common, media_prep
from network.tests import util


class MediaPrep(util.NetTest):
    def setUp(self):
        super().setUp()
        self.card = self.account()
        self.sources = common.OBR_JOBS / 'fixtures'
        self.sources.mkdir()
        self.serial = 0

    def command(self, args):
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def video(self, *, codec='libx264', audio=True, faststart=True, fps=30,
              duration=3, size='96x120', suffix='.mp4', editlist=False, audio_codec='aac'):
        self.serial += 1
        path = self.sources / f'fixture-{self.serial}{suffix}'
        args = [media_prep.FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                '-f', 'lavfi', '-i', f'testsrc=size={size}:rate={fps}']
        if audio:
            args += ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000']
        args += ['-t', str(duration), '-map', '0:v:0']
        if audio:
            args += ['-map', '1:a:0', '-c:a', audio_codec, '-b:a', '128k', '-ac', '2']
        args += ['-c:v', codec, '-pix_fmt', 'yuv420p', '-threads', '1']
        if codec == 'libx264':
            args += ['-profile:v', 'high', '-flags', '+cgop', '-g', '15']
        args += ['-use_editlist', '1' if editlist else '0']
        if faststart:
            args += ['-movflags', '+faststart']
        self.command([*args, str(path)])
        return path

    def png(self, path):
        self.command([media_prep.FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                      '-f', 'lavfi', '-i', 'color=c=red:size=96x120', '-frames:v', '1',
                      '-threads', '1', '-update', '1', str(path)])
        return path

    def release(self, path, kind='video'):
        out = {'video': str(path)}
        if kind == 'carousel':
            second = path.with_name('second.mp4')
            shutil.copyfile(path, second)
            self.png(path.with_suffix('.png'))
            out = {'slides': [str(second), str(path)]}
            self.png(second.with_suffix('.png'))
        return {'id': f'20261013-miss-{kind}', 'kind': kind, 'out': out}

    def prepared_video(self, release):
        result = media_prep.prepare(release, self.card)
        return Path(result['instagram:reels']['video'])

    def test_compliant_file_keeps_bytes_and_no_encoder(self):
        source = self.video(size='90x160')
        with patch.object(media_prep, '_transcode', side_effect=AssertionError('unexpected encoding')):
            result = media_prep.prepare(self.release(source), self.card)
        destination = Path(result['instagram:reels']['video'])
        self.assertEqual(source.read_bytes(), destination.read_bytes())
        self.assertEqual(set(result), {'instagram:reels', 'youtube:shorts'})
        self.assertEqual(result['youtube:shorts']['video'], str(destination))
        self.assertTrue(str(destination).startswith(str(common.RELEASES)))
        cover = Path(result['instagram:reels']['cover'])
        self.assertEqual(cover.suffix, '.jpg')
        raw = json.loads(self.command([media_prep.FFPROBE, '-v', 'error', '-show_streams',
                                      '-of', 'json', str(cover)]))
        self.assertEqual(raw['streams'][0]['codec_name'], 'mjpeg')
        self.assertEqual(raw['streams'][0]['width'], 90)

    def test_carousel_picture_cover_kept_as_jpeg(self):
        source = self.video(size='96x120')
        release = self.release(source, 'carousel')
        first = Path(release['out']['slides'][0])
        picture = first.with_suffix('.jpg')
        self.command([media_prep.FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                      '-i', str(first.with_suffix('.png')), '-q:v', '2', str(picture)])
        release['out']['slides'][0] = str(picture)
        items = media_prep.prepare(release, self.card)['instagram:carousel']['items']
        self.assertEqual(Path(items[0]).name, 'slide-01.jpg')
        self.assertEqual(Path(items[0]).read_bytes(), picture.read_bytes())
        self.assertEqual(Path(items[1]).name, 'slide-02.mp4')
        wide = self.sources / 'wide.jpg'
        self.command([media_prep.FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                      '-f', 'lavfi', '-i', 'color=c=red:size=100x300', '-frames:v', '1', str(wide)])
        self.png(wide.with_suffix('.png'))
        release['out']['slides'][0] = str(wide)
        with self.assertRaisesRegex(media_prep.PreparationError, 'от 4:5'):
            media_prep.prepare(release, self.card)

    def test_own_cover_beside_video_is_used(self):
        source = self.video(size='90x160')
        own = source.with_name('cover.jpg')
        self.command([media_prep.FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                      '-f', 'lavfi', '-i', 'color=c=blue:size=90x160', '-frames:v', '1',
                      '-threads', '1', '-update', '1', str(own)])
        result = media_prep.prepare(self.release(source), self.card)
        self.assertEqual(Path(result['instagram:reels']['cover']).read_bytes(), own.read_bytes())
        own.write_bytes(b'not a jpeg')
        with self.assertRaises(media_prep.PreparationError):
            media_prep.prepare(self.release(source), self.card)

    def test_carousel_order_and_first_png(self):
        first = self.video()
        release = self.release(first, 'carousel')
        with patch.object(media_prep, '_transcode', side_effect=AssertionError('unexpected encoding')):
            result = media_prep.prepare(release, self.card)
        self.assertEqual(set(result), {'instagram:carousel'})
        item = result['instagram:carousel']
        self.assertEqual([Path(p).name for p in item['items']], ['slide-01.mp4', 'slide-02.mp4'])
        self.assertEqual(Path(item['items'][0]).read_bytes(), Path(release['out']['slides'][0]).read_bytes())
        self.assertEqual(Path(item['cover']).read_bytes(),
                         Path(release['out']['slides'][0]).with_suffix('.png').read_bytes())

    def prepared_checked(self, source):
        destination = self.prepared_video(self.release(source))
        info = media_prep._probe(destination)
        self.assertTrue(media_prep._compatible(info, media_prep.PROFILES['video']))
        self.assertEqual(info['video']['profile'], 'High')
        self.assertTrue(info['faststart'])
        self.assertFalse(info['edit_lists'])
        self.assertAlmostEqual(info['duration'], 3, delta=0.15)
        return info

    def test_incompatible_picture_is_encoded_and_verified(self):
        for changes in ({'codec': 'mpeg4'}, {'fps': 10}, {'size': '160x90'}):
            with self.subTest(changes=changes):
                source = self.video(**changes)
                with patch.object(media_prep, '_transcode', wraps=media_prep._transcode) as encode, \
                        patch.object(media_prep, '_remux', side_effect=AssertionError('picture must be encoded')):
                    self.prepared_checked(source)
                self.assertEqual(encode.call_count, 1)

    def test_fine_picture_is_copied_and_only_sound_encoded(self):
        # owner 28.10 «убери повторное сжатие»: the built picture reaches the platforms untouched
        for changes in ({'faststart': False}, {'audio': False}, {'editlist': True},
                        {'audio_codec': 'pcm_s16le', 'suffix': '.mov'}):
            with self.subTest(changes=changes):
                source = self.video(**changes)
                with patch.object(media_prep, '_remux', wraps=media_prep._remux) as remux, \
                        patch.object(media_prep, '_transcode', side_effect=AssertionError('picture re-encoded')):
                    info = self.prepared_checked(source)
                self.assertEqual(remux.call_count, 1)
                original = media_prep._probe(source)['video']
                self.assertEqual((info['video']['width'], info['video']['height'], info['video']['nb_frames']),
                                 (original['width'], original['height'], original['nb_frames']))

    def test_loud_sound_alone_is_re_encoded(self):
        # the real case: final-x1.15.mp4 carries AAC ~198 kbit/s, over the 140 kbit/s limit
        source = self.video()
        loud = source.with_name('loud.mp4')
        self.command([media_prep.FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(source),
                      '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k', '-movflags', '+faststart', str(loud)])
        self.assertFalse(media_prep._compatible(media_prep._probe(loud), media_prep.PROFILES['video']))
        with patch.object(media_prep, '_transcode', side_effect=AssertionError('picture re-encoded')):
            self.prepared_checked(loud)

    def test_failed_remux_falls_back_to_encoding(self):
        source = self.video(faststart=False)
        with patch.object(media_prep, '_remux', side_effect=lambda s, d, i: shutil.copyfile(s, d)), \
                patch.object(media_prep, '_transcode', wraps=media_prep._transcode) as encode:
            self.prepared_checked(source)
        self.assertEqual(encode.call_count, 1)

    def test_silent_carousel_gets_aac(self):
        source = self.video(audio=False)
        with patch.object(media_prep, '_remux', wraps=media_prep._remux) as remux:
            result = media_prep.prepare(self.release(source, 'carousel'), self.card)
        self.assertEqual(remux.call_count, 2)
        for path in result['instagram:carousel']['items']:
            info = media_prep._probe(Path(path))
            self.assertEqual(info['audio']['codec_name'], 'aac')
            self.assertEqual((info['video']['width'], info['video']['height']), (96, 120))

    def test_repeat_does_no_subprocess_work(self):
        release = self.release(self.video(audio=False))
        result = media_prep.prepare(release, self.card)
        before = {p: Path(p).stat().st_mtime_ns for p in
                  (result['instagram:reels']['video'], result['instagram:reels']['cover'])}
        with patch.object(media_prep, '_run', side_effect=AssertionError('cache must skip work')):
            self.assertEqual(media_prep.prepare(release, self.card), result)
        self.assertEqual(before, {p: Path(p).stat().st_mtime_ns for p in before})

    def test_source_mtime_and_size_invalidate_cache(self):
        source = self.video(audio=False)
        release = self.release(source)
        self.prepared_video(release)
        stat = source.stat()
        os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        with patch.object(media_prep, '_remux', wraps=media_prep._remux) as encode:
            self.prepared_video(release)
        self.assertEqual(encode.call_count, 1)
        stat = source.stat()
        with source.open('ab') as handle:
            handle.write(struct.pack('>I4s', 8, b'free'))
        os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with patch.object(media_prep, '_remux', wraps=media_prep._remux) as encode:
            self.prepared_video(release)
        self.assertEqual(encode.call_count, 1)

    def test_missing_output_is_rebuilt(self):
        release = self.release(self.video(audio=False))
        self.prepared_video(release).unlink()
        with patch.object(media_prep, '_remux', wraps=media_prep._remux) as encode:
            self.prepared_video(release)
        self.assertEqual(encode.call_count, 1)

    def test_link_failure_falls_back_to_copy(self):
        source = self.video()
        with patch.object(media_prep.os, 'link', side_effect=OSError('cross device')):
            destination = self.prepared_video(self.release(source))
        self.assertEqual(source.read_bytes(), destination.read_bytes())
        self.assertNotEqual(source.stat().st_ino, destination.stat().st_ino)

    def test_carousel_limits_fail_before_processing(self):
        for count in (0, 1, 11, 20):
            release = {'id': 'limit-test', 'kind': 'carousel', 'out': {'slides': ['/missing.mp4'] * count}}
            with self.subTest(count=count), patch.object(media_prep, '_run') as run:
                with self.assertRaisesRegex(media_prep.PreparationError, 'допускает 2–10'):
                    media_prep.prepare(release, self.card)
                run.assert_not_called()

    def test_duration_limits_are_not_silently_trimmed(self):
        source = self.video(duration=2)
        with self.assertRaisesRegex(media_prep.PreparationError, 'длительность'):
            self.prepared_video(self.release(source))
        info = media_prep._probe(self.video())
        for kind, seconds in (('video', 180.01), ('carousel', 60.01)):
            with self.subTest(kind=kind), patch.object(media_prep, '_probe', return_value={**info, 'duration': seconds}):
                with self.assertRaisesRegex(media_prep.PreparationError, 'обрезка запрещена'):
                    media_prep._video(source, common.DATA / 'over.mp4', {}, kind)

    def test_bad_paths_and_missing_cover_have_russian_errors(self):
        for release, message in (
                ({'id': '../escape', 'kind': 'video'}, 'id выпуска'),
                ({'id': 'test', 'kind': 'unknown'}, 'Неизвестный'),
                ({'id': 'test', 'kind': 'video', 'out': {'video': 'relative.mp4'}}, 'абсолютный'),
                ({'id': 'test', 'kind': 'video', 'out': {'video': str(self.sources / 'missing')}}, 'отсутствует')):
            with self.subTest(message=message), self.assertRaisesRegex(media_prep.PreparationError, message):
                media_prep.prepare(release, self.card)
        release = self.release(self.video(), 'carousel')
        Path(release['out']['slides'][0]).with_suffix('.png').unlink()
        with self.assertRaisesRegex(media_prep.PreparationError, 'первый PNG'):
            media_prep.prepare(release, self.card)

    def test_failed_encoder_does_not_cache_partial_result(self):
        source = self.video(audio=False)
        release = self.release(source)
        def fail(src, dst, info):
            dst.write_bytes(b'partial')
            raise media_prep.PreparationError('Тестовый сбой')
        with patch.object(media_prep, '_remux', side_effect=fail):
            with self.assertRaisesRegex(media_prep.PreparationError, 'Тестовый'):
                media_prep.prepare(release, self.card)
        directory = common.RELEASES / release['id'] / 'media'
        self.assertEqual(list(directory.iterdir()), [])

    def test_atom_parser_ignores_moov_bytes_inside_mdat(self):
        path = self.sources / 'atoms.mp4'
        def atom(kind, payload=b''):
            return struct.pack('>I4s', 8 + len(payload), kind) + payload
        path.write_bytes(atom(b'ftyp') + atom(b'mdat', b'moov') + atom(b'moov'))
        self.assertFalse(media_prep._mp4_layout(path)[0])
        path.write_bytes(atom(b'ftyp') + atom(b'moov') + atom(b'mdat'))
        self.assertTrue(media_prep._mp4_layout(path)[0])
