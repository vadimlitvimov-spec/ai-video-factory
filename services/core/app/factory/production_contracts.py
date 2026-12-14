import re

from pydantic import Field
from typing import Literal
from .contracts import Strict
from .media_background import framed_picture, framed_variant


class CaptionMask(Strict):
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    rect: list[int] = Field(min_length=4, max_length=4)
    sigma: float = Field(ge=12, le=40, allow_inf_nan=False)
    feather: int = Field(ge=4, le=32)
    purpose: Literal['speech_subtitle']
    reason: str = Field(min_length=1)


class SceneDesign(Strict):
    background_frame: int = Field(ge=0)
    background_rect: list[int] = Field(min_length=4,max_length=4)
    picture_xywh: list[int] = Field(min_length=4,max_length=4)
    feather_y: list[int] = Field(min_length=2,max_length=2)
    rationale: str
    background_mode: Literal['reflected_texture','stationary_texture','source_texture','native_canvas','framed_white']
    caption_band: list[int] | None


class Crop(Strict):
    shot_index: int = Field(ge=0)
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    preserves_action: str
    excluded_host_captions: str
    scene: SceneDesign | None
    freeze_frame: int | None = Field(ge=0)
    caption_masks: list[CaptionMask]


class CropPlan(Strict):
    crops: list[Crop]
    issues: list[str]
    limitations: list[str]


class ProposedScene(SceneDesign):
    # Keep legacy reflection readable in saved plans, but never propose a new
    # mirrored extension of the donor's large blurred shapes.
    background_mode: Literal['stationary_texture', 'source_texture', 'native_canvas', 'framed_white']


class ProposedCrop(Crop):
    scene: ProposedScene | None


class CropProposal(CropPlan):
    crops: list[ProposedCrop]


class MediaReview(Strict):
    decision: str = Field(pattern='^(PASS|REVISE)$')
    issues: list[str]
    observations: list[str]
    limitations: list[str]


class CropCorrection(Strict):
    issue_index: int = Field(ge=0)
    shot_indices: list[int] = Field(min_length=1)
    instruction: str = Field(min_length=1, max_length=2400)


class PrevoiceReview(MediaReview):
    content_decision: Literal['PASS', 'REVISE']
    crop_corrections: list[CropCorrection]


class EncodedReview(MediaReview):
    video_sha256: str = Field(pattern='^[a-f0-9]{64}$')
    review_role: Literal['content', 'visual']


def explicit_picture_rect(shot):
    """Recognize an exact director placement, rather than a prose preference.

    Older saved directions express a repair's locked rectangle in their reason.
    Require one unambiguous rectangle before treating that prose as binding.
    """
    # New plans use one typed field. Prose is never executable geometry. The
    # parser below exists solely for immutable pre-8.3 plans already in jobs.
    if 'picture_xywh' in shot:
        rect=shot['picture_xywh']
        if rect is not None and (not isinstance(rect,list) or len(rect)!=4 or any(type(n)!=int for n in rect)):
            raise ValueError('Invalid structured director picture_xywh')
        return rect
    reason = shot.get('reason', '')
    pattern = r'(?<!\w)picture_xywh\s*=\s*\[\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\]'
    rects = set()
    for match in re.finditer(pattern, reason):
        # A director may cite a rejected placement alongside the chosen one.
        # Treat only an affirmative assignment as a lock; never let a negated
        # example turn a valid plan into a conflicting-rect failure.
        clause = re.split(r'[.;\n]', reason[:match.start()])[-1][-120:]
        if re.search(r'(?:не\s+(?:использовать|возвращать|ставить|назначать|брать|выбирать|применять)\b|'
                     r'запрещ\w*|(?:do\s+not|don.t)\s+use\b|\bavoid\b)', clause, re.IGNORECASE):
            continue
        rects.add(tuple(map(int, match.groups())))
    if len(rects) > 1:
        raise ValueError('Director specifies conflicting exact picture placements')
    return list(next(iter(rects))) if rects else None


def balance_v_picture(scene, shot):
    """Share unused space above and below short V pictures without scaling them.

    The lower 540 pixels remain available for speech captions. Native canvases
    already contain the donor's complete composition and must not be moved.
    """
    if scene['background_mode'] in ('native_canvas','framed_white') or explicit_picture_rect(shot) is not None:
        return
    x, y, width, height = scene['picture_xywh']
    centered_y = min((1920 - height) // 2, 1380 - height)
    if centered_y - y < 160:
        return
    scene['picture_xywh'] = [x, centered_y, width, height]
    scene['rationale'] = scene['rationale'].rstrip() + (
        f' Автоматический баланс V: y={y}→{centered_y}; размер вставки сохранён, '
        'область титров свободна. Новый верхний стык требует проверки на исходных кадрах.'
    )


def validate_crops(plan, shots, width, height, require_scene=False, source_pts=None):
    # Historical plan fixtures did not separate limitations; current model output
    # requires every property for the strict structured-output API.
    crops=[]
    for original in plan['crops']:
        scene=original.get('scene')
        if scene:scene={'background_mode':'reflected_texture','caption_band':None,**scene}
        crops.append(dict(original,scene=scene,freeze_frame=original.get('freeze_frame'),caption_masks=original.get('caption_masks',[])))
    data=CropPlan.model_validate(dict(plan,crops=crops,limitations=plan.get('limitations',[]))).model_dump()
    required={i for i,s in enumerate(shots) if s['mode']!='A'}
    indexes=[c['shot_index'] for c in data['crops']]
    if set(indexes)!=required or len(indexes)!=len(set(indexes)):
        raise ValueError('One crop per actual B-roll shot is required; missing='+str(sorted(required-set(indexes)))+
                         '; unexpected='+str(sorted(set(indexes)-required))+
                         '; duplicate='+str(sorted({i for i in indexes if indexes.count(i)>1})))
    for crop in data['crops']:
        freeze=crop['freeze_frame'];shot=shots[crop['shot_index']]
        from .caption_cleanup import validate_masks
        validate_masks(crop['caption_masks'], shot, width, height)
        if freeze is not None:
            if (source_pts is None or freeze>=len(source_pts) or
                not shot['source_start']-1e-6<=source_pts[freeze]<shot['source_end']):
                raise ValueError('Freeze frame must be an actual source frame inside the shot')
        if crop['x']+crop['width']>width or crop['y']+crop['height']>height:
            raise ValueError('Crop outside actual source pixels')
        if crop['width']<160 or crop['height']<120:
            raise ValueError('Source crop too small for readable delivery')
        scene=crop.get('scene')
        if require_scene and not scene:raise ValueError('Source background and placement must be reviewed before voice')
        if scene:
            locked = explicit_picture_rect(shots[crop['shot_index']])
            if locked is not None and scene['picture_xywh'] != locked:
                raise ValueError('Crop placement conflicts with exact director picture_xywh')
            if shots[crop['shot_index']]['mode']=='V':balance_v_picture(scene,shots[crop['shot_index']])
            x,y,w,h=scene['background_rect']
            if min(x,y)<0 or min(w,h)<24 or max(w,h)<64 or x+w>width or y+h>height:raise ValueError('Invalid clean source background sample')
            x,y,w,h=scene['picture_xywh'];mode=shots[crop['shot_index']]['mode']
            if scene['background_mode']=='framed_white':
                if scene['picture_xywh']!=framed_picture(crop['width'],crop['height'],mode) or any(scene['feather_y']):
                    raise ValueError('Rounded white frame must preserve the whole picture and its clear outer margin')
            native_pass = mode=='V' and scene['background_mode']=='native_canvas' and scene['caption_band'] is None
            if min(x,y)<0 or min(w,h)<120 or x+w>1080 or y+h>(1920 if native_pass else 870 if mode=='S' else 1380):
                raise ValueError('Picture placement overlaps captions/avatar or exceeds canvas')
            if abs(w/h-crop['width']/crop['height'])>.01:raise ValueError('Picture placement distorts source aspect ratio')
            if min(scene['feather_y'])<0 or sum(scene['feather_y'])>h//3:raise ValueError('Invalid clean-background feather')
            if scene['background_mode']=='native_canvas':
                band=scene['caption_band']
                if (mode!='V' or freeze is not None or (width,height)!=(1080,1920) or
                    scene['picture_xywh'] != [crop[k] for k in ('x','y','width','height')] or
                    (band is not None and (len(band)!=2 or band[0]<y+h or band[0]<1 or band[1]>=height or
                    not 1<=band[1]-band[0]<=400)) or any(scene['feather_y'])):
                    raise ValueError('Native canvas requires an unchanged V picture and a bounded empty caption band below it')
            elif scene['caption_band'] is not None:
                raise ValueError('Caption band requires native canvas')
            if scene['background_mode']=='source_texture' and freeze is not None:
                raise ValueError('Source texture requires an unfrozen source interval')
    if data['issues']:
        raise ValueError('Source cleanup needs revision: '+ '; '.join(data['issues']))
    return data
