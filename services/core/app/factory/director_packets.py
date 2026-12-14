"""Compact wire records; expand back to the unchanged per-frame evidence contract."""
from pydantic import Field
from .contracts import Strict


class Observation(Strict):
    frame_ids: list[int] = Field(min_length=1)
    original_layout: str = Field(min_length=1)
    visible_content: str = Field(min_length=1)
    change_from_previous: str = Field(min_length=1)


class Question(Strict):
    frame_id: int = Field(ge=0)
    question: str = Field(min_length=1)
    detail_rect: list[int] | None
    reinspect_range: list[int] | None


class CompactFrameBatch(Strict):
    source_sha256: str
    observations: list[Observation] = Field(min_length=1)
    questions: list[Question]
    summary: str = Field(min_length=1)
    cut_frames: list[int]


COMPACT_TASK = '''
WIRE FORMAT: use CompactFrameBatch instead of repeating FrameNote boilerplate.
Inspect EVERY attached image at its native resolution. In observations, cover every
requested frame ID exactly once, in supplied order. Group consecutive requested IDs
only while their production-relevant layout, visible content and action state remain
the same. This groups descriptions, NOT images or evidence coverage. Every meaningful
UI/action/result/label/crop change starts a new observation; every cut starts a group.
Do not separately narrate lip shapes, blinks, incidental hand motion or individual
animation positions of removable donor speech captions when source action/layout is
unchanged. Keep their removal area/occlusion limits in summary; a meaningful change
or obstruction still starts a new observation. Never merge distinct product states.
change_from_previous describes the FIRST frame of each observation; '=' means the
production-relevant state is unchanged. The first observation must describe layout
and content explicitly. Questions contains ONLY genuinely disputed frame IDs with
the same exact question/detail_rect/reinspect_range requirements as above; [] if none.
Do not make an observation span across a disputed frame: that frame has its own group.
summary preserves shared geometry, motion/rhythm, extraction limits and source facts.
'''


def expand(raw, frame_ids):
    """Do not trust compressed coverage, ordering or cuts merely because JSON parses."""
    data = CompactFrameBatch.model_validate(raw).model_dump()
    groups = data['observations']
    if [i for g in groups for i in g['frame_ids']] != frame_ids:
        raise ValueError('Compact director observation skipped, duplicated or reordered frames')
    if groups[0]['original_layout'] == '=' or groups[0]['visible_content'] == '=':
        raise ValueError('Compact director packet lacks initial source context')
    starts = {g['frame_ids'][0] for g in groups}
    if any(i not in starts for i in data['cut_frames']):
        raise ValueError('Compact director observation crosses a cut')
    questions = {q['frame_id']:q for q in data['questions']}
    if len(questions) != len(data['questions']) or not set(questions) <= set(frame_ids):
        raise ValueError('Compact director question has duplicate or unseen frame')
    frames = []
    for group in groups:
        if set(group['frame_ids']) & set(questions) and len(group['frame_ids']) != 1:
            raise ValueError('Compact director observation hides a disputed frame')
        for index, ident in enumerate(group['frame_ids']):
            question = questions.get(ident, {})
            frames.append({'frame_id':ident,
                'original_layout':group['original_layout'] if index == 0 else '=',
                'visible_content':group['visible_content'] if index == 0 else '=',
                'change_from_previous':group['change_from_previous'] if index == 0 else '=',
                'disputed':bool(question), 'question':question.get('question', ''),
                'detail_rect':question.get('detail_rect'), 'reinspect_range':question.get('reinspect_range')})
    return {'source_sha256':data['source_sha256'], 'frames':frames,
            'summary':data['summary'], 'cut_frames':data['cut_frames']}
