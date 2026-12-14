"""Queue adapters for actual files, paid-provider checkpoints and encoded delivery."""
import hashlib
import html
import json
import shutil
import sys
from pathlib import Path

from .codex import execute
from .contracts import digest
from .files import artifact, atomic_json, file_hash, verified
from .handlers import checked
from .production_contracts import CropPlan, CropProposal, MediaReview, PrevoiceReview, EncodedReview, validate_crops
from .production_graph import CRITIC_FOCUSES

MEDIA_PY='/srv/video-factory/projects/stage5/venv/bin/python'
ALIGN_PY='/srv/video-factory/projects/stage5/align-venv/bin/python'


def source_input(inputs):
    return inputs.get('seed', inputs.get('visuals'))


def require_gate(directory):
    from .prevoice_gate import require_prevoice
    try:
        require_prevoice(directory)
    except SystemExit as error:
        # The original CLI gate exits; the durable worker must record a failed
        # stage instead of disappearing with a live lease.
        raise ValueError(str(error)) from error


def copy_ref(base, ref, target):
    src=verified(base,ref)
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,target)
    return artifact(base,target)


def replay_file(claim, name, target, base):
    refs=claim['manifest']['profile']['production']['accepted_replays'][claim['payload']['accepted_replay']]
    ref=refs[name];source=Path(ref['path'])
    if not source.is_file() or file_hash(source)!=ref['sha256']:
        raise ValueError('Accepted asset changed: '+name)
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(source,target)
    return artifact(base,target)


def media_job(action, config, directory, cancel, timeout=1800, python=MEDIA_PY):
    path=directory/(action+'-input.json');atomic_json(path,config)
    try:
        checked([python,str(Path(__file__).with_name('media_pipeline.py')),action,str(path)],directory,timeout,cancel)
    except RuntimeError:
        diagnostic=directory/(action+'-failure.json')
        if diagnostic.is_file():
            from .media_pipeline import safe_media_failure
            data=json.loads(diagnostic.read_text())
            if data==safe_media_failure(data.get('message','')):
                raise ValueError('Media '+action+': '+data['message']) from None
        raise
    return json.loads((directory/(action+'-output.json')).read_text())


def seed(claim,base,directory,inputs,cancel):
    files={}
    for name in ['narration.txt','description.txt','composition/montage.json','composition/captions.json',
                 'evidence/forced-alignment.json','evidence/source-frame-map.json']:
        files[name]=replay_file(claim,name,directory/name,base)
    shots=json.loads(verified(base,files['composition/montage.json']).read_text())
    text=verified(base,files['narration.txt']).read_text().strip()
    paragraphs=[t.strip() for t in text.split('\n\n') if t.strip()]
    chapters=list(dict.fromkeys(s['chapter'] for s in shots))
    if len(paragraphs)!=len(chapters):raise ValueError('Accepted narration chapters changed')
    script={'beats':[{'id':cid,'spoken_text':tx,'visual_action':'Accepted original donor demonstration'} for cid,tx in zip(chapters,paragraphs)]}
    clean=replay_file(claim,'composition/assets/donor-clean.mp4',directory/'donor-clean.mp4',base)
    source=inputs['acquire']['source']
    expected=claim['manifest']['profile']['production']['accepted_replays'][claim['payload']['accepted_replay']]['assets/donor.mp4']['sha256']
    if source['sha256']!=expected:raise ValueError('Replay donor differs from accepted original')
    sampled=media_job('sample',{'video':str(verified(base,clean)),'shots':shots,'output_dir':str(directory)},directory,cancel)
    sheets=[artifact(base,Path(p)) for p in sampled['sheets']]
    return {'replay':True,'script':script,'narration':files['narration.txt'],'source':source,'files':files,
            'clean':clean,'shots':shots,'duration':shots[-1]['end'], 'contact_sheets':sheets,
            'artifacts':list(files.values())+[clean]+sheets,'accepted_input_reused':True,'new_encode_required':True},{}


def crop_plan(claim,base,directory,inputs,cancel):
    if claim['spec'].get('repair_candidate'):
        from .repair_workbench import load_candidate
        value=load_candidate(base,claim['spec']['repair_candidate'],inputs['inspect'],
            inputs['handoff']['script'],inputs['handoff']['direction'])
        return {'kind':'crop_plan','result':dict(value['crops'],repair_candidate=claim['spec']['repair_candidate']),
                'repair_candidate':claim['spec']['repair_candidate'],
                'artifacts':[claim['spec']['repair_candidate']]},{'workbench_candidate_reused':True,'model_calls':0}
    direction=inputs['handoff']['direction']
    revisions=[r for r in claim['spec'].get('revision_context',[]) if not isinstance(r,dict) or r.get('source')!='verified_factory_learning']
    if direction.get('executable_crops') and not revisions and not any(claim['spec'].get(k) for k in
            ('crop_revision_scope','crop_revision_baseline','direction_revision')):
        from .compact_montage import bound_crops
        plan=bound_crops(base,direction,inputs['inspect'],inputs['handoff']['script'])
        return {'kind':'crop_plan','result':plan,'artifacts':[direction['executable_crops']]}, {'model_calls':0,'bound_montage_reused':True}
    from .crop_revision import revision_input, merge_revision, producer_claim
    from .crop_fastpath import prompt_inputs
    inputs = revision_input(claim['spec'], base, inputs)
    claim = producer_claim(claim, inputs)
    scope = claim['spec'].get('crop_revision_scope') if inputs.get('previous_crop_plan') else None
    if scope and not set(scope) <= {c['shot_index'] for c in inputs['previous_crop_plan']['crops']}:
        raise ValueError('Crop revision scope differs from the verified baseline')
    if 'direction_revision' in inputs:
        scope = inputs['direction_revision']['changed_shots']
        if not scope:
            proposal = merge_revision({'crops':[], 'issues':[], 'limitations':['Unchanged crop records retained from the verified previous direction.']}, inputs)
            pts=json.loads(verified(base,inputs['inspect']['source_pts']).read_text())
            proposal=validate_crops(proposal,inputs['handoff']['direction']['shots'],inputs['inspect']['width'],inputs['inspect']['height'],require_scene=True,
                source_pts=[float(f['best_effort_timestamp_time']) for f in pts['frames']])
            proposal['crop_revision_baseline']=inputs['crop_revision_baseline']
            return {'kind':'crop_plan','result':proposal,'artifacts':[]},{}
    sampled=media_job('source_sample',{'source':str(verified(base,inputs['handoff']['source']['source'])),
        'source_pts':str(verified(base,inputs['inspect']['source_pts'])),
        'shots':inputs['handoff']['direction']['shots'],'shot_indices':scope,'output_dir':str(directory)},directory,cancel)
    sheets=[artifact(base,Path(p)) for p in sampled['sheets']]
    inputs=dict(inputs,inspect=dict(inputs['inspect'],contact_sheets=sheets,shot_samples=sampled['samples']))
    result,usage=execute(claim,base,directory,prompt_inputs(inputs,scope),cancel,schema_type=CropProposal,task='''Plan concrete source-pixel crop rectangles for each non-A shot, indexed from zero in handoff.direction.shots. In a scoped revision, required_shot_indices and each row's explicit shot_index retain the ORIGINAL indices; never renumber the filtered list. Correct exactly those scenes, preserve everything else.
When required_shot_indices is supplied, return exactly those records: other compatible scenes are retained by the executor. Otherwise, when previous_crop_plan is supplied, return ONLY the crop records that need correction, with their original shot_index. The executor merges this patch into the exact verified baseline and retains omitted records byte-for-byte as structured data, including earlier corrections. Do not rewrite unaffected crops. Return crops=[] only when no crop needs changing AND there is no required_shot_indices list. Report concrete unresolved defects in issues; the merged full plan still undergoes every geometry and pixel check. Without a baseline or explicit scope return every non-A crop. Current direction and the explicit scope supersede historical local repairs; never demand missing old coordinates for a new full plan.
The source contact sheets show first/middle/last ACTUAL original frames for EACH planned non-A shot, labelled with shot index, frame and original PTS. Exclude the original presenter and foreign promotional CTA. Retain useful cards/documents; clean changing donor speech subtitles using a safe crop or timed local blur; never destroy visual content merely to remove English text.
Keep product labels, actions and results readable. Return issues if a clean usable crop cannot be extracted.
Use actual inspect.width/height, never assume this donor has the same layout as a previous donor.
Every crop must include a non-null scene design. Preserve useful donor context, scale and margins inside the whole S picture: prefer a wider clean crop including useful original surroundings, rather than enlarging a tight graphic crop to fill the panel. The approved framed_white design may replace only the external field; native_canvas/source_texture remain valid for useful native surroundings or motion without UI loss.
scene.picture_xywh is the final 1080x1920 picture rectangle (S must end above y=870; V above y=1380 except unchanged native_canvas with caption_band=null may use the full1920 height), preserving aspect ratio. In portrait S prefer original scale/position normalized to width1080. Keep intentional zooms already present in the source.
If a direction shot has a non-null picture_xywh field, that exact placement is binding. If the field is null, choose feasible geometry; prose examples in reason are not binding. Legacy directions without the field may contain an exact picture_xywh=[x,y,w,h] in reason. Preserve a binding placement or report a concrete conflict; do not center it automatically. Every visible picture/background join is checked on the produced frames before voice.
For short unframed V pictures, balance unused margins where source preservation allows it. Honor explicit picture_xywh; edge anchoring is valid when useful content touches the original edge. Prefer owner-approved framed_white for useful screen-based S/V inserts whenever the whole source picture fits the existing size/readability limits, and use it immediately for difficult picture/background edges. The renderer supplies a rounded OUTER double contour with near-black outer line, thin gray inner line, white spacer/mat and soft shadow on warm ivory with static soft sunlight-blinds bands. Keep all original corners rectangular inside the frame. Do not request new image generation or paid design assets. The intentional frame, shadow and light bands are valid. Preserve complete readable UI/cards in planned S within existing fitting limits; height alone is not a reason to request a long V block. Report concrete fit/readability conflicts without cutting useful content. Only seamless layouts require matching picture/background joins.
scene.background_frame is an actual original frame number. scene.background_rect selects representative ORIGINAL background texture, with each dimension >=24 and at least one >=64 pixels. Exclude readable text, captions, host, foreground graphics/UI and identifiable moving-object shadows. A donor's already defocused abstract backdrop is legitimate original background even when it was made from a blurred copy of its UI; do not reject that texture merely for its origin. Never sample the sharp foreground card or invent a blur. For stationary_texture choose a locally featureless peripheral patch with the correct tone at the picture edges. Do not feed a broad spiral, page-shaped blur, leaf shadow or horizontal band into texture extension: these are structured shapes, even when defocused. Use a broad sample only if it is genuinely featureless and preserves the required left/right palette. Choose clean feather margins long enough to remove a tonal seam without touching a card or its shadow. No automatic reflection is performed for new proposals. Samples below the donor captions may preserve more native background than a narrow strip above the demonstration; consider all supplied full source images. Retain changing native surroundings inside the main video crop, preserve light/dark scene changes, and require processed review to reject seams or obvious repeated shapes. scene.feather_y is [top,bottom] in output pixels, normally [0,0]; nonzero values blend ONLY verified EMPTY background margins, including existing defocused texture, never product pixels or their distinct shadows. Explain background, placement and any feather in scene.rationale. If no usable original background is available, report the concrete geometric conflict rather than treating all native blur as forbidden UI.
caption_masks is a list (empty when unnecessary) of timed local Gaussian blurs: start/end are absolute SOURCE seconds (end exclusive); rect=[x,y,width,height] in original source pixels; sigma=12..40 source pixels, feather=4..32 pixels, purpose="speech_subtitle", reason identifies the speech line and protected content. Use only a small speech region (at most 15% area, 20% height), with padded soft edges; keep titles/logos/document text untouched. Split masks when position or protected content changes. A stable safe speech area may use one mask for the entire shot, without measuring each word change. Use this when cropping would damage useful content; never erase the whole card or switch it to A. Inspect processed before/active/after frames; readable leftovers require adjusting the exact mask.
Choose scene.background_mode explicitly: source_texture follows real source dimming/light changes by extending the SAME verified clean background_rect from every exact source frame; inspect that it stays featureless and free of host/text/product throughout. Do not split smooth fades into one-frame scenes. No freeze_frame is supported in this mode. stationary_texture extends verified featureless original grain/palette without reflecting low-frequency bands. Reflected texture is supported only for unchanged saved legacy scenes; it is unavailable for new proposals because repeating blurred spiral/page shapes produces mirrored loops and stripes. For an already moving abstract donor backdrop in V, native_canvas retains the full original source frame: source must be 1080x1920, picture_xywh must equal the crop x/y/width/height without rescaling, feather_y=[0,0]. Use caption_band=null to retain the source unchanged, including card/product/document text; an unchanged full1080x1920 crop is supported. Supply caption_band=[top,bottom] ONLY around donor captions on otherwise EMPTY background below the picture, strictly inside the source, max400px high. Pixels inside this narrow band interpolate between same-frame background above/below; all outside pixels remain from the source. This is never a tool for hiding a host, product, action, logo, legible UI or reconstructing useful content. Verify both anchors stay clean across the interval; if not, use another supported layout/interval. caption_band must be null for other modes. Native source dark/light motion is preserved, not flattened or invented. A still sample still records provenance, but native_canvas uses the same-time moving original background.
This is a proposed crop, not a claim that pixels have been inspected after processing.
freeze_frame is null for video. If direction explicitly requires holding an observed source frame, set its exact zero-based index inside that shot's source interval. The renderer will actually hold that frame, without invented scrolling or motion; do not leave a required still as prose only. Never freeze an action that must remain moving. Native_canvas cannot be used with freeze_frame.
issues contains concrete present blockers only. Put sampled-review uncertainty and downstream processed-crop/encoding checks in limitations, not issues. Actual crops will be reviewed separately before voice.''')
    pts=json.loads(verified(base,inputs['inspect']['source_pts']).read_text())
    if scope and {c['shot_index'] for c in result['result']['crops']} != set(scope):
        raise ValueError('Crop correction must cover exactly the requested scenes')
    result['result']=validate_crops(merge_revision(result['result'],inputs),inputs['handoff']['direction']['shots'],inputs['inspect']['width'],inputs['inspect']['height'],require_scene=True,
        source_pts=[float(f['best_effort_timestamp_time']) for f in pts['frames']])
    result['artifacts']=sheets+[artifact(base,directory/'source_sample-output.json')]
    if inputs.get('crop_revision_baseline',{}).get('visuals'):
        result['result']['crop_revision_baseline']=inputs['crop_revision_baseline']
    return result,usage


def prepare_visuals(claim,base,directory,inputs,cancel):
    import copy
    from .crop_fastpath import reusable_visuals, clip_key, clip_artifacts, recipe_sha
    handoff=copy.deepcopy(inputs['handoff']);shots=handoff['direction']['shots'];crops=inputs['crops']['crops']
    source=handoff['source']['source'];clips=[];fresh=[];reused=[]
    previous=reusable_visuals(base,inputs)
    cache={c['shot_index']:c for c in previous['clips']} if previous else {}
    candidate_ref=claim.get('spec',{}).get('repair_candidate') or inputs['crops'].get('repair_candidate')
    if candidate_ref:
        from .repair_workbench import reusable_probes
        cache.update(reusable_probes(base,candidate_ref,inputs['inspect'],handoff['script'],handoff['direction']))
    source_path=str(verified(base,source));pts=inputs['inspect']['source_pts'];pts_path=str(verified(base,pts))
    if handoff['direction'].get('executable_crops'):
        from .repair_workbench import batch_probes, geometry_checkpoint
        from .frame_evidence import load_frames
        root=geometry_checkpoint(base,inputs);root.mkdir(parents=True,exist_ok=True)
        needed=[c for c in crops if not (cache.get(c['shot_index'],{}).get('cache_key')==clip_key(source,pts,shots[c['shot_index']],c)
                                       and cache.get(c['shot_index'],{}).get('review_frames'))]
        tested=batch_probes(base,root,needed,shots,inputs,[f['pts'] for f in load_frames(base,inputs['inspect'])['frames']],cancel)
        outcomes=[];errors=[]
        for c,(report,ref,failures) in zip(needed,tested):
            i=c['shot_index'];outcomes.append({'shot_index':i,'report':ref,'failures':failures})
            if report:
                shots[i]=report['shot'];cache[i]=report['prepared_clip']
            else:errors.append('shot '+str(i)+': '+'; '.join(f['error'] for f in failures))
        atomic_json(root/'outcomes.json',{'source':source,'source_pts':pts,'script_sha256':digest(handoff['script']),
                    'direction':handoff['direction'],'outcomes':outcomes})
        if errors:raise ValueError('Compact geometry requires targeted recovery: '+' | '.join(errors))
        crops=[cache[c['shot_index']]['crop'] for c in crops]
        # This produced direction describes the exact applied frame placement.
        # The immutable upstream proposal remains available in its own checkpoint.
        handoff['direction'].pop('executable_crops',None)
    for c in crops:
        i=c['shot_index'];s=shots[i];p=directory/f'crop-{i:03}.mp4'
        key=clip_key(source,pts,s,c);old=cache.get(i)
        if old and old.get('cache_key')==key and old.get('review_frames'):
            clips.append(old);reused.append(i);continue
        extra=media_job('extract_crop',dict(source=source_path,crop=c,target=str(p),source_start=s['source_start'],source_end=s['source_end'],
            source_pts=pts_path,output_dir=str(directory)),directory,cancel,timeout=480)
        clip={'shot_index':i,'crop':c,'file':artifact(base,p),'cache_key':key,**extra}
        clips.append(clip);fresh.append(clip)
    text='\n\n'.join(b['spoken_text'] for b in handoff['script']['beats'])
    (directory/'narration.txt').write_text(text)
    from .frame_evidence import frame_paths
    scenes=media_job('prepare_scenes',{'source':source_path,
        'source_frames':frame_paths(base,inputs['inspect'],[c['crop']['scene']['background_frame'] for c in fresh]),
        'clips':[dict(c,path=str(verified(base,c['file'])),mode=shots[c['shot_index']]['mode'],
                      source_start=shots[c['shot_index']]['source_start'],source_end=shots[c['shot_index']]['source_end']) for c in fresh],'output_dir':str(directory)},directory,cancel)
    sampled=media_job('crop_sample',{'clips':scenes['clips'],'save_frames':True,'output_dir':str(directory)},directory,cancel)
    scene_files=[]
    for clip,prepared in zip(fresh,scenes['clips']):
        for key,pathkey in [('background','background_path'),('background_sample','background_sample_path'),('background_source','reference_path')]:
            clip[key]=artifact(base,Path(prepared[pathkey]));scene_files.append(clip[key])
        if prepared.get('background_video_path'):
            clip['background_video']=artifact(base,Path(prepared['background_video_path']));scene_files.append(clip['background_video'])
        clip['review_frames']=[{'label':r['label'],'file':artifact(base,Path(r['path']))} for r in sampled['frames'] if r['shot_index']==clip['shot_index']]
    sheets=visual_sheets(base,directory,clips,cancel)
    return {'replay':False,'script':handoff['script'],'direction':handoff['direction'],'narration':artifact(base,directory/'narration.txt'),
            'source':source,'clips':clips,'contact_sheets':sheets,'duration':inputs['inspect']['duration'],
            'media_recipe_sha256':recipe_sha(),'reused_shots':reused,
            'crop_revision_baseline':inputs['crops'].get('crop_revision_baseline',{}),
            'artifacts':[r for c in clips for r in clip_artifacts(c)]+sheets+[artifact(base,directory/'narration.txt')]},{}


def visual_sheets(base,directory,clips,cancel,prefix='review-sheet'):
    rows=[]
    for c in clips:
        i=c['shot_index']
        for key,label in [('background_source','original source'),('background_sample','clean background sample')]:
            if key=='background_sample' and c['crop'].get('scene',{}).get('background_mode')=='framed_white':continue
            rows.append({'label':f'shot {i} {label}','path':str(verified(base,c[key]))})
        rows.extend({'label':r['label'],'path':str(verified(base,r['file']))} for r in c['review_frames'])
    sampled=media_job('pack_review',{'frames':rows,'prefix':prefix,'output_dir':str(directory)},directory,cancel)
    return [artifact(base,Path(p)) for p in sampled['sheets']]


def visual_review(claim,base,directory,inputs,cancel):
    from .review_policy import composition_facts
    from .crop_fastpath import review_scope,review_binding
    src=source_input(inputs)
    scope=review_scope(base,src,inputs) if not src['replay'] else None
    data={'source':src,'inspect':{'duration':src['duration'],'contact_sheets':src['contact_sheets']}}
    if 'audit' in inputs and 'inspect' in inputs:
        original=inputs['inspect']
        data['original_evidence']={'audit':inputs['audit'],'transcript':original['transcript'],
            'source_sha256':original['source_sha256'],'contact_sheets':original['contact_sheets']}
        data['inspect']['contact_sheets']=original['contact_sheets']+src['contact_sheets']
    if scope:
        clips=[c for c in src['clips'] if c['shot_index'] in scope['review_shots']]
        sheets=visual_sheets(base,directory,clips,cancel,'revision-review-sheet')
        data={'source':{k:src[k] for k in ('script','direction','duration')},'revision_scope':scope,
              'clips':clips,'inspect':{'duration':src['duration'],'contact_sheets':sheets}}
    data['composition_facts']=composition_facts(src)
    # Reuse saved actual pixels; no new extraction or additional review stage.
    details=[]
    for clip in src.get('clips', []):
        i=clip['shot_index']
        if src['direction']['shots'][i]['mode']=='V' and clip.get('review_frames') and (not scope or i in scope['review_shots']):
            details.extend([{'shot_index':i,'kind':'original','file':clip['background_source']},
                {'shot_index':i,'kind':'prepared','file':clip['review_frames'][len(clip['review_frames'])//2]['file']}])
    data['composition_details']=details
    data['inspect']['contact_sheets']=data['inspect']['contact_sheets']+[d['file'] for d in details]
    result,usage=execute(claim,base,directory,data,cancel,schema_type=PrevoiceReview,task='''Review the supplied ACTUAL cleaned media samples against the exact script.
Return content_decision=PASS only when source/script fidelity and direction have no concrete blockers. crop_corrections gives one entry per issues item ONLY when that blocker can be solved by changing the existing crops/backgrounds/masks, without changing script or direction. Use original zero-based shot_indices and a concrete actionable instruction. For ambiguous causes, source/wording/montage problems, or unsupported remedies, leave crop_corrections empty so the repair agent diagnoses them. Never invent a crop remedy for a content defect. PASS requires issues=[] and crop_corrections=[].
When revision_scope is supplied, a prior independent review accepted the exact unchanged content and all other scene assets. Check every changed scene, its picture/background joins and transitions to the supplied neighboring scenes; the previous_verdict lists the defects to resolve. Keep its sampling limitations. Reuse its content verdict only while no new contradictory evidence appears. The executor combines this new review with the SHA-bound prior evidence; you are not claiming to have re-viewed omitted scenes. Any new observed content problem still requires content_decision=REVISE and a blocker.
This is the single independent pre-voice content AND visual review. When original_evidence is supplied, compare the Russian script to its original transcript/audit and source images: mistranslations, omitted useful facts, invented claims, product names, action order and own_cta. Compare direction to the actual crops and source evidence, including useful source actions replaced with A. Do not trust the writer/director rationale as proof. Original source contact sheets precede the cleaned media samples. Request only concrete current corrections, not another separate plan approval.
These are source-derived crop pixels already acquired, not plans. Assess whether product names/actions/results survive,
the original presenter and foreign promotional CTA have been excluded, and spoken lines match the visual meaning. Card headings, logos and document text must remain. Donor speech subtitles must be cropped out or made unreadable by localized soft blur. Reject readable speech remnants, missed timing, hard mask edges, or damaged product/document content.
Compare original donor scene/background source samples, the extracted clean texture samples, and the actual composed 1080x1920 canvases. Reject lost useful source context, unrequested enlargement, wrong source light/dark palette, visible reflected objects/text, texture seams, stretched edges, or a background sample taken inside a product graphic. The approved framed_white external ivory field and static sunlight-blinds bands intentionally differ from the source background; inspect source fidelity inside its whole rectangular picture and the integrity/readability of the designed exterior. A matching crop alone is insufficient. Preserve source zoom only where the source already has it.
Apply the shared visual acceptance rules to composition_facts and the full-size composition_details after the contact sheets. Check that S carries the main presentation and V/A serve brief content accents; a complete readable UI in S is valid, not a reason to demand V. Identify an unjustified long V/A passage by its specific scenes and missing content/fit reason; do not enforce equal shares, percentages or a cycle. Check short V placement and joins; preserve whole tall cards within existing fitting limits and native motion. Honor source-preserving edge anchoring and owner-approved framed_white; its double contour, white spacer/mat, soft shadow and warm ivory field with static sunlight-blinds bands are intentional design supplied by the renderer. The rounded OUTER frame must preserve all source corners. Do not demand seamless texture from a framed picture; retain numerical fit/readability limits and actual-pixel checks.
On replay, full-avatar placeholder backgrounds in A shots are intentional and will be replaced by the accepted avatar.
Return PASS with issues=[] only when there are no concrete blockers to voice. List sampled-review limitations honestly.
Do not block for avatar/captions/audio/final encoding that this stage necessarily precedes.''')
    verdict=result['result']
    if verdict['decision']=='PASS' and (verdict['issues'] or verdict['content_decision']!='PASS' or verdict['crop_corrections']):
        raise ValueError('Inconsistent prevoice review verdict')
    if verdict['decision']=='REVISE' and not verdict['issues']:
        raise ValueError('Revision review must identify a concrete blocker')
    result['review_binding']=review_binding(src,inputs)
    result['review_scope']=scope
    if scope:result.setdefault('artifacts',[]).extend(sheets)
    return result,usage


def prevoice(claim,base,directory,inputs):
    src=source_input(inputs);review=inputs['visual_review']
    if review['decision']!='PASS' or review['issues'] or review.get('content_decision','PASS')!='PASS':
        raise ValueError('Actual-visual editorial review requires revision: '+ '; '.join(review['issues'])[:1000])
    if not src['replay']:
        from .media_align import alignment_tokens
        from .review_policy import pronunciation_map
        alignment_tokens(verified(base,src['narration']).read_text(),pronunciation_map(src['script'],claim['spec'].get('pronunciation_aliases')))
    (directory/'planning').mkdir();(directory/'assets').mkdir()
    copy_ref(base,src['narration'],directory/'narration.txt')
    copy_ref(base,src['source'],directory/'assets/donor.mp4')
    # Verify all reviewed derived files again before binding their hashes.
    for ref in src['artifacts']:verified(base,ref)
    text=(directory/'narration.txt').read_text().strip();ts=hashlib.sha256(text.encode()).hexdigest()
    preserved=claim['spec'].get('preserve_script_sha256')
    if preserved and ts!=preserved:
        raise ValueError('Адресная правка изменила текст сохранённого голоса; требуется отдельная правка речи')
    ds=src['source']['sha256'];ids=[b['id'] for b in src['script']['beats']]
    rows=[{'beat':i,'path':'assets/donor.mp4','sha256':ds,'visual_role':'licensed_donor_footage','visual_policy':'licensed_donor_reedit_v1'} for i in ids]
    binding=hashlib.sha256(json.dumps(sorted(rows,key=lambda x:(x['beat'],x['path'])),sort_keys=True,separators=(',',':')).encode()).hexdigest()
    report={'review':review,'script_sha256':ts,'reviewed_derived_assets':src['artifacts'],'source_sha256':ds,
            'scope':'actual cleaned sampled frames, not every frame or human listening'}
    atomic_json(directory/'planning/editorial-review.json',report)
    contract={'visual_policy':'licensed_donor_reedit_v1','script_sha256':ts,'required_beat_ids':ids,
      'donor_authorization':{'user_confirmed_rights':True,'instruction_excerpt':claim['manifest']['profile']['rights_context'],
        'source_path':'assets/donor.mp4','source_sha256':ds},
      'beats':[{'id':b['id'],'spoken_excerpt':b['spoken_text'],'visual_assets':[{'path':'assets/donor.mp4','sha256':ds,'visual_role':'licensed_donor_footage'}]} for b in src['script']['beats']],
      'editorial_review':{'script_sha256':ts,'visual_binding_sha256':binding,'report_path':'planning/editorial-review.json',
        'report_sha256':file_hash(directory/'planning/editorial-review.json'),'decision':'READY_FOR_VOICE','unresolved_major_issues':[]}}
    atomic_json(directory/'planning/prevoice-readiness.json',contract);require_gate(directory)
    return {'gate':'PASS','script_sha256':ts,'gate_directory':str(directory.relative_to(base)),
            'narration':artifact(base,directory/'narration.txt'),'artifacts':[artifact(base,directory/'planning'/p) for p in ['prevoice-readiness.json','editorial-review.json']]},{}


def alignment(claim,base,directory,inputs,cancel):
    src=source_input(inputs);voice=inputs['voice']['audio']
    if src['replay']:
        ref=copy_ref(base,src['files']['evidence/forced-alignment.json'],directory/'alignment.json')
        data=json.loads(verified(base,ref).read_text())
        if data['provenance']['audio_sha256']!=voice['sha256']:raise ValueError('Alignment belongs to a different voice')
    else:
        from .review_policy import pronunciation_map
        aliases=directory/'pronunciation-aliases.json';atomic_json(aliases,pronunciation_map(src['script'],claim['spec'].get('pronunciation_aliases')))
        checked([ALIGN_PY,str(Path(__file__).with_name('media_align.py')),str(verified(base,voice)),str(verified(base,src['narration'])),str(directory/'alignment.json'),str(aliases)],directory,1200,cancel)
        ref=artifact(base,directory/'alignment.json');data=json.loads(verified(base,ref).read_text())
    result={'alignment':ref,'duration':data['provenance']['duration'],'voice_sha256':voice['sha256'],
            'artifacts':[ref]+([] if src['replay'] else [artifact(base,aliases)])}
    if not src['replay'] and claim['spec'].get('prepare_timeline_while_avatar'):
        folder=directory/'prepared';folder.mkdir()
        prepared=prepare_timeline(claim,base,folder,dict(inputs,alignment=result),cancel)
        result['prepared_timeline']=prepared;result['artifacts']+=prepared['files']
    return result,{}


def timeline_binding(inputs):
    from .crop_fastpath import recipe_sha
    src=source_input(inputs)
    return digest({'script':src['script'],'direction':src['direction'],'clips':src['clips'],
        'voice':inputs['voice']['audio'],'alignment':inputs['alignment']['alignment'],
        'duration':inputs['alignment']['duration'],'media_recipe':recipe_sha()})


def prepare_timeline(claim,base,directory,inputs,cancel):
    """B-roll, captions and audio do not wait for remote avatar generation."""
    src=source_input(inputs);assets=directory/'composition/assets';assets.mkdir(parents=True,exist_ok=True)
    copy_ref(base,inputs['voice']['audio'],assets/'narration.mp3')
    config={'output_dir':str(directory),'alignment':str(verified(base,inputs['alignment']['alignment'])),
        'script':src['script'],'replay':False,'duration':inputs['alignment']['duration'],'direction':src['direction'],
        'clips':[dict(c,path=str(verified(base,c['file'])),background_path=str(verified(base,c['background'])),
            **({'background_video_path':str(verified(base,c['background_video']))} if c.get('background_video') else {})) for c in src['clips']]}
    for name in ['Manrope.ttf','gsap.min.js']:
        ref=claim['manifest']['profile']['production']['accepted_replays']['zhilnikov-v2']['composition/assets/'+name]
        if file_hash(Path(ref['path']))!=ref['sha256']:raise ValueError('Shared render asset changed')
        shutil.copyfile(ref['path'],assets/name)
    checked(['ffmpeg','-nostdin','-v','error','-i',str(assets/'narration.mp3'),'-af','loudnorm=I=-15:TP=-1.5:LRA=11',
        '-ar','48000','-ac','2','-y',str(assets/'narration-master.wav')],directory,120,cancel)
    out=media_job('compose',config,directory,cancel,timeout=1800)
    return {'binding':timeline_binding(inputs),'output':out,'composition':str((directory/'composition').relative_to(base)),
        'files':[artifact(base,p) for p in sorted((directory/'composition').rglob('*')) if p.is_file()]}


def reuse_timeline(base,directory,inputs):
    prepared=inputs['alignment'].get('prepared_timeline')
    if not prepared or prepared['binding']!=timeline_binding(inputs):return None
    root=(base/prepared['composition']).resolve()
    if not root.is_relative_to(base.resolve()):raise ValueError('Prepared timeline outside job')
    for ref in prepared['files']:
        path=verified(base,ref);target=directory/'composition'/path.relative_to(root)
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    return prepared['output']


def compose(claim,base,directory,inputs,cancel):
    src=source_input(inputs);assets=directory/'composition/assets';assets.mkdir(parents=True)
    media={}
    avatar_name='avatar-iii.mp4' if src['replay'] else 'avatar-original.mp4'
    for key,ref,name in [('voice',inputs['voice']['audio'],'narration.mp3'),('avatar',inputs['avatar']['video'],avatar_name)]:
        media[key]=copy_ref(base,ref,assets/name)
    config={'output_dir':str(directory),'alignment':str(verified(base,inputs['alignment']['alignment'])),
            'script':src['script'],'replay':src['replay'],'duration':inputs['alignment']['duration']}
    if src['replay']:
        copy_ref(base,src['clean'],assets/'donor-clean.mp4')
        config['shots']=src['shots'];config['captions']=json.loads(verified(base,src['files']['composition/captions.json']).read_text())
        for name in ['composition/assets/avatar-rounded-scene.mp4','composition/assets/narration-master.wav','composition/assets/Manrope.ttf','composition/assets/gsap.min.js']:
            replay_file(claim,name,assets/Path(name).name,base)
        out=media_job('compose',config,directory,cancel,timeout=1800)
    else:
        out=reuse_timeline(base,directory,inputs)
        if out is None:out=prepare_timeline(claim,base,directory,inputs,cancel)['output']
    if not src['replay']:
        checked([MEDIA_PY,str(Path(__file__).with_name('media_normalize.py')),
                 '--input',str(assets/'avatar-original.mp4'),'--output',str(assets/'avatar-iii.mp4'),
                 '--duration',str(inputs['alignment']['duration'])],directory,600,cancel)
        framing=[] if claim['manifest']['profile']['avatar']['look_id']=='demo_avatar_01' else ['--framing','full_frame_fit']
        checked([MEDIA_PY,str(Path(__file__).with_name('media_matte.py')),'--input',str(assets/'avatar-iii.mp4'),
                 '--output',str(assets/'avatar-rounded-scene.mp4'),'--backdrop',str(assets/'donor-clean.mp4')]+framing,directory,3600,cancel)
    refs=[artifact(base,p) for p in sorted((directory/'composition').rglob('*')) if p.is_file()]
    return {'composition':str((directory/'composition').relative_to(base)),'files':refs,'shots':out['shots'],'captions':out['captions'],
            'duration':out['duration'],'voice':media['voice'],'avatar':media['avatar'],'artifacts':refs},{}


def render(claim,base,directory,inputs,cancel):
    comp=inputs['compose'];[verified(base,r) for r in comp['files']]
    project=base/comp['composition'];version=claim['manifest']['profile']['production']['hyperframes_version']
    # Stable pin chosen at release; deployment probes latest before accepting the release.
    checked(['npx','hyperframes@'+version,'timeline','--json'],project,120,cancel)
    timeline=(project/'process.stdout').read_text();(directory/'timeline.json').write_text(timeline)
    output=directory/'candidate.mp4'
    checked(['npx','hyperframes@'+version,'render','--output',str(output),'--fps','30','--workers','4','--quality','delivery'],project,3600,cancel)
    shutil.copyfile(project/'process.stdout',directory/'render.log')
    ref=artifact(base,output)
    return {'video':ref,'artifacts':[ref,artifact(base,directory/'render.log'),artifact(base,directory/'timeline.json')],'rendered_on':'existing_linux_server'},{}


def encoded_qa(claim,base,directory,inputs,cancel):
    comp=inputs['compose'];ref=inputs['render']['video']
    result=media_job('qa',{'output_dir':str(directory),'video':str(verified(base,ref)),
        'composition':str(base/comp['composition']),'shots':comp['shots'],'captions':comp['captions'],
        'duration':comp['duration'],'source':str(verified(base,source_input(inputs)['source'])),
        'replay':source_input(inputs)['replay']},directory,cancel,timeout=1800)
    audio=media_job('audio_qa',{'output_dir':str(directory),'video':str(verified(base,ref)),
        'voice':str(verified(base,inputs['voice']['audio'])),'avatar':str(verified(base,inputs['avatar']['video']))},directory,cancel,python=ALIGN_PY)
    checked([ALIGN_PY,str(Path(__file__).with_name('transcribe.py')),str(verified(base,ref)),str(directory/'encoded-asr.json')],directory,900,cancel)
    sheets=[artifact(base,Path(p)) for p in result.pop('sheets')]
    details=[{'label':d['label'],'file':artifact(base,Path(d['path']))} for d in result.pop('visual_details')]
    return {'video':ref,'measurements':result,'audio':audio,'asr':json.loads((directory/'encoded-asr.json').read_text()),
            'contact_sheets':sheets,'visual_details':details,
            'artifacts':sheets+[d['file'] for d in details]+[artifact(base,directory/p) for p in ['qa-output.json','audio_qa-output.json','encoded-asr.json']],
            'review_scope':'all output frames decoded; boundary/midpoint pixels compared; sampled visual review; no human listening'},{}


def critic(claim,base,directory,inputs,cancel):
    qa=inputs['qa'];comp=inputs['compose']
    key=claim['spec']['key']
    if key not in CRITIC_FOCUSES:raise ValueError('Unknown encoded review role')
    role=key.removeprefix('critic_')
    data={'qa':qa,'script':source_input(inputs)['script'],'shots':comp['shots'],'captions':comp['captions'],
          'inspect':{'duration':comp['duration'],'contact_sheets':qa['contact_sheets']}}
    if role=='visual':
        from .review_policy import composition_facts
        data['composition_facts']=composition_facts(source_input(inputs))
        data['inspect']['contact_sheets']=qa['contact_sheets']+[d['file'] for d in qa.get('visual_details',[])]
    if claim['payload'].get('revision'):
        data['operator_correction']={'note':claim['payload']['revision']['note'],'applied_plan':comp.get('revision_plan')}
    if comp.get('background_repair'):data['background_repair']=comp['background_repair']
    task='''Independently review the actual ENCODED MP4 evidence, identified by qa.video.sha256.
Images are encoded boundary/midpoint frames, not preview HTML. Check your assigned focus and flag concrete defects.
All frames were decoded for integrity; pixel/layout checks are sampled. Audio is assessed using ASR and correlation,
not human listening. Do not invent lip-sync or pronunciation verification. Return PASS/issues=[] only without concrete
blockers; limitations are separate from defects. This is not user acceptance. Do not demand new paid generation for
mere uncertainty when evidence supports the preserved accepted source. Return the exact qa.video.sha256 in video_sha256.
Review independently from the other critic; no previous decision is evidence that this file is correct.
'''
    if role=='content':
        task+='''Set review_role to content. Compare encoded ASR to the fixed spoken script and CTA, allowing ordinary ASR spelling/segmentation uncertainty.
An uncorroborated ASR inflection/ending difference is not proof that the generated speech changed. Identify a concrete changed meaning or corroborating audio evidence before treating it as a blocker; otherwise record the exact uncertain interval in limitations. This does not excuse supported omissions, wrong names, changed claims or technical audio failures. Never claim to have listened to audio from text evidence.
Check product names, omitted or added speech, demonstration order and text/action consistency using shots and actual frames.
Read audio correlation, lag, drift and loudness measurements; do not turn those metrics into claims of human listening.
Flag concrete changes of meaning or technical failures. Visual design and layout cadence belong to the separate visual review.
'''
    else:
        task+='''Set review_role to visual. Inspect S as the main presentation, brief meaningful V/A accents and avatar continuity. Do not reject sustained useful S or demand equal mode shares/a fixed cycle. Identify unjustified long V/A blocks with their actual scene/time and content/fit evidence.
After the contact sheets, the attached visual_details are full-resolution ORIGINAL/ENCODED frame pairs in the listed order. Inspect these pixels, not only the thumbnails. Compare source surroundings and scale, and scan all the empty output field around each picture.
Compare useful source cards/documents/actions against the output, INCLUDING source pairs for A shots. Mentioning the name in speech or captions does not preserve its visual. A source-host interval may legitimately use our avatar; a lost useful card/document requires REVISE.
The rounded panel requirement applies to the presenter panel, not to the donor B-roll rectangle. Square source-picture corners alone are not a defect. Do not require rounded upper B-roll corners or redesign the accepted layout.
Inspect the actual picture/background join and the area between B-roll and the avatar in EVERY split scene.
Apply the same shared visual acceptance rules used before voice, using composition_facts and actual encoded pairs. Preserve tall source cards, source-preserving edge anchoring and native moving canvases. Owner-approved framed_white permits uniform fitting within the existing numerical limits, preserving the whole rectangular source picture inside a rounded OUTER double contour: near-black outer line, thin gray inner line, white spacer/mat and soft shadow, on warm ivory with static soft sunlight-blinds bands. Treat this external design as intentional; do not require seamless texture, clip source corners or remove useful source content to balance margins. Its intentional static light bands are not source ghost activity or stretched source edges.
Use the ORIGINAL/ENCODED paired frames to assess source-faithful scene context, light/dark changes, margins and scale. Output/source clocks differ; use the supplied mapping. Reject added enlargement and lost surrounding source background, but preserve zoom already present in the donor. Inspect the ENTIRE empty field for stretched vertical columns, ghost activity, seams in texture, or remnants of the donor presenter or foreign promotional CTA. Original card/document text is permitted, including English. Changing donor speech subtitles are different: reject readable remnants. Inspect all supplied before/active/after mask samples for complete coverage and soft localized edges; no blur over useful document content. A localized blurred trace is expected, but words must no longer be readable. Adjacent-row continuity, similarity to a previous delivery, and a previous PASS never excuse these defects.
A full-width abrupt color boundary, separator strip, or incoherent empty background is a concrete design defect,
even if encoded pixels match the composition or other metrics pass. Distinguish intended edges INSIDE the donor
graphic from an artificial edge where its crop meets the extended background. Check readability on the actual
background; do not infer visual quality solely from metrics. Spoken ASR and audio metrics belong to the separate content review.
'''
        avatar_profile=claim['manifest']['profile'].get('avatar',{})
        if avatar_profile.get('look_id') and avatar_profile['look_id']!='demo_avatar_01':
            data['selected_presenter']={'name':avatar_profile.get('name'),'look_id':avatar_profile['look_id'],
                                        'framing':'full_frame_fit'}
            task+='''This order explicitly selects another presenter look. Its complete portrait and room are intentionally fitted proportionally in the lower half, with the existing scene background beside it. The full portrait's rectangular edges and a head contained within the picture are valid for this full_frame_fit mode; the accepted default's rounded cutout and protruding-head crop are not applicable to this different person. Inspect for actual clipping, distortion, unreadable scale or unintended seams; all other content, timing and encoded quality requirements remain.
'''
    result,usage=execute(claim,base,directory,data,cancel,schema_type=EncodedReview,task=task)
    review=result['result']
    if review['video_sha256']!=qa['video']['sha256'] or review['review_role']!=role:
        raise ValueError('Encoded review belongs to a different video or role')
    return result,usage


def delivery(claim,base,directory,inputs,cancel):
    ref=inputs['render']['video'];qa=inputs['qa'];reviews={k:v for k,v in inputs.items() if k.startswith('critic_')}
    if (qa['video']['sha256']!=ref['sha256'] or set(reviews)!=set(CRITIC_FOCUSES) or
        any(r.get('video_sha256')!=ref['sha256'] or r.get('review_role')!=k.removeprefix('critic_') for k,r in reviews.items())):
        raise ValueError('Final encoded review binding missing')
    if any(r['decision']!='PASS' or r['issues'] for r in reviews.values()):raise ValueError('Encoded critics require revision; preserve evidence and rerun the affected upstream stage')
    out=copy_ref(base,ref,directory/'final.mp4')
    (directory/'index.html').write_text('''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Готовый ролик</title><style>body{margin:0;background:#11131b;color:#fff;font:16px system-ui;text-align:center}main{max-width:800px;margin:auto;padding:24px}video{max-width:100%;max-height:82vh;border-radius:16px}a{color:#a9c5ff}</style><main><h1>Готовый ролик</h1><video controls playsinline preload="metadata" src="final.mp4"></video><p><a href="final.mp4" download>Скачать MP4</a></p></main></html>''',encoding='utf-8')
    review={'video_sha256':out['sha256'],'critics':reviews,'qa':qa,'user_acceptance':'pending','paid_media_reused':bool(claim['payload'].get('accepted_replay') or claim['payload'].get('revision'))}
    atomic_json(directory/'review.json',review)
    # Browser/player regression belongs to release verification. Encoded QA has
    # already decoded this exact MP4; copying it needs an identity check only.
    if out['sha256'] != ref['sha256']:
        raise ValueError('Delivery copy differs from reviewed MP4')
    atomic_json(directory/'delivery-check.json', {'ok':True,'video_sha256':out['sha256'],
        'scope':'verified copy of encoded-QA and critic-reviewed MP4','browser_playback_performed':False})
    return {'final_video_ready':True,'video':out,'page':artifact(base,directory/'index.html'),
            'review':artifact(base,directory/'review.json'),'user_acceptance':'pending',
            'artifacts':[out,artifact(base,directory/'index.html'),artifact(base,directory/'review.json'),artifact(base,directory/'delivery-check.json')]},{}


def handle_production(store,claim,base,directory,inputs,cancel):
    kind=claim['spec']['kind']
    if kind in {'voice','avatar'}:
        from .providers import voice,avatar
        return (voice if kind=='voice' else avatar)(store,claim,base,directory,inputs,cancel)
    if kind=='prevoice':return prevoice(claim,base,directory,inputs)
    handlers={'accepted_seed':seed,'crop_plan':crop_plan,'prepare_visuals':prepare_visuals,'visual_review':visual_review,
              'alignment':alignment,'compose':compose,'render':render,'encoded_qa':encoded_qa,'encoded_critic':critic,'delivery':delivery}
    return handlers[kind](claim,base,directory,inputs,cancel)
