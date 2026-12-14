"""One durable author with executable media tools and an independent acceptance gate."""
import copy
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import Field
from .contracts import Strict, ScriptProposal, digest, validate_result
from .compact_montage import Montage, Recipe, clock_map, expand
from .files import artifact, atomic_json, read_result, verified

PROTOCOL = 'chat-producer-v1'
MAX_TURNS = 12
MAX_SECONDS = 1800


class Decision(Strict):
    action: Literal['inspect_frames', 'build', 'finish']
    reason: str = Field(min_length=1, max_length=800)
    frame_ids: list[int] = Field(max_length=24)
    script: ScriptProposal | None
    montage: Montage | None
    recipe_updates: list[Recipe] = Field(max_length=24)


def _save(base, path, data):
    atomic_json(path, data)
    return artifact(base, path)


def _event(store, claim, step, phase, reason):
    if store is not None:
        with store.tx() as c:
            store.require_lease(c, claim['token'])
            store.event(c, claim['job_id'], 'script', 'producer_progress',
                        {'turn':step, 'phase':phase, 'reason':reason[:800]})


def _pictures(frames, ids):
    if len(ids) != len(set(ids)) or any(type(i) is not int or not 0 <= i < len(frames) for i in ids):
        raise ValueError('Inspect requires unique existing source frame IDs')
    return [{'label':f'source f{i} PTS {frames[i]["pts"]}', 'file':frames[i]['image']} for i in ids]


def _build(claim, base, folder, inputs, frames, metrics, state, cancel):
    from .crop_fastpath import recipe_sha
    from .repair_workbench import probe_choices
    from .production import visual_sheets
    script = validate_result('script', state['script'], inputs['inspect']['duration'])
    # Overlapping beats duplicate donor action and corrupt the continuous output clock.
    if any(b['source_start'] < a['source_end']-.001 for a,b in zip(script['beats'],script['beats'][1:])):
        raise ValueError('Script source beats must not overlap')
    local = dict(inputs, script=script)
    mapping = clock_map(frames, script, metrics, inputs['inspect']['duration'])
    direction, crops = expand(state['montage'], mapping, frames, local)
    handoff = {'source':inputs['acquire'], 'script':script, 'direction':direction}
    results = dict(inputs, handoff=handoff, crops=crops)
    pts = [f['pts'] for f in frames]
    cache = folder.parent.parent/'probes'
    def probe(crop):
        shot = direction['shots'][crop['shot_index']]
        key = digest({'source':inputs['acquire']['source'], 'pts':inputs['inspect']['source_pts'],
                      'shot':shot, 'crop':crop, 'media':recipe_sha()})
        accepted = cache/(key+'-accepted.json')
        if accepted.exists():
            saved = read_result(base,artifact(base,accepted))
            report = read_result(base,saved['report'])
            from .crop_fastpath import clip_artifacts
            for ref in clip_artifacts(report['prepared_clip']):verified(base,ref)
            return report,saved['report'],[]
        outcome = probe_choices(base, cache/key, crop, shot, results, pts, cancel)
        if outcome[0]:atomic_json(accepted,{'report':outcome[1]})
        return outcome
    # Each exact scene has its own cache; changing one recipe retains every other probe.
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(probe, crops['crops']))
    clips, failures, images, proofs = [], [], [], []
    for crop, (report, ref, errors) in zip(crops['crops'], outcomes):
        i = crop['shot_index']
        if report:
            direction['shots'][i] = report['shot']
            clips.append(report['prepared_clip']); proofs.append(ref)
        else:
            failures.extend({'shot_index':i, 'error':e['error'], 'measurements':e.get('measurements')} for e in errors)
            images.extend(row for e in errors for row in e.get('images', []))
    _save(base, folder/'probes.json', {'proofs':proofs, 'failures':failures})
    if failures:
        return None, {'ok':False, 'errors':failures, 'successful_shots':[c['shot_index'] for c in clips]}, images[:24]
    sheets = visual_sheets(base, folder, clips, cancel)
    narration = folder/'narration.txt'
    narration.write_text('\n\n'.join(b['spoken_text'] for b in script['beats']), encoding='utf-8')
    from .crop_fastpath import clip_artifacts
    visuals = {'replay':False, 'script':script, 'direction':direction, 'source':inputs['acquire']['source'],
               'narration':artifact(base,narration), 'clips':clips, 'contact_sheets':sheets,
               'duration':inputs['inspect']['duration'], 'media_recipe_sha256':recipe_sha(),
               'reused_shots':[], 'crop_revision_baseline':{},
               'artifacts':[r for c in clips for r in clip_artifacts(c)]+sheets+[artifact(base,narration)]}
    built = {'script':script, 'direction':direction,
             'crops':dict(crops,crops=[c['crop'] for c in clips]),
             'visuals':_save(base,folder/'visuals.json',visuals)}
    details = [{'label':'actual prepared scenes', 'file':ref} for ref in sheets]
    feedback = {'ok':True, 'shots':len(direction['shots']), 'prepared_shots':[c['shot_index'] for c in clips],
                'applied_crops':built['crops'], 'instruction':'Inspect the actual scenes; finish requests independent review.'}
    return built, feedback, details


def _candidate(base, ref):
    from .crop_fastpath import recipe_sha, review_binding
    value = read_result(base,ref)
    if value.get('protocol') != PROTOCOL or value.get('media_recipe_sha256') != recipe_sha():
        raise ValueError('Producer candidate protocol or media recipe changed')
    visuals = read_result(base,value['visuals'])
    review = read_result(base,value['review'])
    evidence = {k:read_result(base,value['evidence'][k]) for k in ('audit','inspect')}
    verdict = review['result']
    if (review['review_binding'] != review_binding(visuals,evidence) or verdict['decision'] != 'PASS'
        or verdict['content_decision'] != 'PASS' or verdict['issues'] or verdict['crop_corrections']):
        raise ValueError('Producer candidate lacks independent review of these exact assets')
    if any(value[k] != visuals[k] for k in ('script','direction')):
        raise ValueError('Candidate plan differs from the actual prepared scenes')
    return value, visuals, review, evidence


def _root(base,claim,inputs):
    from .crop_fastpath import recipe_sha
    binding = digest({'protocol':PROTOCOL, 'source':inputs['acquire'], 'inspect':inputs['inspect'],
                      'audit':inputs['audit'], 'request':claim['payload'],
                      'revision':claim['spec'].get('revision_context'), 'media':recipe_sha()})
    return base/'chat-producer'/binding


def produce(store, claim, base, directory, inputs, cancel):
    # Pause/resume can overlap two worker processes until the old heartbeat
    # notices its lost lease. Serialize the durable session across that boundary.
    import fcntl
    root = _root(base,claim,inputs); root.mkdir(parents=True,exist_ok=True)
    with (root/'session.lock').open('a') as lock:
        while True:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if cancel.wait(.2):
                    from .store import LeaseLost
                    raise LeaseLost('Producer waiting for its preceding worker checkpoint')
        try:
            return _produce(store,claim,base,directory,inputs,cancel)
        finally:
            fcntl.flock(lock,fcntl.LOCK_UN)


def _produce(store, claim, base, directory, inputs, cancel):
    from .agent_session import execute_turn
    from .crop_fastpath import recipe_sha
    from .frame_evidence import load_frames
    from .frame_selection import selection
    from .producer_prompt import TASK, STANDARD
    from .production import visual_review, media_job
    root = _root(base,claim,inputs); root.mkdir(parents=True,exist_ok=True)
    state_path = root/'state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else {
        'next_turn':0, 'spent_seconds':0, 'script':None, 'montage':None, 'built':None,
        'history':[], 'feedback':None, 'images':[], 'candidate':None}
    if state['candidate']:
        value, _, _, _ = _candidate(base,state['candidate'])
        return {'kind':'script','result':value['script'],'producer_candidate':state['candidate'],
                'artifacts':[state['candidate']]}, {'model_calls':0,'producer_checkpoint_reused':True}
    frames = load_frames(base,inputs['inspect'])['frames']
    measured = selection(base,inputs['inspect'],frames,{'beats':[]},cancel)
    metrics = read_result(base,measured['metrics'])
    initial = clock_map(frames,{'beats':[]},metrics,inputs['inspect']['duration'])
    if not state['history']:
        ids = initial['sample_ids']
        if len(ids) <= 24:
            state['images'] = _pictures(frames,ids)
        else:
            packed = media_job('pack_review',{'frames':[{'label':f'f{i} PTS {frames[i]["pts"]}',
                'path':str(verified(base,frames[i]['image']))} for i in ids],
                'prefix':'source-overview','output_dir':str(root)},root,cancel)
            state['images'] = [{'label':'source geometry overview; use inspect_frames for details',
                                'file':artifact(base,Path(p))} for p in packed['sheets']]
        state['images'] = [{'label':'original source overview','file':r} for r in inputs['inspect']['contact_sheets']] + state['images']
        atomic_json(state_path,state)
    evidence = {k:_save(base,root/(k+'.json'),inputs[k]) for k in ('audit','inspect')}
    while state['next_turn'] < MAX_TURNS and state['spent_seconds'] < MAX_SECONDS:
        if cancel.is_set():
            from .store import LeaseLost
            raise LeaseLost('Producer cancelled; checkpoint retained')
        step = state['next_turn']; folder = root/f'turn-{step:02}'; folder.mkdir(exist_ok=True)
        before = copy.deepcopy(state)
        profile=claim.get('manifest',{}).get('profile',{})
        payload = {'request':{k:claim['payload'].get(k) for k in ('donor_url','own_cta','notes')},
            'presenter':{'avatar':{k:profile.get('avatar',{}).get(k) for k in ('name','look_id','engine')},
                'voice':{k:profile.get('voice',{}).get(k) for k in ('voice_id','model_id','speed')}},
            'source':{'width':inputs['inspect']['width'],'height':inputs['inspect']['height'],
                'duration':inputs['inspect']['duration'],'transcript':inputs['inspect']['transcript'],
                'frame_clock':[[f['id'],f['pts']] for f in frames], 'cut_candidates':initial['cut_candidates']},
            'current_script':state['script'],'current_montage':state['montage'],
            'tool_history':state['history'][-4:],'feedback':state['feedback'],
            'revision_instructions':claim['spec'].get('revision_context',[]),
            'image_index':[{'label':r['label'],'sha256':r['file']['sha256']} for r in state['images']],
            'remaining_decisions':MAX_TURNS-step}
        prompt = TASK+'\n'+STANDARD+'\nSTATE\n'+json.dumps(payload,ensure_ascii=False,separators=(',',':'))
        _event(store,claim,step,'authoring','Автор собирает сценарий и монтаж в одной сессии')
        started = time.monotonic()
        try:
            action, usage = execute_turn(claim,base,folder,cancel,schema_type=Decision,prompt=prompt,
                images=[r['file'] for r in state['images']],session_path=root/'session.json')
        except Exception:
            state['spent_seconds'] += time.monotonic()-started
            atomic_json(state_path,state)
            raise
        images = []; feedback = {}; candidate = None
        try:
            images = _pictures(frames,action['frame_ids'])
            if action['action'] == 'inspect_frames':
                if not images:raise ValueError('Specify the exact source frames needed')
                feedback = {'ok':True,'inspected_ids':action['frame_ids']}
            elif action['action'] == 'build':
                state['built'] = None
                if action['script'] is not None:
                    if action['montage'] is None:raise ValueError('A changed script requires its full corresponding montage')
                    state['script'] = action['script']
                if action['montage'] is not None:state['montage'] = action['montage']
                if not state['script'] or not state['montage']:raise ValueError('Initial build requires script and montage')
                proposal = copy.deepcopy(state['montage']); recipes = {r['id']:r for r in proposal['recipes']}
                for update in action['recipe_updates']:
                    if update['id'] not in recipes:raise ValueError('Recipe patch must use an existing ID')
                    recipes[update['id']] = update
                proposal['recipes'] = list(recipes.values()); state['montage'] = proposal
                if state.get('rejected_proposal') == digest({'script':state['script'],'montage':state['montage']}):
                    raise ValueError('Correct the rejected recipe or script before rebuilding; unchanged review cannot be repeated')
                _event(store,claim,step,'building',action['reason'])
                state['built'], feedback, prepared = _build(claim,base,folder,inputs,frames,metrics,state,cancel)
                images += prepared
            else:
                if action['script'] or action['montage'] or action['recipe_updates']:
                    raise ValueError('finish accepts the latest built candidate; build requested changes first')
                if not state['built']:raise ValueError('finish requires a successful actual-media build')
                built = state['built']; build_hash = digest(built)
                if state.get('rejected_build') == build_hash:
                    raise ValueError('Independent review already rejected this unchanged build; correct its specific issues')
                src = read_result(base,built['visuals'])
                review_folder = folder/'independent-review'; review_folder.mkdir(exist_ok=True)
                reviewer = copy.deepcopy(claim)
                reviewer['spec'].update(kind='visual_review',key='visual_review',model='gpt-6-astra',effort='high')
                reviewer['spec'].pop('prompt_role',None)
                _event(store,claim,step,'independent_review','Независимая проверка сценария и готовых сцен')
                reviewed_path = review_folder/'review.json'
                if reviewed_path.exists():review = read_result(base,artifact(base,reviewed_path))
                else:
                    review, used = visual_review(reviewer,base,review_folder,dict(inputs,visuals=src),cancel)
                    _save(base,reviewed_path,review)
                    from .director import add_usage
                    add_usage(usage,used)
                feedback = {'independent_review':review['result']}
                if review['result']['decision'] == 'PASS':
                    candidate = dict(built,protocol=PROTOCOL,media_recipe_sha256=recipe_sha(),
                        source=inputs['acquire']['source'],source_pts=inputs['inspect']['source_pts'],
                        review=artifact(base,reviewed_path),evidence=evidence)
                    ref = _save(base,root/'candidate.json',candidate)
                    _candidate(base,ref)
                    state['candidate'] = ref
                else:
                    state['rejected_build'] = build_hash
                    state['rejected_proposal'] = digest({'script':state['script'],'montage':state['montage']})
                    images += [{'label':'actual scenes rejected by independent review','file':r} for r in src['contact_sheets']]
                    affected = {i for correction in review['result'].get('crop_corrections',[])
                                for i in correction['shot_indices']}
                    clips = [c for c in src['clips'] if not affected or c['shot_index'] in affected]
                    for clip in clips[:12]:
                        images.append({'label':f'shot {clip["shot_index"]} original source',
                                       'file':clip['background_source']})
                        samples = clip['review_frames']
                        images.append({'label':f'shot {clip["shot_index"]} actual full-size prepared scene',
                                       'file':samples[len(samples)//2]['file']})
        except ValueError as error:
            feedback = {'ok':False,'error':str(error)[:4000]}
        except Exception:
            # Reapply the saved decision after a worker/provider failure. The
            # prompt and proposal stay identical while consumed time persists.
            before['spent_seconds'] += time.monotonic()-started
            atomic_json(state_path,before)
            raise
        state['spent_seconds'] += time.monotonic()-started
        state['next_turn'] += 1
        state['history'].append({'turn':step,'action':action['action'],'reason':action['reason'],
                                 'feedback':feedback,'usage':usage})
        state['feedback'] = feedback; state['images'] = images
        atomic_json(state_path,state)
        if state['candidate']:
            from .director import add_usage
            total_usage = {}
            for h in state['history']:add_usage(total_usage,h['usage'])
            return {'kind':'script','result':candidate['script'],'producer_candidate':state['candidate'],
                    'artifacts':[state['candidate']]}, dict(total_usage,producer_turns=state['next_turn'],
                    producer_seconds=round(state['spent_seconds'],3))
    raise ValueError('Producer retained its checkpoint after the bounded authoring budget; no paid calls were made')


def stage_passthrough(claim,base,inputs):
    """Legacy stage keys transport the same reviewed files; they do no new planning."""
    if claim['spec'].get('producer_protocol') != PROTOCOL:return None
    kind = claim['spec']['kind']
    refs = [v.get('producer_candidate') for v in inputs.values() if isinstance(v,dict)]
    for ref in claim['dep_outputs'].values():
        refs.append(read_result(base,ref).get('producer_candidate'))
    ref = next((r for r in refs if r),None)
    if not ref:raise ValueError('Unified producer candidate missing from the immutable dependency chain')
    value, visuals, review, evidence = _candidate(base,ref)
    if 'inspect' in inputs and inputs['inspect'] != evidence['inspect']:
        raise ValueError('Producer source evidence changed')
    if 'audit' in inputs and inputs['audit'] != evidence['audit']:
        raise ValueError('Producer source audit changed')
    if 'script' in inputs and inputs['script'] != value['script']:
        raise ValueError('Producer script changed after independent review')
    usage = {'model_calls':0,'producer_candidate_reused':True}
    if kind == 'direction':
        return {'kind':'direction','result':value['direction'],'producer_candidate':ref,'artifacts':[ref]},usage
    if kind == 'handoff':
        return {'schema_version':1,'job_id':str(claim['job_id']),'workflow':PROTOCOL,
            'source':inputs['acquire'],'script':value['script'],'direction':value['direction'],
            'editorial':None,'profile_sha256':claim['manifest']['profile_sha256'],
            'producer_candidate':ref,'artifacts':[ref,visuals['narration']],
            'final_video_ready':False,'voice_authorized_by_this_plan':False,'source_time_is_not_output_time':True},usage
    if kind == 'crop_plan':
        return {'kind':'crop_plan','result':value['crops'],'producer_candidate':ref,'artifacts':[ref]},usage
    if kind == 'prepare_visuals':return dict(visuals,producer_candidate=ref),usage
    if kind == 'visual_review':
        from .crop_fastpath import review_binding
        if review['review_binding'] != review_binding(inputs['visuals'],inputs):
            raise ValueError('Prepared scenes differ from the independent producer review')
        return dict(review,producer_candidate=ref),usage
    return None
