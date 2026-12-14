"""Timed, source-coordinate speech-caption masks. No whole-frame treatment."""
import math
import subprocess
from pathlib import Path


def validate_masks(masks, shot, width, height):
    if len(masks) > 80:
        raise ValueError('Too many caption masks in one shot')
    for m in masks:
        values = [m[k] for k in ('start', 'end', 'sigma', 'feather')] + m['rect']
        if not all(math.isfinite(v) for v in values):
            raise ValueError('Caption mask values must be finite')
        x, y, w, h = m['rect']
        if (min(x,y)<0 or min(w,h)<8 or x+w>width or y+h>height or
            w*h>width*height*.15 or h>height*.2):
            raise ValueError('Caption mask must be a bounded local source region')
        if not shot['source_start'] <= m['start'] < m['end'] <= shot['source_end']:
            raise ValueError('Caption mask time outside source shot')
        if not 12 <= m['sigma'] <= 40 or not 4 <= m['feather'] <= min(32, w/3, h/3):
            raise ValueError('Invalid caption mask blur/feather')
        if m['purpose'] != 'speech_subtitle' or not m['reason'].strip():
            raise ValueError('Caption masks require identified speech, not product text')
    return masks


def mask_review_times(masks, shot):
    times = set()
    for m in masks:
        # Before, first active, midpoint, last active, after. Clipped to source shot.
        for t in (m['start']-1/30, m['start']+1/30, (m['start']+m['end'])/2,
                  m['end']-1/30, m['end']+1/30):
            if shot['source_start'] <= t < shot['source_end']:
                times.add(t)
    return sorted(times)


def apply_masks(frame, masks, source_time, crop=None):
    """Pixels outside the feathered rectangles are bit-identical before encoding."""
    import cv2
    import numpy as np
    fh, fw = frame.shape[:2]
    crop = crop or dict(x=0,y=0,width=fw,height=fh)
    sx, sy = fw/crop['width'], fh/crop['height']
    result = frame.copy()
    for m in masks:
        # ffprobe PTS are serialized to microseconds; masks may use exact n/fps.
        if not m['start']-1e-6 <= source_time < m['end']-1e-6:
            continue
        x,y,w,h = m['rect']
        left,top = (x-crop['x'])*sx, (y-crop['y'])*sy
        right,bottom = left+w*sx, top+h*sy
        x0,y0,x1,y1 = max(0,math.floor(left)),max(0,math.floor(top)),min(fw,math.ceil(right)),min(fh,math.ceil(bottom))
        if x0>=x1 or y0>=y1: continue
        # Include surrounding pixels in the filter, but never alter them.
        pad = math.ceil(3*m['sigma']*max(sx,sy))
        a,b,c,d = max(0,x0-pad),max(0,y0-pad),min(fw,x1+pad),min(fh,y1+pad)
        blurred=cv2.GaussianBlur(frame[b:d,a:c],(0,0),m['sigma']*sx,sigmaY=m['sigma']*sy)
        xx=np.arange(x0,x1,dtype=np.float32)+.5; yy=np.arange(y0,y1,dtype=np.float32)+.5
        # A mask ending at a crop boundary has no visible exterior there.
        # Fading back to the original at that edge resurrects the very letters
        # being removed. Keep soft joins only on edges inside the visible crop.
        dx0=(xx-left)/sx if left>0 else np.full_like(xx,np.inf)
        dx1=(right-xx)/sx if right<fw else np.full_like(xx,np.inf)
        dy0=(yy-top)/sy if top>0 else np.full_like(yy,np.inf)
        dy1=(bottom-yy)/sy if bottom<fh else np.full_like(yy,np.inf)
        edge=np.minimum(np.minimum(dx0,dx1)[None,:],np.minimum(dy0,dy1)[:,None])
        alpha=np.clip(edge/m['feather'],0,1);alpha=(alpha*alpha*(3-2*alpha))[...,None]
        original=result[y0:y1,x0:x1]
        result[y0:y1,x0:x1]=np.rint(original*(1-alpha)+blurred[y0-b:y1-b,x0-a:x1-a]*alpha).astype(np.uint8)
    return result


def blur_file(source, target, masks, source_start, crop=None, freeze_time=None, source_times=None):
    """Treat an already decoded source derivative, retaining its frame count/rate."""
    import cv2
    cap=cv2.VideoCapture(str(source));fps=cap.get(cv2.CAP_PROP_FPS)
    width,height=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    expected=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if not cap.isOpened() or not fps>0 or expected<1:
        cap.release();raise ValueError('Caption cleanup source cannot be decoded')
    if source_times is not None and len(source_times)!=expected:
        cap.release();raise ValueError('Caption cleanup source frame mapping mismatch')
    writer=subprocess.Popen(['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24',
        '-s',f'{width}x{height}','-r',str(fps),'-i','-','-an','-c:v','libx264','-preset','fast',
        '-crf','12','-pix_fmt','yuv420p',str(target)],stdin=subprocess.PIPE)
    n=0
    try:
        while True:
            ok,frame=cap.read()
            if not ok:break
            t=freeze_time if freeze_time is not None else source_times[n] if source_times is not None else source_start+n/fps
            writer.stdin.write(apply_masks(frame,masks,t,crop).tobytes());n+=1
        writer.stdin.close()
        if writer.wait()!=0 or n!=expected:raise ValueError('Caption cleanup changed/truncated frame clock')
    finally:
        cap.release()
        if writer.poll() is None:writer.kill();writer.wait()
    return dict(frames=n,fps=fps,masks=masks)
