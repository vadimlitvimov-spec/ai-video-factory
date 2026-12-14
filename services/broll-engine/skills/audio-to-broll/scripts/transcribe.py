"""Word-level transcription for the voiceover.

The audio is decoded by ffmpeg into 16 kHz mono float32 and handed to
faster-whisper as a numpy array (its own PyAV decoder fails on some machines).

usage: python transcribe.py <audio> <out_dir> [--lang ru] [--model large-v3-turbo] [--ffmpeg ffmpeg]
writes: <out_dir>/words.json  {duration, segments:[{start,end,text,words:[{w,s,e}]}]}
        <out_dir>/words.txt   readable: one segment per line + word timings
"""
import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('audio')
    ap.add_argument('out_dir')
    ap.add_argument('--lang', default='ru')
    ap.add_argument('--model', default='large-v3-turbo')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    a = ap.parse_args()

    if a.audio.endswith('.f32'):  # already decoded by the caller: 16 kHz mono float32
        audio = np.fromfile(a.audio, dtype=np.float32)
    else:
        raw = subprocess.run([a.ffmpeg, '-hide_banner', '-loglevel', 'error', '-i', a.audio, '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'],
                             check=True, capture_output=True).stdout
        audio = np.frombuffer(raw, dtype=np.float32)
    model = WhisperModel(a.model, device='cpu', compute_type='int8')
    segs, info = model.transcribe(audio, language=a.lang, word_timestamps=True, beam_size=5, vad_filter=False)

    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    res = {'duration': round(len(audio) / 16000, 3), 'segments': []}
    lines = []
    for s in segs:
        words = [{'w': w.word.strip(), 's': round(w.start, 3), 'e': round(w.end, 3)} for w in s.words]
        res['segments'].append({'start': round(s.start, 3), 'end': round(s.end, 3), 'text': s.text.strip(), 'words': words})
        lines.append(f'[{s.start:6.2f}-{s.end:6.2f}] {s.text.strip()}')
        lines.append('    ' + ' | '.join(f"{w['w']} {w['s']:.2f}" for w in words))
    (out / 'words.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    (out / 'words.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f"duration {res['duration']:.2f}s, {len(res['segments'])} segments -> {out / 'words.txt'}")


if __name__ == '__main__':
    main()
