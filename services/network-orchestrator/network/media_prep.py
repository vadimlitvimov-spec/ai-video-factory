"""Prepare local media for official publishing, without contacting either platform.

Owner 2026-10-12: carousel MP4 slides (4:5), Instagram Reels and YouTube Shorts
from the already accelerated final-x1.15 video. Preserve compliant files; only
repair technical incompatibilities. Platform limits and local choices: reports/media-prep.md.
"""
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from network import common, registry

FFPROBE = '/usr/bin/ffprobe'
FFMPEG = '/usr/bin/ffmpeg'
CACHE_VERSION = 1
CAROUSEL_MAX = 10
PROFILES = {
    'carousel': {'seconds': 60, 'bytes': 100_000_000, 'ratio': [4 / 5, 1.91], 'canvas': [1080, 1350]},
    'video': {'seconds': 180, 'bytes': 300_000_000, 'ratio': [0.01, 1], 'canvas': [1080, 1920]},
}


class PreparationError(ValueError):
    """A preparation failure with a short Russian explanation."""


def _run(args, timeout=120):
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise PreparationError(f'Подготовка: {Path(args[0]).name} не завершился за {timeout} с') from exc
    except OSError as exc:
        raise PreparationError(f'Подготовка: не удалось запустить {args[0]}: {exc}') from exc
    if result.returncode:
        raise PreparationError(f'Подготовка: {Path(args[0]).name} завершился с ошибкой: '
                               + result.stderr[-1600:].strip())
    return result.stdout


def _number(value):
    try:
        number = float(Fraction(str(value)))
        return number if math.isfinite(number) else 0
    except (ValueError, ZeroDivisionError):
        return 0


def _atoms(handle, start, end):
    """Read atom headers, never the full mdat or a byte-pattern false positive."""
    position = start
    while position + 8 <= end:
        handle.seek(position)
        size, kind = struct.unpack('>I4s', handle.read(8))
        header = 8
        if size == 1:
            data = handle.read(8)
            if len(data) != 8:
                return
            size = struct.unpack('>Q', data)[0]
            header = 16
        elif size == 0:
            size = end - position
        if size < header or position + size > end:
            return
        yield kind, position, position + header, position + size
        position += size


def _mp4_layout(path):
    with path.open('rb') as handle:
        atoms = list(_atoms(handle, 0, path.stat().st_size))
        types = [atom[0] for atom in atoms]
        faststart = b'ftyp' in types and b'moov' in types and b'mdat' in types
        faststart = faststart and types.index(b'moov') < types.index(b'mdat')
        edit_lists = False
        stack = [(a[2], a[3]) for a in atoms if a[0] == b'moov']
        while stack:
            start, end = stack.pop()
            for kind, _, payload, stop in _atoms(handle, start, end):
                if kind == b'elst':
                    edit_lists = True
                if kind in (b'trak', b'edts'):
                    stack.append((payload, stop))
        return faststart, edit_lists


def _probe(path):
    try:
        data = json.loads(_run([FFPROBE, '-v', 'error', '-show_streams',
                                '-show_format', '-of', 'json', str(path)]))
        videos = [s for s in data['streams'] if s.get('codec_type') == 'video'
                  and not s.get('disposition', {}).get('attached_pic')]
        audios = [s for s in data['streams'] if s.get('codec_type') == 'audio']
        if not videos:
            raise PreparationError(f'Нет видеодорожки: {path}')
        video = videos[0]
        duration = _number(video.get('duration') or data.get('format', {}).get('duration'))
        if ((duration <= 0 and video.get('codec_name') != 'png')
                or not video.get('width') or not video.get('height')):
            raise PreparationError(f'Не определены размер или длительность видео: {path}')
        faststart, edit_lists = _mp4_layout(path)
        return {'video': video, 'audio': audios[0] if audios else None,
                'videos': len(videos), 'audios': len(audios), 'duration': duration,
                'fps': _number(video.get('avg_frame_rate')), 'size': path.stat().st_size,
                'container': data.get('format', {}).get('format_name', ''),
                'faststart': faststart, 'edit_lists': edit_lists}
    except (OSError, KeyError, TypeError, json.JSONDecodeError, struct.error) as exc:
        raise PreparationError(f'Не удалось проверить видео {path}: {exc}') from exc


def _picture_ok(info, profile):
    """The video stream alone fits the platforms — then only the sound and the container may need work."""
    v = info['video']
    width, height = v['width'], v['height']
    sar = v.get('sample_aspect_ratio', '1:1')
    rotation = any(_number(s.get('rotation')) % 360 for s in v.get('side_data_list', []))
    low, high = profile['ratio']
    return (v.get('codec_name') == 'h264' and v.get('pix_fmt') == 'yuv420p'
            and v.get('field_order') in ('progressive', 'unknown', None)
            and width <= 1920 and width % 2 == 0 and height % 2 == 0
            and low <= width / height <= high and sar in ('1:1', 'N/A') and not rotation
            and 23 <= info['fps'] <= 60 and info['duration'] >= 3
            and info['size'] <= profile['bytes'] and 0 < _number(v.get('bit_rate')) <= 25_000_000
            and info['videos'] == 1)


def _compatible(info, profile):
    a = info['audio']
    return (_picture_ok(info, profile)
            and a is not None and a.get('codec_name') == 'aac'
            and 0 < _number(a.get('sample_rate')) <= 48000 and a.get('channels') in (1, 2)
            and 0 < _number(a.get('bit_rate')) <= 140_000
            and info['videos'] == 1 and info['audios'] == 1
            and 'mp4' in info['container'].split(',')
            and info['faststart'] and not info['edit_lists'])


def _signature(path):
    stat = path.stat()
    return {'path': str(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}


def _source(value, label):
    if not isinstance(value, (str, os.PathLike)) or not str(value):
        raise PreparationError(f'Не указан исходник: {label}')
    path = Path(value)
    if not path.is_absolute():
        raise PreparationError(f'Нужен абсолютный путь исходника: {label}: {path}')
    path = path.resolve()
    if not path.is_file() or not path.stat().st_size:
        raise PreparationError(f'Исходник отсутствует или пуст: {label}: {path}')
    return path


def _transcode(source, destination, info, profile):
    width, height = profile['canvas']
    fps = info['fps'] if 23 <= info['fps'] <= 60 else 30
    v = info['video']
    filters = []
    if v.get('field_order') not in ('progressive', 'unknown', None):
        filters.append('yadif')
    filters += [f'scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2',
                f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2', 'setsar=1']
    args = [FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(source)]
    if info['audio'] is None:
        args += ['-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000']
    args += ['-map', '0:v:0', '-map', '0:a:0' if info['audio'] else '1:a:0',
             '-vf', ','.join(filters), '-r', str(fps),
             '-c:v', 'libx264', '-profile:v', 'high', '-pix_fmt', 'yuv420p',
             '-preset', 'medium', '-crf', '20', '-maxrate', '8M', '-bufsize', '16M',
             '-flags', '+cgop', '-g', str(max(1, round(fps / 2))), '-bf', '2',
             '-threads', '2', '-c:a', 'aac', '-b:a', '128k', '-ar', '48000', '-ac', '2',
             '-af', 'apad', '-t', str(info['duration']), '-map_metadata', '-1',
             '-movflags', '+faststart', '-use_editlist', '0', '-f', 'mp4', str(destination)]
    _run(args, timeout=3600)


def _remux(source, destination, info):
    """Owner 28.10 «убери повторное сжатие»: the picture is copied as built; only the sound is re-encoded."""
    args = [FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(source)]
    if info['audio'] is None:
        args += ['-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=48000']
    args += ['-map', '0:v:0', '-map', '0:a:0' if info['audio'] else '1:a:0', '-c:v', 'copy',
             '-c:a', 'aac', '-b:a', '128k', '-ar', '48000', '-ac', '2',
             '-af', 'apad', '-t', str(info['duration']), '-map_metadata', '-1',
             '-movflags', '+faststart', '-use_editlist', '0', '-f', 'mp4', str(destination)]
    _run(args, timeout=600)


def _install(source, destination):
    try:
        os.link(source, destination)
    except OSError:
        shutil.copyfile(source, destination)


def _cached(source, destination, cache, recipe, build):
    fingerprint = {'source': _signature(source), 'recipe': recipe, 'version': CACHE_VERSION}
    previous = cache.get(destination.name, {})
    if not isinstance(previous, dict):
        previous = {}
    if destination.is_file() and previous.get('input') == fingerprint:
        if previous.get('output') == _signature(destination):
            return str(destination)
    fd, name = tempfile.mkstemp(prefix='.' + destination.stem + '-', suffix=destination.suffix,
                                dir=destination.parent)
    os.close(fd)
    temporary = Path(name)
    temporary.unlink()
    try:
        build(temporary)
        if _signature(source) != fingerprint['source']:
            raise PreparationError(f'Исходник изменился во время подготовки: {source}')
        if not temporary.is_file() or not temporary.stat().st_size:
            raise PreparationError(f'Не создан подготовленный файл: {destination}')
        os.replace(temporary, destination)
        cache[destination.name] = {'input': fingerprint, 'output': _signature(destination)}
        common.write_json(destination.parent / 'prepare.json', cache)
    finally:
        temporary.unlink(missing_ok=True)
    return str(destination)


def _video(source, destination, cache, kind):
    profile = PROFILES[kind]

    def build(temporary):
        info = _probe(source)
        if not 3 <= info['duration'] <= profile['seconds']:
            raise PreparationError(f'Видео {source.name}: длительность {info["duration"]:.3f} с; '
                                   f'допустимо 3–{profile["seconds"]} с, обрезка запрещена')
        if _compatible(info, profile):
            _install(source, temporary)
            return
        fits = lambda converted: (_compatible(converted, profile)
                                  and converted['duration'] <= profile['seconds'] + 0.05)
        if _picture_ok(info, profile):
            _remux(source, temporary, info)
            if fits(_probe(temporary)):
                return
            temporary.unlink(missing_ok=True)
        _transcode(source, temporary, info, profile)
        if not fits(_probe(temporary)):
            raise PreparationError(f'После кодирования видео не отвечает требованиям: {source.name}')

    return _cached(source, destination, cache, {'video': kind, 'profile': profile, 'remux': True}, build)


def _cover(source, destination, cache, seconds=None):
    def build(temporary):
        if seconds == 'jpeg':  # the mode's own cover (own-broll tools/video_cover.py, owner 2026-10-15)
            with source.open('rb') as handle:
                if handle.read(3) != b'\xff\xd8\xff':
                    raise PreparationError(f'Обложка Reels должна быть JPEG: {source}')
            if source.stat().st_size > 8_000_000:
                raise PreparationError('Обложка Reels больше 8 МБ')
            _install(source, temporary)
            return
        if seconds is None:
            info = _probe(source)
            if info['video'].get('codec_name') != 'png':
                raise PreparationError(f'Обложка карусели должна быть PNG: {source}')
            _install(source, temporary)
            return
        _run([FFMPEG, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
              '-ss', str(seconds), '-i', str(source), '-frames:v', '1', '-q:v', '2',
              '-threads', '1', '-update', '1', str(temporary)])
        if temporary.stat().st_size > 8_000_000:
            raise PreparationError('Обложка Reels больше 8 МБ')

    return _cached(source, destination, cache, {'cover_at': seconds}, build)


def _picture(source, destination, cache):
    """A carousel picture slide (owner 2026-10-28: the cover as a picture): JPEG 4:5…1.91:1, at most 8 MB."""
    def build(temporary):
        with source.open('rb') as handle:
            if handle.read(3) != b'\xff\xd8\xff':
                raise PreparationError(f'Картинка карусели должна быть JPEG: {source}')
        if source.stat().st_size > 8_000_000:
            raise PreparationError(f'Картинка карусели больше 8 МБ: {source.name}')
        try:
            stream = json.loads(_run([FFPROBE, '-v', 'error', '-show_streams', '-of', 'json', str(source)]))['streams'][0]
            width, height = int(stream['width']), int(stream['height'])
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise PreparationError(f'Не удалось проверить картинку {source}: {exc}') from exc
        low, high = PROFILES['carousel']['ratio']
        if not low - 0.01 <= width / height <= high:
            raise PreparationError(f'Картинка карусели {source.name}: {width}×{height}, нужно от 4:5 до 1,91:1')
        _install(source, temporary)

    return _cached(source, destination, cache, {'picture': 'carousel'}, build)


def prepare(release: dict, account: dict) -> dict:
    """Return CONTRACTS §6 paths; enabled platforms do not affect preparation.

    out.video is already ×1.15 (producer responsibility), never accelerated twice.
    out.slides contains ordered MP4 paths (a JPEG among them is a picture slide, the cover since 2026-10-28);
    the first sibling PNG is the carousel cover.
    """
    try:
        release_id = release.get('id', '')
        if not isinstance(release_id, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}', release_id):
            raise PreparationError('Некорректный id выпуска для подготовки файлов')
        kind = release.get('kind')
        if kind not in registry.FORMATS:
            raise PreparationError(f'Неизвестный вид выпуска: {kind}')
        out = release.get('out') or {}
        formats = {f'{platform}:{fmt}' for platform, fmt in registry.FORMATS[kind]}
        directory = common.RELEASES / release_id / 'media'
        result = {}
        if 'instagram:carousel' in formats:
            slides = out.get('slides')
            if not isinstance(slides, (list, tuple)) or not 2 <= len(slides) <= CAROUSEL_MAX:
                count = len(slides) if isinstance(slides, (list, tuple)) else 0
                raise PreparationError(f'Карусель: {count} слайдов; Instagram API допускает 2–{CAROUSEL_MAX}')
            sources = [_source(value, f'слайд {i}') for i, value in enumerate(slides, 1)]
            cover_source = _source(sources[0].with_suffix('.png'), 'первый PNG')
        else:
            sources = [_source(out.get('video'), 'ролик ×1.15')]
        directory.mkdir(parents=True, exist_ok=True)
        cache = common.read_json(directory / 'prepare.json', {})
        if not isinstance(cache, dict):
            cache = {}
        if 'instagram:carousel' in formats:
            items = [_picture(source, directory / f'slide-{i:02d}.jpg', cache)
                     if source.suffix.lower() in ('.jpg', '.jpeg') else
                     _video(source, directory / f'slide-{i:02d}.mp4', cache, 'carousel')
                     for i, source in enumerate(sources, 1)]
            cover = _cover(cover_source, directory / 'cover.png', cache)
            result['instagram:carousel'] = {'items': items, 'cover': cover}
        else:
            video = _video(sources[0], directory / 'video.mp4', cache, 'video')
            if 'instagram:reels' in formats:
                # own-broll's cover beside final-x1.15.mp4 (owner 2026-10-15); otherwise the frame at 1 s
                own = sources[0].with_name('cover.jpg')
                cover = (_cover(own, directory / 'cover.jpg', cache, 'jpeg') if own.is_file()
                         else _cover(Path(video), directory / 'cover.jpg', cache, 1))
                result['instagram:reels'] = {'video': video, 'cover': cover}
            if 'youtube:shorts' in formats:
                result['youtube:shorts'] = {'video': video}
        return result
    except PreparationError:
        raise
    except (OSError, TypeError, AttributeError) as exc:
        raise PreparationError(f'Не удалось подготовить файлы выпуска: {exc}') from exc
