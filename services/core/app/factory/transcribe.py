"""Invoked only by the server's existing ASR environment, automatic language detection."""
import json
import sys
from pathlib import Path
from faster_whisper import WhisperModel

model = WhisperModel('small', device='cpu', compute_type='int8', cpu_threads=4)
segments, info = model.transcribe(sys.argv[1], beam_size=5, word_timestamps=True, vad_filter=False)
result = {'tool': 'faster-whisper', 'model': 'small', 'language': info.language,
          'human_verified': False, 'reference_prompt_used': False,
          'segments': [{'start': s.start, 'end': s.end, 'text': s.text,
                        'words': [{'start': w.start, 'end': w.end, 'text': w.word} for w in s.words or []]} for s in segments]}
Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False, indent=2))
