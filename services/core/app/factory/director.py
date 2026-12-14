"""One director: measured changes, exhaustive disputed intervals and an individual edit."""
import copy
import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Literal
from pydantic import Field
from .contracts import Strict, Direction, Shot, digest, validate_result
from .files import artifact, atomic_json, verified, read_result
from .frame_evidence import load_frames
from .codex import execute
from .prompts import policy

BATCH = 24
SELECTED_BATCH = 48


def ordered_packets(pool, review, packets):
    """Refill either reserved slot immediately; collect results in source order."""
    remaining = iter(enumerate(packets))
    pending, ready = {}, {}
    next_result = 0

    def refill():
        while len(pending) < 2:
            following = next(remaining, None)
            if following is None:
                break
            index, packet = following
            pending[pool.submit(review, packet)] = (index, packet)

    try:
        refill()
        while pending:
            completed, _ = wait(pending, return_when=FIRST_COMPLETED)
            # Observe all completed failures before starting further requests.
            for future in completed:
                index, packet = pending.pop(future)
                ready[index] = (packet, future.result())
            refill()
            while next_result in ready:
                yield ready.pop(next_result)
                next_result += 1
    finally:
        for future in pending:
            future.cancel()


def selected_batch_size(inspect):
    # Keep the existing pixel budget for sources larger than portrait HD.
    # 48 HD frames remain below ~150k image tokens; no resizing or skipped IDs.
    return min(SELECTED_BATCH, max(1, 48 * 1080 * 1920 // (inspect['width'] * inspect['height'])))


class FrameNote(Strict):
    frame_id: int = Field(ge=0)
    original_layout: str = Field(min_length=1)
    visible_content: str = Field(min_length=1)
    change_from_previous: str = Field(min_length=1)
    # Coordinates are source pixels; null asks for another look without a detail crop.
    disputed: bool
    question: str
    detail_rect: list[int] | None
    reinspect_range: list[int] | None


class FrameBatch(Strict):
    source_sha256: str
    frames: list[FrameNote]
    summary: str = Field(min_length=1)
    cut_frames: list[int]


class FocusReview(Strict):
    frame_ids: list[int]
    resolved: bool
    findings: str = Field(min_length=1)
    remaining_issues: list[str]


class TimelineSummary(Strict):
    first_frame: int
    last_frame: int
    observations: str = Field(min_length=1)
    important_frames: list[int]


class DonorStyle(Strict):
    original_compositions: str = Field(min_length=1)
    original_rhythm: str = Field(min_length=1)
    preserve: list[str] = Field(min_length=1)
    adapt: list[str] = Field(min_length=1)
    individual_editing_logic: str = Field(min_length=1)


class EvidenceShot(Shot):
    evidence_frames: list[int] = Field(min_length=1)
    source_decision: Literal['preserve', 'reframe', 'change_layout']
    picture_xywh: list[int] | None = Field(min_length=4, max_length=4)


class DonorDirection(Direction):
    shots: list[EvidenceShot] = Field(min_length=5, max_length=80)
    donor_style: DonorStyle


FRAME_TASK = '''You are the montage director inspecting selected source changes BEFORE making the edit plan.
Every source frame was saved and measured automatically. These images are selected changes and temporal/beat anchors,
NOT an exhaustive visual review of the source. Each attached image is native-resolution, in frame_index order. Look at EVERY attached image.
Frame IDs can have gaps: do not claim to see intermediate action or the precise cut inside an unseen gap.
If preceding_frame is supplied, the FIRST image is this previous packet's final frame for boundary comparison;
the remaining images follow frame_index. Do not return a separate record for preceding_frame.
Return exactly one frame record for every listed ID, in that order; never skip identical-looking frames.
Record the ORIGINAL layout, product/action/result, readable details and change from the preceding frame.
Do not replace original layouts with our desired A/V/S. Distinguish source layout changes from a change inside the same layout.
Report cuts, motion/action starts and ends, temporary tooltips/results, source zoom, host/caption positions and extraction obstacles.
Mark disputed=true with a precise question when the content, boundary, small text or usable crop is unclear; request one
source-pixel detail_rect [x,y,width,height] when useful, otherwise null. For disputed action/boundary/transition, set
reinspect_range=[first_source_frame,last_source_frame] to the COMPLETE interval needed, including the gap between relevant
selected frames. Every frame of that interval will be shown in the detailed pass; do not restrict uncertainty to one still.
Use null when only this frame and immediate neighbours need reinspection. Never guess unreadable text. Non-disputed question is empty.
Selected changes across the whole source are processed in ordered packets; preserve events and donor rhythm in the summary.
Return the supplied source_sha256. No claim of hearing audio or seeing frames outside this packet.'''

# Record brevity and production relevance do not invalidate earlier, more cautious factual observations.
# Every image still has its own record; disputed intervals receive a separate detailed inspection below.
BRIEF_RECORDS = '''
Inspect EVERY image and return EVERY frame ID, but keep routine records compact. For original_layout, visible_content,
and change_from_previous, use the literal "=" whenever that field is unchanged from the immediately preceding attached frame.
Do not write a sentence referring to a prior frame or repeat the same description. For a changed field use at most 6 words;
put shared geometry and longer factual descriptions in the packet summary. A blink or mouth movement can be a short delta.
Preserve every meaningful cut, action, brief label and uncertainty in the summary and records. For each disputed frame,
state its concrete question briefly (about 8 words). Do not mark an uncertain image resolved merely to shorten the output.
The following focused review, with neighbours and native crops, will resolve disputed intervals in detail.
Reserve disputed=true for uncertainty that can change interpretation of a product/action, action order, crop feasibility,
readable product evidence or a montage choice. Do not request exhaustive reinspection merely to timestamp every removed
foreign speech subtitle, blink or lip movement, or to identify intentionally abstract/blurred decorative animation.
Describe such decoration as unverified without guessing labels and preserve its original motion. If it may contain a
meaningful action or product evidence, request the complete interval; do not dismiss a real production uncertainty.'''


FOCUS_TASK = '''Reinspect the disputed donor interval in detail.
CURRENT SCOPE: source observation and feasible editing constraints only. Do not act as the editorial or final-video critic.
Address the supplied source questions; do not require the not-yet-created montage, cleaned frames, voice or a complete shot plan.
Future cleanup/encoding checks are constraints in findings, not unresolved source questions. A real source ambiguity still blocks.
The first images are every listed full-resolution frame in order; extra images are exact pixel crops listed in detail_images.
Compare neighbouring frames, readable labels, changes, source framing and crop feasibility. Address every supplied question
and the operator revision context. Return exactly the supplied frame_ids in order. Resolve from visible evidence only.
An interval may span several independently reviewed packets. Report what this attached part establishes and keep
unresolved questions explicit; the later reconciliation will combine all parts. Never claim to see later frames.
If something remains unreadable, explicitly describe a safe editing constraint that avoids relying on it; resolved=true only
if a concrete usable interpretation/constraint is established. Otherwise resolved=false with actionable remaining_issues.
Do not guess or erase an uncertainty just to allow production.'''


RESOLVE_TASK = '''Resolve the supplied source questions across completed visual observations.
Every listed disputed frame has now been visually inspected in completed_reviews. Other selected source observations are
also supplied with their exact IDs and ordered packet summaries. This is text reconciliation, not a new visual inspection.
Do not label a later selected frame unseen merely because it is outside the focused interval. Do not invent intermediate action.
Check later recorded facts against earlier open questions and reconcile boundary observations even when individual
packet reviews say resolved. Preserve any contradiction or still unsupported substantive source uncertainty.
Resolve only from recorded visible facts or a concrete editing constraint; do not guess or turn missing evidence into PASS.
The current task does not approve a montage or cleaned pixels: script beats are supplied for context, but the director creates
the shot plan AFTER this source review. Do not demand that future plan, a cleanup sample, voice, lip-sync or encoded QA here.
Put those future requirements in findings. A source ambiguity with no supported usable constraint remains unresolved.
Return exactly the supplied frame_ids and concrete combined findings; remaining_issues contains only unresolved source questions.'''


def resolution_data(inspect, script, focus_ids, disputed, focused, packets, records):
    return {'frame_ids':focus_ids, 'frame_index':[{'id':i} for i in focus_ids],
            'questions':list(disputed.values()), 'completed_reviews':copy.deepcopy(focused),
            'completed_selected_reviews':packets, 'selected_frame_records':records,
            'script_beats':script['beats'],
            'inspect':{'duration':inspect['duration'], 'contact_sheets':[]}}


def add_usage(total, usage):
    for key, value in usage.items():
        if isinstance(value, (int, float)):
            total[key] = total.get(key, 0) + value


def validate_batch(review, batch, source_sha):
    review = FrameBatch.model_validate(review).model_dump()
    ids = [f['id'] for f in batch]
    if review['source_sha256'] != source_sha or [r['frame_id'] for r in review['frames']] != ids:
        raise ValueError('Director frame coverage has omissions, duplicates or a different source')
    if not set(review['cut_frames']) <= set(ids):
        raise ValueError('Director cut outside attached packet')
    for note in review['frames']:
        if note['disputed'] and not note['question'].strip():
            raise ValueError('Disputed frame needs a concrete question')
    return review


def progress(store, claim, completed, total, source_total=None, phase='selected', focus_reviewed=0, focus_total=0):
    if store is None:
        return
    with store.tx() as c:
        store.require_lease(c, claim['token'])
        store.event(c, claim['job_id'], 'direction', 'frames_reviewed',
                    {'reviewed': completed, 'total': total, 'source_total':source_total or total,
                      'scope':'selected_changes', 'phase':phase, 'focus_reviewed':focus_reviewed,
                      'focus_total':focus_total,
                      'reason': f'Режиссёр: {phase}, {completed} из {total} отобранных кадров'})


def frame_data(inspect, batch):
    return {'source_sha256': inspect['source_sha256'],
            'frame_index': [{'id': f['id'], 'pts': f['pts'], 'sha256': f['image']['sha256']} for f in batch],
            'source_width': inspect['width'], 'source_height': inspect['height'],
            'inspect': {'duration': inspect['duration'], 'contact_sheets': [f['image'] for f in batch]}}


def validate_direction(data, inputs, frames, reviewed_ids=None):
    data = DonorDirection.model_validate(data).model_dump()
    common = {k: data[k] for k in Direction.model_fields}
    common['shots'] = [{k: s[k] for k in Shot.model_fields} for s in data['shots']]
    validate_result('direction', common, inputs['inspect']['duration'], inputs['script'])
    if any(b['source_start'] < a['source_start'] for a, b in zip(data['shots'], data['shots'][1:])):
        raise ValueError('Director reverses the original action order inside a beat')
    for shot in data['shots']:
        rect = shot['picture_xywh']
        if rect is not None:
            x,y,w,h = rect
            if shot['mode']=='A' or min(x,y)<0 or min(w,h)<120 or x+w>1080 or y+h>(870 if shot['mode']=='S' else 1920):
                raise ValueError('Director picture_xywh does not fit the chosen layout')
        for ident in shot['evidence_frames']:
            if not 0 <= ident < len(frames) or not shot['source_start']-.05 <= frames[ident]['pts'] <= shot['source_end']+.05:
                raise ValueError('Director shot evidence is outside its source range')
            if reviewed_ids is not None and ident not in reviewed_ids:
                raise ValueError('Director shot refers to a frame it has not visually reviewed')
    return data


def direct(store, claim, base, directory, inputs, cancel):
    if claim['spec'].get('repair_candidate'):
        from .repair_workbench import load_candidate
        value=load_candidate(base,claim['spec']['repair_candidate'],inputs['inspect'],inputs['script'])
        return {'kind':'direction','result':value['direction'],
                'repair_candidate':claim['spec']['repair_candidate'],
                'artifacts':[claim['spec']['repair_candidate']]},{'workbench_candidate_reused':True,'model_calls':0}
    if claim['spec'].get('montage_protocol') == 'interval-montage-v1':
        from .compact_montage import direct as compact_direct
        return compact_direct(store, claim, base, directory, inputs, cancel)
    inspect = inputs['inspect']; evidence = load_frames(base, inspect); frames = evidence['frames']
    from .frame_selection import selection
    selected = selection(base, inspect, frames, inputs['script'], cancel)
    selected_ids = selected['selected_ids']; review_frames = [frames[i] for i in selected_ids]
    atomic_json(directory/'selection.json', selected)
    total_usage = {}; records = []; packets = []; artifacts = []; calls = 0; cache_hits = 0
    artifacts += [artifact(base, directory/'selection.json'), selected['metrics']]
    # Source observations survive a plan-only correction; they never contain a proposed edit or a prior PASS.
    observer = copy.deepcopy(claim); observer['spec']['revision_context'] = []
    observer['spec']['prompt_role'] = 'direction_observe'
    observer['spec']['focus'] = 'Observe supplied source images; record facts and source uncertainties only, not a montage verdict.'
    cache_key = digest({'manifest': inspect['all_frames'], 'task': FRAME_TASK+BRIEF_RECORDS,
                        'policy': policy('direction_observe'), 'payload':claim.get('payload'),
                        'profile':claim.get('manifest', {}).get('profile'), 'focus':observer['spec']['focus'],
                        'selection':selected_ids, 'selection_reasons':selected['reasons'],
                        'selection_scope':selected['scope'],
                        'inspect':{k:inspect[k] for k in ('source_sha256','duration','width','height')},
                        'model': claim['spec']['model'], 'effort': claim['spec']['effort'], 'version': 4})
    cache = base/'director-frame-cache'/cache_key
    from .director_images import METHOD, native_ids, overview_size, prepare, task_for_overviews
    # Existing native observations are stronger evidence and must not be discarded
    # by this speed release, including partially completed native packet caches.
    use_overviews = (overview_size(inspect['width'], inspect['height']) != (inspect['width'], inspect['height'])
                     and not any(cache.glob('packet-*/checkpoint.json')))
    observe_task = FRAME_TASK + BRIEF_RECORDS
    native = set()
    if use_overviews:
        native = native_ids(selected)
        observe_task = task_for_overviews(observe_task)
        cache_key = digest({'native_review_key': cache_key, 'image_method': METHOD,
                            'native_ids': sorted(native), 'task': observe_task})
        cache = base/'director-frame-cache'/cache_key
    cache.mkdir(parents=True, exist_ok=True)
    packet_sizes = []
    offset = 0
    while offset < len(review_frames):
        checkpoint = cache/f'packet-{offset:08d}'/'checkpoint.json'
        saved = json.loads(checkpoint.read_text()) if checkpoint.exists() else None
        cached = read_result(base, saved['report']) if saved else None
        size = len(cached['result']['frames']) if cached else min(selected_batch_size(inspect), len(review_frames)-offset)
        if not 1 <= size <= SELECTED_BATCH or offset+size > len(review_frames):
            raise ValueError('Invalid director checkpoint packet size')
        packet_sizes.append((offset, size))
        offset += size

    def review_packet(packet):
        offset, size = packet
        if cancel.is_set():
            raise RuntimeError('lease_lost')
        folder = cache/f'packet-{offset:08d}'; folder.mkdir(exist_ok=True)
        checkpoint = folder/'checkpoint.json'
        saved = json.loads(checkpoint.read_text()) if checkpoint.exists() else None
        cached = read_result(base, saved['report']) if saved else None
        batch = review_frames[offset:offset+size]; ids = [f['id'] for f in batch]
        data = frame_data(inspect, batch)
        data['selection_scope'] = selected['scope']
        data['source_frame_count'] = len(frames)
        data['selection_reasons'] = {str(i):selected['reasons'][str(i)] for i in ids}
        if offset:
            data['preceding_frame'] = review_frames[offset-1]
            data['inspect']['contact_sheets'].insert(0, review_frames[offset-1]['image'])
        if use_overviews:
            data = prepare(base, folder, inspect, data, native, cancel)
        attachments = data['inspect']['contact_sheets']
        # Check actual bytes even on checkpoint reuse: a cached report cannot bless changed source pixels.
        for ref in attachments:
            verified(base, ref)
        if saved:
            out = cached
            if saved['images'] != attachments or out['image_bindings'] != attachments:
                raise ValueError('Director checkpoint image binding changed')
            review = validate_batch(out['result'], batch, inspect['source_sha256'])
            usage = {}; hit = True
        else:
            out, usage = execute(observer, base, folder, data, cancel,
                                 schema_type=FrameBatch, task=observe_task)
            review = validate_batch(out['result'], batch, inspect['source_sha256'])
            if out['image_bindings'] != attachments:
                raise ValueError('Director did not receive the complete packet')
            hit = False
            atomic_json(folder/'review.json', out)
            saved = {'report': artifact(base, folder/'review.json'), 'images': attachments}
            atomic_json(checkpoint, saved)
        packet_summary = {'first_frame': ids[0], 'last_frame': ids[-1],
                          'start': batch[0]['pts'], 'end': batch[-1]['pts'],
                          'observations': review['summary'], 'important_frames': review['cut_frames']}
        return review['frames'], saved['report'], packet_summary, usage, hit

    reserved = bool(store and len(packet_sizes) > 1 and store.reserve_direction_slot(claim['token']))
    try:
        if reserved:
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix='director-frame') as pool:
                for _, result in ordered_packets(pool, review_packet, packet_sizes):
                    packet_records, report, packet_summary, usage, hit = result
                    records.extend(packet_records); artifacts.append(report); packets.append(packet_summary)
                    add_usage(total_usage, usage); calls += int(not hit); cache_hits += int(hit)
                    progress(store, claim, len(records), len(review_frames), len(frames))
        else:
            for packet in packet_sizes:
                packet_records, report, packet_summary, usage, hit = review_packet(packet)
                records.extend(packet_records); artifacts.append(report); packets.append(packet_summary)
                add_usage(total_usage, usage); calls += int(not hit); cache_hits += int(hit)
                progress(store, claim, len(records), len(review_frames), len(frames))
    finally:
        if reserved:
            store.release_direction_slot(claim['token'])
    if [n['frame_id'] for n in records] != selected_ids:
        raise ValueError('Director has not reviewed every selected source frame')
    disputed = {n['frame_id']: n for n in records if n['disputed']}
    for ident in claim['spec'].get('repair_frames', []):
        if not 0 <= ident < len(frames):
            raise ValueError('Repair requested a nonexistent source frame')
        disputed.setdefault(ident, {'frame_id': ident, 'question': 'Reinspect for the specific repair instruction',
                                    'detail_rect': None, 'reinspect_range':None})
    focused = []; focus_reports = []; focus_scopes = []; cached_focus = 0
    # Include neighbours around every disputed frame, merging overlaps without dropping any requested frame.
    focus_set = set(); question_ranges = {}
    for ident, note in disputed.items():
        bounds = note['reinspect_range'] or [ident, ident]
        if len(bounds) != 2 or not 0 <= bounds[0] <= ident <= bounds[1] < len(frames):
            raise ValueError('Disputed interval must contain its frame and stay inside the source')
        start, end = max(0, bounds[0]-2), min(len(frames)-1, bounds[1]+2)
        question_ranges[ident] = (start, end); focus_set.update(range(start, end+1))
    focus_ids = sorted(focus_set)
    # A resolved source review is immutable evidence. Plan-only corrections may
    # reuse it, while new requested frames, script facts or source/policy changes
    # require the complete visual pass again.
    resolved_key = digest({'source_review':cache_key, 'source_sha256':inspect['source_sha256'],
                           'payload':claim.get('payload'), 'profile':claim.get('manifest', {}).get('profile'),
                           'focus':observer['spec']['focus'], 'script_beats':inputs['script']['beats'],
                           'disputed':disputed, 'focus_ids':focus_ids, 'focus_task':FOCUS_TASK,
                           'resolve_task':RESOLVE_TASK, 'focus_policy':policy('direction_focus'),
                           'resolve_policy':policy('direction_resolve'), 'version':2})
    resolved_path = cache/f'resolved-{resolved_key}.json'
    saved_resolved = json.loads(resolved_path.read_text()) if not claim['spec'].get('repair_frames') and resolved_path.exists() else None
    if saved_resolved:
        if saved_resolved['focus_ids'] != focus_ids:
            raise ValueError('Resolved director review changed its frame scope')
        for ident in focus_ids:
            verified(base, frames[ident]['image'])
        for ref in saved_resolved['artifacts']:
            verified(base, ref)
        focused = [FocusReview.model_validate(x).model_dump() for x in saved_resolved['reviews']]
        reports = [read_result(base, ref) for ref in saved_resolved['reports']]
        scopes = saved_resolved['scopes']
        if (len(reports) != len(focused) or len(scopes) != len(focused)
                or [FocusReview.model_validate(out['result']).model_dump() for out in reports] != focused
                or [r['frame_ids'] for r in focused] != scopes
                or sorted({ident for scope in scopes for ident in scope}) != focus_ids):
            raise ValueError('Cached director resolution no longer matches its model reports')
        for out, scope in zip(reports, scopes):
            bindings = out['image_bindings']
            if bindings and bindings[:len(scope)] != [frames[i]['image'] for i in scope]:
                raise ValueError('Cached director resolution changed its image bindings')
            for ref in bindings:
                verified(base, ref)
        if not all(r['resolved'] and not r['remaining_issues'] for r in focused[-1:]):
            raise ValueError('Cached director review is unresolved')
        if focus_ids and not focused:
            raise ValueError('Cached director review omitted disputed frames')
        artifacts.extend(saved_resolved['artifacts'])
        cached_focus = len(focused)
        progress(store, claim, len(review_frames), len(review_frames), len(frames),
                 phase='synthesis', focus_reviewed=len(focus_ids), focus_total=len(focus_ids))
    else:
        progress(store, claim, len(review_frames), len(review_frames), len(frames),
                 phase='focus' if focus_ids else 'synthesis', focus_total=len(focus_ids))
    def review_focus(offset):
        if cancel.is_set():
            raise RuntimeError('lease_lost')
        ids = focus_ids[offset:offset+BATCH]; batch = [frames[i] for i in ids]
        if offset and focus_ids[offset-1]+1 == ids[0]:
            ids = [focus_ids[offset-1]]+ids; batch = [frames[i] for i in ids]
        folder = directory/f'focus-{offset:08d}'; folder.mkdir()
        data = frame_data(inspect, batch)
        data['questions'] = [dict(note, detail_rect=note['detail_rect'] if ident in ids else None)
                             for ident,note in disputed.items() if any(question_ranges[ident][0] <= i <= question_ranges[ident][1] for i in ids)]
        data['complete_disputed_intervals'] = [list(question_ranges[i]) for i in disputed
                                               if any(question_ranges[i][0] <= f <= question_ranges[i][1] for f in ids)]
        # Factual source questions survive a plan-only correction. Explicit requested frame
        # reinspections additionally receive the new instruction and get a separate cache binding.
        focuser = copy.deepcopy(observer)
        focuser['spec']['prompt_role'] = 'direction_focus'
        if any(any(question_ranges[i][0] <= f <= question_ranges[i][1] for f in ids)
               for i in claim['spec'].get('repair_frames', [])):
            focuser['spec']['revision_context'] = claim['spec'].get('revision_context', [])
        focus_key = digest({'source_review': cache_key, 'ids': ids, 'questions': data['questions'],
                            'revision_context': focuser['spec']['revision_context'],
                            'task': FOCUS_TASK, 'policy':policy('direction_focus'), 'version': 4})
        focus_checkpoint = cache/f'focus-{focus_key}.json'
        saved_focus = json.loads(focus_checkpoint.read_text()) if focus_checkpoint.exists() else None
        details = saved_focus['details'] if saved_focus else []
        for note in data['questions']:
            rect = note['detail_rect']
            if rect is None:
                continue
            if (len(rect) != 4 or any(v < 0 for v in rect) or rect[2] < 1 or rect[3] < 1 or
                rect[0]+rect[2] > inspect['width'] or rect[1]+rect[3] > inspect['height']):
                raise ValueError('Director detail crop outside the source frame')
            if saved_focus:
                continue
            from .handlers import checked
            path = folder/f"detail-{note['frame_id']:08d}.png"
            checked(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(verified(base, frames[note['frame_id']]['image'])),
                     '-vf', f'crop={rect[2]}:{rect[3]}:{rect[0]}:{rect[1]}', '-frames:v', '1', '-y', str(path)],
                    folder, 120, cancel)
            ref = artifact(base, path)
            details.append({'frame_id': note['frame_id'], 'rect': rect, 'image': ref})
        data['detail_images'] = details
        data['inspect']['contact_sheets'] += [d['image'] for d in details]
        expected_details = [(n['frame_id'], n['detail_rect']) for n in data['questions'] if n['detail_rect'] is not None]
        if [(d['frame_id'], d['rect']) for d in details] != expected_details:
            raise ValueError('Cached focused crops differ from requested source areas')
        for ref in data['inspect']['contact_sheets']:
            verified(base, ref)
        if saved_focus:
            out = read_result(base, saved_focus['report']); usage = {}
        else:
            out, usage = execute(focuser, base, folder, data, cancel, schema_type=FocusReview, task=FOCUS_TASK)
        review = FocusReview.model_validate(out['result']).model_dump()
        if review['frame_ids'] != ids or out['image_bindings'] != data['inspect']['contact_sheets']:
            raise ValueError('Detailed reinspection skipped frames')
        if saved_focus:
            report_ref = saved_focus['report']
            atomic_json(folder/'reused-review.json', {'report': report_ref, 'focus_key': focus_key})
        else:
            atomic_json(folder/'review.json', out); report_ref = artifact(base, folder/'review.json')
        if not saved_focus and review['resolved'] and not review['remaining_issues']:
            atomic_json(focus_checkpoint, {'report': report_ref, 'details': details})
        return review, report_ref, ids, [d['image'] for d in details], usage, bool(saved_focus)

    def collect_focus(offset, result):
        nonlocal calls, cached_focus
        review, report_ref, ids, detail_refs, usage, hit = result
        artifacts.extend(detail_refs)
        artifacts.append(report_ref)
        focus_reports.append(report_ref)
        focus_scopes.append(ids)
        focused.append(review)
        add_usage(total_usage, usage)
        calls += int(not hit)
        cached_focus += int(hit)
        progress(store, claim, len(review_frames), len(review_frames), len(frames), phase='focus',
                 focus_reviewed=min(offset+BATCH, len(focus_ids)), focus_total=len(focus_ids))

    focus_offsets = [] if saved_resolved else list(range(0, len(focus_ids), BATCH))
    # Independent visual packets can share the two already-accounted-for Codex slots.
    # Only the coordinator aggregates findings, in source order, before reconciliation.
    focus_reserved = bool(store and len(focus_offsets) > 1 and store.reserve_direction_slot(claim['token']))
    try:
        if focus_reserved:
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix='director-focus') as pool:
                for offset, result in ordered_packets(pool, review_focus, focus_offsets):
                    collect_focus(offset, result)
        else:
            for offset in focus_offsets:
                collect_focus(offset, review_focus(offset))
    finally:
        if focus_reserved:
            store.release_direction_slot(claim['token'])
    unresolved = [] if saved_resolved else [r for r in focused if not r['resolved'] or r['remaining_issues']]
    # Packet-local PASS cannot by itself establish continuity across packet boundaries.
    if not saved_resolved and len(focused) > 1:
        folder = directory/'focus-resolution'; folder.mkdir()
        data = resolution_data(inspect, inputs['script'], focus_ids, disputed, focused, packets, records)
        resolver = copy.deepcopy(observer); resolver['spec']['revision_context'] = claim['spec'].get('revision_context', [])
        resolver['spec']['prompt_role'] = 'direction_resolve'
        out, usage = execute(resolver, base, folder, data, cancel, schema_type=FocusReview, task=RESOLVE_TASK)
        calls += 1; add_usage(total_usage, usage); review = FocusReview.model_validate(out['result']).model_dump()
        if review['frame_ids'] != focus_ids or out['image_bindings']:
            raise ValueError('Detailed interval reconciliation changed its scope')
        atomic_json(folder/'review.json', out); report_ref = artifact(base, folder/'review.json')
        artifacts.append(report_ref); focus_reports.append(report_ref)
        focus_scopes.append(focus_ids)
        focused.append(review); unresolved = [review] if not review['resolved'] or review['remaining_issues'] else []
    if unresolved:
        atomic_json(directory/'unresolved-frames.json', {'reviews':unresolved})
        raise ValueError('Спорный участок не разрешён: '+'; '.join(r['findings'] for r in unresolved))
    if not saved_resolved and not claim['spec'].get('repair_frames'):
        focus_artifacts = [r for r in artifacts if '/focus-' in r['path']]
        atomic_json(resolved_path, {'focus_ids':focus_ids, 'reviews':focused,
                                    'reports':focus_reports, 'scopes':focus_scopes,
                                    'artifacts':focus_artifacts})
    progress(store, claim, len(review_frames), len(review_frames), len(frames), phase='synthesis',
             focus_reviewed=len(focus_ids), focus_total=len(focus_ids))
    # Long donors are reduced through ordered text summaries AFTER every image was actually reviewed.
    timeline = packets; level = 0
    while len(json.dumps(timeline, ensure_ascii=False)) > 60000:
        reduced = []
        for offset in range(0, len(timeline), 20):
            group = timeline[offset:offset+20]; folder = directory/f'timeline-{level}-{offset}'; folder.mkdir()
            data = {'ordered_reviews': group, 'inspect': {'duration': inspect['duration'], 'contact_sheets': []}}
            summarizer = copy.deepcopy(observer); summarizer['spec']['prompt_role'] = 'direction_summary'
            summarizer['spec']['focus'] = 'Consolidate recorded facts, source constraints and evidence IDs only.'
            out, usage = execute(summarizer, base, folder, data, cancel, schema_type=TimelineSummary, task='''Consolidate consecutive completed director reviews.
Preserve original composition/rhythm, actions, results, brief changes, extraction constraints and all important frame references.
This is text consolidation, not a new visual inspection. Return the exact first_frame and last_frame bounds of this group.
Never invent missing visual facts. Keep useful specifics; omit repetition of identical static states.''')
            add_usage(total_usage, usage); calls += 1; summary = out['result']
            if summary['first_frame'] != group[0]['first_frame'] or summary['last_frame'] != group[-1]['last_frame']:
                raise ValueError('Timeline consolidation lost a reviewed interval')
            if any(i < summary['first_frame'] or i > summary['last_frame'] for i in summary['important_frames']):
                raise ValueError('Timeline consolidation invented a frame reference')
            reduced.append(summary); atomic_json(folder/'review.json', out); artifacts.append(artifact(base, folder/'review.json'))
        if len(reduced) >= len(timeline):
            raise ValueError('Director timeline too large to consolidate safely')
        timeline = reduced; level += 1
    coverage = {'source_sha256': inspect['source_sha256'], 'frames_manifest': inspect['all_frames'],
                'total_frames': len(frames), 'measured_frames':selected['measured_frames'],
                'selected_frames':len(selected_ids), 'selected_ids':selected_ids,
                'reviewed_frames':len(set(selected_ids) | set(focus_ids)),
                'reviewed_ids':sorted(set(selected_ids) | set(focus_ids)),
                'visual_review_scope':'selected_changes_and_complete_disputed_intervals',
                'packet_reports': [r for r in artifacts if '/packet-' in r['path']],
                'focus_frame_ids': focus_ids, 'focused_reviews': focused, 'native_resolution': not use_overviews,
                'initial_image_mode': METHOD if use_overviews else 'native',
                'focus_native_resolution': True, 'native_event_frame_ids': sorted(native),
                'new_codex_calls_before_plan': calls, 'cached_packets': cache_hits, 'cached_focused_reviews': cached_focus}
    atomic_json(directory/'coverage.json', coverage); artifacts.append(artifact(base, directory/'coverage.json'))
    data = dict(inputs, director_timeline=timeline, detailed_reinspection=focused,
                coverage={k: coverage[k] for k in ('total_frames', 'measured_frames', 'selected_frames', 'reviewed_frames', 'source_sha256', 'visual_review_scope')},
                visually_reviewed_frame_ids=coverage['reviewed_ids'])
    data['inspect'] = dict(inspect)
    data['visual_preservation_baseline'] = claim['spec'].get('visual_preservation_baseline', [])
    # Final synthesis is grounded in the complete director review, with representative visual reminders.
    reminders = sorted({0, len(frames)-1} | {n for p in packets for n in p['important_frames']})
    reminder_ids = reminders if len(reminders) <= 12 else [reminders[round(i*(len(reminders)-1)/11)] for i in range(12)]
    data['reminder_frame_ids'] = reminder_ids
    data['inspect']['contact_sheets'] = [frames[i]['image'] for i in reminder_ids]
    out, usage = execute(claim, base, directory, data, cancel, schema_type=DonorDirection, task='''Create ONE implementable donor-specific montage plan using the fixed script.
You have reviewed selected changes across the source and EVERY frame of the requested disputed intervals.
All source frames were saved and measured, but not all were visually inspected. Never claim exhaustive visual review.
The timeline covers selected observations, not unseen frames; final images are reminders only. Ground every shot in evidence_frames
from visually_reviewed_frame_ids inside its time range. Do not invent actions between observations or dismiss remaining uncertainty.
Describe this donor's actual compositions, rhythm, action progression and zooms in donor_style. State what you preserve and why each
adaptation is needed. Do not infer a style from the author's name or copy a universal template. Use visible source evidence.
When original alternating layouts serve the content and our S-led presentation, retain their useful transitions and timings where compatible with speech.
When a donor stays split-screen, preserve the demonstration and its internal changes but design our own meaningful A/V/S emphasis:
S is the main presentation with complete readable UI; use brief V accents for a result/necessary detail and brief A for emphasis without hiding an action, then return to S. Whole UI/cards do not by themselves justify long V blocks. Sustained S explanation with changing useful footage is valid.
If excluding the donor presenter leaves a small inset only in the upper half, do not choose a long V shot with the lower half occupied only by texture. Prefer S with our avatar when its picture fits, or a V placement balanced above the caption area. If neither preserves the useful source and clean joins, choose another source interval/layout and explain the constraint.
Use unequal shares; avoid a fixed cycle, percentage quotas or assigning one mode per product. Include all three modes and at least three meaningful changes in the main
body, including avatar within the content; if the donor makes this difficult, identify concrete usable moments from the full review.
Preserve every script beat in order, original action/result order, source zoom and surrounding context. Do not enlarge a tight crop
unnecessarily. Source times are not output times: final timing follows the real unretimed voice. Maintain continuous avatar clock.
For each shot set source_decision=preserve/reframe/change_layout and explain its content-based reason. Every evidence_frames ID must
fall inside that shot's source interval. Preserve clean crop feasibility and remove the donor presenter. Keep card headings and document content; distinguish changing speech subtitles.
picture_xywh is the ONLY binding output placement: normally null so the crop producer can choose feasible geometry. Set [x,y,width,height] only for a necessary exact placement. S must fit above y=870; V above y=1380 unless native_canvas preserves the original complete 1080x1920 scene. Prefer the complete readable picture in S within the existing permitted fitting limits; never require a 950px-tall 1:1 picture inside an 870px split or damage content to force S. A concrete fit/readability conflict may need V for the necessary action/result, followed by S when feasible. Do not put competing machine constraints or old rejected rectangles in reason; describe content and let the crop producer handle extraction, masks and supported backgrounds.
Available cleanup: rectangular crops, original background samples, and timed local feathered Gaussian caption_masks blur in original source coordinates. Use localized blur for speech subtitles when cropping would damage the useful visual. It does not reconstruct hidden pixels. Record precise speech region/times versus protected card/document content for the crop stage.
When a supplied repair identifies an infeasible shot, change only the necessary source subinterval/layout/shot split using recorded
evidence. Retain every useful card, document, demonstration and result in V/S. Keep original card/product/document text, including English. Donor speech words need a safe crop or timed local blur; permission to keep card titles does not permit retaining all speech subtitles. Use native canvas plus local cleanup to preserve useful visuals. A spoken name does not replace its visual card. Never broaden a local crop repair into removing other cards. If visual_preservation_baseline is supplied, its V/S intervals must remain visually covered; splitting/merging and reframing are allowed. A is only for source-host narration or emphasis without omitted useful visual content.
Do not require removing incidental unreadable UI labels that speech does not assert as facts; preserve the original demonstration.
Do not rewrite the script, approve cleaned pixels not yet produced, or claim lip-sync verification.''')
    add_usage(total_usage, usage)
    out['result'] = validate_direction(out['result'], inputs, frames, set(coverage['reviewed_ids']))
    from .visual_preservation import validate_visual_preservation
    validate_visual_preservation(out['result']['shots'], data['visual_preservation_baseline'])
    out['result']['frame_coverage'] = {k: coverage[k] for k in ('source_sha256', 'total_frames', 'measured_frames', 'selected_frames', 'reviewed_frames', 'native_resolution', 'visual_review_scope')}
    out['result']['frame_coverage']['report'] = artifact(base, directory/'coverage.json')
    out['artifacts'] = artifacts
    return out, total_usage
