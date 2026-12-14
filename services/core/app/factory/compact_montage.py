"""One bounded geometry plan over an exact source clock; no frame narration loop."""
import bisect
import copy
from typing import Literal

from pydantic import Field
from .contracts import Strict, digest
from .files import artifact, atomic_json, read_result
from .frame_evidence import load_frames
from .production_contracts import validate_crops

PROTOCOL = 'interval-montage-v1'
IMAGE_BUDGET = 48


class MaskArea(Strict):
    rect: list[int] = Field(min_length=4, max_length=4)
    sigma: float = Field(ge=12, le=40)
    feather: int = Field(ge=4, le=32)


class Recipe(Strict):
    id: str = Field(min_length=1, max_length=48)
    mode: Literal['A', 'V', 'S']
    source_rect: list[int] | None
    picture_rect: list[int] | None
    background_frame: int = Field(ge=0)
    background_rect: list[int] | None
    background_mode: Literal['stationary_texture', 'source_texture', 'native_canvas', 'framed_white']
    feather_y: list[int] = Field(min_length=2, max_length=2)
    masks: list[MaskArea] = Field(max_length=4)
    reason: str = Field(min_length=1, max_length=300)


class Interval(Strict):
    beat_id: str
    first: int = Field(ge=0)
    end: int = Field(gt=0)
    recipe: str


class Montage(Strict):
    recipes: list[Recipe] = Field(min_length=1, max_length=24)
    intervals: list[Interval] = Field(min_length=5, max_length=80)
    limitations: list[str] = Field(max_length=8)


TASK = '''Build the executable edit and crops together. This is geometry/timing work, not an investigation of B-roll meaning.
The source's complete frame clock and measured cut candidates are supplied. Images are representative geometry samples,
NOT evidence that every intermediate frame was visually inspected. Preserve continuous B-roll intervals, including all
their internal UI/animation changes. Do not explain product functions, transcribe small labels, narrate frames or ask for
semantic reinspection. The fixed script supplies speech; preserve its source interval and beat order.
Return compact reusable recipes and a contiguous partition of EACH beat's [first,end) frame range. No gaps, overlap,
missing short tails or intervals outside the beat. The end frame is EXCLUSIVE. The frame number of a transition is the
first frame of the new state. Use measured boundary candidates and attached geometry; do not split subtitles/mouth motion.
Preserve every useful B-roll picture; A is only donor-presenter narration/our CTA, never an escape from a difficult crop.
Use S as the main presentation, with brief V result/detail accents and brief A emphasis/transitions, returning to S.
Use all A/V/S modes and at least three meaningful mode changes in the body; no equal shares, percentage quota or cycle.
Reuse a recipe while geometry stays the same; an internal action or text change does not need another recipe.
Each V/S recipe includes source_rect [x,y,w,h], picture_rect, a real background_frame and featureless background_rect.
Prefer framed_white for useful screen-based S/V inserts whenever the WHOLE crop fits the existing size/readability guard.
The renderer supplies the approved double contour (near-black outer line, thin gray inner line, white spacer/mat,
soft shadow) on a warm ivory external background with static soft sunlight-blinds bands. No image generation or
new paid design asset is needed. The executor uniformly fits the WHOLE crop with its existing size/readability guard,
without trimming or rounding away source corners. For S that guard compares the same whole picture's ordinary V fit,
not raw source pixels. Keep whole readable UI/cards in S when they fit these supported limits.
Height alone does not justify long V blocks; use a brief V accent only for a result/detail or a concrete S fit/readability conflict.
For framed_white use background_rect=[0,0,64,64], feather_y=[0,0]; this is a reference, not a copied background.
The executor computes picture_rect for this mode. Do not waste model calls trying to make its designed border invisible.
Keep native scale, original source zoom and useful surrounding context. S ends at y=870; ordinary V at y=1380.
For S put a fitting native picture at the top to avoid a new internal top join. Center a short V when both source
edges are empty. If useful content touches the source's top edge, keep that edge at y=0; do not create a new seam
through it by moving it down. The remaining bottom/background join still must pass the real pixel check.
native_canvas/source_texture remain valid when preserving useful native surroundings or motion without UI loss.
native_canvas is allowed only for already clean full 1080x1920 source without donor host: identical source/picture rect,
zero feather. stationary_texture extends a clean same-tone source patch. source_texture follows the SAME empty patch in
each original frame, including smooth dimming; no freeze. Background patch width/height >=24 and one dimension >=64.
feather_y blends EMPTY margins only. Do not feather product pixels. Masks are soft local donor-speech cleanup across the
whole interval; preserve product/document text. Use a separate recipe only if mask geometry changes. No guessed hidden pixels.
For A set source_rect, picture_rect, background_rect=null, masks=[], feather_y=[0,0].
Give every recipe a short geometric reason, not a content essay. Choose complete feasible recipes now; no missing-crop list.
The independent actual-pixel review follows. Minor source-native occlusion or non-legible residue is a limitation, not a
request to reconstruct the source. The executor will return exact validation failures for one targeted correction.'''


def clock_map(frames, script, metrics, duration):
    """Every frame retained in the clock; local movement never explodes model images."""
    times = [f['pts'] for f in frames]
    if not times or any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError('Source clock must be strictly increasing')
    beats = []
    for beat in script['beats']:
        first = bisect.bisect_left(times, beat['source_start']-1e-7)
        end = bisect.bisect_left(times, beat['source_end']-1e-7)
        if not 0 <= first < end <= len(times):
            raise ValueError('Script beat has no exact source frames: '+beat['id'])
        beats.append({'id':beat['id'], 'first':first, 'end':end})
    rows = metrics['frames']
    if len(rows) != len(frames) or any(r['id'] != i or r['pts'] != times[i] for i,r in enumerate(rows)):
        raise ValueError('Boundary measurements differ from exact source clock')
    cuts = [r['id'] for r in rows[1:] if r['mean'] >= 22 or r['changed_fraction'] >= .38]
    # A cut pair one frame apart stays two boundaries, never deduplicated by seconds.
    boundaries = sorted({0,len(times)} | set(cuts) | {i for b in beats for i in (b['first'],b['end'])})
    ranges = [{'first':a,'end':b} for a,b in zip(boundaries,boundaries[1:])]
    visual_bounds = sorted({0,len(times)} | set(cuts))
    # One geometry example per measured cut interval, including brief inserts.
    # Beat subdivisions and subtitle/mouth movement add no duplicate pictures.
    ids = [(a+b-1)//2 for a,b in zip(visual_bounds,visual_bounds[1:])]
    return {'method':PROTOCOL,'frame_count':len(times),'duration':duration,'beats':beats,
        'cut_candidates':cuts,'intervals':ranges,'sample_ids':ids,
        'scope':'Every PTS measured; numeric cut candidates, representative geometry only; no exhaustive semantic review.'}


def expand(proposal, mapping, frames, inputs):
    proposal = Montage.model_validate(proposal).model_dump()
    recipes = {r['id']:r for r in proposal['recipes']}
    if len(recipes) != len(proposal['recipes']):raise ValueError('Duplicate recipe IDs')
    beats = {b['id']:b for b in mapping['beats']}; cursors = {k:v['first'] for k,v in beats.items()}
    shots=[];crops=[];times=[f['pts'] for f in frames]
    for row in proposal['intervals']:
        beat=beats.get(row['beat_id']);recipe=recipes.get(row['recipe'])
        if not beat or not recipe:raise ValueError('Unknown beat or geometry recipe')
        if row['first']!=cursors[row['beat_id']] or not row['first']<row['end']<=beat['end']:
            raise ValueError('Every beat must be partitioned completely without gap/overlap: '+row['beat_id'])
        cursors[row['beat_id']]=row['end'];i=len(shots)
        start=times[row['first']];end=times[row['end']] if row['end']<len(times) else inputs['inspect']['duration']
        # Preserve original beat bounds in the external contract; extraction uses precisely the enclosed PTS.
        original=next(b for b in inputs['script']['beats'] if b['id']==row['beat_id'])
        start=max(original['source_start'],start);end=min(original['source_end'],end)
        shot={'beat_id':row['beat_id'],'mode':recipe['mode'],'source_start':start,'source_end':end,
            'reason':recipe['reason'],'evidence_frames':[row['first'],row['end']-1] if row['end']-row['first']>1 else [row['first']],
            'source_decision':'preserve' if recipe['mode']=='A' else 'reframe','picture_xywh':recipe['picture_rect']}
        shots.append(shot)
        if recipe['mode']=='A':
            if any(recipe[k] is not None for k in ('source_rect','picture_rect','background_rect')) or recipe['masks']:
                raise ValueError('Avatar recipe must not include a source crop')
            continue
        for key in ('source_rect','picture_rect','background_rect'):
            if recipe[key] is None or len(recipe[key])!=4:raise ValueError('Incomplete recipe '+recipe['id']+': '+key)
        if not 0<=recipe['background_frame']<len(frames):raise ValueError('Background frame outside source')
        x,y,w,h=recipe['source_rect']
        if recipe['background_mode']=='framed_white':
            from .production_contracts import framed_picture
            recipe=dict(recipe,picture_rect=framed_picture(w,h,recipe['mode']))
            shot['picture_xywh']=recipe['picture_rect']
        crops.append({'shot_index':i,'x':x,'y':y,'width':w,'height':h,
            'preserves_action':'Continuous original interval, original internal motion and order.',
            'excluded_host_captions':recipe['reason'],'freeze_frame':None,
            'caption_masks':[dict(m,start=start,end=end,purpose='speech_subtitle',reason='Geometry recipe speech region') for m in recipe['masks']],
            'scene':{'background_frame':recipe['background_frame'],'background_rect':recipe['background_rect'],
                'picture_xywh':recipe['picture_rect'],'feather_y':recipe['feather_y'],'rationale':recipe['reason'],
                'background_mode':recipe['background_mode'],'caption_band':None}})
    if any(cursors[k]!=b['end'] for k,b in beats.items()):raise ValueError('Missing source interval or beat tail')
    direction={'rationale':'One executable interval/geometry plan; source intervals retained.', 'shots':shots,
        'cleanup_instructions':['Apply bound crops and local speech masks.'], 'uncertainties':proposal['limitations'],
        'donor_style':{'original_compositions':'Representative source geometry, not semantic frame review.',
            'original_rhythm':'Exact PTS and measured boundary candidates.',
            'preserve':['Continuous donor footage, original zoom and internal action.'],
            'adapt':['Replace presenter and clean speech overlays with supported geometry.'],
            'individual_editing_logic':'Reuse geometric recipes over exact source intervals; preserve internal source motion.'}}
    from .director import validate_direction
    direction=validate_direction(direction,inputs,frames)
    plan=validate_crops({'crops':crops,'issues':[],'limitations':proposal['limitations']},shots,
        inputs['inspect']['width'],inputs['inspect']['height'],True,times)
    return direction,plan


def direct(store, claim, base, directory, inputs, cancel):
    from .codex import execute
    from .director import add_usage, progress
    from .frame_selection import selection
    frames=load_frames(base,inputs['inspect'])['frames']
    selected=selection(base,inputs['inspect'],frames,inputs['script'],cancel)
    mapping=clock_map(frames,inputs['script'],read_result(base,selected['metrics']),inputs['inspect']['duration'])
    atomic_json(directory/'interval-map.json',mapping)
    ids=mapping['sample_ids'];data={'script':inputs['script'],'interval_map':mapping,
        'source_width':inputs['inspect']['width'],'source_height':inputs['inspect']['height'],
        'image_index':[{'id':i,'pts':frames[i]['pts']} for i in ids],
        'inspect':{'duration':inputs['inspect']['duration'],'contact_sheets':[frames[i]['image'] for i in ids]}}
    if len(ids)>IMAGE_BUDGET:
        from .production import media_job
        from .files import verified
        from pathlib import Path
        packed=media_job('pack_review',{'frames':[{'label':f'f{i} PTS {frames[i]["pts"]}',
            'path':str(verified(base,frames[i]['image']))} for i in ids],
            'prefix':'geometry-overview','output_dir':str(directory)},directory,cancel)
        data['inspect']['contact_sheets']=[artifact(base,Path(p)) for p in packed['sheets']]
        data['image_format']='Labelled geometry overviews; coordinates always refer to original source dimensions.'
    local=copy.deepcopy(claim);local['spec']['prompt_role']='compact_montage';usage={}
    progress(store,claim,0,len(ids),len(frames),phase='geometry')
    for attempt in range(2):
        folder=directory/f'plan-{attempt}';folder.mkdir(exist_ok=True)
        out,used=execute(local,base,folder,data,cancel,schema_type=Montage,task=TASK);add_usage(usage,used)
        try:
            direction,plan=expand(out['result'],mapping,frames,inputs)
            break
        except ValueError as error:
            if attempt:raise
            data['correction']={'error':str(error),'previous_proposal':out['result'],
                'instruction':'Correct this exact invalid geometry/partition; retain all unaffected intervals and recipes.'}
    package={'protocol':PROTOCOL,'source_sha256':inputs['inspect']['source_sha256'],
        'source_pts':inputs['inspect']['source_pts'],'script_sha256':digest(inputs['script']),
        'direction_sha256':digest(direction),'crops':plan}
    atomic_json(directory/'executable-crops.json',package)
    direction['executable_crops']=artifact(base,directory/'executable-crops.json')
    direction['frame_coverage']={'total_frames':len(frames),'measured_frames':len(frames),
        'selected_frames':len(ids),'reviewed_frames':len(ids),'visual_review_scope':mapping['scope'],
        'report':artifact(base,directory/'interval-map.json')}
    progress(store,claim,len(ids),len(ids),len(frames),phase='geometry_complete')
    out['result']=direction;out['artifacts']=[direction['executable_crops'],direction['frame_coverage']['report']]
    usage['model_calls']=attempt+1;usage['geometry_images']=len(ids)
    return out,usage


def bound_crops(base, direction, inspect, script):
    package=read_result(base,direction['executable_crops'])
    clean={k:v for k,v in direction.items() if k not in ('executable_crops','frame_coverage')}
    if (package['protocol']!=PROTOCOL or package['source_sha256']!=inspect['source_sha256'] or
        package['source_pts']!=inspect['source_pts'] or package['script_sha256']!=digest(script) or
        package['direction_sha256']!=digest(clean)):
        raise ValueError('Executable crop plan source/script/direction changed')
    frames=load_frames(base,inspect)['frames']
    return validate_crops(package['crops'],direction['shots'],inspect['width'],inspect['height'],True,[f['pts'] for f in frames])
