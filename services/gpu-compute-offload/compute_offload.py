"""Optional offload at existing media boundaries; every rejection runs the original server code."""
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from html.parser import HTMLParser
from bridge_store import Store, sha

CONFIG = Path('/etc/video-factory-compute.json')
ALLOWED = [Path('/srv/video-factory/projects'), Path('/opt/video-factory-own-broll/assets'),
           Path('/opt/video-factory-carousel/assets'), Path('/opt/video-factory/app/factory/assets')]


def note(log, event, **values):
    if log:
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        with open(log, 'a', encoding='utf-8') as f:
            f.write('[compute] ' + json.dumps({'event': event, **values}, ensure_ascii=False) + '\n')


def permitted(path):
    p = Path(path).resolve(strict=True)
    if not p.is_file() or not any(p.is_relative_to(root) for root in ALLOWED):
        raise ValueError('input_outside_media_roots')
    return p


def probe(path):
    p = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_streams', '-show_format',
                        '-of', 'json', str(path)], capture_output=True, text=True, timeout=180, check=True)
    j = json.loads(p.stdout)
    st = next(s for s in j['streams'] if s['codec_type'] == 'video')
    n, d = map(int, st['r_frame_rate'].split('/'))
    return {'width': st['width'], 'height': st['height'], 'fps': n / d,
            'frames': int(st.get('nb_read_frames') or st.get('nb_frames') or 0),
            'duration': float(j['format']['duration']),
            'audio': any(s['codec_type'] == 'audio' for s in j['streams'])}


def validate(path, expected):
    got = probe(path)
    for k in ('width', 'height', 'frames', 'audio'):
        if k in expected and got[k] != expected[k]:
            raise ValueError('invalid_result_' + k)
    if 'fps' in expected and abs(got['fps'] - expected['fps']) > .01:
        raise ValueError('invalid_result_fps')
    if 'duration' in expected and abs(got['duration'] - expected['duration']) > .12:
        raise ValueError('invalid_result_duration')
    if expected.get('uniform'):
        p = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                            'frame=best_effort_timestamp_time', '-of', 'csv=p=0', str(path)],
                           capture_output=True, text=True, timeout=180, check=True)
        times = [float(s.split(',')[0]) for s in p.stdout.split() if s.split(',')[0]]
        if len(times) != got['frames'] or not times or abs(times[0]) > .002 or any(
                abs(b - a - 1 / got['fps']) > .002 for a, b in zip(times, times[1:])):
            raise ValueError('invalid_result_timestamps')
    return got


def run_task(kind, params, sources, output, timeout, log=None, expected=None, config=None, media=True):
    """sources = [(local path, safe worker filename)]. Returns record or None to fall back.
    media=False: the result is an archive the caller checks (matte layers), not one media file."""
    ident = store = None
    started = time.monotonic()
    try:
        cfg = config or json.loads(CONFIG.read_text())
        if not cfg.get('enabled') or kind not in cfg.get('kinds', []):
            return None
        # kind_scopes (owner 2026-10-25): the matte runs for real orders while the other kinds stay in the pilot.
        scopes = cfg.get('kind_scopes', {}).get(kind, cfg.get('scope_prefixes', []))
        if scopes and not any(str(Path(output).resolve()).startswith(s) for s in scopes):
            return None
        store = Store(cfg['queue_root'])
        if not store.available(kind, cfg.get('worker_max_age', 45)):
            note(log, 'server_fallback', kind=kind, reason='no_online_worker')
            return None
        inputs = []
        for source, name in sources:
            p = permitted(source)
            if p.stat().st_size > 2 * 1024 ** 3:
                raise ValueError('input_too_large')
            inputs.append({'path': str(p), 'name': name, 'size': p.stat().st_size, 'sha256': sha(p)})
        payload = {'params': params, 'inputs': inputs, 'expected': expected or {}, 'version': 1}
        ident = store.enqueue(kind, payload, timeout)
        note(log, 'queued', id=ident, kind=kind)
        while True:
            row = store.get(ident)
            now = time.time()
            if row['state'] == 'uploaded':
                result = json.loads(row['result'])
                candidate = Path(result['path'])
                if not candidate.resolve().is_relative_to((store.root / 'results').resolve()):
                    raise ValueError('invalid_result_path')
                if candidate.stat().st_size != result['size'] or sha(candidate) != result['sha256']:
                    raise ValueError('invalid_result_hash')
                info = validate(candidate, expected or {}) if media else {'bytes': result['size']}
                if kind == 'face' and result['record'].get('frames') != info['frames']:
                    raise ValueError('invalid_face_record')
                out = Path(output)
                out.parent.mkdir(parents=True, exist_ok=True)
                staged = out.with_name(out.name + '.worker-' + ident)
                shutil.copyfile(candidate, staged)
                os.replace(staged, out)
                store.complete(ident)
                candidate.unlink(missing_ok=True)
                record = dict(result['record'], compute_worker=result['worker'], compute_job=ident,
                              transfer_and_compute_seconds=round(time.monotonic() - started, 2))
                note(log, 'accepted', id=ident, kind=kind, worker=result['worker'],
                     elapsed=record['transfer_and_compute_seconds'], media=info)
                return record
            if row['state'] in ('fallback', 'failed'):
                raise ValueError(row['error'] or 'worker_failed')
            if now > row['deadline']:
                raise ValueError('task_deadline')
            if row['state'] == 'queued' and now - row['created'] > cfg.get('claim_timeout', 90):
                raise ValueError('not_claimed')
            if row['state'] == 'claimed' and now > row['lease_until']:
                raise ValueError('heartbeat_expired')
            time.sleep(2)
    except Exception as e:
        reason = str(e)[:300]
        if store is not None and ident:
            store.fallback(ident, reason)
        note(log, 'server_fallback', kind=kind, id=ident, reason=reason)
        return None


def face(src, output, frames, window, timeout, log):
    info = probe(src)
    return run_task('face', {'frames': frames, 'window': window}, [(src, 'input.mp4')], output, timeout, log,
                    {'width': info['width'], 'height': info['height'], 'fps': 30, 'frames': info['frames'],
                     'audio': False, 'uniform': True})


def smooth(src, output, mode, timeout, log, frames=None, factor=1.15):
    info = probe(src)
    count = frames if mode == 'avatar' else round(info['duration'] / factor * 30)
    result = run_task('smooth', {'mode': mode, 'frames': frames, 'factor': factor}, [(src, 'input.mp4')],
                      output, timeout, log, {'width': info['width'], 'height': info['height'], 'fps': 30,
                                            'frames': count, 'audio': mode == 'speed', 'uniform': True})
    if result is None:
        return None
    return subprocess.CompletedProcess(['compute-worker', mode], 0, json.dumps(result), '')


# Owner 2026-10-25 («давай лучше на ноутбуке… не 30-40 мин»). The server matte's ONNX weights → the official TorchScript
# twin of the same RVM v1.0.0 ResNet50 checkpoint that the worker runs (checked on 4 s of the auburn look: alpha ≤ 2/255).
RVM_TWINS = {'25db300fcb6ee27f941a1b52c97856e8d1f13c7f35817f81a612f89af0e8a85c': '072adec3c75a1af773ec35d8b595612f8e3472b7a4b8a210684432b493376852'}
MATTE_FILES = re.compile(r'(color\.mkv|alpha\.mkv|rows\.json|alpha-\d{5}\.png)')


def matte(src, folder, crop, frames, fps, downsample, edge, model_sha, timeout, log, max_seconds_per_frame=0.6):
    """The RVM layer pass of media_matte_obr.py on the worker GPU. The layers land in `folder` (must not exist);
    returns the worker record with the rows, or None (the server pass runs). A worker slower than 0.6 s a frame
    (the server CPU does ~0.9) gives up after 120 frames."""
    folder = Path(folder)
    archive = folder.with_name(folder.name + '.zip')
    twin = RVM_TWINS.get(model_sha)
    if twin is None or folder.exists():
        note(log, 'server_fallback', kind='matte', reason='no_worker_twin_for_model' if twin is None else 'layers_exist')
        return None
    record = run_task('matte', {'crop': crop, 'frames': frames, 'fps': fps, 'downsample': downsample, 'edge': edge,
                                'model': 'rvm_resnet50_fp32', 'max_seconds_per_frame': max_seconds_per_frame},
                      [(src, 'input.mp4')], archive, timeout, log, media=False)
    if record is None:
        return None
    try:
        if record.get('model_sha256') != twin or record.get('frames') != frames:
            raise ValueError('invalid_matte_record')
        folder.mkdir(parents=True)
        total = 0
        with zipfile.ZipFile(archive) as z:
            for i in z.infolist():
                if not MATTE_FILES.fullmatch(i.filename):
                    raise ValueError('unexpected_matte_member')
                total += i.file_size
                if total > 4 * 1024 ** 3:
                    raise ValueError('matte_archive_too_large')
                z.extract(i, folder)
        for name in ('color.mkv', 'alpha.mkv'):
            validate(folder / name, {'width': 1080, 'height': 960, 'frames': frames, 'fps': float(Fraction(fps)),
                                     'audio': False})
        rows = json.loads((folder / 'rows.json').read_text(encoding='utf-8'))
        if [r.get('frame') for r in rows] != list(range(frames)):
            raise ValueError('invalid_matte_rows')
        return dict(record, rows=rows)
    except Exception as e:
        note(log, 'server_fallback', kind='matte', id=record.get('compute_job'), reason=str(e)[:300])
        shutil.rmtree(folder, ignore_errors=True)
        return None
    finally:
        archive.unlink(missing_ok=True)


def bundle(folder, output):
    folder = Path(folder).resolve()
    skip = {'renders', 'node_modules', '.git', '.hyperframes', 'previews', '__pycache__'}
    seen = set()
    total = 0
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        def walk(directory, rel, ancestors):
            nonlocal total
            resolved = directory.resolve()
            if resolved in ancestors:
                raise ValueError('cyclic_asset_link')
            for p in directory.iterdir():
                if p.name in skip or p.name.startswith('.'):
                    continue
                name = rel / p.name
                if p.is_dir():
                    walk(p, name, ancestors | {resolved})
                elif p.is_file():
                    source = permitted(p)
                    if source.suffix.lower() in {'.py', '.sqlite', '.db', '.token', '.env', '.log', '.jsonl'}:
                        continue
                    total += source.stat().st_size
                    if total > 1024 ** 3:
                        raise ValueError('render_bundle_too_large')
                    z.write(source, str(name).replace('\\', '/'))
                    seen.add(str(name))
        walk(folder, Path(), set())
    if 'index.html' not in seen:
        raise ValueError('missing_composition')


def checked(cmd, cwd, timeout, log):
    """Recognise the existing pinned HyperFrames command; never forward arbitrary shell commands."""
    if not cmd or str(cmd[0]) != 'npx' or 'render' not in cmd:
        return False
    package = next((str(c) for c in cmd if str(c).startswith('hyperframes@')), None)
    if not package or '--output' not in cmd:
        return False
    try:
        cfg = json.loads(CONFIG.read_text())
        if not cfg.get('enabled') or 'hyperframes' not in cfg.get('kinds', []):
            return False
        if not Store(cfg['queue_root']).available('hyperframes'):
            return False
        output = Path(cmd[cmd.index('--output') + 1])
        scopes = cfg.get('scope_prefixes', [])
        if scopes and not any(str(output.resolve()).startswith(s) for s in scopes):
            return False
        staging = Path(cfg['queue_root']) / 'bundles'
        staging.mkdir(exist_ok=True)
        fd, name = tempfile.mkstemp(suffix='.zip', dir=staging)
        os.close(fd)
        archive = Path(name)
        bundle(cwd, archive)
        params = {'package': package, 'fps': int(cmd[cmd.index('--fps') + 1]) if '--fps' in cmd else 30,
                  'quality': str(cmd[cmd.index('--quality') + 1]) if '--quality' in cmd else 'delivery'}
        class Composition(HTMLParser):
            root = None
            audio = False
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if self.root is None and 'data-composition-id' in attrs:
                    self.root = attrs
                if tag == 'audio' and 'muted' not in attrs:
                    self.audio = True
        html = Composition()
        html.feed((Path(cwd) / 'index.html').read_text(encoding='utf-8'))
        if not html.root:
            raise ValueError('missing_composition_metadata')
        duration = float(html.root['data-duration'])
        expected = {'fps': params['fps'], 'width': int(html.root['data-width']),
                    'height': int(html.root['data-height']), 'duration': duration,
                    'frames': round(duration * params['fps']), 'uniform': True}
        # Explicit narration must survive rendering. Video-only clips may also contain audio.
        if html.audio:
            expected['audio'] = True
        # This archive is generated inside the bridge, rather than read from a project.
        ALLOWED.append(staging.resolve())
        result = run_task('hyperframes', params, [(archive, 'project.zip')], output, timeout, log,
                          expected, config=cfg)
        return result is not None
    except Exception as e:
        note(log, 'server_fallback', kind='hyperframes', reason=str(e)[:300])
        return False
    finally:
        if 'archive' in locals():
            archive.unlink(missing_ok=True)
