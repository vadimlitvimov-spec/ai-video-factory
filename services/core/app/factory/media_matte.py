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

DEFAULT_MODEL = '/srv/video-factory/projects/stage5/split-rounded/rvm_mobilenetv3_fp32.onnx'
MODEL_URL = 'https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx'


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
    evidence = args.evidence or output.with_suffix('.matting.json')
    review = args.review_dir or output.parent / 'matting-review'
    for folder in (output.parent, evidence.parent, review):
        folder.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.stem + f'.partial-{os.getpid()}.mp4')
    if temporary.exists():
        raise SystemExit('A partial output already exists; inspect it before another run.')

    # Import heavy inference dependencies only after the Linux guard and source checks.
    import numpy as np
    import onnxruntime as ort
    from PIL import Image

    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), sess_options=options, providers=['CPUExecutionProvider'])
    width, height = 1080, 960
    y, x = np.mgrid[:height, :width].astype(np.float32)
    left, right, top, radius = 20, 1060, 220, 200
    cx = np.clip(x, left + radius, right - radius)
    cy = np.maximum(y, top + radius)
    distance = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) - radius
    panel = (np.clip(0.5 - distance, 0, 1) * ((x >= left) & (x < right)))[..., None]
    import cv2
    backdrop_reader=cv2.VideoCapture(str(args.backdrop))
    backdrop_total=int(backdrop_reader.get(cv2.CAP_PROP_FRAME_COUNT))
    backdrop_index=-1
    backdrop=None
    states = [np.zeros([1, 1, 1, 1], np.float32) for _ in range(4)]
    samples = {round(i * (total_frames - 1) / 15) for i in range(16)}
    rows = []
    reader = writer = None
    started = time.monotonic()
    index = 0
    try:
        with (review / 'decode.log').open('wb') as decode_log, (review / 'encode.log').open('wb') as encode_log:
            reader = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', str(source),
                '-vf', 'crop=864:768:108:390,scale=1080:960:flags=lanczos', '-frames:v', str(total_frames),
                '-fps_mode', 'passthrough', '-an', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                stdout=subprocess.PIPE, stderr=decode_log)
            writer = subprocess.Popen(['ffmpeg', '-v', 'error', '-n', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                '-s', f'{width}x{height}', '-framerate', str(fps), '-i', '-', '-an',
                '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264',
                '-preset', 'fast', '-crf', '10', '-g', str(round(float(fps))),
                '-keyint_min', str(round(float(fps))), '-sc_threshold', '0',
                '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
                '-movflags', '+faststart', str(temporary)],
                stdin=subprocess.PIPE, stderr=encode_log)
            while True:
                raw = reader.stdout.read(width * height * 3)
                if not raw:
                    break
                if len(raw) != width * height * 3 or index >= total_frames:
                    raise RuntimeError('Unexpected decoded frame length or count')
                rgb = np.frombuffer(raw, np.uint8).reshape(height, width, 3).astype(np.float32) / 255
                foreground, alpha, *states = session.run(None, {
                    'src': rgb.transpose(2, 0, 1)[None].copy(),
                    **{f'r{i+1}i': value for i, value in enumerate(states)},
                    'downsample_ratio': np.array([0.375], np.float32)})
                alpha = np.clip(alpha[0].transpose(1, 2, 0), 0, 1)
                combined_alpha = np.maximum(panel, alpha)
                fg = np.clip(foreground[0].transpose(1, 2, 0), 0, 1)
                isolated = rgb * alpha + fg * (1 - alpha)
                color = np.where(panel > 0.999, rgb, isolated)
                target_frame=min(backdrop_total-1,int(index*30/fps))  # 8.5.5: exact Fraction; the float form lagged one backdrop frame on ~1.5 % of frames
                while backdrop_index<target_frame:
                    ok,backdrop=backdrop_reader.read()
                    if not ok:raise RuntimeError('Missing donor scene background')
                    backdrop_index+=1
                background=cv2.cvtColor(backdrop[960:1920],cv2.COLOR_BGR2RGB).astype(np.float32)/255
                result = np.rint((color * combined_alpha + background * (1 - combined_alpha)) * 255).clip(0, 255).astype(np.uint8)
                writer.stdin.write(result.tobytes())
                ys, xs = np.where(alpha[:220, :, 0] > 0.5)
                rows.append({'frame': index, 'source_time_s': index / float(fps),
                    'protruding_pixels': int(len(xs)), 'head_bbox_above_panel': None if len(xs) == 0 else
                    [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())],
                    'top_band_max_alpha': float(alpha[:20].max()),
                    'face_core_min_alpha': float(alpha[240:420, 450:630].min())})
                if index in samples:
                    Image.fromarray(result).save(review / f'lower-{index:05}.png')
                    Image.fromarray(np.rint(alpha[:, :, 0] * 255).astype(np.uint8)).save(review / f'alpha-{index:05}.png')
                if index % max(1, round(float(fps))) == 0:
                    print(f'matte {index}/{total_frames}, {time.monotonic()-started:.1f}s', flush=True)
                index += 1
            reader.stdout.close()
            writer.stdin.close()
            if reader.wait() != 0 or writer.wait() != 0 or index != total_frames:
                raise RuntimeError('FFmpeg or expected frame count failed; partial output retained for inspection')
        encoded = probe(temporary)
        if encoded['decoded_frames'] != total_frames or encoded['fps'] != str(fps) or (encoded['width'], encoded['height']) != (1080, 960):
            raise RuntimeError('Encoded output differs from frame/geometry contract')
        os.replace(temporary, output)
        Image.fromarray(result).save(output.with_name(output.stem + '-end.png'))
        report = {'status': 'completed', 'model_url': MODEL_URL, 'model': 'Robust Video Matting MobileNetV3 FP32',
            'model_sha256': sha256(model), 'license': 'GPL-3.0', 'runtime': ort.__version__,
            'source_sha256': sha256(source), 'output_sha256': sha256(output), 'source_probe': info,
            'source_crop_xywh': [108, 390, 864, 768], 'uniform_scale': 1.25,
            'panel_in_lower_xywh': [20, 220, 1040, 740], 'top_corner_radius': 200,
            'source_fps': float(fps), 'output_fps': float(fps), 'fps_rational': str(fps),
            'frames': index, 'requested_trim_duration_s': args.duration, 'output_duration_s': index / float(fps),
            'recurrent_states_reused': True, 'downsample_ratio': 0.375, 'speed': 1.0,
            'audio_in_output': False, 'new_paid_generations': 0, 'elapsed_s': round(time.monotonic()-started, 2),
            'frames_review': rows, 'visual_acceptance': 'pending_review_of_new_source'}
        evidence.write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps({k: v for k, v in report.items() if k != 'frames_review'}), flush=True)
    finally:
        stop(reader)
        stop(writer)


if __name__ == '__main__':
    main()
