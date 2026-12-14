"""Server-only donor acquisition, evidence and production-plan handlers."""
import json
import math
import shutil
import sys
from pathlib import Path

from .codex import execute
from .files import artifact, atomic_json, file_hash, read_result
from .process import run
from .donor_access import download_checked, runtime_args, session_args


def checked(cmd, directory, timeout, cancel):
    code, stdout, _ = run(cmd, directory, timeout, cancel)
    if code:
        raise RuntimeError(f'{Path(cmd[0]).name} failed ({code}); inspect protected attempt logs')
    return stdout


def contact_filter(interval):
    # Keep source PTS. fps=1 selected midpoint frames and rewrote their timestamps.
    return (f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{interval})',"
            "scale=320:560:force_original_aspect_ratio=decrease,"
            "pad=320:600:(ow-iw)/2:0:color=0x101820,"
            "drawtext=text='source %{pts\\:flt}s':fontcolor=white:fontsize=20:x=8:y=574,"
            "tile=4x4:nb_frames=16:padding=4:margin=4")


def contact_command(source, output, interval):
    # A tiled frame spans many source seconds. CFR duplicates the first sheet
    # until the output frame limit, hiding later source samples entirely.
    return ['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','2','-i',str(source),
            '-vf',contact_filter(interval),'-fps_mode','vfr','-frames:v','4','-y',str(output)]


def acquire(store, claim, base, directory, cancel):
    source = store.source(claim['payload']['video_id'])
    dest = directory / 'donor.mp4'
    if source:
        src = Path(source['path'])
        if not src.is_file() or file_hash(src) != source['sha256']:
            raise ValueError('Registered donor source changed')
        shutil.copyfile(src, dest)
        if file_hash(dest) != source['sha256']:
            raise ValueError('Source copy mismatch')
        metadata = source['metadata']
        provenance = 'verified_registered_source'
    else:
        # Canonical host/ID validated before enqueue. No shell, playlist or client path.
        ytdlp = '/srv/video-factory/projects/stage5/venv/bin/yt-dlp'
        if not Path(ytdlp).is_file():
            raise ValueError('YouTube downloader unavailable; register the supplied donor MP4')
        with session_args() as session:
            common = [ytdlp, '--ignore-config', '--no-playlist', '--socket-timeout', '20',
                      '--retries', '0', '--fragment-retries', '0', '--sleep-requests', '2'] + runtime_args() + session
            raw = download_checked(common + ['--skip-download', '--dump-single-json', claim['payload']['donor_url']], directory, 120, cancel)
            info = json.loads(raw)
            if info.get('id') != claim['payload']['video_id'] or not 0 < info.get('duration', 0) <= 900 or info.get('is_live'):
                raise ValueError('Donor must be a completed video, at most 15 minutes')
            download_checked(common + ['--max-filesize', '1G', '-f', 'bv*[height<=1920]+ba/b[height<=1920]',
                              '--merge-output-format', 'mp4', '-o', str(dest), claim['payload']['donor_url']], directory, 900, cancel)
        metadata = {k: info.get(k) for k in ['id','title','uploader','channel_id','duration','upload_date','webpage_url']}
        provenance = 'youtube_download'
    if not dest.is_file() or dest.stat().st_size > 1024 ** 3:
        raise ValueError('Donor file missing or exceeds 1 GiB')
    ref = artifact(base, dest)
    return {'source': ref, 'artifacts': [ref], 'metadata': metadata,
            'donor_url': claim['payload']['donor_url'], 'video_id': claim['payload']['video_id'],
            'provenance': provenance, 'original_footage': True}, {}


def inspect(claim, base, directory, inputs, cancel):
    from .files import verified
    source = verified(base, inputs['acquire']['source'])
    probe = json.loads(checked(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(source)], directory, 60, cancel))
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    duration = float(probe['format']['duration'])
    if not 0 < duration <= 900:
        raise ValueError('Donor duration outside 0..900 seconds')
    if not any(s['codec_type'] == 'audio' for s in probe['streams']):
        raise ValueError('Donor has no spoken audio; needs an explicit separate workflow')
    atomic_json(directory / 'probe.json', probe)
    # Keep actual presentation timestamps; no forced 30-fps interpretation of the donor.
    frames = json.loads(checked(['ffprobe','-v','error','-select_streams','v:0','-show_frames',
        '-show_entries','frame=best_effort_timestamp_time,pkt_duration_time,key_frame','-of','json',str(source)], directory, 240, cancel))
    atomic_json(directory / 'source-pts.json', frames)
    from .frame_evidence import extract_frames
    all_frames = extract_frames(base, directory, source, inputs['acquire']['source'], frames, cancel)
    interval = max(1, duration / 48)
    checked(contact_command(source, directory / 'sheet-%02d.jpg', interval), directory, 240, cancel)
    sheets = [artifact(base, p) for p in sorted(directory.glob('sheet-*.jpg'))]
    if not sheets:
        raise ValueError('No source contact sheets produced')
    transcript_path = directory / 'transcript.json'
    checked(['/srv/video-factory/projects/stage5/align-venv/bin/python', str(Path(__file__).with_name('transcribe.py')),
             str(source), str(transcript_path)], directory, 900, cancel)
    transcript = json.loads(transcript_path.read_text())
    return {'duration': duration, 'width': video['width'], 'height': video['height'],
            'avg_frame_rate': video['avg_frame_rate'], 'time_base': video['time_base'],
            'source_sha256': inputs['acquire']['source']['sha256'], 'frame_count': len(frames['frames']),
            'all_frames': all_frames,
            'source_pts': artifact(base, directory / 'source-pts.json'),
            'contact_sheets': sheets, 'sample_interval_seconds': interval,
            'visual_review_scope': 'timestamped_sampled_frames_and_asr; not every decoded frame',
            'transcript': transcript, 'metadata': inputs['acquire']['metadata'],
            'artifacts': sheets + [all_frames] + [artifact(base, directory / p) for p in ['source-pts.json','probe.json','transcript.json']]}, {}


def handle(store, claim, base, directory, cancel):
    inputs = {k: read_result(base, v) for k, v in claim['dep_outputs'].items()}
    # Role dependencies expose result bodies, plus measured source evidence.
    inputs = {k: v.get('result', v) for k, v in inputs.items()}
    kind = claim['spec']['kind']
    if claim['spec'].get('producer_protocol') == 'chat-producer-v1':
        from .chat_producer import produce, stage_passthrough
        if kind == 'script':
            return produce(store, claim, base, directory, inputs, cancel)
        if kind in {'direction', 'handoff', 'crop_plan', 'prepare_visuals', 'visual_review'}:
            prepared = stage_passthrough(claim, base, inputs)
            if prepared is not None:
                return prepared
    if kind == 'repair_agent':
        from .repair import diagnose
        return diagnose(store, claim, base, directory, cancel)
    if kind == 'direction':
        from .director import direct
        return direct(store, claim, base, directory, inputs, cancel)
    if claim['payload'].get('revision'):
        from .revisions import handle as handle_revision
        return handle_revision(store, claim, base, directory, inputs, cancel)
    if kind in {'accepted_seed','crop_plan','prepare_visuals','visual_review','prevoice','voice','alignment','avatar','compose','render','encoded_qa','encoded_critic','delivery'}:
        from .production import handle_production
        return handle_production(store, claim, base, directory, inputs, cancel)
    if kind == 'acquire':
        return acquire(store, claim, base, directory, cancel)
    if kind == 'inspect':
        return inspect(claim, base, directory, inputs, cancel)
    if kind == 'audit' and claim['spec'].get('source_clock_only'):
        original = inputs['inspect']
        return {'kind':'audit','result':{
            'scope':'measured_source_clock_and_original_asr',
            'summary':'Original ASR and exact source clock supplied directly to the script and montage. No separate model interpretation.',
            'source_sha256':original['source_sha256'], 'source_pts':original['source_pts'],
            'frame_count':original['frame_count'], 'duration':original['duration'],
            'uncertainties':['ASR is machine transcription; geometry samples do not certify unseen visual content.']},
            'artifacts':[]},{'model_calls':0}
    if kind == 'handoff':
        editorial = inputs.get('editorial')
        if editorial is None and not claim['spec'].get('combined_prevoice_review'):
            raise ValueError('Editorial review missing from planning handoff')
        if editorial is not None and (editorial['decision'] != 'READY_FOR_PRODUCTION_REVIEW' or editorial['issues']):
            raise ValueError('Editorial review requires revision; see editorial result')
        narration = '\n\n'.join(b['spoken_text'] for b in inputs['script']['beats'])
        (directory / 'narration.txt').write_text(narration, encoding='utf-8')
        return {'schema_version': 1, 'job_id': str(claim['job_id']), 'workflow': 'youtube-donor-adaptation-v1',
                'source': inputs['acquire'], 'script': inputs['script'], 'direction': inputs['direction'],
                'editorial': editorial, 'profile_sha256': claim['manifest']['profile_sha256'],
                'artifacts': [artifact(base, directory / 'narration.txt')],
                'final_video_ready': False, 'voice_authorized_by_this_plan': False,
                'next': ['clean original donor footage and verify actual crops',
                         'run acquired-visual editorial gate against current file hashes',
                         'voice 1.0 via existing bridge; Avatar III; align to actual audio',
                         'render and review actual encoded MP4 with its SHA'],
                'source_time_is_not_output_time': True}, {}
    return execute(claim, base, directory, inputs, cancel)
