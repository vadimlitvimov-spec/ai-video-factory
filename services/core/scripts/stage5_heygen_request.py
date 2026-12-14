"""Validate and construct a proposed external-audio request. Never dispatch it."""
from hashlib import file_digest
from pathlib import Path


def prepare(config, audio_path, audio_sha256, asset_id, callback_id, title):
    """Compare the proposal to the frozen upload and reviewer intent."""
    try:
        provider = config['heygen']
        approved = config['approved_intent']
        voice = config['voice']
        tempos = (voice['source_settings']['speed'], voice['prototype_post_tempo'])
        if (provider['engine'] != 'avatar_iii' or provider['automatic_engine_fallback'] is not False
                or provider['route'] != 'mcp' or provider['external_audio_required'] is not True):
            raise ValueError('Expected Avatar III via MCP with external audio and no fallback')
        if any(type(value) not in (int, float) or value != 1 for value in tempos):
            raise ValueError('The approved recording must play at its original tempo')
        fields = {'avatar_id': provider['avatar_id'], 'audio_asset_id': asset_id,
                  'callback_id': callback_id, 'title': title, 'audio_sha256': audio_sha256}
        for key, value in fields.items():
            if not isinstance(value, str) or not value.strip() or value != approved[key]:
                raise ValueError(f'Unapproved or missing field: {key}')
        path = Path(audio_path)
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError('Missing source recording')
        with path.open('rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != audio_sha256:
                raise ValueError('The recording has changed since approval')
    except (KeyError, TypeError, OSError) as exc:
        raise ValueError('Missing recording, upload receipt or approved settings') from exc

    return {'avatarId': provider['avatar_id'], 'audioAssetId': asset_id,
            'engine': {'type': 'avatar_iii'}, 'aspectRatio': '9:16',
            'resolution': '1080p', 'outputFormat': 'mp4',
            'callbackId': callback_id, 'title': title}
