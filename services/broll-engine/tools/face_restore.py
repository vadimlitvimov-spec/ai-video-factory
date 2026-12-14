"""face_restore: GFPGAN v1.4 face restoration of the presenter's full-screen (A) frames, own B-roll mode.

Owner 2026-10-14 (heroine «как в 144p», chose «100 %» from the side-by-side trial): HeyGen Avatar III on a photo
avatar smooths the face to about a third of the photo's detail (1080p is its ceiling, no quality option). GFPGAN v1.4
(TencentARC, Apache-2.0) redraws eyes, lashes, lips and teeth. CodeFormer is not used: its licence is non-commercial.

Runs in its own venv (torch CPU): /var/lib/video-factory/face-restore/venv/bin/python face_restore.py …
Input: the normalized avatar (30 fps, 1080x1920). Only frames inside --frames windows are restored, inside the face
--window (the presenter sits still; detecting on the full frame cost most of the time); every other frame passes
through. 25→30 fps duplicates (≤DUPLICATE_MEAN apart) are restored once. The parsing mask (which pixels are face) is redone every
MASK_EVERY frames of a chunk — it barely moves in the aligned 512 face — the rest of the time costs: detect ≈0.15 s,
GFPGAN ≈1.4 s at 8 threads. Output: the same frame count and rate, libx264 crf 10 like media_normalize; a JSON
record beside it.
"""
import argparse, json, os, subprocess, sys, time
from multiprocessing import get_context

import numpy as np

W, H = 1080, 1920
MASK_EVERY = 5
DETECT_SHORT_SIDE = 400
DUPLICATE_MEAN = 0.15
MASK_COLORMAP = [0, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 0, 255, 0, 0, 0]

_net = _helper = None
_mask = None


def _init(weights, threads):
    global _net, _helper
    import torch
    torch.set_num_threads(threads)
    from facexlib.utils.face_restoration_helper import FaceRestoreHelper
    from gfpgan.archs.gfpganv1_clean_arch import GFPGANv1Clean
    _net = GFPGANv1Clean(out_size=512, num_style_feat=512, channel_multiplier=2, decoder_load_path=None, fix_decoder=False,
                         num_mlp=8, input_is_latent=True, different_w=True, narrow=1, sft_half=True)
    ckpt = torch.load(os.path.join(weights, 'GFPGANv1.4.pth'), map_location='cpu', weights_only=True)
    _net.load_state_dict(ckpt['params_ema'] if 'params_ema' in ckpt else ckpt['params'], strict=True)
    _net.eval()
    _helper = FaceRestoreHelper(1, face_size=512, crop_ratio=(1, 1), det_model='retinaface_resnet50', save_ext='png',
                                use_parse=True, device=torch.device('cpu'), model_rootpath=weights)


def _parse_mask(face):
    """Soft face mask in the aligned 512 face, as facexlib paste_faces_to_input_image computes it."""
    import cv2, torch
    from basicsr.utils import img2tensor
    from torchvision.transforms.functional import normalize
    t = img2tensor(cv2.resize(face, (512, 512)).astype('float32') / 255., bgr2rgb=True, float32=True)
    normalize(t, (0.5, 0.5, 0.5), (0.5, 0.5, 0.5), inplace=True)
    with torch.no_grad():
        out = _helper.face_parse(t.unsqueeze(0))[0].argmax(dim=1).squeeze().numpy()
    mask = np.zeros(out.shape, np.float32)
    for idx, color in enumerate(MASK_COLORMAP):
        mask[out == idx] = color
    mask = cv2.GaussianBlur(cv2.GaussianBlur(mask, (101, 101), 11), (101, 101), 11)
    mask[:10, :], mask[-10:, :], mask[:, :10], mask[:, -10:] = 0, 0, 0, 0
    return mask / 255.


def _restore(job):
    """(position in chunk, crop bytes, crop h, crop w) → restored crop bytes or None (no face found)."""
    global _mask
    import cv2, torch
    from basicsr.utils import img2tensor, tensor2img
    from torchvision.transforms.functional import normalize
    pos, raw, h, w = job
    crop = np.frombuffer(raw, np.uint8).reshape(h, w, 3).copy()
    _helper.clean_all()
    _helper.read_image(crop)
    _helper.get_face_landmarks_5(only_center_face=True, resize=DETECT_SHORT_SIDE, eye_dist_threshold=5)
    if not _helper.all_landmarks_5:
        return None
    _helper.align_warp_face()
    face = _helper.cropped_faces[0]
    t = img2tensor(face / 255., bgr2rgb=True, float32=True)
    normalize(t, (0.5, 0.5, 0.5), (0.5, 0.5, 0.5), inplace=True)
    with torch.no_grad():
        out = _net(t.unsqueeze(0), return_rgb=False)[0]
    restored = tensor2img(out.squeeze(0), rgb2bgr=True, min_max=(-1, 1)).astype(np.uint8)
    if _mask is None or pos % MASK_EVERY == 0:
        _mask = _parse_mask(restored)
    _helper.add_restored_face(restored)
    _helper.get_inverse_affine(None)
    inverse = _helper.inverse_affine_matrices[0]
    pasted = cv2.warpAffine(restored, inverse, (w, h)).astype(np.float32)
    soft = cv2.warpAffine(_mask, inverse, (w, h), flags=3)[:, :, None]
    result = soft * pasted + (1 - soft) * crop.astype(np.float32)
    return np.clip(result + .5, 0, 255).astype(np.uint8).tobytes()


def _chunked(jobs, size):
    for k in range(0, len(jobs), size):
        yield [(i, raw, h, w) for i, (raw, h, w) in enumerate(jobs[k:k + size])]


def _run_chunk(chunk):
    return [_restore(j) for j in chunk]


def decode(path):
    p = subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-i', path, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'],
                         stdout=subprocess.PIPE)
    while True:
        raw = p.stdout.read(W * H * 3)
        if len(raw) < W * H * 3:
            break
        yield raw
    p.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', required=True)
    ap.add_argument('--output', required=True)
    ap.add_argument('--frames', required=True, help='JSON [[first, last], …] frame windows to restore (inclusive)')
    ap.add_argument('--window', required=True, help='x0,y0,x1,y1 face window in the 1080x1920 frame')
    ap.add_argument('--weights', required=True)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--threads', type=int, default=2)
    ap.add_argument('--record', help='write the JSON record here too')
    a = ap.parse_args()
    started = time.monotonic()
    windows = [(int(x), int(y)) for x, y in json.loads(a.frames)]
    x0, y0, x1, y1 = (int(v) for v in a.window.split(','))
    if not (0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H):
        sys.exit('--window must be inside 1080x1920')
    inside = lambda n: any(f <= n <= l for f, l in windows)
    # pass 1: face crops of the window frames, each distinct picture once
    # (the 25→30 fps duplicates differ from their twin only by encoder noise, ≤0.04 mean; real motion ≥0.4)
    order, jobs, previous = [], [], None
    for n, raw in enumerate(decode(a.input)):
        if not inside(n):
            previous = None
            continue
        crop = np.frombuffer(raw, np.uint8).reshape(H, W, 3)[y0:y1, x0:x1]
        if previous is None or np.abs(crop.astype(np.int16) - previous).mean() >= DUPLICATE_MEAN:
            jobs.append((crop.tobytes(), y1 - y0, x1 - x0))
            previous = crop.astype(np.int16)
        order.append((n, len(jobs) - 1))
    results = []
    with get_context('fork').Pool(a.workers, initializer=_init, initargs=(a.weights, a.threads)) as pool:
        for part in pool.imap(_run_chunk, list(_chunked(jobs, MASK_EVERY))):
            results.extend(part)
    restored_at = dict(order)
    # pass 2: the whole video, window frames patched
    enc = subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}',
                            '-framerate', '30', '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '10',
                            '-pix_fmt', 'yuv420p', '-g', '30', '-keyint_min', '30', '-sc_threshold', '0', a.output],
                           stdin=subprocess.PIPE)
    total = missed = 0
    for n, raw in enumerate(decode(a.input)):
        k = restored_at.get(n)
        if k is not None and results[k] is not None:
            frame = np.frombuffer(raw, np.uint8).reshape(H, W, 3).copy()
            frame[y0:y1, x0:x1] = np.frombuffer(results[k], np.uint8).reshape(y1 - y0, x1 - x0, 3)
            raw = frame.tobytes()
        elif k is not None:
            missed += 1
        enc.stdin.write(raw)
        total += 1
    enc.stdin.close()
    if enc.wait():
        sys.exit('encode failed')
    record = {'tool': 'GFPGAN v1.4 (TencentARC, Apache-2.0) + facexlib RetinaFace/ParseNet', 'frames': total,
              'window_frames': len(order), 'restored_distinct': sum(r is not None for r in results),
              'no_face': missed, 'frames_windows': windows, 'face_window': [x0, y0, x1, y1],
              'workers': a.workers, 'threads': a.threads, 'mask_every': MASK_EVERY,
              'seconds': round(time.monotonic() - started, 1)}
    print(json.dumps(record))
    if a.record:
        with open(a.record, 'w') as f:
            json.dump(record, f, indent=1)


if __name__ == '__main__':
    main()
