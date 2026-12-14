"""Explicit, narrow release adoption without rewriting a job's original manifest."""
import json
from . import VERSION
from .contracts import digest
from .files import verified
from .graph import code_revision

SOURCE_SHA = '24ac05ab732d018f78a0a6e3bbd44f595808f4d4be413cca052dab4b0a37595e'
PATCH_ID = '8.0.8-to-8.0.9-ready-asset'
ALLOWED = ('avatar','compose','render','qa','critic_1','critic_2','critic_3','critic_4','delivery')
EVENT = 'executor_patch_authorized'
RENDER_SOURCE_SHA = '3d3d1c3afd55b5f69a3c32eed738636cbe4f7b916b326d57d5f91488017509e5'
RENDER_PATCH_ID = '8.0.9-to-8.0.10-avatar-render-clock'
RENDER_ALLOWED = ALLOWED[1:]
SCENE_SOURCE_SHA = 'd55137c117ccd4ba9f56326b1933bca164edb42a1db20e1b5563745353223307'
SCENE_PATCH_ID = '8.0.10-to-8.0.11-scene-background'
CONTRAST_SOURCE_SHA = '19b3a4b692d9345a02abb356bc536277f476cde05d067753b9604882a09e3ceb'
CONTRAST_PATCH_ID = '8.0.11-to-8.0.12-caption-contrast'
BACKGROUND_SOURCE_SHA = '01acbf831547ceb9ad2dd9742fbaebe9ab9fee417169379c4b4ff1bfca027b88'
BACKGROUND_PATCH_ID = '8.1.0-to-8.1.1-donor-background'
ACQUISITION_SOURCE_SHA = '5aeef50f8e09fed0880c9f31b3b00c9c15b90aeb8030fb06dcf70c6c5f04347d'
ACQUISITION_PATCH_ID = '8.2.1-to-8.2.3-youtube-session'
REPAIR_PREDECESSOR_SHA = 'f9f40f79bb05f749709f15d7fecc42401c30f25348bd1d790d23dc5821f56c11'
REPAIR_PATCH_ID = '8.2.3-to-8.2.4-targeted-recovery'
TEXTURE_PREDECESSOR_SHA = '76a287bbe5b2ed60b2fa2cf71d76c8fbe08682857b25fecb42fe162ba634d5ce'
TEXTURE_PATCH_ID = '8.2.4-to-8.2.5-native-backdrop'
CANVAS_PREDECESSOR_SHA = '0ae466fe1e4dc464ca64dc5e57b6221c2b1af342efff254fc04f976dcb73f5ee'
CANVAS_PATCH_ID = '8.2.5-to-8.2.6-canvas-recovery'
PRONUNCIATION_PREDECESSOR_SHA = '67427127b5667f5aa3404dcf2b811314f2c95a7feafd7ede58d73fee8701465f'
PRONUNCIATION_PATCH_ID = '8.2.6-to-8.2.7-pronunciation-recovery'
POLL_PREDECESSOR_SHA = 'c7c3efb6f6ad6afc67d148232ff362c6d209f5add995e79b5af5501b3e3be0dd'
POLL_PATCH_ID = '8.2.7-to-8.2.8-read-only-provider-recovery'
MONTAGE_PREDECESSOR_SHA = '2c7221737e7e217e11b4c4afe95a78c0249062c8c2f5483faf5a3ab48ca527e6'
MONTAGE_PATCH_ID = '8.2.8-to-8.2.9-beat-boundaries'
ACCOUNT_SOURCE_SHA = '2443d274db72e8055c138063f34c1b441af0ad953eb9f8f238121408ed570dab'
ACCOUNT_PATCH_ID = '8.2.11-to-8.2.12-codex-service-recovery'
DISPATCH_PREDECESSOR_SHA = 'ea2387f04dee24619bdef157bc143e1789a866f865504c757a88c5a7ec094dd9'
DISPATCH_PATCH_ID = '8.2.12-to-8.2.13-repair-dispatch'
DISPATCH_CHECKPOINTS = {'acquire', 'inspect', 'audit', 'script', 'direction', 'editorial', 'handoff'}
EXTRACTION_PREDECESSOR_SHA = '97a87ce956533effe1079d5839715e7f32e62c509a337e3ddee7c9dda29530c9'
EXTRACTION_PATCH_ID = '8.2.13-to-8.2.14-exact-source-frames'
CROP_CONTEXT_PREDECESSOR_SHA = '5a9d519d400814867e0e7ee6348dd14adc5c2f95c117e12152ab6a4409674c6d'
CROP_CONTEXT_PATCH_ID = '8.2.14-to-8.2.15-crop-revision-context'
CAPTION_TIMING_PREDECESSOR_SHA = 'ef594f828e8f3f8edb59b6f1228338112d96c8f2de18da7ee1e410dac9b9de56'
CAPTION_TIMING_PATCH_ID = '8.2.15-to-8.2.16-caption-readability'
PLACEMENT_PREDECESSOR_SHA = 'eef762c2e7f81163ee8f866cba245566ae1faca30ca7bc31c1283f8c8f495acf'
PLACEMENT_PATCH_ID = '8.2.18-to-8.2.19-explicit-crop-placement'
PLACEMENT_JOB_ID = 'db76dcba-6682-4e05-af6e-a781ca6a87b1'
STREAMLINE_PREDECESSOR_SHA = '45a4d4c856ccf68b671d20ff0a0994e02bced25a5a87f7d8a525bbc96806248e'
STREAMLINE_PATCH_ID = '8.2.19-to-8.3.0-streamlined-production'
SCHEMA_PREDECESSOR_SHA = 'ebb6825a960d5bd43f1da2729a9b3456287abb272f53d858233444f6cbafe910'
CROP_SPEED_PREDECESSOR_SHA = '578eed82059a68b6adb05005e31a63746bc5cbc90917d1161453da90f0037a28'
PACKETS_PREDECESSOR_SHA = 'e824afc641032c00924b8f53be44541dc22b21642718922ba9360bde82313a29'
CALIBRATION_PREDECESSOR_SHA = '35af247d36ec0f056fcf676e4dc61283d0f72673af7b638901da8e6c426684bf'
TEMPORAL_PREDECESSOR_SHA = 'e91cf5c9a088017c3e93c6eb4e4ad2455d848ea8c23ae91e3756708e6944030f'
AUTONOMY_PREDECESSOR_SHA = 'c6fe8126ef6ab0a71cb7f5e2a7441aac38ab32746619c7378af130aad04ab750'
IMAGES_PREDECESSOR_SHA = '634830ff1dd51950e0e7940c22fa0fdd7c54f2a143c79583a6a53c15ec9a54ce'
QUEUE_PREDECESSOR_SHA = '25c52b4e4aa9fdda041ec8fbb327487f347ab60e2bafddf7d73c202bb4b9f728'
REPAIR_FLOW_PREDECESSOR_SHA = '6a9acb3911b4540d8956a7a3efc66f2f87b556c1c984b8f1515577a42c78e143'


def placement_predecessor(data, manifest):
    return (data.get('patch_id') == PLACEMENT_PATCH_ID and
            data.get('from_sha256') == manifest.get('executor_sha256') == PLACEMENT_PREDECESSOR_SHA and
            data.get('to_sha256') == STREAMLINE_PREDECESSOR_SHA and
            data.get('manifest_sha256') == digest(manifest) and
            data.get('allowed_stages') == [k for k in repair_allowed(manifest) if k not in ('acquire','inspect')] and
            data.get('repair_budget_scope') == 'failed_stage' and
            data.get('failed_stage') == 'visuals' and data.get('shot_index') == 10)


def authorize_streamline(store, job_id, reason):
    """Preserve the paused order's original graph and checkpoints across this release."""
    from .files import read_result
    from .store import Conflict
    if not reason.strip():
        raise ValueError('A concrete reason is required')
    if str(job_id) != PLACEMENT_JOB_ID or VERSION != '8.3.0':
        raise Conflict('Streamline adoption applies only to the existing paused order')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (store.settings.schema + ':scheduler',))
        job = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job_id,)).fetchone()
        if not job:
            raise KeyError(job_id)
        permitted = permission(store, job, c)
        if permitted and permitted.get('patch_event_id'):
            return permitted
        stages = c.execute('SELECT * FROM stages WHERE job_id=%s', (job_id,)).fetchall()
        prior = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                          (job_id, EVENT)).fetchone()
        if (job['state'] != 'paused' or any(s['state']=='running' for s in stages) or
                not prior or not placement_predecessor(prior['data'], job['manifest'])):
            raise Conflict('Streamline adoption requires the paused order and verified 8.2.19 predecessor')
        if c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s LIMIT 1', (job_id,)).fetchone():
            raise Conflict('Paid requests must not exist for this adoption')
        checkpoints = {s['key']:s['output'] for s in stages if s['state']=='succeeded'}
        if not {'acquire','inspect'} <= checkpoints.keys():
            raise Conflict('Source checkpoints must be preserved')
        for ref in checkpoints.values():
            read_result(store.settings.root / str(job_id), ref)
        data = {'patch_id':STREAMLINE_PATCH_ID,'from_sha256':STREAMLINE_PREDECESSOR_SHA,
                'to_sha256':code_revision(),'manifest_sha256':digest(job['manifest']),
                'previous_event_id':prior['id'],'previous_patch_sha256':digest(prior['data']),
                'allowed_stages':prior['data']['allowed_stages'],'repair_budget_scope':'failed_stage',
                'verified_checkpoints':checkpoints,'reason':reason[:3000]}
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def repair_allowed(manifest):
    graph = [s['key'] for s in manifest['graph']]
    count = manifest.get('repair_policy', {}).get('max_cycles', 0) * len(graph)
    return graph + [f'repair_{i}' for i in range(1, count+1)]


def authorize_crop_placement(store, job_id, reason):
    """Adopt the exact-placement fix for one stopped, unpaid visual job."""
    from .files import read_result
    from .production_contracts import explicit_picture_rect
    from .store import Conflict
    if not reason.strip():
        raise ValueError('A concrete reason is required')
    if str(job_id) != PLACEMENT_JOB_ID or VERSION != '8.2.19':
        raise Conflict('Placement recovery applies only to the diagnosed order and release')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (store.settings.schema + ':scheduler',))
        job = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job_id,)).fetchone()
        if not job:
            raise KeyError(job_id)
        permitted = permission(store, job, c)
        if permitted and permitted.get('patch_event_id'):
            return permitted
        if job['state'] != 'failed' or job['manifest'].get('executor_sha256') != PLACEMENT_PREDECESSOR_SHA:
            raise Conflict('Placement recovery requires the stopped 8.2.18 order')
        stages = c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal', (job_id,)).fetchall()
        by_key = {s['key']:s for s in stages}
        required = DISPATCH_CHECKPOINTS | {'crops'}
        if (any(s['state']=='running' for s in stages) or
                {s['key'] for s in stages if s['state']=='failed'} != {'visuals'} or
                not required.issubset({s['key'] for s in stages if s['state']=='succeeded'})):
            raise Conflict('Placement recovery requires the preserved crop plan and failed visuals')
        if c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s LIMIT 1', (job_id,)).fetchone():
            raise Conflict('Paid requests must not exist for this recovery')
        base = store.settings.root / str(job_id)
        checkpoints = {s['key']:s['output'] for s in stages if s['state']=='succeeded'}
        results = {key:read_result(base,ref) for key,ref in checkpoints.items()}
        shots = results['handoff']['direction']['shots']
        if len(shots) <= 10 or shots[10]['mode'] != 'V' or explicit_picture_rect(shots[10]) != [0,0,1080,950]:
            raise Conflict('Verified direction lacks the exact shot 10 placement')
        crop_result = results['crops'].get('result',results['crops'])
        crop = next((x for x in crop_result['crops'] if x['shot_index']==10),None)
        if (not crop or crop['scene']['picture_xywh'] != [0,430,1080,950] or
                'Автоматический баланс V' not in crop['scene']['rationale']):
            raise Conflict('Recorded crop does not exhibit the diagnosed auto-placement defect')
        allowed = [key for key in repair_allowed(job['manifest']) if key not in ('acquire','inspect')]
        data = {'patch_id':PLACEMENT_PATCH_ID,'from_sha256':PLACEMENT_PREDECESSOR_SHA,
                'to_sha256':code_revision(),'manifest_sha256':digest(job['manifest']),
                'allowed_stages':allowed,'repair_budget_scope':'failed_stage',
                'failed_stage':'visuals','shot_index':10,'verified_checkpoints':checkpoints,
                'reason':reason[:3000]}
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def repair_predecessor(row, manifest):
    data = row['data']
    return (data.get('patch_id') == ACQUISITION_PATCH_ID and
            data.get('from_sha256') == manifest.get('executor_sha256') == ACQUISITION_SOURCE_SHA and
            data.get('to_sha256') == REPAIR_PREDECESSOR_SHA and
            data.get('manifest_sha256') == digest(manifest) and data.get('source_not_acquired') is True and
            data.get('allowed_stages') == [s['key'] for s in manifest['graph']]+['repair_1','repair_2','repair_3'])


def texture_predecessor(c, job, row):
    data = row['data']; manifest = job['manifest']
    if (data.get('patch_id') != REPAIR_PATCH_ID or data.get('from_sha256') != REPAIR_PREDECESSOR_SHA or
        data.get('to_sha256') != TEXTURE_PREDECESSOR_SHA or data.get('manifest_sha256') != digest(manifest) or
        data.get('allowed_stages') != repair_allowed(manifest) or data.get('repair_budget_scope') != 'failed_stage'): return False
    previous = c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
                         (job.get('id',job.get('job_id')),data.get('previous_event_id'),EVENT)).fetchone()
    return bool(previous and digest(previous['data']) == data.get('previous_patch_sha256') and repair_predecessor(previous,manifest))


def permission(store, job, c=None, current_sha=None):
    current_sha = current_sha or code_revision()
    manifest = job['manifest']
    source = manifest.get('executor_sha256')
    evidence = {'version': VERSION, 'sha256': current_sha, 'manifest_sha256': digest(manifest)}
    if source == current_sha:
        return evidence
    # 8.3.1 repairs the provider schema/diagnosis only; graph, cached observations,
    # produced artifacts and paid-operation identities remain compatible.
    if ((VERSION in ('8.3.1','8.3.2','8.3.3','8.3.4','8.3.5','8.3.6','8.3.7','8.3.8','8.3.9','8.4.0') and source == SCHEMA_PREDECESSOR_SHA) or
        (VERSION in ('8.3.2','8.3.3','8.3.4','8.3.5','8.3.6','8.3.7','8.3.8','8.3.9','8.4.0') and source == CROP_SPEED_PREDECESSOR_SHA) or
        (VERSION in ('8.3.3','8.3.4','8.3.5','8.3.6','8.3.7','8.3.8','8.3.9','8.4.0') and source == REPAIR_FLOW_PREDECESSOR_SHA) or
        (VERSION in ('8.3.4','8.3.5','8.3.6','8.3.7','8.3.8','8.3.9','8.4.0') and source == PACKETS_PREDECESSOR_SHA) or
        (VERSION in ('8.3.5','8.3.6','8.3.7','8.3.8','8.3.9','8.4.0') and source == QUEUE_PREDECESSOR_SHA) or
        (VERSION in ('8.3.6','8.3.7','8.3.8','8.3.9','8.4.0') and source == IMAGES_PREDECESSOR_SHA) or
        (VERSION in ('8.3.7','8.3.8','8.3.9','8.4.0') and source == AUTONOMY_PREDECESSOR_SHA) or
        (VERSION in ('8.3.8','8.3.9','8.4.0') and source == TEMPORAL_PREDECESSOR_SHA) or
        (VERSION in ('8.3.9','8.4.0') and source == CALIBRATION_PREDECESSOR_SHA) or
        (VERSION == '8.4.0' and source == '7953c9d6307a320d801d622165286fdccca9b802fb1ae1dfde615f1fa90ba496')):
        return dict(evidence,compatible_from_sha256=source,allowed_stages=repair_allowed(manifest),
                    repair_budget_scope='failed_stage')
    if VERSION in ('8.3.0','8.3.1','8.3.2','8.3.3','8.3.4','8.3.5','8.3.6','8.3.7','8.3.8','8.3.9','8.4.0'):
        jid = job.get('id', job.get('job_id'))
        if source != PLACEMENT_PREDECESSOR_SHA or str(jid) != PLACEMENT_JOB_ID:
            return None
        if c is None:
            with store.tx() as connection:return permission(store,job,connection,current_sha)
        row = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                         (jid,EVENT)).fetchone()
        if not row:return None
        data = row['data'];allowed=[k for k in repair_allowed(manifest) if k not in ('acquire','inspect')]
        target_sha = current_sha if VERSION=='8.3.0' else SCHEMA_PREDECESSOR_SHA
        if (data.get('patch_id')!=STREAMLINE_PATCH_ID or data.get('from_sha256')!=STREAMLINE_PREDECESSOR_SHA or
                data.get('to_sha256')!=target_sha or data.get('manifest_sha256')!=digest(manifest) or
                data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage'):
            return None
        prior = c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
                          (jid,data.get('previous_event_id'),EVENT)).fetchone()
        if not prior or digest(prior['data'])!=data.get('previous_patch_sha256') or not placement_predecessor(prior['data'],manifest):
            return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),
                    allowed_stages=allowed,repair_budget_scope='failed_stage')
    if VERSION == '8.2.19':
        if source != PLACEMENT_PREDECESSOR_SHA or str(job.get('id',job.get('job_id'))) != PLACEMENT_JOB_ID:
            return None
        if c is None:
            with store.tx() as connection:return permission(store,job,connection,current_sha)
        row=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                      (PLACEMENT_JOB_ID,EVENT)).fetchone()
        if not row:return None
        data=row['data'];allowed=[k for k in repair_allowed(manifest) if k not in ('acquire','inspect')]
        if (data.get('patch_id')!=PLACEMENT_PATCH_ID or data.get('from_sha256')!=source or
            data.get('to_sha256')!=current_sha or data.get('manifest_sha256')!=digest(manifest) or
            data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage' or
            data.get('failed_stage')!='visuals' or data.get('shot_index')!=10):return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),
                    allowed_stages=allowed,repair_budget_scope='failed_stage')
    if VERSION == '8.2.16':
        if source != ACCOUNT_SOURCE_SHA:return None
        if c is None:
            with store.tx() as connection:return permission(store,job,connection,current_sha)
        jid=job.get('id',job.get('job_id'))
        row=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(jid,EVENT)).fetchone()
        if not row:return None
        data=row['data'];allowed=[k for k in repair_allowed(manifest) if k not in ('acquire','inspect')]
        if (data.get('patch_id')!=CAPTION_TIMING_PATCH_ID or data.get('from_sha256')!=CAPTION_TIMING_PREDECESSOR_SHA or
            data.get('to_sha256')!=current_sha or data.get('manifest_sha256')!=digest(manifest) or
            data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage' or
            data.get('new_repair_incidents')!=['compose']):return None
        prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',(jid,data.get('previous_event_id'),EVENT)).fetchone()
        if not prior or digest(prior['data'])!=data.get('previous_patch_sha256') or not crop_context_predecessor(c,job,prior):return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),allowed_stages=allowed,
                    repair_budget_scope='failed_stage',new_repair_incidents=data['new_repair_incidents'])
    if VERSION == '8.2.15':
        if source != ACCOUNT_SOURCE_SHA:return None
        if c is None:
            with store.tx() as connection:return permission(store,job,connection,current_sha)
        jid=job.get('id',job.get('job_id'))
        row=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(jid,EVENT)).fetchone()
        if not row:return None
        data=row['data'];allowed=[k for k in repair_allowed(manifest) if k not in ('acquire','inspect')]
        if (data.get('patch_id')!=CROP_CONTEXT_PATCH_ID or data.get('from_sha256')!=CROP_CONTEXT_PREDECESSOR_SHA or
            data.get('to_sha256')!=current_sha or data.get('manifest_sha256')!=digest(manifest) or
            data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage' or
            data.get('new_repair_incidents')!=['crops','prevoice']):return None
        prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',(jid,data.get('previous_event_id'),EVENT)).fetchone()
        if not prior or digest(prior['data'])!=data.get('previous_patch_sha256') or not extraction_predecessor(c,job,prior):return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),allowed_stages=allowed,
                    repair_budget_scope='failed_stage',new_repair_incidents=data['new_repair_incidents'])
    if VERSION == '8.2.14':
        if source != ACCOUNT_SOURCE_SHA:return None
        if c is None:
            with store.tx() as connection:return permission(store,job,connection,current_sha)
        jid=job.get('id',job.get('job_id'))
        row=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(jid,EVENT)).fetchone()
        if not row:return None
        data=row['data'];allowed=[k for k in repair_allowed(manifest) if k not in ('acquire','inspect')]
        if (data.get('patch_id')!=EXTRACTION_PATCH_ID or data.get('from_sha256')!=EXTRACTION_PREDECESSOR_SHA or
            data.get('to_sha256')!=current_sha or data.get('manifest_sha256')!=digest(manifest) or
            data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage'):return None
        prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',(jid,data.get('previous_event_id'),EVENT)).fetchone()
        if not prior or digest(prior['data'])!=data.get('previous_patch_sha256') or not dispatch_predecessor(c,job,prior):return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),allowed_stages=allowed,repair_budget_scope='failed_stage')
    if VERSION == '8.2.13':
        if source != ACCOUNT_SOURCE_SHA: return None
        if c is None:
            with store.tx() as connection: return permission(store, job, connection, current_sha)
        jid = job.get('id', job.get('job_id'))
        row = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1', (jid, EVENT)).fetchone()
        if not row: return None
        data = row['data']
        allowed = [key for key in repair_allowed(manifest) if key not in ('acquire', 'inspect')]
        if (data.get('patch_id') != DISPATCH_PATCH_ID or data.get('from_sha256') != DISPATCH_PREDECESSOR_SHA or
                data.get('to_sha256') != current_sha or data.get('manifest_sha256') != digest(manifest) or
                data.get('allowed_stages') != allowed or data.get('repair_budget_scope') != 'failed_stage' or
                set(data.get('verified_checkpoints', {})) != DISPATCH_CHECKPOINTS): return None
        prior = c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
                          (jid, data.get('previous_event_id'), EVENT)).fetchone()
        if (not prior or digest(prior['data']) != data.get('previous_patch_sha256') or
                not account_predecessor(prior, manifest)): return None
        return dict(evidence, patch_event_id=row['id'], patch_sha256=digest(data),
                    allowed_stages=allowed, repair_budget_scope='failed_stage')
    if VERSION == '8.2.12':
        if source != ACCOUNT_SOURCE_SHA: return None
        if c is None:
            with store.tx() as connection: return permission(store, job, connection, current_sha)
        jid = job.get('id', job.get('job_id'))
        row = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1', (jid, EVENT)).fetchone()
        if not row: return None
        data = row['data']
        allowed = [key for key in repair_allowed(manifest) if key not in ('acquire', 'inspect')]
        if (data.get('patch_id') != ACCOUNT_PATCH_ID or data.get('from_sha256') != source or
                data.get('to_sha256') != current_sha or data.get('manifest_sha256') != digest(manifest) or
                data.get('allowed_stages') != allowed or set(data.get('verified_checkpoints', {})) != {'acquire', 'inspect'}):
            return None
        return dict(evidence, patch_event_id=row['id'], patch_sha256=digest(data), allowed_stages=allowed)
    if VERSION in ('8.2.6','8.2.7','8.2.8','8.2.9'):
        if source != ACQUISITION_SOURCE_SHA: return None
        if c is None:
            with store.tx() as connection: return permission(store,job,connection,current_sha)
        jid=job.get('id',job.get('job_id'))
        row=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(jid,EVENT)).fetchone()
        if not row:return None
        data=row['data'];allowed=repair_allowed(manifest)
        patch_id,predecessor,verify = (PRONUNCIATION_PATCH_ID,PRONUNCIATION_PREDECESSOR_SHA,pronunciation_predecessor) if VERSION=='8.2.7' else (CANVAS_PATCH_ID,CANVAS_PREDECESSOR_SHA,canvas_predecessor)
        if VERSION=='8.2.8':patch_id,predecessor,verify=POLL_PATCH_ID,POLL_PREDECESSOR_SHA,poll_predecessor
        if VERSION=='8.2.9':patch_id,predecessor,verify=MONTAGE_PATCH_ID,MONTAGE_PREDECESSOR_SHA,montage_predecessor
        if (data.get('patch_id')!=patch_id or data.get('from_sha256')!=predecessor or
            data.get('to_sha256')!=current_sha or data.get('manifest_sha256')!=digest(manifest) or
            data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage'):return None
        prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',(jid,data.get('previous_event_id'),EVENT)).fetchone()
        if not prior or digest(prior['data'])!=data.get('previous_patch_sha256') or not verify(c,job,prior):return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),allowed_stages=allowed,repair_budget_scope='failed_stage')
    if VERSION == '8.2.5':
        if source != ACQUISITION_SOURCE_SHA: return None
        if c is None:
            with store.tx() as connection: return permission(store, job, connection, current_sha)
        job_id = job.get('id',job.get('job_id'))
        row = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not row: return None
        data=row['data']; allowed=repair_allowed(manifest)
        if (data.get('patch_id') != TEXTURE_PATCH_ID or data.get('from_sha256') != TEXTURE_PREDECESSOR_SHA or
            data.get('to_sha256') != current_sha or data.get('manifest_sha256') != digest(manifest) or
            data.get('allowed_stages') != allowed or data.get('repair_budget_scope') != 'failed_stage'): return None
        previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
                           (job_id,data.get('previous_event_id'),EVENT)).fetchone()
        if not previous or digest(previous['data']) != data.get('previous_patch_sha256') or not texture_predecessor(c,job,previous): return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),allowed_stages=allowed,repair_budget_scope='failed_stage')
    if VERSION == '8.2.4':
        if source != ACQUISITION_SOURCE_SHA: return None
        if c is None:
            with store.tx() as connection: return permission(store, job, connection, current_sha)
        job_id = job.get('id', job.get('job_id'))
        row = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1', (job_id, EVENT)).fetchone()
        if not row: return None
        data = row['data']; allowed = repair_allowed(manifest)
        if (data.get('patch_id') != REPAIR_PATCH_ID or data.get('from_sha256') != REPAIR_PREDECESSOR_SHA or
            data.get('to_sha256') != current_sha or data.get('manifest_sha256') != digest(manifest) or
            data.get('allowed_stages') != allowed or data.get('repair_budget_scope') != 'failed_stage'): return None
        previous = c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
                             (job_id, data.get('previous_event_id'), EVENT)).fetchone()
        if not previous or digest(previous['data']) != data.get('previous_patch_sha256') or not repair_predecessor(previous, manifest): return None
        return dict(evidence, patch_event_id=row['id'], patch_sha256=digest(data), allowed_stages=allowed,
                    repair_budget_scope='failed_stage')
    if VERSION == '8.2.3':
        if source != ACQUISITION_SOURCE_SHA: return None
        if c is None:
            with store.tx() as connection: return permission(store, job, connection, current_sha)
        row = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                        (job.get('id', job.get('job_id')), EVENT)).fetchone()
        if not row: return None
        data = row['data']
        allowed = [s['key'] for s in manifest['graph']] + ['repair_1', 'repair_2', 'repair_3']
        if (data.get('patch_id') != ACQUISITION_PATCH_ID or data.get('from_sha256') != source or
            data.get('to_sha256') != current_sha or data.get('manifest_sha256') != digest(manifest) or
            data.get('allowed_stages') != allowed or data.get('source_not_acquired') is not True): return None
        return dict(evidence, patch_event_id=row['id'], patch_sha256=digest(data), allowed_stages=allowed)
    if VERSION == '8.1.1':
        if source!=BACKGROUND_SOURCE_SHA:return None
        if c is None:
            with store.tx() as connection:return permission(store,job,connection,current_sha)
        row=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
            (job.get('id',job.get('job_id')),EVENT)).fetchone()
        if not row:return None
        data=row['data']
        if (data.get('patch_id')!=BACKGROUND_PATCH_ID or data.get('from_sha256')!=BACKGROUND_SOURCE_SHA or
            data.get('to_sha256')!=current_sha or data.get('manifest_sha256')!=digest(manifest) or
            data.get('allowed_stages')!=list(RENDER_ALLOWED) or not data.get('background_repair')):return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),allowed_stages=list(RENDER_ALLOWED),background_repair=data['background_repair'])
    if VERSION == '8.0.12':
        if c is None:
            with store.tx() as connection:return permission(store,job,connection,current_sha)
        row=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                      (job.get('id',job.get('job_id')),EVENT)).fetchone()
        if not row:return None
        data=row['data']
        if (data.get('patch_id')!=CONTRAST_PATCH_ID or data.get('from_sha256')!=CONTRAST_SOURCE_SHA or
            data.get('to_sha256')!=current_sha or data.get('manifest_sha256')!=digest(manifest) or
            data.get('allowed_stages')!=list(RENDER_ALLOWED)):return None
        if source!=CONTRAST_SOURCE_SHA:
            previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
                (job.get('id',job.get('job_id')),data.get('previous_event_id'),EVENT)).fetchone()
            if (not previous or digest(previous['data'])!=data.get('previous_patch_sha256') or
                not contrast_predecessor(c,job,previous)):return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),allowed_stages=list(RENDER_ALLOWED))
    if VERSION == '8.0.11':
        if c is None:
            with store.tx() as connection:return permission(store,job,connection,current_sha)
        row=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                      (job.get('id',job.get('job_id')),EVENT)).fetchone()
        if not row:return None
        data=row['data']
        if (data.get('patch_id')!=SCENE_PATCH_ID or data.get('from_sha256')!=SCENE_SOURCE_SHA or
            data.get('to_sha256')!=current_sha or data.get('manifest_sha256')!=digest(manifest) or
            data.get('allowed_stages')!=list(RENDER_ALLOWED)):return None
        if source!=SCENE_SOURCE_SHA:
            previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
                (job.get('id',job.get('job_id')),data.get('previous_event_id'),EVENT)).fetchone()
            if (not previous or digest(previous['data'])!=data.get('previous_patch_sha256') or
                not scene_predecessor(c,job,previous)):return None
        return dict(evidence,patch_event_id=row['id'],patch_sha256=digest(data),allowed_stages=list(RENDER_ALLOWED))
    if VERSION not in ('8.0.9','8.0.10') or source not in (SOURCE_SHA,RENDER_SOURCE_SHA):
        return None
    if c is None:
        with store.tx() as connection:
            return permission(store, job, connection, current_sha)
    row = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                    (job.get('id', job.get('job_id')), EVENT)).fetchone()
    if not row:
        return None
    data = row['data']
    allowed = ALLOWED if VERSION=='8.0.9' else RENDER_ALLOWED
    patch_id = PATCH_ID if VERSION=='8.0.9' else RENDER_PATCH_ID
    from_sha = SOURCE_SHA if VERSION=='8.0.9' else RENDER_SOURCE_SHA
    if (data.get('patch_id') != patch_id or data.get('from_sha256') != from_sha or
        data.get('to_sha256') != current_sha or data.get('manifest_sha256') != digest(manifest) or
        data.get('allowed_stages') != list(allowed)):
        return None
    if VERSION=='8.0.10' and source==SOURCE_SHA:
        previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
            (job.get('id',job.get('job_id')),data.get('previous_event_id'),EVENT)).fetchone()
        if not previous or not render_predecessor(previous,manifest) or digest(previous['data'])!=data.get('previous_patch_sha256'):
            return None
    return dict(evidence, patch_event_id=row['id'], patch_sha256=digest(data), allowed_stages=list(allowed))


def canvas_predecessor(c,job,row):
    data=row['data'];manifest=job['manifest']
    if (data.get('patch_id')!=TEXTURE_PATCH_ID or data.get('from_sha256')!=TEXTURE_PREDECESSOR_SHA or
        data.get('to_sha256')!=CANVAS_PREDECESSOR_SHA or data.get('manifest_sha256')!=digest(manifest) or
        data.get('allowed_stages')!=repair_allowed(manifest) or data.get('repair_budget_scope')!='failed_stage'):return False
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
        (job.get('id',job.get('job_id')),data.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and digest(prior['data'])==data.get('previous_patch_sha256') and texture_predecessor(c,job,prior))


def pronunciation_predecessor(c,job,row):
    data=row['data'];manifest=job['manifest']
    if (data.get('patch_id')!=CANVAS_PATCH_ID or data.get('from_sha256')!=CANVAS_PREDECESSOR_SHA or
        data.get('to_sha256')!=PRONUNCIATION_PREDECESSOR_SHA or data.get('manifest_sha256')!=digest(manifest) or
        data.get('allowed_stages')!=repair_allowed(manifest) or data.get('repair_budget_scope')!='failed_stage'):return False
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
        (job.get('id',job.get('job_id')),data.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and digest(prior['data'])==data.get('previous_patch_sha256') and canvas_predecessor(c,job,prior))


def poll_predecessor(c,job,row):
    data=row['data'];manifest=job['manifest']
    if (data.get('patch_id')!=PRONUNCIATION_PATCH_ID or data.get('from_sha256')!=PRONUNCIATION_PREDECESSOR_SHA or
        data.get('to_sha256')!=POLL_PREDECESSOR_SHA or data.get('manifest_sha256')!=digest(manifest) or
        data.get('allowed_stages')!=repair_allowed(manifest) or data.get('repair_budget_scope')!='failed_stage'):return False
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
        (job.get('id',job.get('job_id')),data.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and digest(prior['data'])==data.get('previous_patch_sha256') and pronunciation_predecessor(c,job,prior))


def montage_predecessor(c,job,row):
    data=row['data'];manifest=job['manifest']
    if (data.get('patch_id')!=POLL_PATCH_ID or data.get('from_sha256')!=POLL_PREDECESSOR_SHA or
        data.get('to_sha256')!=MONTAGE_PREDECESSOR_SHA or data.get('manifest_sha256')!=digest(manifest) or
        data.get('allowed_stages')!=repair_allowed(manifest) or data.get('repair_budget_scope')!='failed_stage'):return False
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
        (job.get('id',job.get('job_id')),data.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and digest(prior['data'])==data.get('previous_patch_sha256') and poll_predecessor(c,job,prior))


def authorize_montage(store,job_id,reason):
    """Retain both paid results while correcting deterministic text boundary matching."""
    from .store import Conflict
    from .files import read_result
    if not reason.strip():raise ValueError('Concrete recovery reason required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        if VERSION!='8.2.9' or job['manifest'].get('executor_sha256')!=ACQUISITION_SOURCE_SHA:raise Conflict('Montage correction requires the exact preceding release chain')
        if job['state'] not in ('failed','paused'):raise Conflict('Montage correction requires a stopped order')
        prior=permission(store,job,c)
        if prior:return prior
        previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not previous or not montage_predecessor(c,job,previous):raise Conflict('Missing or altered preceding polling release')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s',(job_id,)).fetchall();by_key={s['key']:s for s in stages}
        if any(s['state']=='running' for s in stages):raise Conflict('Fence running work before montage correction')
        if by_key['compose']['state']!='failed' or any(by_key[k]['state']!='succeeded' for k in ('voice','alignment','avatar','prevoice')):raise Conflict('Completed paid media and failed composition required')
        calls=c.execute('SELECT id,provider,state,external_id FROM provider_calls WHERE job_id=%s',(job_id,)).fetchall()
        if len(calls)!=2 or {x['provider'] for x in calls}!={'elevenlabs_bridge','heygen_avatar_iii'} or any(x['state']!='succeeded' or not x['external_id'] for x in calls):raise Conflict('Both original paid outputs must be reconciled')
        base=store.settings.root/str(job_id);checkpoints={s['key']:s['output'] for s in stages if s['output']}
        for ref in checkpoints.values():read_result(base,ref)
        data={'patch_id':MONTAGE_PATCH_ID,'from_sha256':MONTAGE_PREDECESSOR_SHA,'to_sha256':code_revision(),
            'manifest_sha256':digest(job['manifest']),'allowed_stages':repair_allowed(job['manifest']),
            'repair_budget_scope':'failed_stage','previous_event_id':previous['id'],
            'previous_patch_sha256':digest(previous['data']),'verified_checkpoints':checkpoints,
            'provider_calls':[dict(x,id=str(x['id'])) for x in calls],'reason':reason[:3000]}
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def authorize_poll(store,job_id,reason):
    """Adopt read-only recovery with an already recorded HeyGen generation ID."""
    from .store import Conflict
    from .files import read_result
    from .providers import find_value
    if not reason.strip():raise ValueError('Concrete recovery reason required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        if VERSION!='8.2.8' or job['manifest'].get('executor_sha256')!=ACQUISITION_SOURCE_SHA:raise Conflict('Read-only recovery requires the exact preceding release chain')
        if job['state'] not in ('failed','paused'):raise Conflict('Read-only recovery requires a stopped order')
        prior=permission(store,job,c)
        if prior:return prior
        previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not previous or not poll_predecessor(c,job,previous):raise Conflict('Missing or altered preceding pronunciation release')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s',(job_id,)).fetchall();by_key={s['key']:s for s in stages}
        if any(s['state']=='running' for s in stages):raise Conflict('Fence running work before read-only recovery')
        if by_key['avatar']['state']!='failed' or any(by_key[k]['state']!='succeeded' for k in ('voice','alignment','prevoice')):raise Conflict('Recorded speech and stopped avatar required')
        calls=c.execute('SELECT id,provider,state,external_id FROM provider_calls WHERE job_id=%s',(job_id,)).fetchall()
        if len(calls)!=2 or {x['provider'] for x in calls}!={'elevenlabs_bridge','heygen_avatar_iii'}:raise Conflict('Exact original provider pair required')
        voice=next(x for x in calls if x['provider']=='elevenlabs_bridge');avatar=next(x for x in calls if x['provider']=='heygen_avatar_iii')
        if voice['state']!='succeeded' or not voice['external_id'] or avatar['state']!='uncertain' or not avatar['external_id']:raise Conflict('Existing generation identity is required; no new submission allowed')
        base=store.settings.root/str(job_id);receipt=base/'provider-checkpoints'/str(avatar['id'])/'generation.json'
        if not receipt.is_file() or find_value(json.loads(receipt.read_text()),['video_id','videoId','id'])!=avatar['external_id']:raise Conflict('Generation receipt does not match the existing provider identity')
        checkpoints={s['key']:s['output'] for s in stages if s['output']}
        for ref in checkpoints.values():read_result(base,ref)
        data={'patch_id':POLL_PATCH_ID,'from_sha256':POLL_PREDECESSOR_SHA,'to_sha256':code_revision(),
            'manifest_sha256':digest(job['manifest']),'allowed_stages':repair_allowed(job['manifest']),
            'repair_budget_scope':'failed_stage','previous_event_id':previous['id'],
            'previous_patch_sha256':digest(previous['data']),'verified_checkpoints':checkpoints,
            'provider_calls':[dict(x,id=str(x['id'])) for x in calls],'reason':reason[:3000]}
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def authorize_pronunciation(store,job_id,reason):
    """Retain passed visuals and adopt bounded alignment metadata recovery before speech."""
    from .store import Conflict
    from .files import read_result
    if not reason.strip():raise ValueError('Concrete recovery reason required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        if VERSION!='8.2.7' or job['manifest'].get('executor_sha256')!=ACQUISITION_SOURCE_SHA:raise Conflict('Pronunciation adoption requires the exact preceding release chain')
        if job['state'] not in ('failed','paused'):raise Conflict('Pronunciation adoption requires a stopped order')
        prior=permission(store,job,c)
        if prior:return prior
        previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not previous or not pronunciation_predecessor(c,job,previous):raise Conflict('Missing or altered preceding canvas release')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s',(job_id,)).fetchall()
        if any(s['state']=='running' for s in stages) or c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s',(job_id,)).fetchone():raise Conflict('Pronunciation adoption requires no running work or provider intent')
        if not any(s['key']=='prevoice' and s['state']=='failed' and (s['error'] or '').startswith('Add an explicit pronunciation alias') for s in stages):raise Conflict('Failed pronunciation preparation required')
        checkpoints={s['key']:s['output'] for s in stages if s['output']}
        for ref in checkpoints.values():read_result(store.settings.root/str(job_id),ref)
        review=read_result(store.settings.root/str(job_id),checkpoints['visual_review']);review=review.get('result',review)
        if review.get('decision')!='PASS' or review.get('issues'):raise Conflict('Passed visual review required')
        data={'patch_id':PRONUNCIATION_PATCH_ID,'from_sha256':PRONUNCIATION_PREDECESSOR_SHA,'to_sha256':code_revision(),
            'manifest_sha256':digest(job['manifest']),'allowed_stages':repair_allowed(job['manifest']),
            'repair_budget_scope':'failed_stage','previous_event_id':previous['id'],
            'previous_patch_sha256':digest(previous['data']),'verified_checkpoints':checkpoints,'reason':reason[:3000]}
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def authorize_canvas(store,job_id,reason):
    """Adopt a verified renderer remedy for a stopped prevoice failure."""
    from .store import Conflict
    from .files import read_result
    if not reason.strip():raise ValueError('Concrete recovery reason required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        if VERSION!='8.2.6' or job['manifest'].get('executor_sha256')!=ACQUISITION_SOURCE_SHA:raise Conflict('Canvas adoption requires the exact preceding release chain')
        if job['state'] not in ('failed','paused'):raise Conflict('Canvas adoption requires a stopped order')
        prior=permission(store,job,c)
        if prior:return prior
        previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not previous or not canvas_predecessor(c,job,previous):raise Conflict('Missing or altered preceding texture release')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s',(job_id,)).fetchall()
        if any(s['state']=='running' for s in stages) or c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s',(job_id,)).fetchone():raise Conflict('Canvas adoption requires no running work or provider intent')
        if not any(s['key']=='prevoice' and s['state']=='failed' for s in stages):raise Conflict('Failed prevoice required')
        checkpoints={s['key']:s['output'] for s in stages if s['output']}
        for ref in checkpoints.values():read_result(store.settings.root/str(job_id),ref)
        review=read_result(store.settings.root/str(job_id),checkpoints['visual_review'])
        review=review.get('result',review)
        if review.get('decision')!='REVISE' or not review.get('issues'):raise Conflict('Concrete visual-review rejection required')
        data={'patch_id':CANVAS_PATCH_ID,'from_sha256':CANVAS_PREDECESSOR_SHA,'to_sha256':code_revision(),
            'manifest_sha256':digest(job['manifest']),'allowed_stages':repair_allowed(job['manifest']),
            'repair_budget_scope':'failed_stage','previous_event_id':previous['id'],
            'previous_patch_sha256':digest(previous['data']),'verified_checkpoints':checkpoints,'reason':reason[:3000]}
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def authorize_texture(store, job_id, reason):
    """Adopt a native-background instruction fix; never bypass the media review."""
    from .store import Conflict
    if not reason.strip(): raise ValueError('Concrete recovery reason required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job: raise KeyError(job_id)
        if VERSION != '8.2.5' or job['manifest'].get('executor_sha256') != ACQUISITION_SOURCE_SHA:
            raise Conflict('Texture adoption requires the exact preceding release chain')
        if job['state'] not in ('failed','paused'): raise Conflict('Texture adoption requires a stopped order')
        prior=permission(store,job,c)
        if prior: return prior
        previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not previous or not texture_predecessor(c,job,previous): raise Conflict('Missing or altered preceding recovery release')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s',(job_id,)).fetchall()
        if any(s['state']=='running' for s in stages) or c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s',(job_id,)).fetchone():
            raise Conflict('Texture adoption requires no running work or provider intent')
        if not any(s['key']=='crops' and s['state']=='failed' for s in stages): raise Conflict('Failed crop plan required')
        checkpoints={s['key']:s['output'] for s in stages if s['output']}
        for ref in checkpoints.values(): verified(store.settings.root/str(job_id),ref)
        data={'patch_id':TEXTURE_PATCH_ID,'from_sha256':TEXTURE_PREDECESSOR_SHA,'to_sha256':code_revision(),
              'manifest_sha256':digest(job['manifest']),'allowed_stages':repair_allowed(job['manifest']),
              'repair_budget_scope':'failed_stage','previous_event_id':previous['id'],
              'previous_patch_sha256':digest(previous['data']),'verified_checkpoints':checkpoints,'reason':reason[:3000]}
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def authorize_recovery(store, job_id, reason):
    """Adopt repair changes for one stopped 8.2.3 order; retain every completed output."""
    from .store import Conflict
    if not reason.strip(): raise ValueError('Concrete recovery reason required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (store.settings.schema+':scheduler',))
        job = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job_id,)).fetchone()
        if not job: raise KeyError(job_id)
        if VERSION != '8.2.4' or job['manifest'].get('executor_sha256') != ACQUISITION_SOURCE_SHA:
            raise Conflict('Recovery adoption requires the exact preceding release chain')
        if job['state'] not in ('failed','paused'): raise Conflict('Recovery adoption requires a stopped order')
        prior = permission(store, job, c)
        if prior: return prior
        previous = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1', (job_id,EVENT)).fetchone()
        if not previous or not repair_predecessor(previous, job['manifest']):
            raise Conflict('Missing or altered preceding acquisition release')
        stages = c.execute('SELECT * FROM stages WHERE job_id=%s', (job_id,)).fetchall()
        if any(s['state'] == 'running' for s in stages) or c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s', (job_id,)).fetchone():
            raise Conflict('Recovery adoption requires no running work or provider intent')
        if not any(s['key'] == 'crops' and s['state'] == 'failed' for s in stages):
            raise Conflict('This recovery adoption requires a failed crop plan')
        checkpoints = {s['key']:s['output'] for s in stages if s['output']}
        for ref in checkpoints.values(): verified(store.settings.root/str(job_id), ref)
        data = {'patch_id':REPAIR_PATCH_ID, 'from_sha256':REPAIR_PREDECESSOR_SHA, 'to_sha256':code_revision(),
                'manifest_sha256':digest(job['manifest']), 'allowed_stages':repair_allowed(job['manifest']),
                'repair_budget_scope':'failed_stage', 'previous_event_id':previous['id'],
                'previous_patch_sha256':digest(previous['data']), 'verified_checkpoints':checkpoints, 'reason':reason[:3000]}
        store.event(c, job_id, None, EVENT, data)
        return permission(store, job, c)


def authorize_acquisition(store, job_id, reason):
    """Explicit release adoption for a stopped order which never acquired its source."""
    from .store import Conflict
    if not reason.strip(): raise ValueError('Concrete acquisition repair reason required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (store.settings.schema+':scheduler',))
        job = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job_id,)).fetchone()
        if not job: raise KeyError(job_id)
        if VERSION != '8.2.3' or job['manifest'].get('executor_sha256') != ACQUISITION_SOURCE_SHA:
            raise Conflict('Acquisition repair requires the exact preceding release')
        if job['state'] not in ('failed', 'paused'): raise Conflict('Acquisition repair requires a stopped order')
        stages = c.execute('SELECT * FROM stages WHERE job_id=%s', (job_id,)).fetchall()
        if (any(s['state'] == 'running' for s in stages) or
            any(s['output'] or s['state'] not in ('pending', 'failed') for s in stages if s['spec']['kind'] != 'repair_agent') or
            c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s', (job_id,)).fetchone()):
            raise Conflict('Acquisition repair cannot adopt existing production outputs or provider intents')
        prior = permission(store, job, c)
        if prior: return prior
        data = {'patch_id': ACQUISITION_PATCH_ID, 'from_sha256': ACQUISITION_SOURCE_SHA,
                'to_sha256': code_revision(), 'manifest_sha256': digest(job['manifest']),
                'allowed_stages': [s['key'] for s in job['manifest']['graph']] + ['repair_1', 'repair_2', 'repair_3'],
                'source_not_acquired': True, 'reason': reason[:3000]}
        store.event(c, job_id, None, EVENT, data)
        return permission(store, job, c)


def authorize_background(store,job_id,repair_ref,reason):
    """Completed 8.1.0 visual revision only; immutable repair and paid sources."""
    from .store import Conflict
    if not reason.strip():raise ValueError('A concrete repair reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        prior=permission(store,job,c)
        if prior and prior.get('patch_event_id'):
            if prior.get('background_repair')!=repair_ref:raise Conflict('Adopted repair differs')
            return prior
        if VERSION!='8.1.1' or job['manifest'].get('executor_sha256')!=BACKGROUND_SOURCE_SHA:
            raise Conflict('Background repair requires the exact 8.1.0 source')
        if job['state']!='completed' or not job['payload'].get('revision'):
            raise Conflict('This repair is limited to completed visual revisions')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal',(job_id,)).fetchall()
        if not stages or any(s['state']!='succeeded' for s in stages):raise Conflict('All checkpoints must be complete')
        if c.execute('SELECT id FROM provider_calls WHERE job_id=%s',(job_id,)).fetchone():
            raise Conflict('Visual revision must reuse paid media without provider calls')
        base=store.settings.root/str(job_id);checkpoints={}
        repair=json.loads(verified(base,repair_ref).read_text())
        if repair.get('policy')!='donor-texture-v1':raise Conflict('Unknown scene repair policy')
        for ref in repair['artifacts']:verified(base,ref)
        for s in stages:
            output=json.loads(verified(base,s['output']).read_text())
            for ref in output.get('artifacts',[]):verified(base,ref)
            if s['key'] in RENDER_ALLOWED and output.get('execution',{}).get('sha256')!=BACKGROUND_SOURCE_SHA:
                raise Conflict('Completed stage executor differs')
            checkpoints[s['key']]=s['output']
        data={'patch_id':BACKGROUND_PATCH_ID,'from_sha256':BACKGROUND_SOURCE_SHA,'to_sha256':code_revision(),
            'manifest_sha256':digest(job['manifest']),'allowed_stages':list(RENDER_ALLOWED),
            'verified_checkpoints':checkpoints,'background_repair':repair_ref,'reason':reason[:3000]}
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def render_predecessor(event,manifest):
    d=event['data']
    return (d.get('patch_id')==PATCH_ID and d.get('from_sha256')==SOURCE_SHA and
            d.get('to_sha256')==RENDER_SOURCE_SHA and d.get('manifest_sha256')==digest(manifest) and
            d.get('allowed_stages')==list(ALLOWED))


def scene_predecessor(c,job,event):
    manifest=job['manifest'];source=manifest.get('executor_sha256');d=event['data']
    if (source not in (SOURCE_SHA,RENDER_SOURCE_SHA) or d.get('patch_id')!=RENDER_PATCH_ID or
        d.get('from_sha256')!=RENDER_SOURCE_SHA or d.get('to_sha256')!=SCENE_SOURCE_SHA or
        d.get('manifest_sha256')!=digest(manifest) or d.get('allowed_stages')!=list(RENDER_ALLOWED)):return False
    if source==RENDER_SOURCE_SHA:return True
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
        (job.get('id',job.get('job_id')),d.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and render_predecessor(prior,manifest) and digest(prior['data'])==d.get('previous_patch_sha256'))


def contrast_predecessor(c,job,event):
    d=event['data'];manifest=job['manifest']
    if (d.get('patch_id')!=SCENE_PATCH_ID or d.get('from_sha256')!=SCENE_SOURCE_SHA or
        d.get('to_sha256')!=CONTRAST_SOURCE_SHA or d.get('manifest_sha256')!=digest(manifest) or
        d.get('allowed_stages')!=list(RENDER_ALLOWED)):return False
    if manifest.get('executor_sha256')==SCENE_SOURCE_SHA:return True
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',
        (job.get('id',job.get('job_id')),d.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and digest(prior['data'])==d.get('previous_patch_sha256') and scene_predecessor(c,job,prior))


def authorize_contrast(store,job_id,reason):
    """Continue the scene repair with readable captions; no provider-stage scope."""
    from .store import Conflict
    if not reason.strip():raise ValueError('A concrete release adoption reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        prior=permission(store,job,c)
        if prior and prior.get('patch_event_id'):return prior
        if VERSION!='8.0.12':raise Conflict('Contrast repair requires release 8.0.12')
        previous=None
        if job['manifest'].get('executor_sha256')!=CONTRAST_SOURCE_SHA:
            previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                               (job_id,EVENT)).fetchone()
            if not previous or not contrast_predecessor(c,job,previous):raise Conflict('Verified 8.0.11 adoption required')
        if job['state'] not in ('paused','completed'):raise Conflict('Pause before adopting contrast correction')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal',(job_id,)).fetchall()
        if any(s['state']=='running' for s in stages):raise Conflict('Fence active attempts first')
        if any(s['state']!='succeeded' for s in stages if s['key'] not in RENDER_ALLOWED):
            raise Conflict('All upstream stages including paid sources must remain complete')
        calls=c.execute('SELECT id,provider,input_hash,state,external_id FROM provider_calls WHERE job_id=%s',(job_id,)).fetchall()
        if (len(calls)!=2 or {r['provider'] for r in calls}!={'elevenlabs_bridge','heygen_avatar_iii'} or
            any(r['state']!='succeeded' or not r['external_id'] for r in calls)):raise Conflict('Paid outputs must be reconciled')
        base=store.settings.root/str(job_id);checkpoints={}
        for s in stages:
            if s['state']!='succeeded':continue
            output=json.loads(verified(base,s['output']).read_text())
            for ref in output.get('artifacts',[]):verified(base,ref)
            if s['key'] in RENDER_ALLOWED:
                execution=output.get('execution',{})
                if execution.get('sha256')!=CONTRAST_SOURCE_SHA:raise Conflict('Intermediate composition executor differs')
                if previous and (execution.get('patch_event_id')!=previous['id'] or execution.get('patch_sha256')!=digest(previous['data'])):
                    raise Conflict('Intermediate composition adoption differs')
            checkpoints[s['key']]=s['output']
        data={'patch_id':CONTRAST_PATCH_ID,'from_sha256':CONTRAST_SOURCE_SHA,'to_sha256':code_revision(),
              'manifest_sha256':digest(job['manifest']),'allowed_stages':list(RENDER_ALLOWED),
              'verified_checkpoints':checkpoints,'provider_calls':[dict(r,id=str(r['id'])) for r in calls],
              'reason':reason[:3000]}
        if previous:data.update(previous_event_id=previous['id'],previous_patch_sha256=digest(previous['data']))
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def authorize_scene(store,job_id,reason):
    """Versioned correction of a completed delivery; paid checkpoints never rerun."""
    from .store import Conflict
    if not reason.strip():raise ValueError('A concrete release adoption reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        prior=permission(store,job,c)
        if prior and prior.get('patch_event_id'):return prior
        if VERSION!='8.0.11':raise Conflict('Scene repair requires release 8.0.11')
        source=job['manifest'].get('executor_sha256');previous=None
        if source!=SCENE_SOURCE_SHA:
            previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                               (job_id,EVENT)).fetchone()
            if not previous or not scene_predecessor(c,job,previous):
                raise Conflict('A verified 8.0.10 executor or adoption is required')
        if job['state']!='completed':raise Conflict('This correction preserves a completed delivery')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal',(job_id,)).fetchall()
        if not stages or any(s['state']!='succeeded' for s in stages):raise Conflict('All checkpoints must be complete')
        calls=c.execute('SELECT id,provider,input_hash,state,external_id FROM provider_calls WHERE job_id=%s',(job_id,)).fetchall()
        if (len(calls)!=2 or {r['provider'] for r in calls}!={'elevenlabs_bridge','heygen_avatar_iii'} or
            any(r['state']!='succeeded' or not r['external_id'] for r in calls)):
            raise Conflict('Both original paid outputs must be reconciled')
        base=store.settings.root/str(job_id);checkpoints={}
        for s in stages:
            output=json.loads(verified(base,s['output']).read_text())
            for ref in output.get('artifacts',[]):verified(base,ref)
            if s['key'] in RENDER_ALLOWED:
                execution=output.get('execution',{})
                if execution.get('sha256')!=SCENE_SOURCE_SHA:
                    raise Conflict('Completed delivery must bind to the previous executor')
                if previous and (execution.get('patch_event_id')!=previous['id'] or execution.get('patch_sha256')!=digest(previous['data'])):
                    raise Conflict('Completed delivery adoption evidence differs')
            checkpoints[s['key']]=s['output']
        data={'patch_id':SCENE_PATCH_ID,'from_sha256':SCENE_SOURCE_SHA,'to_sha256':code_revision(),
              'manifest_sha256':digest(job['manifest']),'allowed_stages':list(RENDER_ALLOWED),
              'verified_checkpoints':checkpoints,'provider_calls':[dict(r,id=str(r['id'])) for r in calls],
              'reason':reason[:3000]}
        if previous:data.update(previous_event_id=previous['id'],previous_patch_sha256=digest(previous['data']))
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def authorize_render(store,job_id,reason):
    """Adopt the render-only repair after BOTH paid outputs have completed and verified."""
    from .store import Conflict
    if not reason.strip():raise ValueError('A concrete release adoption reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        prior=permission(store,job,c)
        if prior and prior.get('patch_event_id'):return prior
        source=job['manifest'].get('executor_sha256')
        if VERSION!='8.0.10' or source not in (SOURCE_SHA,RENDER_SOURCE_SHA):
            raise Conflict('This repair requires the exact 8.0.9 executor or its verified adoption')
        previous=None
        if source==SOURCE_SHA:
            previous=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',
                               (job_id,EVENT)).fetchone()
            if not previous or not render_predecessor(previous,job['manifest']):
                raise Conflict('The original job must have a verified 8.0.9 adoption')
        if job['state']!='paused':raise Conflict('Pause before adopting a media repair')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal',(job_id,)).fetchall()
        if any(s['state']=='running' for s in stages):raise Conflict('Fence active attempts first')
        if any(s['state']!='succeeded' for s in stages if s['key'] not in RENDER_ALLOWED):
            raise Conflict('All upstream stages including voice and avatar must remain complete')
        if any(s['state']=='succeeded' for s in stages if s['key'] in RENDER_ALLOWED[1:]):
            raise Conflict('This repair is only for an uncompleted render')
        calls=c.execute('SELECT id,provider,input_hash,state,external_id FROM provider_calls WHERE job_id=%s',(job_id,)).fetchall()
        if (len(calls)!=2 or {r['provider'] for r in calls}!={'elevenlabs_bridge','heygen_avatar_iii'} or
            any(r['state']!='succeeded' or not r['external_id'] for r in calls)):
            raise Conflict('Reconcile both paid outputs before adopting the render repair')
        base=store.settings.root/str(job_id);checkpoints={}
        for s in stages:
            if s['state']!='succeeded':continue
            output=json.loads(verified(base,s['output']).read_text())
            for ref in output.get('artifacts',[]):verified(base,ref)
            if s['key']=='avatar':
                execution=output.get('execution',{})
                if execution.get('sha256')!=RENDER_SOURCE_SHA:
                    raise Conflict('The avatar must be produced by the verified previous executor')
                if previous and (execution.get('patch_event_id')!=previous['id'] or execution.get('patch_sha256')!=digest(previous['data'])):
                    raise Conflict('Avatar evidence differs from its executor adoption')
            checkpoints[s['key']]=s['output']
        data={'patch_id':RENDER_PATCH_ID,'from_sha256':RENDER_SOURCE_SHA,'to_sha256':code_revision(),
              'manifest_sha256':digest(job['manifest']),'allowed_stages':list(RENDER_ALLOWED),
              'verified_checkpoints':checkpoints,'provider_calls':[dict(r,id=str(r['id'])) for r in calls],
              'reason':reason[:3000]}
        if previous:data.update(previous_event_id=previous['id'],previous_patch_sha256=digest(previous['data']))
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def account_predecessor(row, manifest):
    data = row['data']
    allowed = [key for key in repair_allowed(manifest) if key not in ('acquire', 'inspect')]
    return (data.get('patch_id') == ACCOUNT_PATCH_ID and
            data.get('from_sha256') == manifest.get('executor_sha256') == ACCOUNT_SOURCE_SHA and
            data.get('to_sha256') == DISPATCH_PREDECESSOR_SHA and
            data.get('manifest_sha256') == digest(manifest) and data.get('allowed_stages') == allowed and
            set(data.get('verified_checkpoints', {})) == {'acquire', 'inspect'})


def authorize_repair_dispatch(store, job_id, reason):
    """Explicitly carry the verified account adoption forward at the stopped crop stage."""
    from .store import Conflict
    if not reason.strip(): raise ValueError('A concrete reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (store.settings.schema + ':scheduler',))
        job = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job_id,)).fetchone()
        if not job: raise KeyError(job_id)
        permitted = permission(store, job, c)
        if permitted and permitted.get('patch_event_id'): return permitted
        if VERSION != '8.2.13' or job['manifest'].get('executor_sha256') != ACCOUNT_SOURCE_SHA:
            raise Conflict('Repair dispatch recovery requires the exact account-adopted release')
        if job['state'] != 'failed': raise Conflict('Repair dispatch recovery requires a stopped failure')
        prior = c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1', (job_id, EVENT)).fetchone()
        if not prior or not account_predecessor(prior, job['manifest']):
            raise Conflict('Verified predecessor account adoption is missing')
        stages = c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal', (job_id,)).fetchall()
        if (any(s['state'] == 'running' or s['spec']['kind'] == 'repair_agent' for s in stages) or
                {s['key'] for s in stages if s['state'] == 'failed'} != {'crops'} or
                {s['key'] for s in stages if s['state'] == 'succeeded'} != DISPATCH_CHECKPOINTS):
            raise Conflict('Recovery requires the unhandled crop failure and seven preserved checkpoints')
        if c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s LIMIT 1', (job_id,)).fetchone():
            raise Conflict('Paid requests must not exist for this recovery')
        base = store.settings.root / str(job_id); checkpoints = {}
        for stage in stages:
            if stage['state'] != 'succeeded': continue
            result = json.loads(verified(base, stage['output']).read_text())
            for ref in result.get('artifacts', []): verified(base, ref)
            checkpoints[stage['key']] = stage['output']
        if any(checkpoints[k] != v for k, v in prior['data']['verified_checkpoints'].items()):
            raise Conflict('Donor checkpoints differ from their authorized predecessor')
        data = {'patch_id': DISPATCH_PATCH_ID, 'from_sha256': DISPATCH_PREDECESSOR_SHA,
                'to_sha256': code_revision(), 'manifest_sha256': digest(job['manifest']),
                'allowed_stages': [key for key in repair_allowed(job['manifest']) if key not in ('acquire', 'inspect')],
                'repair_budget_scope': 'failed_stage', 'verified_checkpoints': checkpoints,
                'previous_event_id': prior['id'], 'previous_patch_sha256': digest(prior['data']), 'reason': reason[:3000]}
        store.event(c, job_id, None, EVENT, data)
        return permission(store, job, c)


def dispatch_predecessor(c,job,row):
    data=row['data'];manifest=job['manifest'];jid=job.get('id',job.get('job_id'))
    allowed=[k for k in repair_allowed(manifest) if k not in ('acquire','inspect')]
    if (data.get('patch_id')!=DISPATCH_PATCH_ID or data.get('from_sha256')!=DISPATCH_PREDECESSOR_SHA or
        data.get('to_sha256')!=EXTRACTION_PREDECESSOR_SHA or data.get('manifest_sha256')!=digest(manifest) or
        data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage' or
        set(data.get('verified_checkpoints',{}))!=DISPATCH_CHECKPOINTS):return False
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',(jid,data.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and digest(prior['data'])==data.get('previous_patch_sha256') and account_predecessor(prior,manifest))


def authorize_exact_extraction(store,job_id,reason):
    """Adopt the verified pixel fix at the failed prevoice gate, without paying again."""
    from .store import Conflict
    if not reason.strip():raise ValueError('A concrete reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        permitted=permission(store,job,c)
        if permitted and permitted.get('patch_event_id'):return permitted
        if VERSION!='8.2.14' or job['manifest'].get('executor_sha256')!=ACCOUNT_SOURCE_SHA or job['state']!='failed':
            raise Conflict('Exact extraction recovery requires the stopped account-adopted job')
        prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not prior or not dispatch_predecessor(c,job,prior):raise Conflict('Verified dispatch adoption is missing')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal',(job_id,)).fetchall()
        if (any(s['state']=='running' for s in stages) or
            {s['key'] for s in stages if s['state']=='failed'}!={'prevoice'} or
            not (DISPATCH_CHECKPOINTS|{'crops','visuals','visual_review'}).issubset({s['key'] for s in stages if s['state']=='succeeded'})):
            raise Conflict('Exact extraction recovery requires preserved visual checkpoints')
        if c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s LIMIT 1',(job_id,)).fetchone():
            raise Conflict('Paid requests must not exist for this recovery')
        checkpoints={};base=store.settings.root/str(job_id)
        for stage in stages:
            if stage['state']!='succeeded':continue
            result=json.loads(verified(base,stage['output']).read_text())
            for ref in result.get('artifacts',[]):verified(base,ref)
            checkpoints[stage['key']]=stage['output']
        if any(checkpoints[k]!=prior['data']['verified_checkpoints'][k] for k in ('acquire','inspect')):
            raise Conflict('Original donor checkpoints changed')
        data=dict(patch_id=EXTRACTION_PATCH_ID,from_sha256=EXTRACTION_PREDECESSOR_SHA,to_sha256=code_revision(),
                  manifest_sha256=digest(job['manifest']),allowed_stages=[k for k in repair_allowed(job['manifest']) if k not in ('acquire','inspect')],
                  repair_budget_scope='failed_stage',verified_checkpoints=checkpoints,previous_event_id=prior['id'],
                  previous_patch_sha256=digest(prior['data']),reason=reason[:3000])
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def authorize_account_recovery(store, job_id, reason):
    """Adopt only the account fix before the first model stage, keeping the donor."""
    from .store import Conflict
    if not reason.strip(): raise ValueError('A concrete reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (store.settings.schema + ':scheduler',))
        job = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job_id,)).fetchone()
        if not job: raise KeyError(job_id)
        prior = permission(store, job, c)
        if prior and prior.get('patch_event_id'): return prior
        if VERSION != '8.2.12' or job['manifest'].get('executor_sha256') != ACCOUNT_SOURCE_SHA:
            raise Conflict('Account recovery requires the exact 8.2.11 source release')
        if job['state'] not in ('paused', 'waiting_account'):
            raise Conflict('Account recovery requires a stopped job')
        stages = c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal', (job_id,)).fetchall()
        if any(s['state'] == 'running' for s in stages): raise Conflict('Active attempts must finish first')
        if {s['key'] for s in stages if s['state'] == 'succeeded'} != {'acquire', 'inspect'}:
            raise Conflict('Only a job stopped before its first model stage is supported')
        if c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s LIMIT 1', (job_id,)).fetchone():
            raise Conflict('Paid requests must not exist for this recovery')
        base = store.settings.root / str(job_id)
        checkpoints = {}
        for stage in stages:
            if stage['state'] != 'succeeded': continue
            result = json.loads(verified(base, stage['output']).read_text())
            for ref in result.get('artifacts', []): verified(base, ref)
            checkpoints[stage['key']] = stage['output']
        data = {'patch_id': ACCOUNT_PATCH_ID, 'from_sha256': ACCOUNT_SOURCE_SHA,
                'to_sha256': code_revision(), 'manifest_sha256': digest(job['manifest']),
                'allowed_stages': [key for key in repair_allowed(job['manifest']) if key not in ('acquire', 'inspect')],
                'verified_checkpoints': checkpoints, 'reason': reason[:3000]}
        store.event(c, job_id, None, EVENT, data)
        return permission(store, job, c)


def authorize(store, job_id, reason):
    """Operator-only procedure; a stopped pre-avatar 8.0.8 job, verified checkpoints."""
    from .store import Conflict
    if not reason.strip():
        raise ValueError('A concrete release adoption reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (store.settings.schema + ':scheduler',))
        job = c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (job_id,)).fetchone()
        if not job:
            raise KeyError(job_id)
        prior = permission(store, job, c)
        if prior and prior.get('patch_event_id'):
            return prior
        if VERSION != '8.0.9' or job['manifest'].get('executor_sha256') != SOURCE_SHA:
            raise Conflict('This release adoption only supports the exact 8.0.8 source release')
        if job['state'] != 'paused':
            raise Conflict('Pause the job before adopting this release')
        stages = c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal', (job_id,)).fetchall()
        if any(s['state']=='running' for s in stages):
            raise Conflict('Active attempts must be fenced first')
        if any(s['state']!='succeeded' for s in stages if s['key'] not in ALLOWED):
            raise Conflict('All upstream stages, including voice and alignment, must be complete')
        if any(s['state']=='succeeded' for s in stages if s['key'] in ALLOWED):
            raise Conflict('This adoption is limited to jobs before a successful avatar stage')
        calls = c.execute('SELECT id,provider,input_hash,state,external_id FROM provider_calls WHERE job_id=%s',
                          (job_id,)).fetchall()
        avatars = [r for r in calls if r['provider']=='heygen_avatar_iii']
        if any(r['state']!='prepared' or r['external_id'] for r in avatars):
            raise Conflict('Reconcile any dispatched avatar before changing its executor')
        base = store.settings.root / str(job_id)
        checkpoints = {}
        for s in stages:
            if s['state'] != 'succeeded':
                continue
            data = json.loads(verified(base, s['output']).read_text())
            for ref in data.get('artifacts', []):
                verified(base, ref)
            checkpoints[s['key']] = s['output']
        data = {'patch_id':PATCH_ID, 'from_sha256':SOURCE_SHA, 'to_sha256':code_revision(),
                'manifest_sha256':digest(job['manifest']), 'allowed_stages':list(ALLOWED),
                'verified_checkpoints':checkpoints,
                'provider_calls':[dict(r, id=str(r['id'])) for r in calls], 'reason':reason[:3000]}
        store.event(c, job_id, None, EVENT, data)
        return permission(store, job, c)


def extraction_predecessor(c,job,row):
    data=row['data'];manifest=job['manifest'];jid=job.get('id',job.get('job_id'))
    allowed=[k for k in repair_allowed(manifest) if k not in ('acquire','inspect')]
    if (data.get('patch_id')!=EXTRACTION_PATCH_ID or data.get('from_sha256')!=EXTRACTION_PREDECESSOR_SHA or
        data.get('to_sha256')!=CROP_CONTEXT_PREDECESSOR_SHA or data.get('manifest_sha256')!=digest(manifest) or
        data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage'):return False
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',(jid,data.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and digest(prior['data'])==data.get('previous_patch_sha256') and dispatch_predecessor(c,job,prior))


def authorize_crop_context(store,job_id,reason):
    """Restore the recorded crop baseline before repeating a missing-context failure."""
    from .store import Conflict
    from .files import read_result
    from .crop_revision import pin_baseline
    from psycopg.types.json import Jsonb
    if not reason.strip():raise ValueError('A concrete reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        permitted=permission(store,job,c)
        if permitted and permitted.get('patch_event_id'):return permitted
        if VERSION!='8.2.15' or job['manifest'].get('executor_sha256')!=ACCOUNT_SOURCE_SHA or job['state']!='failed':
            raise Conflict('Crop context recovery requires the stopped adopted job')
        prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not prior or not extraction_predecessor(c,job,prior):raise Conflict('Verified extraction adoption is missing')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal',(job_id,)).fetchall();by_key={s['key']:s for s in stages}
        if (any(s['state']=='running' for s in stages) or
            {s['key'] for s in stages if s['state']=='failed'}!={'crops'} or
            not DISPATCH_CHECKPOINTS.issubset({s['key'] for s in stages if s['state']=='succeeded'})):
            raise Conflict('Crop recovery requires preserved upstream checkpoints')
        if c.execute('SELECT 1 FROM provider_calls WHERE job_id=%s LIMIT 1',(job_id,)).fetchone():
            raise Conflict('Paid requests must not exist for this recovery')
        base=store.settings.root/str(job_id);checkpoints={s['key']:s['output'] for s in stages if s['state']=='succeeded'}
        for ref in checkpoints.values():read_result(base,ref)
        if any(checkpoints[k]!=prior['data']['verified_checkpoints'][k] for k in DISPATCH_CHECKPOINTS):
            raise Conflict('Source or direction checkpoints changed')
        previous=c.execute("SELECT id,data FROM events WHERE job_id=%s AND stage_key='crops' AND type='succeeded' ORDER BY id DESC LIMIT 1",(job_id,)).fetchone()
        if not previous:raise Conflict('Recorded successful crop proposal required')
        changed=c.execute("SELECT 1 FROM events WHERE job_id=%s AND stage_key='handoff' AND type='succeeded' AND id>%s",(job_id,previous['id'])).fetchone()
        if changed:raise Conflict('Crop baseline belongs to an earlier direction')
        target=by_key['crops'];spec=dict(target['spec'])
        pin_baseline(spec,dict(target,output=previous['data']['output']),by_key,base)
        if 'crop_revision_baseline' not in spec:raise Conflict('Recorded crop proposal is empty')
        c.execute("UPDATE stages SET spec=%s WHERE job_id=%s AND key='crops'",(Jsonb(spec),job_id))
        data=dict(patch_id=CROP_CONTEXT_PATCH_ID,from_sha256=CROP_CONTEXT_PREDECESSOR_SHA,to_sha256=code_revision(),
                  manifest_sha256=digest(job['manifest']),allowed_stages=[k for k in repair_allowed(job['manifest']) if k not in ('acquire','inspect')],
                  repair_budget_scope='failed_stage',verified_checkpoints=checkpoints,previous_event_id=prior['id'],
                  previous_patch_sha256=digest(prior['data']),crop_baseline=spec['crop_revision_baseline'],
                  crop_baseline_event_id=previous['id'],new_repair_incidents=['crops','prevoice'],reason=reason[:3000])
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)


def crop_context_predecessor(c,job,row):
    data=row['data'];manifest=job['manifest'];jid=job.get('id',job.get('job_id'))
    allowed=[k for k in repair_allowed(manifest) if k not in ('acquire','inspect')]
    if (data.get('patch_id')!=CROP_CONTEXT_PATCH_ID or data.get('from_sha256')!=CROP_CONTEXT_PREDECESSOR_SHA or
        data.get('to_sha256')!=CAPTION_TIMING_PREDECESSOR_SHA or data.get('manifest_sha256')!=digest(manifest) or
        data.get('allowed_stages')!=allowed or data.get('repair_budget_scope')!='failed_stage' or
        data.get('new_repair_incidents')!=['crops','prevoice']):return False
    prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND id=%s AND type=%s',(jid,data.get('previous_event_id'),EVENT)).fetchone()
    return bool(prior and digest(prior['data'])==data.get('previous_patch_sha256') and extraction_predecessor(c,job,prior))


def authorize_caption_timing(store,job_id,reason):
    """Adopt bounded subtitle timing while preserving both finished paid assets."""
    from .store import Conflict
    from .files import read_result
    if not reason.strip():raise ValueError('A concrete reason is required')
    with store.tx() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',(store.settings.schema+':scheduler',))
        job=c.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE',(job_id,)).fetchone()
        if not job:raise KeyError(job_id)
        permitted=permission(store,job,c)
        if permitted and permitted.get('patch_event_id'):return permitted
        if VERSION!='8.2.16' or job['manifest'].get('executor_sha256')!=ACCOUNT_SOURCE_SHA or job['state']!='failed':
            raise Conflict('Caption timing recovery requires the stopped adopted job')
        prior=c.execute('SELECT id,data FROM events WHERE job_id=%s AND type=%s ORDER BY id DESC LIMIT 1',(job_id,EVENT)).fetchone()
        if not prior or not crop_context_predecessor(c,job,prior):raise Conflict('Verified crop context adoption is missing')
        stages=c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal',(job_id,)).fetchall();by_key={s['key']:s for s in stages}
        if (any(s['state']=='running' for s in stages) or
            {s['key'] for s in stages if s['state']=='failed'}!={'compose'} or
            not (DISPATCH_CHECKPOINTS|{'crops','visuals','visual_review','prevoice','voice','alignment','avatar'}).issubset({s['key'] for s in stages if s['state']=='succeeded'})):
            raise Conflict('Caption recovery requires completed upstream and paid checkpoints')
        calls=c.execute('SELECT id,provider,state,external_id FROM provider_calls WHERE job_id=%s',(job_id,)).fetchall()
        if len(calls)!=2 or {x['provider'] for x in calls}!={'elevenlabs_bridge','heygen_avatar_iii'} or any(x['state']!='succeeded' or not x['external_id'] for x in calls):
            raise Conflict('Both paid identities must be reconciled; no repeat submissions')
        base=store.settings.root/str(job_id);checkpoints={s['key']:s['output'] for s in stages if s['state']=='succeeded'}
        for ref in checkpoints.values():read_result(base,ref)
        if any(checkpoints[k]!=prior['data']['verified_checkpoints'][k] for k in DISPATCH_CHECKPOINTS):
            raise Conflict('Original source or direction checkpoints changed')
        data=dict(patch_id=CAPTION_TIMING_PATCH_ID,from_sha256=CAPTION_TIMING_PREDECESSOR_SHA,to_sha256=code_revision(),
                  manifest_sha256=digest(job['manifest']),allowed_stages=[k for k in repair_allowed(job['manifest']) if k not in ('acquire','inspect')],
                  repair_budget_scope='failed_stage',verified_checkpoints=checkpoints,previous_event_id=prior['id'],
                  previous_patch_sha256=digest(prior['data']),new_repair_incidents=['compose'],
                  provider_calls=[dict(x,id=str(x['id'])) for x in calls],reason=reason[:3000])
        store.event(c,job_id,None,EVENT,data)
        return permission(store,job,c)
