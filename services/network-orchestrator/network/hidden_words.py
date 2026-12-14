"""Key words hidden in the reel (owner 2026-11-19 «ну давай затестим их все равно не будет видно»).

A creator's advice: ten key words of the niche as text in the video, moved «за жёлтую линию» — under Instagram's
caption, where the viewer does not read them. The API has no editor text objects, so the words are drawn into the
Instagram copy of the video only (media/video-ig.mp4); YouTube keeps the clean file. Small, half-transparent, at the
bottom behind the caption. Words: the short's YouTube tags first, then the niche words, at most `count`.
config.json hidden_words: false (or {"enabled": false}) switches it off. Never stops a release: any failure keeps
the prepared item as it was.
"""
import copy
import re
import subprocess
import textwrap
from pathlib import Path

from network import common

FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
NICHE = ('нейросети', 'ИИ', 'Claude', 'ChatGPT', 'искусственный интеллект', 'ИИ-инструменты', 'автоматизация',
         'промпты', 'нейросеть для работы', 'Claude Code')
DEFAULTS = {'enabled': True, 'count': 10, 'size': 26, 'alpha': 0.45, 'bottom': 80, 'line_chars': 58}


def settings(config=None):
    config = common.config() if config is None else config
    value = config.get('hidden_words', True)
    result = dict(DEFAULTS)
    if isinstance(value, dict):
        result.update(value)
    elif value is False:
        result['enabled'] = False
    return result


def words(prepared, count=10):
    tags = ((prepared or {}).get('youtube:shorts') or {}).get('tags') or []
    seen, result = set(), []
    for word in list(tags) + list(NICHE):
        if not isinstance(word, str):
            continue
        word = re.sub(r'[^\w\s.+-]', '', word, flags=re.UNICODE).strip()
        word = re.sub(r'\s+', ' ', word)
        if not word or len(word) > 30 or word.casefold() in seen:
            continue
        seen.add(word.casefold())
        result.append(word)
        if len(result) >= count:
            break
    return result


def _build(source, destination, text_file, options):
    alpha = float(options['alpha'])
    drawtext = (f"drawtext=fontfile={FONT}:textfile={text_file}:fontsize={int(options['size'])}"
                f":fontcolor=white@{alpha}:shadowcolor=black@{alpha}:shadowx=1:shadowy=1:line_spacing=6"
                f":x=(w-text_w)/2:y=h-text_h-{int(options['bottom'])}")
    args = ['/usr/bin/ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(source),
            '-map', '0:v:0', '-map', '0:a:0?', '-vf', drawtext,
            '-c:v', 'libx264', '-profile:v', 'high', '-pix_fmt', 'yuv420p', '-preset', 'medium', '-crf', '18',
            '-maxrate', '8M', '-bufsize', '16M', '-flags', '+cgop', '-g', '15', '-bf', '2', '-threads', '2',
            '-c:a', 'copy', '-map_metadata', '-1', '-movflags', '+faststart', '-f', 'mp4', str(destination)]
    subprocess.run(args, check=True, timeout=1800, capture_output=True)


def current(item, config=None):
    """With the switch off, a reel prepared earlier goes out from the clean file again (checked at the upload)."""
    try:
        video = Path(item.get('video') or '')
        if video.name == 'video-ig.mp4' and not settings(config)['enabled']:
            clean = video.with_name('video.mp4')
            if clean.is_file():
                item = {k: v for k, v in item.items() if k != 'hidden_words'}
                item['video'] = str(clean)
    except Exception:
        pass
    return item


def apply(release, prepared, config=None):
    """prepared with instagram:reels pointing at the copy with the words; unchanged when off or on any failure."""
    try:
        options = settings(config)
        item = (prepared or {}).get('instagram:reels')
        if not options['enabled'] or not isinstance(item, dict) or not item.get('video'):
            return prepared
        source = Path(item['video'])
        if not source.is_file() or source.name == 'video-ig.mp4':
            return prepared
        chosen = words(prepared, int(options['count']))
        if not chosen:
            return prepared
        text = '\n'.join(textwrap.wrap(' · '.join(chosen), int(options['line_chars'])))
        directory = source.parent
        text_file = directory / 'hidden-words.txt'
        common.write_text(text_file, text)
        from network import media_prep  # owns the cache of prepared files
        cache = common.read_json(directory / 'prepare.json', {})
        if not isinstance(cache, dict):
            cache = {}
        recipe = {'hidden_words': text, 'options': {k: options[k] for k in ('size', 'alpha', 'bottom')}}
        video = media_prep._cached(source, directory / 'video-ig.mp4', cache, recipe,
                                   lambda temporary: _build(source, temporary, text_file, options))
        result = copy.deepcopy(prepared)
        result['instagram:reels']['video'] = video
        result['instagram:reels']['hidden_words'] = chosen
        return result
    except Exception:
        return prepared
