"""Own B-roll copy of Factory media_matte.py (sha256 150795e5…, Factory 8.5.4) with two changes, 2026-10-05.

1. Exact backdrop frame. The S panel background is the B-roll frame at the avatar frame's time. The Factory computes
   its index as int(index/float(fps)*30), which floors 610.999… to the previous frame: on 22 of 1508 frames (frame 505 =
   16.833 s in order q3DoYC8oUwk) the panel showed the previous scene's bottom right after a V → S cut. Here the index is
   exact (Fraction). The Factory file is left untouched (its workers pin the code revision); port the fix in a release.
2. Presenter layers cache (--layers DIR). The RVM pass (~227 s for 50 s) does not depend on the B-roll, yet every B-roll
   change re-ran it (6 times in that order). The first run stores the presenter colour (libx264rgb crf 6) and the combined
   alpha (ffv1, lossless) at 8 bits; a later run with another backdrop only composites them (no inference). Both runs
   composite from the same 8-bit layers.
3. Owner 2026-10-25 («у рыжей плохо вырезалось сверху на макушке»; chose «тяжёлая + подробнее + чистка» from the
   trial): RVM ResNet50 instead of MobileNetV3, downsample 0.6 instead of 0.375, and the edge clean above the panel
   (clean_edge). Copper hair against a bright sky left white clumps and a ragged top; neither the heavier model nor the
   detail removed them alone — the clean did. About 4× slower on the server CPU (4 s of avatar: ~110 s, was ~30 s).
4. Owner 2026-10-25 («давай лучше на ноутбуке… не 30-40 мин»): with --layers the RVM pass goes to the laptop GPU
   first (offload_layers, compute bridge kind 'matte'); this server composites its layers. Refused, busy or slower
   than the server → the server pass below, unchanged. --no-offload keeps it here (reference runs).
"""
"""Server-only RVM cutout with the accepted stage-5 rounded panel; source speed is retained.

--duration is an optional trim from source time zero, never a playback-speed target.
Variable frame rate or a changed source geometry is rejected for explicit review.
"""
import argparse
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

DEFAULT_MODEL = '/srv/video-factory/projects/stage5/split-rounded/rvm_resnet50_fp32.onnx'
MODEL_URL = 'https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_resnet50_fp32.onnx'
DOWNSAMPLE, EDGE = 0.6, 'clean'


def sha256(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def probe(path):
    data = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
        '-show_streams', '-show_frames', '-show_entries',
        'stream=width,height,avg_frame_rate,r_frame_rate,nb_frames,duration,start_time:frame=best_effort_timestamp_time',
        '-of', 'json', str(path)], check=True, capture_output=True).stdout)
    if len(data.get('streams', [])) != 1:
        raise ValueError('One video stream is required')
    stream = data['streams'][0]
    fps = Fraction(stream['avg_frame_rate'])
    if not 8 <= fps <= 60:
        raise ValueError('Unexpected frame rate; review the source instead of retiming it')
    timestamps = [float(frame['best_effort_timestamp_time']) for frame in data.get('frames', [])]
    if not timestamps:
        raise ValueError('No decoded source frame timestamps')
    nominal = 1 / float(fps)
    for i, pts in enumerate(timestamps):
        if abs(pts - timestamps[0] - i * nominal) > max(0.0011, nominal * 0.025):
            raise ValueError('Variable/discontinuous frame timing; fixed-rate conversion would change source timing')
    return {'width': stream['width'], 'height': stream['height'], 'fps': str(fps),
            'decoded_frames': len(timestamps), 'duration_s': len(timestamps) / float(fps),
            'first_source_pts_s': timestamps[0], 'stream_duration_s': stream.get('duration'),
            'timestamp_uniformity_verified': True}


def stop(process):
    if process is not None and process.poll() is None:
        process.kill()
        process.wait()


def full_frame_fit_filter(info):
    """Fit another look without assuming the accepted presenter's head position."""
    factor=min(1080/info['width'],960/info['height'])
    width=max(2,int(info['width']*factor)//2*2)
    height=max(2,int(info['height']*factor)//2*2)
    x,y=(1080-width)//2,(960-height)//2
    return (f'[0:v]scale={width}:{height}:flags=lanczos[avatar];'
            '[1:v]crop=1080:960:0:960[background];'
            f'[background][avatar]overlay=x={x}:y={y}:shortest=1:eof_action=endall[result]'),[x,y,width,height]


def full_frame_fit(source,backdrop,output,evidence,info,total_frames):
    """Keep the complete custom look and its room; no paid or model operation."""
    started=time.monotonic();fps=Fraction(info['fps'])
    temporary=output.with_name(output.stem+f'.partial-{os.getpid()}.mp4')
    if temporary.exists():raise ValueError('Existing partial output requires inspection')
    filters,picture=full_frame_fit_filter(info)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-n','-i',str(source),'-i',str(backdrop),
        '-filter_complex',filters,'-map','[result]','-frames:v',str(total_frames),'-an',
        '-fps_mode','passthrough','-c:v','libx264','-preset','fast','-crf','10',
        '-g',str(round(float(fps))),'-keyint_min',str(round(float(fps))),'-sc_threshold','0',
        '-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',
        '-movflags','+faststart',str(temporary)],check=True)
    encoded=probe(temporary)
    if encoded['decoded_frames']!=total_frames or encoded['fps']!=str(fps) or (encoded['width'],encoded['height'])!=(1080,960):
        raise RuntimeError('Fit output differs from the frame/geometry contract')
    os.replace(temporary,output)
    report={'status':'completed','framing':'full_frame_fit','source_sha256':sha256(source),
        'output_sha256':sha256(output),'source_probe':info,'source_crop_xywh':[0,0,info['width'],info['height']],
        'picture_in_lower_xywh':picture,'frames':total_frames,'output_duration_s':total_frames/float(fps),
        'speed':1.0,'audio_in_output':False,'new_paid_generations':0,'elapsed_s':round(time.monotonic()-started,2),
        'visual_acceptance':'pending_review_of_new_source'}
    evidence.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report),flush=True)


LAYERS_VERSION = 2   # 2026-10-25: + settings (downsample, edge)


def read_layers(layers, source_sha, total_frames, model_sha, settings):
    """The complete layer cache for this exact avatar, frame count, model and settings, or None."""
    meta = layers / 'complete.json'
    if not (meta.is_file() and (layers / 'color.mkv').is_file() and (layers / 'alpha.mkv').is_file()):
        return None
    data = json.loads(meta.read_text(encoding='utf-8'))
    if (data.get('version') != LAYERS_VERSION or data.get('source_sha256') != source_sha
            or data.get('frames') != total_frames or data.get('model_sha256') != model_sha
            or data.get('settings') != settings):
        return None
    return data


def layer_writer(path, pix_fmt, codec, width, height, fps, log):
    return subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-n', '-f', 'rawvideo', '-pix_fmt', pix_fmt, '-s', f'{width}x{height}',
                             '-framerate', str(fps), '-i', '-', '-an', *codec, str(path)], stdin=subprocess.PIPE, stderr=log)


def layer_reader(path, pix_fmt, log):
    return subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', pix_fmt, '-'],
                            stdout=subprocess.PIPE, stderr=log)


def clean_edge(alpha, panel, cv2, np):
    """Owner 2026-10-25. Only outside the panel (where the head is cut out): drop the faint halo, open the mask, keep the
    head (the part joined to the panel), cut the alpha to it, pull the edge in by 1 px and soften it. The panel counts as
    opaque throughout, so nothing seams along its top edge."""
    outside = panel[..., 0] < 0.999
    a = alpha[..., 0].astype(np.float32).copy()
    region = np.where(outside, a, 1.0)
    region[region < 0.12] = 0
    mask = (region > 0.5).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    joined = (mask | (~outside).astype(np.uint8)).astype(np.uint8)
    count, labels = cv2.connectedComponents(joined, connectivity=8)
    inside = np.argwhere(~outside)
    head = labels == labels[inside[len(inside) // 2][0], inside[len(inside) // 2][1]]
    support = cv2.dilate((head & outside).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    support = cv2.GaussianBlur(support.astype(np.float32), (0, 0), 2.0)
    support = np.where(outside, support, 1.0)
    region = region * np.clip(support, 0, 1)
    region = cv2.erode(region, np.ones((3, 3), np.uint8))
    region = cv2.GaussianBlur(region, (0, 0), 0.8)
    a[outside] = region[outside]
    return np.clip(a, 0, 1)[..., None]


def offload_layers(source, layers, crop, total_frames, fps, source_sha, model_sha, settings, log):
    """Owner 2026-10-25 («давай лучше на ноутбуке… не 30-40 мин»): the RVM layer pass on the laptop GPU through the
    compute bridge — the TorchScript twin of the same weights, the same crop, clean_edge and 8-bit layers (checked
    against this server pass on 4 s of the auburn look: alpha within 2/255). The layers land in the cache like a
    server pass; any refusal or failure returns None and the server pass runs as before."""
    try:
        sys.path.append('/opt/video-factory-compute')
        import compute_offload
        partial = layers.with_name(layers.name + f'.partial-{os.getpid()}')
        record = compute_offload.matte(source, partial, crop, total_frames, str(fps), settings['downsample'],
                                       settings['edge'], model_sha, timeout=2400, log=log)
        if record is None:
            return None
        rows = record.pop('rows')
        (partial / 'complete.json').write_text(json.dumps({
            'version': LAYERS_VERSION, 'source_sha256': source_sha, 'frames': total_frames, 'model_sha256': model_sha,
            'settings': settings, 'runtime': record.get('runtime'), 'computed_by': record,
            'made_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'rows': rows}), encoding='utf-8')
        if not layers.exists():
            os.rename(partial, layers)
    except Exception as e:
        print(f'matte layers: worker pass failed ({type(e).__name__}: {str(e)[:200]}); server pass', flush=True)
        return None
    print('matte layers: worker GPU ' + json.dumps({k: record.get(k) for k in
          ('compute_worker', 'gpu', 'seconds', 'transfer_and_compute_seconds')}), flush=True)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--backdrop', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--duration', type=float, help='Optional trim duration in source seconds; cannot exceed the source')
    parser.add_argument('--model', type=Path, default=Path(DEFAULT_MODEL))
    parser.add_argument('--evidence', type=Path, help='Defaults to <output stem>.matting.json')
    parser.add_argument('--review-dir', type=Path, help='Defaults to a matting-review directory beside output')
    parser.add_argument('--overwrite', action='store_true', help='Explicitly replace an existing output after successful processing')
    parser.add_argument('--probe-only', action='store_true', help='Read source geometry/timestamps only; no inference or output')
    parser.add_argument('--framing', choices=['accepted_crop','full_frame_fit'], default='accepted_crop',
                        help='The accepted crop is specific to the original look; other looks retain the complete frame')
    parser.add_argument('--crop', default='108,390,864,768',
                        help='Source crop X,Y,W,H for the rounded panel (owner 2026-10-13: per look; default = «бурят 2»). '
                             'W:H must be 9:8 (scaled to 1080x960), inside the 1080x1920 source')
    parser.add_argument('--downsample', type=float, default=DOWNSAMPLE, help='RVM downsample_ratio (detail)')
    parser.add_argument('--edge', choices=['none', 'clean'], default=EDGE, help='Clean the cut-out edge above the panel')
    parser.add_argument('--no-offload', action='store_true', help='Keep the RVM pass on this server (reference runs)')
    parser.add_argument('--layers', type=Path, help='Cache directory of the presenter layers (colour + alpha); a run with another backdrop composites them without inference')
    args = parser.parse_args()
    if sys.platform != 'linux':
        raise SystemExit('Matting is server-only; use stage6_remote.py. No local media process started.')
    source = args.input.resolve(strict=True)
    output = args.output.resolve()
    if source == output:
        raise SystemExit('Input and output must differ.')
    info = probe(source)
    if (info['width'], info['height']) != (1080, 1920):
        raise SystemExit('Accepted geometry requires a 1080x1920 source. Review framing before changing the crop.')
    fps = Fraction(info['fps'])
    total_frames = info['decoded_frames']
    try:
        cx_, cy_, cw_, ch_ = (int(v) for v in args.crop.split(','))
    except ValueError:
        raise SystemExit('--crop must be X,Y,W,H integers')
    if not (cw_ >= 540 and abs(cw_ * 8 - ch_ * 9) <= 9 and cx_ >= 0 and cy_ >= 0 and cx_ + cw_ <= 1080 and cy_ + ch_ <= 1920):
        raise SystemExit('--crop must be 9:8, at least 540 wide and inside the 1080x1920 source')
    if args.duration is not None:
        if not math.isfinite(args.duration) or args.duration <= 0 or args.duration > info['duration_s'] + 0.00001:
            raise SystemExit('--duration must be positive and within source duration; no implicit extension or retiming.')
        total_frames = min(total_frames, math.ceil(args.duration * float(fps) - 1e-8))
    if args.probe_only:
        print(json.dumps({**info, 'selected_frames': total_frames, 'selected_duration_s': total_frames / float(fps),
                          'requested_duration_s': args.duration, 'speed': 1.0}))
        return
    if output.exists() and not args.overwrite:
        raise SystemExit('Output already exists; inspect it or explicitly pass --overwrite.')
    if args.framing=='full_frame_fit':
        evidence=args.evidence or output.with_suffix('.matting.json')
        output.parent.mkdir(parents=True,exist_ok=True);evidence.parent.mkdir(parents=True,exist_ok=True)
        full_frame_fit(source,args.backdrop.resolve(strict=True),output,evidence,info,total_frames)
        return
    model = args.model.resolve(strict=True)
    model_sha = sha256(model)
    source_sha = sha256(source)
    layers = args.layers.resolve() if args.layers else None
    settings = {'downsample': args.downsample, 'edge': args.edge}
    cached = read_layers(layers, source_sha, total_frames, model_sha, settings) if layers else None
    evidence = args.evidence or output.with_suffix('.matting.json')
    review = args.review_dir or output.parent / 'matting-review'
    for folder in (output.parent, evidence.parent, review):
        folder.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.stem + f'.partial-{os.getpid()}.mp4')
    if temporary.exists():
        raise SystemExit('A partial output already exists; inspect it before another run.')

    offloaded = None
    if cached is None and layers is not None and not args.no_offload:
        offloaded = offload_layers(source, layers, f'{cx_},{cy_},{cw_},{ch_}', total_frames, fps, source_sha, model_sha,
                                   settings, review / 'compute.jsonl')
        if offloaded:
            cached = read_layers(layers, source_sha, total_frames, model_sha, settings)

    # Import heavy inference dependencies only after the Linux guard and source checks.
    import numpy as np
    from PIL import Image
    import cv2

    width, height = 1080, 960
    session = runtime = None
    if cached is None:
        import onnxruntime as ort
        runtime = ort.__version__
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(str(model), sess_options=options, providers=['CPUExecutionProvider'])
        y, x = np.mgrid[:height, :width].astype(np.float32)
        left, right, top, radius = 20, 1060, 220, 200
        cx = np.clip(x, left + radius, right - radius)
        cy = np.maximum(y, top + radius)
        distance = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) - radius
        panel = (np.clip(0.5 - distance, 0, 1) * ((x >= left) & (x < right)))[..., None]
    else:
        runtime = cached.get('runtime')
    backdrop_reader=cv2.VideoCapture(str(args.backdrop))
    backdrop_total=int(backdrop_reader.get(cv2.CAP_PROP_FRAME_COUNT))
    backdrop_index=-1
    backdrop=None
    states = [np.zeros([1, 1, 1, 1], np.float32) for _ in range(4)]
    samples = {round(i * (total_frames - 1) / 15) for i in range(16)}
    rows = [] if cached is None else cached['rows']
    reader = writer = creader = areader = cwriter = awriter = None
    partial = None
    started = time.monotonic()
    index = 0
    try:
        with (review / 'decode.log').open('wb') as decode_log, (review / 'encode.log').open('wb') as encode_log:
            if cached is None:
                reader = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', str(source),
                    '-vf', f'crop={cw_}:{ch_}:{cx_}:{cy_},scale=1080:960:flags=lanczos', '-frames:v', str(total_frames),
                    '-fps_mode', 'passthrough', '-an', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                    stdout=subprocess.PIPE, stderr=decode_log)
                if layers is not None:
                    partial = layers.with_name(layers.name + f'.partial-{os.getpid()}')
                    partial.mkdir(parents=True)
                    cwriter = layer_writer(partial / 'color.mkv', 'rgb24', ['-c:v', 'libx264rgb', '-preset', 'fast', '-crf', '6'],
                                           width, height, fps, encode_log)
                    awriter = layer_writer(partial / 'alpha.mkv', 'gray', ['-c:v', 'ffv1'], width, height, fps, encode_log)
            else:
                creader = layer_reader(layers / 'color.mkv', 'rgb24', decode_log)
                areader = layer_reader(layers / 'alpha.mkv', 'gray', decode_log)
            writer = subprocess.Popen(['ffmpeg', '-v', 'error', '-n', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                '-s', f'{width}x{height}', '-framerate', str(fps), '-i', '-', '-an',
                '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264',
                '-preset', 'fast', '-crf', '10', '-g', str(round(float(fps))),
                '-keyint_min', str(round(float(fps))), '-sc_threshold', '0',
                '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
                '-movflags', '+faststart', str(temporary)],
                stdin=subprocess.PIPE, stderr=encode_log)
            while True:
                if cached is None:
                    raw = reader.stdout.read(width * height * 3)
                    if not raw:
                        break
                    if len(raw) != width * height * 3 or index >= total_frames:
                        raise RuntimeError('Unexpected decoded frame length or count')
                    rgb = np.frombuffer(raw, np.uint8).reshape(height, width, 3).astype(np.float32) / 255
                    foreground, alpha, *states = session.run(None, {
                        'src': rgb.transpose(2, 0, 1)[None].copy(),
                        **{f'r{i+1}i': value for i, value in enumerate(states)},
                        'downsample_ratio': np.array([args.downsample], np.float32)})
                    alpha = np.clip(alpha[0].transpose(1, 2, 0), 0, 1)
                    if args.edge == 'clean':
                        alpha = clean_edge(alpha, panel, cv2, np)
                    combined_alpha = np.maximum(panel, alpha)
                    fg = np.clip(foreground[0].transpose(1, 2, 0), 0, 1)
                    isolated = rgb * alpha + fg * (1 - alpha)
                    color = np.where(panel > 0.999, rgb, isolated)
                    # 8-bit layers: the backdrop is composited from exactly what the cache stores.
                    c8 = np.rint(color * 255).clip(0, 255).astype(np.uint8)
                    a8 = np.rint(combined_alpha * 255).clip(0, 255).astype(np.uint8)
                    if cwriter is not None:
                        cwriter.stdin.write(c8.tobytes())
                        awriter.stdin.write(a8.tobytes())
                    ys, xs = np.where(alpha[:220, :, 0] > 0.5)
                    rows.append({'frame': index, 'source_time_s': index / float(fps),
                        'protruding_pixels': int(len(xs)), 'head_bbox_above_panel': None if len(xs) == 0 else
                        [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                        'top_band_max_alpha': float(alpha[:20].max()),
                        'face_core_min_alpha': float(alpha[240:420, 450:630].min())})
                    if index in samples:
                        picture = Image.fromarray(np.rint(alpha[:, :, 0] * 255).astype(np.uint8))
                        picture.save(review / f'alpha-{index:05}.png')
                        if partial is not None:
                            picture.save(partial / f'alpha-{index:05}.png')
                else:
                    raw = creader.stdout.read(width * height * 3)
                    if not raw:
                        break
                    raw_alpha = areader.stdout.read(width * height)
                    if len(raw) != width * height * 3 or len(raw_alpha) != width * height or index >= total_frames:
                        raise RuntimeError('Unexpected cached layer frame length or count')
                    c8 = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
                    a8 = np.frombuffer(raw_alpha, np.uint8).reshape(height, width, 1)
                    if index in samples and (layers / f'alpha-{index:05}.png').is_file():
                        Image.open(layers / f'alpha-{index:05}.png').save(review / f'alpha-{index:05}.png')
                target_frame=min(backdrop_total-1,int(index*30/fps))  # exact Fraction: the float form lagged one frame on 22 of 1508 frames
                while backdrop_index<target_frame:
                    ok,backdrop=backdrop_reader.read()
                    if not ok:raise RuntimeError('Missing donor scene background')
                    backdrop_index+=1
                background=cv2.cvtColor(backdrop[960:1920],cv2.COLOR_BGR2RGB).astype(np.float32)/255
                weight = a8.astype(np.float32) / 255
                result = np.rint((c8.astype(np.float32) / 255 * weight + background * (1 - weight)) * 255).clip(0, 255).astype(np.uint8)
                writer.stdin.write(result.tobytes())
                if index in samples:
                    Image.fromarray(result).save(review / f'lower-{index:05}.png')
                if index % max(1, round(float(fps))) == 0:
                    print(f'matte {index}/{total_frames}, {time.monotonic()-started:.1f}s'
                          + (' (cached layers)' if cached else ''), flush=True)
                index += 1
            if cached is not None and areader.stdout.read(1):
                raise RuntimeError('Cached alpha layer has more frames than the colour layer')
            for process in (reader, creader, areader):
                if process is not None:
                    process.stdout.close()
            for process in (writer, cwriter, awriter):
                if process is not None:
                    process.stdin.close()
            codes = [process.wait() for process in (reader, creader, areader, writer, cwriter, awriter) if process is not None]
            if any(codes) or index != total_frames:
                raise RuntimeError('FFmpeg or expected frame count failed; partial output retained for inspection')
        encoded = probe(temporary)
        if encoded['decoded_frames'] != total_frames or encoded['fps'] != str(fps) or (encoded['width'], encoded['height']) != (1080, 960):
            raise RuntimeError('Encoded output differs from frame/geometry contract')
        os.replace(temporary, output)
        Image.fromarray(result).save(output.with_name(output.stem + '-end.png'))
        if partial is not None:
            (partial / 'complete.json').write_text(json.dumps({
                'version': LAYERS_VERSION, 'source_sha256': source_sha, 'frames': total_frames, 'model_sha256': model_sha,
                'settings': settings,
                'runtime': runtime, 'made_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'rows': rows}),
                encoding='utf-8')
            if not layers.exists():
                os.rename(partial, layers)
        report = {'status': 'completed', 'model_url': MODEL_URL, 'model': 'Robust Video Matting ' + ('ResNet50' if 'resnet50' in model.name else 'MobileNetV3') + ' FP32',
            'model_sha256': model_sha, 'license': 'GPL-3.0', 'runtime': runtime,
            'source_sha256': source_sha, 'output_sha256': sha256(output), 'source_probe': info,
            'source_crop_xywh': [cx_, cy_, cw_, ch_], 'uniform_scale': round(1080 / cw_, 4),
            'panel_in_lower_xywh': [20, 220, 1040, 740], 'top_corner_radius': 200,
            'source_fps': float(fps), 'output_fps': float(fps), 'fps_rational': str(fps),
            'frames': index, 'requested_trim_duration_s': args.duration, 'output_duration_s': index / float(fps),
            'recurrent_states_reused': True, 'downsample_ratio': args.downsample, 'edge': args.edge, 'speed': 1.0,
            'audio_in_output': False, 'new_paid_generations': 0, 'elapsed_s': round(time.monotonic()-started, 2),
            'layers': None if layers is None else {'dir': str(layers), 'replayed': cached is not None,
                                                   'version': LAYERS_VERSION},
            'layers_computed_by': None if not offloaded else {k: offloaded.get(k) for k in (
                'compute_worker', 'compute_job', 'gpu', 'runtime', 'model', 'model_sha256', 'seconds',
                'transfer_and_compute_seconds')},
            'frames_review': rows, 'visual_acceptance': 'pending_review_of_new_source'}
        evidence.write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps({k: v for k, v in report.items() if k != 'frames_review'}), flush=True)
    finally:
        for process in (reader, creader, areader, writer, cwriter, awriter):
            stop(process)

if __name__ == '__main__':
    main()
