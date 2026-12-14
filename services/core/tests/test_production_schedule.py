"""Portable scheduling tests. Real SQLite, isolated stores and no workers or network."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timezone
import json
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest

from controlroom import local_jobs, production_schedule as schedule, production_setup
from network import accounts, common


@pytest.fixture
def env(tmp_path, monkeypatch):
    net = tmp_path / 'network'
    net.mkdir()
    monkeypatch.setattr(common, 'DATA', net)
    monkeypatch.setattr(common, 'ACCOUNTS_FILE', net / 'accounts.json')
    monkeypatch.setenv('VF_LOCAL_MODE', '1')
    monkeypatch.setenv('VF_STUDIO_ROOT', str(tmp_path / 'studios'))
    for key in ('OPENAI_API_KEY', 'OPENAI_MODEL', 'ELEVENLABS_API_KEY'):
        monkeypatch.delenv(key, raising=False)
    env = SimpleNamespace(now=datetime(2031, 1, 2, 8, 59, tzinfo=timezone.utc), launches=[])
    monkeypatch.setattr(schedule, '_clock', lambda: env.now)
    monkeypatch.setattr(local_jobs, '_launch', env.launches.append)
    if os.name == 'nt':
        monkeypatch.setattr(local_jobs, '_lock', lambda path: nullcontext())
    video = schedule.OwnBrollStore(tmp_path / 'video')
    carousel = schedule.CarouselStore(tmp_path / 'carousel')
    video.root.mkdir()
    carousel.root.mkdir()
    monkeypatch.setattr(schedule, 'OwnBrollStore', lambda: video)
    monkeypatch.setattr(schedule, 'CarouselStore', lambda: carousel)
    env.video = video
    return env


def item(**overrides):
    data = dict(at='2031-01-02T12:00:00+03:00', client_id=str(uuid4()), kind='video',
                request={'text': 'Текст для проверки', 'title': 'Тест'}, confirm_paid=False)
    return dict(data, **overrides)


def due(env):
    env.now = env.now.replace(hour=9, minute=0)


def test_switch_time_dedup_and_restart(env):
    assert schedule.status() == {'enabled': False, 'entries': []}
    assert not schedule._path().exists()
    entry = item()
    saved = schedule.add(entry)
    assert not saved['enabled']
    assert saved['entries'][0]['at'].startswith('2031-01-02T09:00:00')
    assert entry['request']['text'] not in json.dumps(saved, ensure_ascii=False)
    assert saved == schedule.add(entry)
    with pytest.raises(ValueError):
        schedule.add(dict(entry, request={'text': 'Другой текст'}))
    assert schedule.configure(True)['enabled']
    assert schedule.tick() == 0
    schedule.configure(False)
    due(env)
    assert schedule.tick() == 0
    assert not env.launches
    schedule.configure(True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(lambda _: schedule.tick(), range(2))) == 1
    assert schedule.tick() == 0
    assert len(env.launches) == 1
    done = schedule.add(entry)
    assert done['id'] == saved['id']
    assert done['entries'][0]['slug'] == 'local-' + saved['id']
    assert done['entries'][0]['state'] == 'submitted'
    with pytest.raises(ValueError):
        schedule.remove(saved['id'])


def test_lost_commit_reuses_local_receipt(env, monkeypatch):
    schedule.configure(True)
    card = dict(accounts.PILOT, id='example', nick='test_account', status='live')
    accounts.save([card])
    saved = schedule.add(item(request={'text': 'Текст', 'account': card['id']}))
    due(env)
    submit = env.video.submit

    class Restart(BaseException):
        pass

    def crash(*args):
        submit(*args)
        raise Restart

    monkeypatch.setattr(env.video, 'submit', crash)
    with pytest.raises(Restart):
        schedule.tick()
    assert schedule.status()['entries'][0]['state'] == 'pending'
    monkeypatch.setattr(env.video, 'submit', submit)
    accounts.save([dict(card, status='paused')])
    assert schedule.tick() == 1
    assert schedule.status()['entries'][0]['slug'] == 'local-' + saved['id']
    assert len(env.launches) == 1


def test_cancel_is_durable_and_old_request_cannot_restore(env):
    entry = item()
    assert schedule.remove(schedule.add(entry)['id'])['entries'] == []
    with pytest.raises(ValueError):
        schedule.add(entry)
    schedule.configure(True)
    due(env)
    assert schedule.tick() == 0
    assert not env.launches


@pytest.mark.parametrize('bad', [
    {'at': '2031-01-02T09:00:00'}, {'at': '2030-01-02T09:00:00Z'}, {'at': None}, {'kind': 'publish'},
    {'request': {}}, {'request': {'url': 'https://example.org'}}, {'request': {'text': 'x', 'publish': True}},
    {'request': {'request_key': str(uuid4()), 'text': 'x'}}, {'request': {'text': 'x', 'account': 'missing'}},
    {'request': {'text': 'x', 'transcribe': 'false'}}, {'request': {'text': 'x', 'studio': 'unsupported'}},
    {'client_id': 'invalid'}, {'confirm_paid': 'true'}, {'autopublish': True},
])
def test_bad_entry_never_reaches_queue(env, bad):
    with pytest.raises(ValueError):
        schedule.add(item(**bad))
    assert schedule.status()['entries'] == []


def test_never_falls_back_to_external_dispatcher(env, monkeypatch):
    with pytest.raises(ValueError):
        schedule.configure('false')
    schedule.add(item())
    schedule.configure(True)
    due(env)
    monkeypatch.setenv('VF_LOCAL_MODE', '0')
    with pytest.raises(ValueError):
        schedule.configure(True)
    with pytest.raises(ValueError):
        schedule.add(item())
    assert schedule.tick() == 0
    assert schedule.status()['entries'][0]['state'] == 'pending'
    assert not env.launches


def test_paid_requires_key_model_and_explicit_confirmation_then_rechecks(env, monkeypatch):
    entry = item(request={'text': 'Пример', 'writer': 'openai'})
    with pytest.raises(ValueError):
        schedule.add(dict(entry, confirm_paid=True))
    monkeypatch.setenv('OPENAI_API_KEY', 'synthetic-only')
    with pytest.raises(ValueError):
        schedule.add(dict(entry, confirm_paid=True))
    monkeypatch.setenv('OPENAI_MODEL', 'invalid/model')
    with pytest.raises(ValueError):
        schedule.add(dict(entry, confirm_paid=True))
    monkeypatch.setenv('OPENAI_MODEL', 'example-model')
    with pytest.raises(ValueError, match='платные'):
        schedule.add(entry)
    assert schedule.add(dict(entry, confirm_paid=True))['entries'][0]['paid']
    monkeypatch.delenv('OPENAI_API_KEY')
    due(env)
    schedule.configure(True)
    assert schedule.tick() == 1
    assert schedule.status()['entries'][0]['state'] == 'failed'
    assert not env.launches


def test_account_locked_and_rechecked_without_substitution(env):
    card = dict(accounts.PILOT, id='example', nick='test_account', status='live')
    other = dict(card, id='second', nick='other_account')
    entry = item(request={'text': 'Текст', 'account': card['id']})
    accounts.save([dict(card, status='paused'), other])
    with pytest.raises(ValueError):
        schedule.add(entry)
    accounts.save([card, other])
    schedule.add(entry)
    schedule.add(item(kind='carousel', request={'account': other['id'], 'text': 'Слайды'}))
    accounts.save([other])
    schedule.configure(True)
    due(env)
    assert schedule.tick() == 2
    assert len(env.launches) == 1
    job = json.loads((env.launches[0] / 'job.json').read_text(encoding='utf-8'))
    assert job['account'] == other['id'] and job['local_format'] == 'carousel'
    assert {e['account']: e['state'] for e in schedule.status()['entries']} == {
        'example': 'failed', 'second': 'submitted'}


def test_backpressure_keeps_paid_item_pending_and_does_not_block_other_format(env, monkeypatch):
    monkeypatch.setenv('ELEVENLABS_API_KEY', 'synthetic-only')
    voice = item(at='2031-01-02T08:59:30Z', request={'text': 'Проверка', 'voice_id': 'example_voice'})
    with pytest.raises(ValueError, match='платные'):
        schedule.add(voice)
    schedule.add(dict(voice, confirm_paid=True))
    schedule.add(item(kind='carousel', at='2031-01-02T09:00:00Z'))
    schedule.configure(True)
    due(env)

    def busy(*args):
        raise local_jobs.BusyError('busy')

    with monkeypatch.context() as m:
        m.setattr(env.video, 'submit', busy)
        assert schedule.tick() == 1
        assert {e['kind']: e['state'] for e in schedule.status()['entries']} == {
            'video': 'pending', 'carousel': 'submitted'}
    assert schedule.tick() == 1
    assert len(env.launches) == 2


def test_read_only_default_without_data_directory(env, monkeypatch, tmp_path):
    root = tmp_path / 'not_created'
    monkeypatch.setattr(common, 'DATA', root)
    assert schedule.status() == {'enabled': False, 'entries': []}
    assert schedule.tick() == 0
    assert not root.exists()


def test_local_studio_and_whisper_checked_before_acceptance_and_start(env, monkeypatch):
    monkeypatch.setenv('VF_WHISPER_MODEL', 'base')
    monkeypatch.setattr(production_setup, 'studio_ready', lambda name: False)
    monkeypatch.setattr(production_setup, 'options', lambda: {'transcription': False})
    req = dict(production=True, studio='kinetic', transcribe=True, url='https://youtu.be/0123456789A?tag=remove')
    entry = item(request=req)
    with pytest.raises(ValueError, match='Студия'):
        schedule.add(entry)
    monkeypatch.setattr(production_setup, 'studio_ready', lambda name: name == 'kinetic')
    with pytest.raises(ValueError, match='распознавания'):
        schedule.add(entry)
    monkeypatch.setattr(production_setup, 'options', lambda: {'transcription': True})
    assert not schedule.add(entry)['entries'][0]['paid']
    schedule.add(item(request=dict(req, studio='local')))
    monkeypatch.setattr(production_setup, 'studio_ready', lambda name: False)
    schedule.configure(True)
    due(env)
    assert schedule.tick() == 2
    assert len(env.launches) == 1
    job = json.loads((env.launches[0] / 'job.json').read_text(encoding='utf-8'))
    assert job['request']['url'] == 'https://www.youtube.com/watch?v=0123456789A'
    assert job['request']['transcribe'] is True
    assert job['request']['studio'] == 'local'
    assert job['request']['cta'] == ''
    assert {e['state'] for e in schedule.status()['entries']} == {'failed', 'submitted'}
