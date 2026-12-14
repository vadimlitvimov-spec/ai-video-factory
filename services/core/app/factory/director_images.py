"""Smaller context images around native event evidence; never drop a frame ID."""
import copy
from pathlib import Path
from .contracts import digest
from .files import artifact, atomic_json, read_result, verified

LONG_EDGE = 1280
METHOD = 'area1280_native_events_v1'


def overview_size(width, height):
    scale = min(1., LONG_EDGE / max(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def native_ids(selected):
    """Only padding neighbours may shrink; every measured novelty stays native."""
    keep = {int(i) for i, reasons in selected['reasons'].items()
            if any(reason != 'local_visual_change' for reason in reasons)}
    for group in selected['local_change_groups']:
        keep.update(group)
    return keep & set(selected['selected_ids'])


def task_for_overviews(native_task):
    return native_task.replace(
        'Each attached image is native-resolution, in frame_index order.',
        'Images follow frame_index order. image_review declares the resolution of EACH attachment: '
        'event/anchor evidence remains native; surrounding context may be an overview with longest edge 1280. '
        'Native originals remain available for the detailed pass. All geometry and detail_rect coordinates '
        'ALWAYS refer to ORIGINAL source pixels. Use the same material-uncertainty criteria below for '
        'native images and overviews; resolution alone is not a new source question.')


def prepare(base, folder, inspect, data, native, cancel):
    """Preserve ordered source bindings alongside the actual resized attachments."""
    from .handlers import checked
    source = data['inspect']['contact_sheets']
    ids = ([data['preceding_frame']['id']] if data.get('preceding_frame') else []) + [r['id'] for r in data['frame_index']]
    if len(ids) != len(source):
        raise ValueError('Director image/source order differs')
    target = overview_size(inspect['width'], inspect['height'])
    for ref in source:
        verified(base, ref)
    request = {'method': METHOD, 'source_size': [inspect['width'], inspect['height']],
               'target_size': list(target), 'images': []}
    # Two native images at either edge preserve immediate boundary comparisons,
    # including the previous packet's final frame and short endpoint changes.
    native = set(native) | set(ids[:2]) | set(ids[-2:])
    for ident, ref in zip(ids, source):
        if ident not in native and target != (inspect['width'], inspect['height']):
            key = digest({'source': ref, 'method': METHOD, 'size': target})
            request['images'].append({'source': ref, 'cache': 'director-image-cache/' + key})
    if request['images']:
        atomic_json(folder/'image-request.json', request)
        if not (folder/'image-result.json').exists():
            try:
                checked(['/srv/video-factory/projects/stage5/venv/bin/python',
                         str(Path(__file__).with_name('director_image_resize.py')), str(base),
                         str(folder/'image-request.json'), str(folder/'image-result.json')], folder, 120, cancel)
            except (OSError, RuntimeError, TimeoutError):
                if cancel.is_set():
                    raise
                # Optional preprocessing cannot stop the factory. The verified
                # originals remain the authoritative fallback; never hide lease loss.
                fallback = copy.deepcopy(data)
                fallback['image_review'] = {'method': 'native_preparation_fallback',
                    'coordinates': 'original_source_pixels', 'images': [
                        {'frame_id': i, 'native': True, 'size': request['source_size']} for i in ids]}
                return fallback
        result = read_result(base, artifact(base, folder/'image-result.json'))
        if result['method'] != METHOD or result['target_size'] != list(target) or len(result['images']) != len(request['images']):
            raise ValueError('Director overview preparation changed its scope')
        converted = {}
        for expected, actual in zip(request['images'], result['images']):
            if actual['source'] != expected['source']:
                raise ValueError('Director overview bound to a different source')
            verified(base, actual['image'])
            converted[expected['source']['path']] = actual['image']
    else:
        converted = {}
    prepared = copy.deepcopy(data); attachments = []; metadata = []
    for ident, ref in zip(ids, source):
        image = converted.get(ref['path'], ref)
        attachments.append(image)
        metadata.append({'frame_id': ident,
                         'size': list(target) if image != ref else request['source_size'],
                         'native': image == ref})
    prepared['inspect']['contact_sheets'] = attachments
    prepared['image_review'] = {'method': METHOD, 'coordinates': 'original_source_pixels', 'images': metadata}
    return prepared
