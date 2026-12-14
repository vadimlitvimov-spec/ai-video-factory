import hashlib
import json
import os
import uuid
from pathlib import Path


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.' + uuid.uuid4().hex + '.partial')
    with temp.open('w', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, default=str)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def artifact(base, path):
    path, base = Path(path).resolve(), Path(base).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise ValueError('Artifact outside job')
    return {'path': path.relative_to(base).as_posix(), 'sha256': file_hash(path), 'bytes': path.stat().st_size}


def verified(base, ref):
    path = (Path(base) / ref['path']).resolve()
    if not path.is_relative_to(Path(base).resolve()) or not path.is_file() or file_hash(path) != ref['sha256']:
        raise ValueError('Artifact missing, changed or outside job')
    return path


def read_result(base, ref):
    result = json.loads(verified(base, ref).read_text())
    for child in result.get('artifacts', []):
        verified(base, child)
    return result
