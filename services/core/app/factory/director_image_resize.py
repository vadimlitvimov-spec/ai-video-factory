"""Server media helper: cached area previews, original files remain immutable."""
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_path(base, ref):
    path = (base / ref['path']).resolve()
    if not path.is_relative_to(base) or not path.is_file() or sha(path) != ref['sha256']:
        raise ValueError('Director image missing, changed or outside job')
    return path


def write_json(path, value):
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.partial')
    tmp.write_text(json.dumps(value)); os.replace(tmp, path)


def resize(base, request, output):
    import cv2
    cv2.setNumThreads(2)
    base = Path(base).resolve(); results = []
    for entry in request['images']:
        source = checked_path(base, entry['source'])
        folder = (base / entry['cache']).resolve()
        if not folder.is_relative_to(base):
            raise ValueError('Director image cache outside job')
        folder.mkdir(parents=True, exist_ok=True); checkpoint = folder/'checkpoint.json'
        if checkpoint.exists():
            saved = json.loads(checkpoint.read_text())
            if saved['source'] != entry['source'] or saved['target_size'] != request['target_size'] or saved['method'] != request['method']:
                raise ValueError('Director image cache binding changed')
            checked_path(base, saved['image'])
        else:
            pixels = cv2.imread(str(source), cv2.IMREAD_UNCHANGED)
            if pixels is None or [pixels.shape[1], pixels.shape[0]] != request['source_size']:
                raise ValueError('Director source dimensions differ')
            w, h = request['target_size']
            if min(w, h) < 1 or w > pixels.shape[1] or h > pixels.shape[0]:
                raise ValueError('Director preview cannot upscale')
            pixels = cv2.resize(pixels, (w, h), interpolation=cv2.INTER_AREA)
            dest = folder/'overview.png'; tmp = folder/(uuid.uuid4().hex+'.png')
            if not cv2.imwrite(str(tmp), pixels, [cv2.IMWRITE_PNG_COMPRESSION, 2]):
                raise ValueError('Director preview encoding failed')
            os.replace(tmp, dest)
            saved = {'source': entry['source'], 'method': request['method'], 'target_size': [w, h],
                     'image': {'path': dest.relative_to(base).as_posix(), 'sha256': sha(dest), 'bytes': dest.stat().st_size}}
            write_json(checkpoint, saved)
        results.append({'source': saved['source'], 'image': saved['image']})
    write_json(Path(output), {'method': request['method'], 'target_size': request['target_size'], 'images': results})


if __name__ == '__main__':
    resize(sys.argv[1], json.loads(Path(sys.argv[2]).read_text()), sys.argv[3])
