"""A video donor for the carousel mode (owner 2026-10-08: «доноров по каруселям очень мало, а по видео много, и там
можно русских доноров» — the trial on two Zhilnikov shorts: «получилось прямо сказать хорошо»).

    yt_fetch.py <youtube-url>   -> /srv/video-factory/projects/carousel-donors/yt-<id>/ (reused when already there)

meta.json (kind video, title, author, duration, description, views, likes, comments), video.mp4, transcript.json,
transcript.txt ([start–end] speech), speech.txt (the speech alone: the verbatim check compares slides with it),
sheet-NN.jpg (16 frames each, time stamped: what the donor shows on screen) and sheet.jpg (one overview for the critic).
The download is own B-roll's obr acquire (yt-dlp with the Factory's donor access), the speech its obr inspect
(faster-whisper of the Factory's ASR environment, language detected). Runs as factory under the Factory interpreter.
Prints one JSON object.
"""
import json
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

APP = Path('/opt/video-factory/app')
ALIGN_PY = '/srv/video-factory/projects/stage5/align-venv/bin/python'
YTDLP = '/srv/video-factory/projects/stage5/venv/bin/yt-dlp'
DONORS = Path('/srv/video-factory/projects/carousel-donors')
MAX_SECONDS = 900  # like own B-roll: a carousel takes the substance of a video up to 15 minutes
SHEET_FRAMES = 64  # 4 sheets of 4×4; one frame a second for a Short, evenly spread for a longer video
URL = re.compile(r'^https://(?:(?:www\.|m\.)?youtube\.com/(?:shorts/|live/|watch\?(?:[^#]*&)?v=)|youtu\.be/)'
                 r'([A-Za-z0-9_-]{11})(?:[/?&#].*)?$')


class Fail(Exception):
    pass


def video_id(url):
    m = URL.match((url or '').strip())
    return m.group(1) if m else None


def ffmpeg(*args, timeout=900):
    p = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-v', 'error', '-y', *args], capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode:
        raise Fail('ffmpeg: ' + p.stderr.strip()[-500:])


def download(vid, d):
    sys.path.insert(0, str(APP))
    from factory.donor_access import download_checked, runtime_args, session_args
    work = d / 'download'
    work.mkdir(exist_ok=True)
    url = f'https://www.youtube.com/watch?v={vid}'
    cancel = threading.Event()
    with session_args() as session:
        common = [YTDLP, '--ignore-config', '--no-playlist', '--socket-timeout', '20', '--retries', '0',
                  '--fragment-retries', '0', '--sleep-requests', '2'] + runtime_args() + session
        info = json.loads(download_checked(common + ['--skip-download', '--dump-single-json', url], work, 120, cancel))
        if info.get('id') != vid or info.get('is_live') or not 0 < (info.get('duration') or 0) <= MAX_SECONDS:
            raise Fail('Нужен завершённый ролик не длиннее 15 минут')
        download_checked(common + ['--max-filesize', '1G', '-f', 'bv*[height<=1920]+ba/b[height<=1920]',
                                   '--merge-output-format', 'mp4', '-o', str(d / 'video.mp4'), url], work, 900, cancel)
    if not (d / 'video.mp4').is_file():
        raise Fail('Ролик не скачался')
    shutil.rmtree(work, ignore_errors=True)
    return info


def speech(d):
    out = d / 'transcript.json'
    p = subprocess.run([ALIGN_PY, str(APP / 'factory' / 'transcribe.py'), str(d / 'video.mp4'), str(out)],
                       capture_output=True, text=True, timeout=1800)
    if p.returncode or not out.is_file():
        raise Fail('Распознавание речи не удалось: ' + (p.stderr or p.stdout).strip()[-400:])
    data = json.loads(out.read_text(encoding='utf-8'))
    segments = [s for s in data.get('segments') or [] if str(s.get('text', '')).strip()]
    (d / 'transcript.txt').write_text(''.join(f'[{s["start"]:.2f}–{s["end"]:.2f}] {s["text"].strip()}\n' for s in segments),
                                      encoding='utf-8')
    (d / 'speech.txt').write_text(' '.join(s['text'].strip() for s in segments) + '\n', encoding='utf-8')
    return data.get('language'), len(segments)


def sheets(d, duration):
    """Contact sheets with the time on every frame (as obr inspect): names, logos, prompts and screens the donor shows."""
    for old in d.glob('sheet*.jpg'):
        old.unlink()
    step = max(1.0, duration / SHEET_FRAMES)
    label = "drawtext=text='%{pts\\:hms}':fontcolor=white:fontsize=22:x=8:y=h-28:box=1:boxcolor=black@0.6"
    ffmpeg('-i', str(d / 'video.mp4'), '-vf', f'fps=1/{step:.3f},scale=320:-2,{label},tile=4x4:padding=4:margin=4:color=white',
           '-fps_mode', 'vfr', '-q:v', '3', str(d / 'sheet-%02d.jpg'))
    over = max(1.0, duration / 24)  # one overview of 24 frames: the critic's «picture 1»
    ffmpeg('-i', str(d / 'video.mp4'), '-vf', f'fps=1/{over:.3f},scale=240:-2,{label},tile=6x4:padding=4:margin=4:color=white',
           '-frames:v', '1', '-q:v', '3', str(d / 'sheet.jpg'))
    return sorted(p.name for p in d.glob('sheet-*.jpg'))


def fetch(url):
    vid = video_id(url)
    if not vid:
        raise Fail('Нужна ссылка на ролик YouTube: https://www.youtube.com/shorts/… или /watch?v=…')
    d = DONORS / f'yt-{vid}'
    if (d / 'meta.json').is_file() and (d / 'speech.txt').is_file() and (d / 'sheet.jpg').is_file():
        return {'ok': True, 'reused': True, 'dir': str(d), **json.loads((d / 'meta.json').read_text(encoding='utf-8'))}
    d.mkdir(parents=True, exist_ok=True)
    info = download(vid, d)
    language, segments = speech(d)
    if not segments:
        raise Fail('В ролике не распознано речи — карусель строится по тому, что говорит донор')
    duration = round(float(info.get('duration') or 0), 2)
    meta = {'kind': 'video', 'id': vid, 'url': f'https://www.youtube.com/watch?v={vid}', 'title': info.get('title'),
            'author': info.get('channel') or info.get('uploader'), 'channel_id': info.get('channel_id'),
            'duration': duration, 'upload_date': info.get('upload_date'), 'description': info.get('description'),
            'views': info.get('view_count'), 'likes': info.get('like_count'), 'comments': info.get('comment_count'),
            'language': language, 'segments': segments, 'sheets': sheets(d, duration), 'video': str(d / 'video.mp4')}
    (d / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'ok': True, 'reused': False, 'dir': str(d), **meta}


def main():
    try:
        if len(sys.argv) != 2:
            raise Fail('yt_fetch.py <youtube-url>')
        result = fetch(sys.argv[1])
        code = 0
    except Exception as e:  # DownloadFailure and friends: one JSON line for crs, never a traceback with paths
        result, code = {'ok': False, 'error': f'{type(e).__name__}: {e}'[:800]}, 1
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(code)


if __name__ == '__main__':
    main()
