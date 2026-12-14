"""The local install must handle manual requests without systemd or paid accounts."""
from pathlib import Path
from uuid import uuid4

import pytest

from controlroom.own_broll.store import OwnBrollStore


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("VF_LOCAL_MODE", "1")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    return OwnBrollStore(root=tmp_path, wait_seconds=0)


def test_empty_install_accepts_manual_order_once(store, monkeypatch):
    assert store.listing()["dispatcher"]
    from controlroom import local_jobs
    started = []
    monkeypatch.setattr(local_jobs, "_launch", lambda folder: started.append(folder))
    request = uuid4()
    body = {"text": "Первая фраза. Финальная мысль.", "title": "Проверка"}
    first = store.submit(request, "start", body)
    assert first["ok"]
    assert store.submit(request, "start", body) == first
    assert started == [store.jobs / first["slug"]]
    assert store.detail(first["slug"])["title"] == "Проверка"
    with pytest.raises(ValueError):
        store.submit(request, "start", {"text": "Другой текст."})


def test_paid_voice_needs_key_and_explicit_choice(store):
    with pytest.raises(ValueError, match="ELEVENLABS_API_KEY"):
        store.submit(uuid4(), "start", {"text": "Текст для озвучки.", "voice_id": "test_voice"})
    assert not list(store.jobs.glob("*"))


def test_order_checks_new_install_inputs(store):
    for payload in ({}, {"text": " "}, {"text": "а" * 1201}, {"url": "https://example.org/not-a-video"}):
        with pytest.raises(ValueError):
            store.submit(uuid4(), "start", payload)
    assert not list(store.jobs.glob("*"))


def test_cannot_modify_other_orders(store):
    outsider = store.jobs / "existing-order"
    outsider.mkdir(parents=True)
    (outsider / "job.json").write_text("{}")
    with pytest.raises(ValueError):
        store.submit(uuid4(), "trash", {"slug": outsider.name})
    assert (outsider / "job.json").is_file()
