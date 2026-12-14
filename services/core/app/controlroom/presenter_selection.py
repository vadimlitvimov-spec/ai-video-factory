"""Freeze presenter choices in a new profile, never in global defaults."""
from copy import deepcopy
from pydantic import BaseModel, ConfigDict, Field

ID = r'^[A-Za-z0-9_-]{1,128}$'
DEFAULT_AVATAR = 'demo_avatar_01'
DEFAULT_VOICE = 'demo_voice_01'


class Presenter(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    avatar_id: str = Field(pattern=ID)
    voice_id: str = Field(pattern=ID)


def projection(profile):
    avatar, voice = profile.get('avatar', {}), profile.get('voice', {})
    return {'avatar_id': avatar.get('look_id', ''),
            'avatar_name': avatar.get('name') or avatar.get('look_id', ''),
            'voice_id': voice.get('voice_id', ''),
            'voice_name': voice.get('name') or ('Принятый голос' if voice.get('voice_id') == DEFAULT_VOICE else voice.get('voice_id', '')),
            'engine': avatar.get('engine', 'avatar_iii')}


def apply_profile(profile, selection, *, resolver=None, voice_catalog=None):
    if selection is None:
        # Saved presets must also validate a custom look before a new order.
        selection = Presenter(avatar_id=profile['avatar']['look_id'], voice_id=profile['voice']['voice_id'])
    result = deepcopy(profile)
    avatar_id, voice_id = selection.avatar_id, selection.voice_id
    if avatar_id == DEFAULT_AVATAR:
        avatar = {'name': 'бурят 2'}
    else:
        if resolver is None:
            from .presenters import resolve_avatar
            resolver = resolve_avatar
        avatar = resolver(avatar_id)
        if avatar.get('id') != avatar_id or avatar.get('status') != 'available' or avatar.get('engine') != 'avatar_iii':
            raise ValueError('Выберите готовый аватар с поддержкой Avatar III.')
    result['avatar'].update(look_id=avatar_id, name=avatar['name'], engine='avatar_iii')
    result['voice']['voice_id'] = voice_id
    result['voice'].pop('name', None)
    if voice_id != DEFAULT_VOICE:
        if voice_catalog is None:
            from .presenters import voices
            voice_catalog = voices()
        item = next((v for v in voice_catalog.get('items', []) if v['id'] == voice_id), None)
        if item:
            result['voice']['name'] = item['name']
    result.pop('presenter_selection', None)
    if avatar_id != DEFAULT_AVATAR or voice_id != DEFAULT_VOICE:
        result['presenter_selection'] = {'version': 1, 'avatar_id': avatar_id, 'voice_id': voice_id}
    return result


def request_data(body):
    data = body.model_dump(mode='json')
    # Previously journaled requests did not have this optional field.
    if data.get('presenter') is None:
        data.pop('presenter', None)
    return data


def recovered(store, key, data):
    from factory.contracts import digest
    from factory.store import Conflict
    with store.tx() as c:
        c.execute('SET TRANSACTION READ ONLY')
        old = c.execute('SELECT * FROM studio_actions WHERE request_key=%s', (key,)).fetchone()
    if old:
        if old['input_hash'] != digest(data):
            raise Conflict('Ключ действия уже использован с другими параметрами.')
        return old['result']
    return None
