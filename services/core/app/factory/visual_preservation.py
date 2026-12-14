"""Keep recorded source visuals through a local director repair."""


def validate_visual_preservation(shots, baseline):
    """Compare source intervals, independent of shot IDs, counts and spoken text.

    Repair may split, merge or reframe a visual, but cannot silently replace it
    with an avatar. The baseline is stored by the scheduler, not the model.
    """
    missing = []
    for old in baseline:
        if old['mode'] == 'A':
            continue
        start, end = old['source_start'], old['source_end']
        cursor = start
        for shot in sorted(shots, key=lambda s: s['source_start']):
            if shot['mode'] == 'A' or shot['source_end'] <= cursor:
                continue
            if shot['source_start'] > cursor + .05:
                break
            cursor = max(cursor, shot['source_end'])
            if cursor >= end - .05:
                break
        if cursor < end - .05:
            missing.append(f'{start:.3f}-{end:.3f}s')
    if missing:
        raise ValueError('Source visual preservation failed: '+', '.join(missing)+
                         '. Retain the card/document/action in V or S; harmless source captions may remain.')


def comparison_time(shot, mapping, frame):
    """A frames have no crop; still compare their corresponding source interval."""
    if mapping.get('source_time') is not None:
        return mapping['source_time']
    start, end = shot.get('source_start'), shot.get('source_end')
    if start is None or end is None:
        return None
    fraction = (frame-shot['start_frame']) / max(1, shot['end_frame']-shot['start_frame'])
    return start + fraction*(end-start)
