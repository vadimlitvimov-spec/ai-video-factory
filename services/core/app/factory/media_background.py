"""A still, scene-matched backdrop; donor motion stays inside its picture."""

from functools import lru_cache

FRAME_POLICY = 'double-contour-sunlit-v1'
BACKGROUND_SHA256 = '35fe3bce97fb8f8cae4187913f58909d8208380046d56e4a250f84748d96c670'


@lru_cache(maxsize=1)
def sunlit_background():
    """Frozen owner-approved background; no per-order generation or network."""
    import cv2
    import hashlib
    from pathlib import Path
    path = Path(__file__).with_name('assets') / 'sunlit-blinds-v1.png'
    if hashlib.sha256(path.read_bytes()).hexdigest() != BACKGROUND_SHA256:
        raise ValueError('Approved sunlight background hash differs')
    image = cv2.imread(str(path))
    if image is None: raise ValueError('Approved sunlight background cannot be decoded')
    image = cv2.resize(image, (1080, 1920), interpolation=cv2.INTER_LANCZOS4)
    image.setflags(write=False)
    return image


def _rounded_fill(canvas, box, radius, color):
    import cv2
    a,b,c,d = box
    cv2.rectangle(canvas, (a+radius,b), (c-radius,d), color, -1)
    cv2.rectangle(canvas, (a,b+radius), (c,d-radius), color, -1)
    for cx,cy in ((a+radius,b+radius),(c-radius,b+radius),
                  (a+radius,d-radius),(c-radius,d-radius)):
        cv2.circle(canvas, (cx,cy), radius, color, -1, lineType=cv2.LINE_AA)


@lru_cache(maxsize=12)
def _framed_backdrop(rect, mode):
    import cv2
    import numpy as np
    x,y,w,h = rect
    if min(x,y)<16 or x+w+16>1080 or y+h+16>(870 if mode=='S' else 1380):
        raise ValueError('Rounded frame overlaps canvas, captions or avatar')
    canvas = sunlit_background().copy()
    left,top,right,bottom = x-16,y-16,x+w+15,y+h+15
    shadow = np.zeros((1920,1080),np.uint8)
    _rounded_fill(shadow,(left+4,top+7,right+4,bottom+7),16,255)
    alpha = cv2.GaussianBlur(shadow,(0,0),8).astype(np.float32)[:,:,None]/255*.22
    canvas = np.rint(canvas*(1-alpha)+np.array([37,30,25])*alpha).astype(np.uint8)
    # Both outlines and the white spacer are OUTSIDE the complete source.
    for inset,radius,color in ((0,16,(26,21,20)),(3,13,(255,255,255)),
                               (11,5,(166,162,160)),(13,3,(255,255,255))):
        _rounded_fill(canvas,(left+inset,top+inset,right-inset,bottom-inset),radius,color)
    canvas.setflags(write=False)
    return canvas


def framed_backdrop(rect, mode):
    """Exact decorated QA reference, including its intentionally soft shadow."""
    return _framed_backdrop(tuple(rect), mode).copy()


def framed_picture(width, height, mode):
    """Whole source picture inside a rounded outer frame; never trim its corners."""
    limit = 870 if mode == 'S' else 1380
    scale = min(1., 1040 / width, (limit - 32) / height)
    w, h = round(width * scale), round(height * scale)
    # Compare split readability with this same complete picture in its V fit.
    # Raw source pixels otherwise reject an ordinary 1080x960 UI in S, even
    # though its displayed size remains over 90% of the existing V picture.
    reference = min(1., 1040 / width, (1380 - 32) / height) if mode == 'S' else 1.
    if scale < .90 * reference:
        raise ValueError('Whole picture needs a brief V accent to preserve its readable size')
    y = (limit-h)//2 if mode == 'S' else min((1920-h)//2, limit-16-h)
    return [(1080-w)//2, y, w, h]


def framed_variant(crop, shot):
    import copy
    crop=copy.deepcopy(crop);shot=copy.deepcopy(shot)
    rect=framed_picture(crop['width'],crop['height'],shot['mode'])
    crop['scene'].update(background_mode='framed_white',picture_xywh=rect,feather_y=[0,0],caption_band=None,
        background_rect=[0,0,64,64],rationale='Whole source picture in the owner-approved double contour on the sunlight-blinds background; no corner clipping.')
    shot['picture_xywh']=rect
    return crop,shot


def panel_geometry(width, height, mode):
    limit = 860 if mode == 'S' else 1040
    scale = min(1080 / width, limit / height)
    w, h = round(width * scale), round(height * scale)
    return [(1080 - w) // 2, (860 - h) // 2 if mode == 'S' else 310, w, h]


def backdrop_color(pictures):
    """Robust perimeter palette, fixed once per shot (BGR, not per frame)."""
    import cv2
    import numpy as np
    samples = []
    for picture in pictures:
        small = cv2.resize(picture, (160, 120), interpolation=cv2.INTER_AREA)
        samples.extend([small[:4].reshape(-1, 3), small[-4:].reshape(-1, 3),
                        small[4:-4, :4].reshape(-1, 3), small[4:-4, -4:].reshape(-1, 3)])
    if not samples: raise ValueError('A backdrop requires source samples')
    pixels = np.concatenate(samples)
    bins = pixels.astype(np.int32) // 16
    keys = bins[:, 0]*256 + bins[:, 1]*16 + bins[:, 2]
    winner = np.bincount(keys, minlength=4096).argmax()
    return np.rint(np.median(pixels[keys == winner], axis=0)).astype('uint8').tolist()


def clip_backdrop(path):
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(str(path)); frames = []
    try:
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if count < 1: raise ValueError('Empty source crop')
        for n in sorted(set(np.linspace(0, count-1, min(9, count), dtype=int))):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(n)); ok, frame = cap.read()
            if not ok: raise ValueError('Source palette sample cannot be decoded')
            frames.append(frame)
    finally: cap.release()
    return backdrop_color(frames)


def texture_plate(sample, origin=(0, 0)):
    """Reflect a reviewed clean donor texture at native scale, fixed in time.

    This never samples graphic/host edges or stretches a one-pixel video row.
    The extraction rectangle and source frame are retained as provenance.
    """
    import numpy as np
    h,w=sample.shape[:2]
    if min(h,w)<24 or max(h,w)<64: raise ValueError('Background sample is too small')
    def reflect(values, size):
        phase=np.mod(values,2*size)
        return np.where(phase<size,phase,2*size-1-phase)
    xx=reflect(np.arange(1080)-origin[0],w)
    yy=reflect(np.arange(1920)-origin[1],h)
    return sample[yy[:,None],xx[None,:]].copy()


def stationary_plate(sample, origin=(0,0)):
    """Match empty donor grain statistics without extruding columns or objects."""
    import cv2
    import numpy as np
    h,w=sample.shape[:2]
    if min(h,w)<24 or max(h,w)<64: raise ValueError('Background sample is too small')
    data=sample.astype(np.float32)
    residual=data-cv2.GaussianBlur(data,(0,0),12)
    # A broad left/right palette is legitimate; per-column means would extrude
    # even tiny sample differences into full-height streaks.
    edge=max(1,w//4);left=data[:,:edge].mean(axis=(0,1));right=data[:,-edge:].mean(axis=(0,1))
    blend=np.clip((np.arange(1080)-origin[0])/max(w-1,1),0,1)[:,None]
    palette=left*(1-blend)+right*blend
    noise=np.random.default_rng(0).normal(size=(1920,1080)).astype(np.float32)
    noise=cv2.GaussianBlur(noise,(0,0),2);noise/=noise.std()
    amplitude=residual.std(axis=(0,1))
    return np.clip(np.rint(palette[None,:,:]+noise[:,:,None]*amplitude),0,255).astype(np.uint8)


def clear_background_band(frame, band):
    """Bridge only a reviewed empty background band; retain every other pixel.

    Both anchors come from this same source frame, so existing donor background
    motion is retained. This must never cover a host, product, action or result.
    """
    import numpy as np
    top,bottom=band
    if frame.shape!=(1920,1080,3) or not (1<=top<bottom<1920) or bottom-top>400:
        raise ValueError('Invalid native background caption band')
    result=frame.copy()
    weights=np.linspace(0,1,bottom-top+2,dtype=np.float32)[1:-1,None,None]
    result[top:bottom]=np.rint(frame[top-1].astype(np.float32)[None]*(1-weights)+frame[bottom].astype(np.float32)[None]*weights).astype(np.uint8)
    return result


def scene_canvas(picture, mode, color=None, background=None, rect=None, feather_y=(0,0), framed=False):
    import cv2
    import numpy as np
    h, w = picture.shape[:2]
    x, y, pw, ph = rect or panel_geometry(w, h, mode)
    panel = cv2.resize(picture, (pw, ph), interpolation=cv2.INTER_LANCZOS4)
    # Never replicate/blur moving picture pixels into the caption/avatar gap.
    if background is not None:
        if background.shape != (1920,1080,3): raise ValueError('Invalid scene background geometry')
        canvas=background.copy()
    else:
        canvas = np.empty((1920, 1080, 3), dtype='uint8')
        canvas[:] = backdrop_color([picture]) if color is None else color
    if framed:
        if min(x,y)<16 or x+pw+16>1080 or y+ph+16>(870 if mode=='S' else 1380) or any(feather_y):
            raise ValueError('Rounded frame overlaps canvas, captions or avatar')
        canvas=framed_backdrop((x,y,pw,ph),mode)
    canvas[y:y+ph, x:x+pw] = panel
    # Only reviewed EMPTY source margins may be blended into a static backplate.
    for edge,length in enumerate(feather_y):
        if not length:continue
        if background is None or length<0 or length>ph//3:raise ValueError('Invalid background feather')
        weights=np.linspace(0,1,length) if edge==0 else np.linspace(1,0,length)
        weights=weights*weights*(3-2*weights)
        start=y if edge==0 else y+ph-length
        area=canvas[start:start+length,x:x+pw].astype(float)
        canvas[start:start+length,x:x+pw]=np.rint(area*weights[:,None,None]+background[start:start+length,x:x+pw]*(1-weights[:,None,None])).astype('uint8')
    return canvas, [x, y, pw, ph]


def background_metrics(frame, rect, mode, captions, time, expected_color=None, previous=None, expected_image=None, framed=False):
    """Inspect the entire visible empty field, excluding real content and text.

    Spatial spread catches edge extrusions even when the adjacent join is perfect.
    A fixed expected palette and temporal delta also catch a uniformly pumping field.
    Returned pixels are kept only for the next frame, never serialized.
    """
    import numpy as np
    x, y, w, h = rect
    mask = np.ones(frame.shape[:2], dtype=bool)
    margin=22 if framed else 8
    mask[max(0,y-margin):y+h+margin, max(0,x-margin):x+w+margin] = False
    if mode == 'S':
        mask[960:] = False  # moving avatar/matte; retain safe outer shoulder gaps
        mask[960:1160,:80] = True
        mask[960:1160,1000:] = True
    for c in captions:
        if c['start']-.04 <= time < c['end']+.04:
            mask[max(0,c['y']-12):c['y']+c['h']+12, 20:1060] = False
    # Sample a regular grid over the whole field; discard codec ringing near panels.
    pixels = frame[::4, ::4][mask[::4, ::4]].astype(float)
    if len(pixels) < 100: return {'pixels': len(pixels), 'failed': False}, None
    reference = (expected_image[::4,::4][mask[::4,::4]].astype(float) if expected_image is not None
                 else np.median(pixels, axis=0) if expected_color is None else np.array(expected_color))
    delta = np.max(np.abs(pixels-reference), axis=1)
    spatial = float(np.percentile(delta, 95))
    median = np.median(pixels-reference, axis=0) if expected_image is not None else np.median(pixels, axis=0)
    temporal = float(np.max(np.abs(median-previous))) if previous is not None else 0.0
    return {'pixels':len(pixels), 'deviation_p95':round(spatial,3),
            'temporal_delta':round(temporal,3), 'failed':spatial>12 or temporal>8}, median


def join_metrics(frame, rect):
    """Measure actual adjacent pixels across only the inserted picture boundary.

    Internal graphic/card edges are intentional donor content, not joins. A
    broad color jump at an artificial boundary is a defect regardless of PSNR
    against a composition that may itself contain the same defect.
    """
    import numpy as np
    x, y, w, h = rect
    pairs = []
    if y > 0: pairs.append(('top', frame[y-1, x:x+w], frame[y, x:x+w]))
    if y+h < frame.shape[0]: pairs.append(('bottom', frame[y+h-1, x:x+w], frame[y+h, x:x+w]))
    if x > 0: pairs.append(('left', frame[y:y+h, x-1], frame[y:y+h, x]))
    if x+w < frame.shape[1]: pairs.append(('right', frame[y:y+h, x+w-1], frame[y:y+h, x+w]))
    result = []
    for name, a, b in pairs:
        delta = np.max(np.abs(a.astype(float)-b.astype(float)), axis=1)
        fraction = float(np.mean(delta > 16))
        result.append({'edge': name, 'mean_delta': float(delta.mean()),
                       'fraction_over_16': fraction, 'failed': fraction > .6})
    return result


def frame_border_metrics(frame, rect, policy=FRAME_POLICY):
    """The approved designed edge must exist in the encoded frame, not be seamless."""
    import numpy as np
    x,y,w,h=rect
    def pixels_at(offset,thickness):
        edges=[frame[y-offset:y-offset+thickness,x:x+w],
               frame[y+h+offset-thickness:y+h+offset,x:x+w],
               frame[y:y+h,x-offset:x-offset+thickness],
               frame[y:y+h,x+w+offset-thickness:x+w+offset]]
        return np.concatenate([edge.reshape(-1,3) for edge in edges]).astype(float)
    if policy=='rounded-white-frame-v1':
        pixels=pixels_at(16,2)
        error=float(np.percentile(np.abs(pixels-202),95))
        return {'pixels':len(pixels),'border_error_p95':error,'failed':error>24}
    if policy!=FRAME_POLICY:raise ValueError('Unknown designed frame policy')
    # Check BOTH lines and the white separating band. Retain the encoded error gate.
    errors={}
    count=0
    for name,offset,thickness,color in (('outer',15,2,(26,21,20)),
            ('spacer',10,3,(255,255,255)),('inner',5,2,(166,162,160))):
        pixels=pixels_at(offset,thickness);count+=len(pixels)
        errors[name]=round(float(np.percentile(np.abs(pixels-np.array(color)),95)),3)
    return {'pixels':count,'border_error_p95':max(errors.values()),
            'contours':errors,'failed':max(errors.values())>24}


def ink_scores(region):
    import numpy as np
    rgb=region[:,:,::-1].astype(float)/255
    linear=np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
    lightness=linear@np.array([.2126,.7152,.0722])
    dark=np.array([20,21,26])/255
    dark=np.where(dark<=.04045,dark/12.92,((dark+.055)/1.055)**2.4)@np.array([.2126,.7152,.0722])
    dark_ratio=(np.maximum(lightness,dark)+.05)/(np.minimum(lightness,dark)+.05)
    return float(np.percentile(dark_ratio,10)),float(np.percentile(1.05/(lightness+.05),10))


def caption_ink(scores):
    # One stable color for the whole caption, measured over its complete duration.
    # A narrow opposite stroke supports text when the scene itself has mixed tones.
    dark=min(s[0] for s in scores);light=min(s[1] for s in scores)
    return {'ink':'light' if light>dark else 'dark','outlined':max(dark,light)<4.5,
            'background_contrast_p10':round(max(dark,light),3)}


def style_captions(video,captions):
    import cv2,math
    scores=[[] for c in captions];cap=cv2.VideoCapture(str(video));n=0
    try:
        while True:
            ok,frame=cap.read()
            if not ok:break
            for i,c in enumerate(captions):
                if c['mode']!='A' and math.floor(c['start']*30+1e-5)<=n<math.ceil(c['end']*30-1e-5):
                    scores[i].append(ink_scores(frame[c['y']:c['y']+c['h'],100:980]))
            n+=1
    finally:cap.release()
    for i,c in enumerate(captions):
        if c['mode']=='A':continue
        if not scores[i]:raise ValueError('Caption has no background frames')
        c.update(caption_ink(scores[i]))
    return captions
