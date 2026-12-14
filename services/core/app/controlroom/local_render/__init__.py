"""Turn a script into a vertical narrated MP4. No service or account required."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import wave

import numpy as np

from .artwork import HEIGHT, WIDTH, _font, frames
from .speech import DEMO_TEXT, DEMO_TITLE, MAX_SCENES, MAX_TEXT, MOTIFS, RATE, narrate, plan


FPS = 30
MAX_TITLE = 100


def _check_video(path, nframes):
    raw = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(path)],
        capture_output=True, check=True, timeout=15,
    )
    streams = json.loads(raw.stdout)["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"), {})
    audio = next((s for s in streams if s["codec_type"] == "audio"), {})
    if not (video.get("codec_name") == "h264" and video.get("pix_fmt") == "yuv420p"
            and video.get("width") == WIDTH and video.get("height") == HEIGHT
            and int(video.get("nb_frames", 0)) == nframes
            and audio.get("codec_name") == "aac"
            and abs(float(audio.get("duration", 0)) - nframes / FPS) < 0.1):
        raise RuntimeError("У файла неверный размер, число кадров или длительность звука.")


def _encode(output, wav, images, *, height=HEIGHT, fps=FPS):
    # A pipe keeps disk use bounded independently of the uncompressed image sequence.
    args = [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{WIDTH}x{height}",
        "-framerate", str(fps), "-i", "pipe:0",
    ]
    if wav is not None:
        args += [
            "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
            "-af", "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
        ]
    args += [
        "-filter_threads", "2", "-c:v", "libx264", "-threads", "3",
        "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(output),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL) as encoder:
        watchdog = threading.Timer(600, encoder.kill)
        watchdog.daemon = True
        watchdog.start()
        try:
            for image in images:
                encoder.stdin.write(image.tobytes())
            encoder.stdin.close()
            if encoder.wait() != 0:
                raise RuntimeError("FFmpeg не смог собрать MP4.")
        except BrokenPipeError:
            raise RuntimeError("Сборка остановилась. Проверьте FFmpeg и свободное место.") from None
        finally:
            watchdog.cancel()
            if encoder.poll() is None:
                encoder.kill()


def render(workdir: Path, text: str, *, title: str = "", voice_id: str = "",
           progress=None, scenes: list[dict] | None = None) -> Path:
    """Render one job atomically. Only explicit voice_id enables a paid API call."""
    parts = plan(text, scenes)
    title = " ".join(title.split())
    if not title and not text.strip() and scenes is None:
        title = DEMO_TITLE
    if len(title) > MAX_TITLE:
        raise ValueError(f"Сократите заголовок до {MAX_TITLE} знаков.")
    send = progress or (lambda stage: None)
    voice_id = voice_id.strip()
    for tool in ("ffmpeg", "ffprobe", *([] if voice_id else ["espeak-ng"])):
        if not shutil.which(tool):
            raise RuntimeError(f"Для сборки нужен {tool}. Запустите установщик.")
    try:
        _font(32)
    except OSError:
        raise RuntimeError("Установите шрифты DejaVu Sans (fonts-dejavu-core).") from None
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    target = workdir / "final.mp4"
    with tempfile.TemporaryDirectory(dir=workdir, prefix=".render-") as scratch:
        send("Озвучка")
        pcm, starts = narrate(workdir, parts, voice_id)
        # Keep a readable final frame, even for very short scripts.
        nframes = math.ceil(max(1.5, starts[-1] + 0.33) * FPS)
        pcm = pcm.ljust(round(nframes * RATE / FPS) * 2, b"\x00")
        wav = Path(scratch) / "voice.wav"
        with wave.open(str(wav), "wb") as track:
            track.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            track.writeframes(pcm)
        send("Сборка ролика")
        output = Path(scratch) / "video.mp4"
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        _encode(output, wav, frames(parts, title, starts, samples, RATE, FPS, nframes))
        send("Проверка MP4")
        _check_video(output, nframes)
        output.replace(target)
    return target
