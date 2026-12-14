"""Only disposable fixtures, without external services or connected accounts."""
from pathlib import Path
import json
import wave

import pytest

from controlroom import production_qa as qa, production_source as source, production_setup as setup


def test_installed_dependencies_survive_repeated_setup(monkeypatch, tmp_path):
    seeds, root = tmp_path / 'image', tmp_path / 'volume'
    monkeypatch.setenv('VF_BUNDLED_STUDIOS', str(seeds))
    monkeypatch.setenv('VF_STUDIO_ROOT', str(root))
    monkeypatch.setenv('VF_STUDIOS', '1')
    monkeypatch.setattr(setup, '_browser_path', lambda: Path('/bin/sh'))
    for name in setup.STUDIOS.values():
        for rel in ('src/index.ts', 'node_modules/remotion/package.json', 'node_modules/@remotion/cli/remotion-cli.js'):
            path = seeds / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('starter')
    (root / 'skill-studio').mkdir(parents=True)
    setup.install_workspaces()
    assert set(setup.options()['studios']) == {'crab', 'kinetic'}
    custom = root / 'skill-studio/src/index.ts'
    custom.write_text('user edit')
    setup.install_workspaces()
    assert custom.read_text() == 'user edit'
    assert (seeds / 'skill-studio/src/index.ts').read_text() == 'starter'
    monkeypatch.setenv('VF_STUDIOS', '0')
    with pytest.raises(ValueError):
        setup.validate_request(dict(production=True, studio='kinetic'), 'video')
    with pytest.raises(ValueError):
        setup.validate_request(dict(production=False, transcribe=True), 'video')


def test_transcript_reuses_local_result_and_never_uses_cookies(monkeypatch, tmp_path):
    calls = []

    def fake(cmd, **kwargs):
        calls.append(cmd[0])
        if cmd[0] == 'ffmpeg':
            Path(cmd[-1]).touch()
            return
        assert '--ignore-config' in cmd and '--no-playlist' in cmd and '--max-filesize' in cmd
        assert not any('cookie' in part for part in cmd)
        assert cmd[-2] == '--'
        (kwargs['cwd'] / 'input.mp4').write_bytes(b'test')

    monkeypatch.setattr(source.subprocess, 'run', fake)
    monkeypatch.setattr(source, '_recognize', lambda path, language: 'Моя запись.' if language == 'ru' else '')
    url = 'https://www.youtube.com/watch?v=abcdefghijk'
    assert source.transcript(tmp_path, url, 'ru') == 'Моя запись.'
    assert source.transcript(tmp_path, url, 'ru') == 'Моя запись.'
    assert len(calls) == 2
    assert list((tmp_path / 'source').iterdir()) == [tmp_path / 'source/transcript.txt']


def test_whisper_receives_pcm_and_language(monkeypatch, tmp_path):
    from types import SimpleNamespace
    import faster_whisper

    class Model:
        def __init__(self, *args, **kwargs):
            assert kwargs['device'] == 'cpu'

        def transcribe(self, audio, language, **kwargs):
            assert language == 'ru' and len(audio) == 16000
            assert audio[0] == .5
            return [SimpleNamespace(text=' Привет! ')], None

    monkeypatch.setattr(faster_whisper, 'WhisperModel', Model)
    monkeypatch.setenv('VF_MODEL_ROOT', str(tmp_path))
    path = tmp_path / 'sound.wav'
    with wave.open(str(path), 'wb') as f:
        f.setparams((1, 2, 16000, 0, 'NONE', ''))
        f.writeframes(bytes([0, 64]) * 16000)
    assert source._recognize(path, 'ru') == 'Привет!'


def test_bad_streams_cannot_reach_delivery(monkeypatch, tmp_path):
    video = dict(codec_type='video', codec_name='h264', width=1080, height=1920, duration=2,
                 nb_frames=60, pix_fmt='yuv420p')
    audio = dict(codec_type='audio', codec_name='aac', duration=2)
    monkeypatch.setattr(qa.subprocess, 'check_output', lambda *a, **k: json.dumps(dict(streams=[video, audio])))
    data = {'-an': bytes(60 * 36 * 64), '-vn': bytes(32000)}
    monkeypatch.setattr(qa, '_decode', lambda path, flag, *args: data[flag])
    with pytest.raises(RuntimeError, match='пустые кадры'):
        qa.verify(tmp_path)
    data['-an'] = bytes([0, 200]) * (60 * 36 * 32)
    with pytest.raises(RuntimeError, match='озвучки'):
        qa.verify(tmp_path)
    data['-vn'] = bytes([0, 8]) * 16000
    assert qa.verify(tmp_path)['frames'] == 60
    audio['duration'] = 1.6
    with pytest.raises(RuntimeError, match='синхронизацию'):
        qa.verify(tmp_path)
