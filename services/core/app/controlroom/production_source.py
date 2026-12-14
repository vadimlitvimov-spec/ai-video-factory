"""Read the sound of one public video without browser profiles or user cookies."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .local_script import OrderError

LIMIT_SECONDS = 900
MAX_BYTES = 100 * 1024 * 1024


def model_name():
    name = os.getenv('VF_WHISPER_MODEL', 'base')
    if name not in {'tiny', 'base', 'small', 'medium'}:
        raise ValueError('Укажите модель Whisper tiny, base, small или medium.')
    return name


def _recognize(audio, language='auto'):
    import wave
    import numpy as np
    from faster_whisper import WhisperModel
    cache = Path(os.getenv('VF_MODEL_ROOT', '/var/lib/video-factory/models')) / 'whisper'
    cache.mkdir(parents=True, exist_ok=True)
    model = WhisperModel(model_name(), device='cpu', compute_type='int8',
                         cpu_threads=min(os.cpu_count() or 2, 4), download_root=str(cache))
    with wave.open(str(audio), 'rb') as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError('Ожидается монофоническая дорожка PCM 16 кГц.')
        samples = np.frombuffer(wav.readframes(16000 * LIMIT_SECONDS), dtype='<i2').astype('float32')
    # FFmpeg has already decoded and normalized this file. Avoid a second decoder.
    segments, _ = model.transcribe(samples / 32768.0, language=None if language == 'auto' else language,
                                   beam_size=3, vad_filter=True)
    return ' '.join(s.text.strip() for s in segments if s.text.strip())


def transcript(order, url, language='auto'):
    target = order / 'source' / 'transcript.txt'
    if target.is_file():
        return target.read_text(encoding='utf-8')
    from factory.contracts import youtube_url
    canonical, _ = youtube_url(url)
    target.parent.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            path = Path(temp)
            # Fixed output stem, single video, audio only. Never read yt-dlp user settings.
            subprocess.run([
                sys.executable, '-m', 'yt_dlp', '--ignore-config', '--no-playlist',
                '--no-warnings', '--quiet', '--retries', '1', '--socket-timeout', '20',
                '--max-filesize', str(MAX_BYTES), '--match-filter', f'!is_live & duration <= {LIMIT_SECONDS}',
                '--js-runtimes', 'node', '-f', 'bestaudio/best', '-o', 'input.%(ext)s', '--', canonical,
            ], cwd=path, stdin=subprocess.DEVNULL, capture_output=True, timeout=300, check=True)
            inputs = list(path.glob('input.*'))
            if len(inputs) != 1 or not 0 < inputs[0].stat().st_size <= MAX_BYTES:
                raise OrderError('Нужен открытый ролик YouTube до 15 минут и 100 МБ. Можно вставить текст.')
            wav = path / 'sound.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-protocol_whitelist', 'file,pipe',
                            '-i', str(inputs[0]), '-t', str(LIMIT_SECONDS), '-vn', '-ac', '1',
                            '-ar', '16000', str(wav)], timeout=150, check=True, capture_output=True)
            try:
                result = ' '.join(_recognize(wav, language).split())
            except Exception:
                raise OrderError('Не удалось запустить Whisper. Проверьте доступ к модели и свободное место.') from None
    except (OSError, subprocess.SubprocessError):
        raise OrderError('Не удалось получить звук YouTube. Проверьте доступность видео или вставьте текст.') from None
    if not result:
        raise OrderError('Whisper не нашёл речи. Выберите другой ролик или вставьте текст.')
    temp_text = target.with_suffix('.tmp')
    temp_text.write_text(result, encoding='utf-8')
    temp_text.replace(target)
    return result
