"""Create the speech track and derive scene boundaries from the real audio."""
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import wave

import httpx
import numpy as np


RATE = 22050
MAX_DURATION = 180
MAX_TEXT = 1200
MAX_SCENES = 24
MOTIFS = ("orbit", "type", "wave", "layers", "bars", "play")
DEMO_TITLE = "От текста до видео"
DEMO_TEXT = (
    "Как получается короткое видео? Сначала пишем текст. Голос читает его по фразам. "
    "К каждой фразе добавляем титры и движение. Остаётся собрать всё в один ролик. "
    "Вот и результат!"
)


def plan(text, scenes=None):
    """Split for legibility. Keep words and sentence order, including punctuation."""
    if scenes is None:
        text = text.strip() or DEMO_TEXT
        scenes = [{"text": text}]
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= MAX_SCENES:
        raise ValueError(f"Нужно от 1 до {MAX_SCENES} сцен.")
    parts = []
    for scene in scenes:
        if not isinstance(scene, dict) or not isinstance(scene.get("text"), str):
            raise ValueError("Для каждой сцены нужен текст.")
        body = " ".join(scene["text"].split())
        if not any(c.isalnum() for c in body) or "\x00" in body:
            raise ValueError("Добавьте слова для озвучки.")
        if len(body) > MAX_TEXT:
            raise ValueError(f"Сократите текст до {MAX_TEXT} знаков.")
        motif = scene.get("motif")
        if motif is not None and motif not in MOTIFS:
            raise ValueError("Неизвестный тип графики.")
        for sentence in re.split(r"(?<=[.!?…])\s+", body):
            words = sentence.split()
            while words:
                cut = len(words)
                while cut > 1 and len(" ".join(words[:cut])) > 43:
                    cut -= 1
                if cut > 2 and (cut == len(words) - 1 or len(words[cut - 1]) <= 2):
                    cut -= 1
                line = " ".join(words[:cut])
                if len(line) > 43:
                    raise ValueError("Сократите длинные слова и уберите из озвучки ссылки.")
                parts.append((line, motif or MOTIFS[len(parts) % len(MOTIFS)]))
                words = words[cut:]
                if len(parts) > 64:
                    raise ValueError("Слишком много коротких фраз. Объедините их в предложения.")
    if len(" ".join(line for line, _ in parts)) > MAX_TEXT:
        raise ValueError(f"Сократите текст до {MAX_TEXT} знаков.")
    return parts


def _local(lines):
    chunks, starts = [], []
    count = 0
    language = "ru" if re.search("[А-Яа-яЁё]", " ".join(lines)) else "en-us"
    for line in lines:
        # Send as plain UTF-8 data, never as options, shell input or SSML.
        wav = subprocess.run(
            ["espeak-ng", "--stdin", "--stdout", "-b", "1", "-v", language, "-s", "162", "-z"],
            input=line.encode("utf-8"), capture_output=True, check=True, timeout=10,
        ).stdout
        with wave.open(io.BytesIO(wav), "rb") as sound:
            if (sound.getframerate(), sound.getsampwidth(), sound.getnchannels()) != (RATE, 2, 1):
                raise RuntimeError("Неподдерживаемый формат голоса eSpeak NG.")
            pcm = sound.readframes(RATE * MAX_DURATION)
        starts.append(count / RATE)
        silence = 0.21 if line.endswith((".", "!", "?", "…")) else 0.09
        chunks.extend((pcm, b"\x00\x00" * round(silence * RATE)))
        count += len(pcm) // 2 + round(silence * RATE)
        if count > MAX_DURATION * RATE:
            raise ValueError("Озвучка длиннее трёх минут. Сократите текст.")
    return b"".join(chunks), starts


def _paid_response(folder: Path, text: str, voice_id: str):
    """One explicit, non-retried billable request. A lost response requires human review."""
    key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if not key or key.startswith("your_"):
        raise ValueError("Для выбранного голоса нужен ключ ElevenLabs.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", voice_id):
        raise ValueError("Проверьте ID голоса ElevenLabs.")
    digest = hashlib.sha256(f"{voice_id}\n{text}".encode()).hexdigest()
    cached = folder / f"speech-{digest}.json"
    if cached.is_file():
        return json.loads(cached.read_bytes())
    marker = folder / ".eleven-request"
    try:
        with marker.open("x", encoding="ascii") as f:
            f.write(digest)
    except FileExistsError:
        raise RuntimeError("Запрос озвучки уже отправлен. Проверьте историю ElevenLabs.") from None
    try:
        with httpx.stream(
            "POST", f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
            headers={"xi-api-key": key},
            json={"model_id": "eleven_multilingual_v2", "text": text},
            timeout=90, follow_redirects=False, trust_env=False,
        ) as response:
            if response.status_code != 200:
                raise RuntimeError(f"ElevenLabs отклонил запрос (HTTP {response.status_code}).")
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw) > 8 * 1024 * 1024:
                    raise RuntimeError("Слишком большой ответ ElevenLabs.")
        pending = cached.with_suffix(".tmp")
        pending.write_bytes(raw)
        pending.replace(cached)
        return json.loads(raw)
    except (httpx.HTTPError, ValueError):
        raise RuntimeError("Нет подтверждения озвучки. Проверьте историю ElevenLabs.") from None


def _external(folder, lines, voice_id):
    body = " ".join(lines)
    data = _paid_response(folder, body, voice_id)
    try:
        audio = base64.b64decode(data["audio_base64"], validate=True)
        a = data["alignment"]
        if "".join(a["characters"]) != body:
            raise ValueError
        times = a["character_start_times_seconds"]
        pos, starts = 0, []
        for line in lines:
            starts.append(float(times[pos]))
            pos += len(line) + 1
        starts[0] = 0.0
    except (ValueError, KeyError, TypeError, IndexError):
        raise RuntimeError("ElevenLabs не прислал разметку фраз. Запрос сохранён.") from None
    pcm = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "mp3", "-i", "pipe:0",
         "-t", str(MAX_DURATION + 1), "-ar", str(RATE), "-ac", "1", "-f", "s16le", "pipe:1"],
        input=audio, capture_output=True, timeout=30, check=True,
    ).stdout
    return pcm, starts


def narrate(folder, parts, voice_id):
    lines = [text for text, _ in parts]
    pcm, starts = _external(folder, lines, voice_id) if voice_id else _local(lines)
    samples = np.frombuffer(pcm, dtype="<i2")
    if len(samples) > MAX_DURATION * RATE:
        raise ValueError("Озвучка длиннее трёх минут. Сократите текст.")
    if not len(samples) or np.max(np.abs(samples.astype(np.int32))) < 200:
        raise ValueError("Озвучка пустая. Проверьте текст и выбор голоса.")
    starts.append(len(samples) / RATE)
    if any(not math.isfinite(a) or a >= b for a, b in zip(starts, starts[1:])):
        raise RuntimeError("Неверные отметки времени озвучки.")
    return pcm, starts
