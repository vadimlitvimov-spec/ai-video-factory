"""Versioned input, role and handoff contracts; no provider credentials here."""
import hashlib
import json
import re
from urllib.parse import parse_qs, urlparse
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def youtube_url(value):
    p = urlparse(value.strip())
    if p.scheme != 'https' or p.username or p.password or p.port not in (None, 443):
        raise ValueError('A public HTTPS YouTube donor URL is required')
    host = (p.hostname or '').lower()
    if host == 'youtu.be':
        video_id = p.path.strip('/')
    elif host in {'youtube.com', 'www.youtube.com', 'm.youtube.com'}:
        parts = p.path.strip('/').split('/')
        if p.path == '/watch':
            values = parse_qs(p.query).get('v', [])
            video_id = values[0] if len(values) == 1 else ''
        else:
            video_id = parts[1] if len(parts) == 2 and parts[0] in {'shorts', 'embed', 'live'} else ''
    else:
        raise ValueError('Only youtube.com and youtu.be donor URLs are accepted')
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise ValueError('A single YouTube video ID is required; playlists/topics are not inputs')
    return 'https://www.youtube.com/watch?v=' + video_id, video_id


class Intake(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    donor_url: str = Field(min_length=12, max_length=500)
    own_cta: str = Field(default='Сохрани, чтобы не потерять.', max_length=500)
    notes: str = Field(default='', max_length=3000)
    accepted_replay: Literal['zhilnikov-v2'] | None = None

    def canonical(self):
        data = self.model_dump()
        data['donor_url'], data['video_id'] = youtube_url(self.donor_url)
        if self.accepted_replay and data['video_id'] != 'xhhwFqxA4_c':
            raise ValueError('Accepted replay must use its actual YouTube donor')
        if self.accepted_replay:
            accepted_cta='Сохрани подборку. Ссылки на все пять сайтов — в описании.'
            if 'own_cta' in self.model_fields_set and self.own_cta not in (accepted_cta,'Сохрани, чтобы не потерять.'):
                raise ValueError('Replay preserves its accepted spoken CTA; use normal production to change the speech')
            data['own_cta']=accepted_cta
        return data


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Observation(Strict):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    description: str
    donor_layout: str
    reusable_visual: str
    risk: str


class Audit(Strict):
    scope: str = Field(pattern='^original_donor_observation$')
    summary: str
    observations: list[Observation] = Field(min_length=1, max_length=50)
    uncertainties: list[str]


class Beat(Strict):
    id: str
    source_start: float = Field(ge=0)
    source_end: float = Field(gt=0)
    spoken_text: str
    visual_action: str = Field(min_length=1)
    purpose: str


class ScriptPronunciation(Strict):
    word: str = Field(pattern='^[a-z]{1,80}$')
    phonetic: str = Field(pattern='^[а-яё]+(-[а-яё]+)*$', max_length=100)


class Script(Strict):
    rationale: str
    beats: list[Beat] = Field(min_length=3, max_length=40)
    changes_from_donor: list[str]
    uncertainties: list[str]


class ScriptProposal(Script):
    # Required for the provider, optional only when reading historical scripts.
    pronunciations: list[ScriptPronunciation]


class Shot(Strict):
    beat_id: str
    mode: str = Field(pattern='^(A|V|S)$')
    source_start: float = Field(ge=0)
    source_end: float = Field(gt=0)
    reason: str


class Direction(Strict):
    rationale: str
    shots: list[Shot] = Field(min_length=5, max_length=80)
    cleanup_instructions: list[str]
    uncertainties: list[str]


class Editorial(Strict):
    decision: str = Field(pattern='^(READY_FOR_PRODUCTION_REVIEW|NEEDS_REVISION)$')
    strengths: list[str]
    issues: list[str]
    downstream_checks: list[str]
    source_fidelity: str
    montage_cadence: str


SCHEMAS = {'audit': Audit, 'script': Script, 'direction': Direction, 'editorial': Editorial}


def validate_result(kind, result, duration, script=None):
    schema = ScriptProposal if kind == 'script' and 'pronunciations' in result else SCHEMAS[kind]
    data = schema.model_validate(result).model_dump()
    rows = data.get('observations', data.get('beats', data.get('shots', [])))
    for row in rows:
        start, end = row.get('start', row.get('source_start')), row.get('end', row.get('source_end'))
        if not (0 <= start < end <= duration + 0.03):
            raise ValueError('Source range outside donor')
    if kind == 'script':
        if 'pronunciations' in result:
            from .review_policy import pronunciation_map
            from .media_align import alignment_tokens
            alignment_tokens('\n'.join(b['spoken_text'] for b in rows), pronunciation_map(data))
        ids = [b['id'] for b in rows]
        if len(ids) != len(set(ids)) or any(not b['spoken_text'].strip() or not b['visual_action'].strip() for b in rows):
            raise ValueError('Duplicate beat, empty spoken text or missing source action')
        if any(b['source_start'] < a['source_start'] for a, b in zip(rows, rows[1:])):
            raise ValueError('Donor scene order must be preserved')
    if kind == 'direction':
        ids = [b['id'] for b in script['beats']]
        if {s['beat_id'] for s in rows} != set(ids):
            raise ValueError('Direction does not cover every script beat')
        order = [ids.index(s['beat_id']) for s in rows]
        if order != sorted(order):
            raise ValueError('Direction changes beat order')
        # Main body excludes closing CTA. No fixed A/V/S quota or mechanical cycle.
        body = [s for s in rows if s['beat_id'] != ids[-1]]
        if {s['mode'] for s in body} != {'A', 'V', 'S'}:
            raise ValueError('All three modes are required in the main body')
        if sum(a['mode'] != b['mode'] for a, b in zip(body, body[1:])) < 3:
            raise ValueError('Insufficient mode changes in the main body')
        for shot in rows:
            beat = next(b for b in script['beats'] if b['id'] == shot['beat_id'])
            if shot['source_start'] < beat['source_start'] or shot['source_end'] > beat['source_end'] + .03:
                raise ValueError('Shot must refer to its beat source range')
    return data
