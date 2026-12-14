"""Pure timing tests and opt-in offline integration with both real Remotion engines."""
import json
import os
import subprocess

from PIL import Image, ImageChops, ImageStat
import pytest

from controlroom import studio_render as studio


def test_frame_boundaries_follow_speech_and_hold_last_frame():
    parts = [('Один.', 'type'), ('Два.', 'orbit'), ('Три.', 'wave')]
    order = studio._timeline(parts, [0.0, .6, 1.07, 2.0], 'Счёт')
    assert order['frames'] == 70
    assert [s['start'] for s in order['scenes']] == [0, 18, 32]
    assert [s['duration'] for s in order['scenes']] == [18, 14, 38]
    assert [s['motif'] for s in order['scenes']] == ['type', 'orbit', 'wave']


def test_invalid_input_never_orders_voice(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, 'narrate', lambda *args: pytest.fail('Unexpected voice request'))
    with pytest.raises(ValueError):
        studio.render(tmp_path, 'Привет', studio='../elsewhere', voice_id='paid')
    with pytest.raises(ValueError):
        studio.render(tmp_path, '', scenes=[{'text':'Привет', 'motif':'../code'}], voice_id='paid')


def test_closely_spaced_phrases_and_untrusted_text():
    line = '</script> \u2028 {alert("x")} & \x60'
    parts = [(line, 'type')] * 64
    order = studio._timeline(parts, [i / 1000 for i in range(65)], line)
    assert json.loads(json.dumps(order))['scenes'][0]['line'] == line
    assert all(s['duration'] > 0 for s in order['scenes'])
    assert sum(s['duration'] for s in order['scenes']) == order['frames']


def frame_at(path, t):
    image = subprocess.check_output([
        'ffmpeg', '-v', 'error', '-nostdin', '-ss', str(t), '-i', str(path),
        '-frames:v', '1', '-vf', 'scale=216:384', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-',
    ], timeout=30)
    return Image.frombytes('RGB', (216,384), image)


@pytest.mark.skipif(os.getenv('VF_TEST_STUDIOS') != '1', reason='Requires the installed studios and Chromium')
@pytest.mark.parametrize('name', ['kinetic', 'crab'])
def test_narrated_studio_cut(tmp_path, name):
    updates = []
    output = studio.render(tmp_path, '', title='Текст и голос',
                           scenes=[{'text': 'Пишем текст.', 'motif': 'type'},
                                   {'text': 'Теперь озвучим.', 'motif': 'wave'}],
                           studio=name, progress=updates.append)
    assert output == tmp_path / 'final.mp4'
    assert updates == ['Озвучка', 'Сборка ролика', 'Проверка MP4']
    assert not list(tmp_path.glob('.studio-*'))
    streams = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(output)
    ], timeout=15))['streams']
    video = next(s for s in streams if s['codec_name'] == 'h264')
    sound = next(s for s in streams if s['codec_name'] == 'aac')
    assert (video['width'], video['height']) == (1080, 1920)
    assert abs(float(video['duration']) - float(sound['duration'])) < .1
    early = frame_at(output, .2)
    late = frame_at(output, float(video['duration'])-.4)
    for image in (early, late):
        assert ImageStat.Stat(image.convert('L')).stddev[0] > 10
    assert ImageStat.Stat(ImageChops.difference(early, late).convert('L')).mean[0] > 2
