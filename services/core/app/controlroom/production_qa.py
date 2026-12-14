"""Final decode test before a video becomes available for download or publication."""
import json
import subprocess

import numpy as np


def _decode(path, *args):
    return subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
                           *args, 'pipe:1'], check=True, capture_output=True, timeout=240).stdout


def verify(path):
    try:
        raw = subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams',
                                      '-of', 'json', str(path)], timeout=30)
        streams = json.loads(raw)['streams']
        v = next(s for s in streams if s['codec_type'] == 'video')
        a = next(s for s in streams if s['codec_type'] == 'audio')
        seconds = float(v['duration'])
        if (v['codec_name'] != 'h264' or a['codec_name'] != 'aac' or v['pix_fmt'] != 'yuv420p'
                or (v['width'], v['height']) != (1080, 1920) or not 1 <= seconds <= 182
                or abs(seconds - float(a['duration'])) > .15):
            raise RuntimeError('Проверьте размер видео, кодеки и синхронизацию дорожек.')
        # Decode the entire stream at reduced resolution. Compare with the declared frame count.
        raw = _decode(path, '-an', '-vf', 'scale=36:64:flags=area', '-pix_fmt', 'gray',
                      '-fps_mode', 'passthrough', '-f', 'rawvideo')
        frames = np.frombuffer(raw, dtype=np.uint8).reshape((-1, 36 * 64))
        if not len(frames) or len(frames) != int(v['nb_frames']):
            raise RuntimeError('Видеодорожка обрывается до последнего кадра.')
        flat = np.ptp(frames, axis=1) < 6
        # Allow a short fade at an edit, reject blank spans of a quarter second.
        run = max_run = 0
        for empty in flat:
            run = run + 1 if empty else 0
            max_run = max(max_run, run)
        if max_run * seconds / len(frames) >= .25:
            raise RuntimeError('В ролике остались пустые кадры. Проверьте графику.')
        pcm = np.frombuffer(_decode(path, '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le'),
                            dtype='<i2').astype('float32')
        if not len(pcm) or abs(len(pcm) / 8000 - seconds) > .25 or np.max(np.abs(pcm)) < 100:
            raise RuntimeError('Не удалось подтвердить наличие озвучки по всей длине дорожки.')
        return dict(frames=len(frames), seconds=round(seconds, 3), max_blank_run=max_run,
                    audio_peak=int(np.max(np.abs(pcm))))
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, StopIteration):
        raise RuntimeError('Не удалось полностью декодировать итоговое видео и звук.') from None
