"""Bounded Linux media operations. No providers, credentials or network requests."""
import hashlib,html,json,math,re,subprocess,sys
from pathlib import Path
from fractions import Fraction
from bisect import bisect_left


def probe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))


def sheets_from_frames(frames, directory, prefix):
    from PIL import Image,ImageDraw
    import cv2
    sheets=[]
    for offset in range(0,len(frames),16):
        group=frames[offset:offset+16];sheet=Image.new('RGB',(1296,2400),'#171a23');draw=ImageDraw.Draw(sheet)
        for i,(label,f) in enumerate(group):
            im=Image.fromarray(cv2.cvtColor(f,cv2.COLOR_BGR2RGB));im.thumbnail((320,560))
            x=(i%4)*324;y=(i//4)*600;sheet.paste(im,(x+(320-im.width)//2,y))
            draw.text((x+4,y+565),label,fill='white')
        path=directory/f'{prefix}-{offset//16:02}.jpg';sheet.save(path,quality=88);sheets.append(str(path))
    return sheets


def save_review_details(frames, directory):
    """Preserve full-resolution comparison pixels for the visual critic."""
    import cv2
    details=[]
    for i,(label,frame) in enumerate(frames):
        path=Path(directory)/f'review-detail-{i:03}.png'
        if not cv2.imwrite(str(path),frame):raise ValueError('Full-resolution review frame could not be saved')
        details.append({'label':label,'path':str(path)})
    return details


def sample(config):
    import cv2
    cap=cv2.VideoCapture(config['video']);frames=[]
    for s in config['shots']:
        if s['mode']=='A':continue
        n=(s['start_frame']+s['end_frame'])//2;cap.set(cv2.CAP_PROP_POS_FRAMES,n);ok,f=cap.read()
        if not ok:raise ValueError('Clean sample decode failed')
        frames.append((f"{s['id']} {s['mode']} {n/30:.2f}s",f))
    cap.release()
    return {'sheets':sheets_from_frames(frames,Path(config['output_dir']),'clean-sheet')}


def crop_sample(config):
    import cv2
    frames=[];saved=[]
    for clip in config['clips']:
        cap=cv2.VideoCapture(clip['path']);total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        backdrop=cv2.VideoCapture(clip['background_video_path']) if clip.get('background_video_path') else None
        if total<1:
            cap.release()
            if backdrop is not None:backdrop.release()
            raise ValueError('Empty source crop')
        wanted=set(crop_sample_indices(total))
        if clip['crop'].get('caption_masks'):
            from factory.caption_cleanup import mask_review_times
            sf=cap.get(cv2.CAP_PROP_FPS)
            wanted.update(max(0,min(total-1,round((t-clip['source_start'])*sf))) for t in mask_review_times(clip['crop']['caption_masks'],clip))
        # Sequential decoding also handles one-frame clips, where OpenCV seeking
        # back to frame zero after EOF can fail despite a valid encoded frame.
        try:
            for n in range(max(wanted)+1):
                ok,f=cap.read()
                if not ok:raise ValueError(f"Crop {clip['shot_index']} decode failed at frame {n}")
                native=None
                if backdrop is not None:
                    good,native=backdrop.read()
                    if not good:raise ValueError('Native background truncated')
                if n in wanted:
                    if clip.get('background_path'):
                        from factory.media_background import scene_canvas
                        f,_=scene_canvas(f,clip['mode'],background=native if native is not None else cv2.imread(clip['background_path']),rect=clip['crop']['scene']['picture_xywh'],feather_y=clip['crop']['scene'].get('feather_y',[0,0]),framed=clip['crop']['scene'].get('background_mode')=='framed_white')
                    frames.append((f"shot {clip['shot_index']} composed frame {n}/{total-1}",f))
                    if config.get('save_frames'):
                        # Preserve exactly the evidence resolution used in sheets.
                        scale=min(320/f.shape[1],560/f.shape[0])
                        thumb=f if config.get('save_native_frames') else cv2.resize(f,(round(f.shape[1]*scale),round(f.shape[0]*scale)),interpolation=cv2.INTER_AREA)
                        path=Path(config['output_dir'])/f"sample-{clip['shot_index']:03}-{n:05}.png"
                        if not cv2.imwrite(str(path),thumb):raise ValueError('Cannot save crop review sample')
                        saved.append({'shot_index':clip['shot_index'],'label':frames[-1][0],'path':str(path)})
        finally:
            cap.release()
            if backdrop is not None:backdrop.release()
    return {'sheets':sheets_from_frames(frames,Path(config['output_dir']),'crop-sheet'),'frames':saved}


def pack_review(config):
    import cv2
    frames=[]
    for row in config['frames']:
        pic=cv2.imread(row['path'])
        if pic is None:raise ValueError('Cached review sample cannot be decoded')
        frames.append((row['label'],pic))
    return {'sheets':sheets_from_frames(frames,Path(config['output_dir']),config.get('prefix','review-sheet'))}


def source_interval(times, start, end):
    """Resolve the half-open source interval against inspected frame PTS."""
    first=bisect_left(times,start-1e-6);stop=bisect_left(times,end-1e-6)
    if first>=stop:raise ValueError('Source shot contains no actual frame')
    return first,stop


def extract_crop(config):
    """Extract the actual source interval or an explicitly selected still frame."""
    source=config['source'];crop=config['crop'];target=config['target'];freeze=crop.get('freeze_frame')
    duration=config['source_end']-config['source_start'];extra={}
    if freeze is None:
        data=json.loads(Path(config['source_pts']).read_text())
        times=[float(f['best_effort_timestamp_time']) for f in data['frames']]
        first,stop=source_interval(times,config['source_start'],config['source_end'])
        # Duration rounding after input seeking can include the next scene.
        # Decode exactly the inspected frame indices, preserving each once.
        source_args=['-i',source]
        interval_filter=f'trim=start_frame={first}:end_frame={stop},setpts=PTS-STARTPTS,'
        timing_args=['-fps_mode','passthrough']
        extra=dict(source_frame_indices=list(range(first,stop)),source_frame_pts=times[first:stop])
    else:
        data=json.loads(Path(config['source_pts']).read_text())
        times=[float(f['best_effort_timestamp_time']) for f in data['frames']]
        if not 0<=freeze<len(times) or not config['source_start']-1e-6<=times[freeze]<config['source_end']:
            raise ValueError('Freeze frame outside original source interval')
        frame=Path(target).with_suffix('.png')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-i',source,'-vf',f'select=eq(n\\,{freeze})','-frames:v','1','-y',str(frame)],check=True,timeout=180)
        source_args=['-loop','1','-framerate','30','-i',str(frame)]
        interval_filter='';timing_args=['-t',str(duration)]
        extra=dict(freeze_source_frame=freeze,freeze_source_pts=times[freeze])
    subprocess.run(['ffmpeg','-nostdin','-v','error',*source_args,*timing_args,'-vf',
        interval_filter+f"crop={crop['width']}:{crop['height']}:{crop['x']}:{crop['y']},scale=trunc(iw/2)*2:trunc(ih/2)*2",
        '-an','-c:v','libx264','-preset','fast','-crf','14','-pix_fmt','yuv420p','-y',str(target)],check=True,timeout=300)
    if freeze is None:
        stream=next(s for s in probe(target)['streams'] if s['codec_type']=='video')
        if int(stream.get('nb_frames',0))!=stop-first:raise ValueError('Source interval extraction changed frame count')
    if crop.get('caption_masks'):
        from factory.caption_cleanup import blur_file
        clean=Path(target).with_name(Path(target).stem+'-caption-clean.mp4')
        blur_file(target,clean,crop['caption_masks'],config['source_start'],crop,extra.get('freeze_source_pts'),extra.get('source_frame_pts'))
        clean.replace(target)
    return extra


def native_background(source, clip, root):
    import cv2
    from factory.media_background import clear_background_band, stationary_plate
    scene=clip['crop']['scene'];mode=scene.get('background_mode','native_canvas')
    if mode not in ('native_canvas','source_texture') or clip.get('freeze_source_frame') is not None:
        raise ValueError('Moving background requires an unfrozen reviewed source mode')
    index=clip['shot_index'];raw=root/f'native-source-{index:03}.mkv';target=root/f'native-backdrop-{index:03}.mp4'
    indices=clip['source_frame_indices'];times=clip['source_frame_pts']
    if not indices or len(indices)!=len(times) or indices!=list(range(indices[0],indices[-1]+1)):
        raise ValueError('Native background requires exact source frame mapping')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-i',source,'-vf',
        f'trim=start_frame={indices[0]}:end_frame={indices[-1]+1},setpts=PTS-STARTPTS',
        '-fps_mode','passthrough','-an','-c:v','ffv1','-y',str(raw)],check=True,timeout=180)
    cap=cv2.VideoCapture(str(raw));fps=cap.get(cv2.CAP_PROP_FPS)
    if not cap.isOpened() or not fps>0:
        cap.release();raise ValueError('Native source frame rate unavailable')
    writer=subprocess.Popen(['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24',
        '-s','1080x1920','-r',str(fps),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','12','-pix_fmt','yuv420p',str(target)],stdin=subprocess.PIPE)
    count=0
    try:
        while True:
            ok,frame=cap.read()
            if not ok:break
            if count>=len(times):raise ValueError('Native background/crop frame mismatch')
            band=scene['caption_band']
            clean=clear_background_band(frame,band) if band is not None else frame
            if mode=='native_canvas' and clip['crop'].get('caption_masks'):
                from factory.caption_cleanup import apply_masks
                clean=apply_masks(clean,clip['crop']['caption_masks'],times[count])
            if mode=='source_texture':
                x,y,w,h=scene['background_rect'];sample=frame[y:y+h,x:x+w]
                if sample.shape[:2]!=(h,w):raise ValueError('Background sample outside source')
                px,py,pw,ph=scene['picture_xywh'];crop=clip['crop'];scale=pw/crop['width']
                transformed=cv2.resize(sample,(round(w*scale),round(h*scale)),interpolation=cv2.INTER_LANCZOS4)
                origin=(round(px+(x-crop['x'])*scale),round(py+(y-crop['y'])*scale))
                clean=stationary_plate(transformed,origin)
            if not count:cv2.imwrite(str(root/f'backdrop-{index:03}.png'),clean)
            writer.stdin.write(clean.tobytes());count+=1
        writer.stdin.close()
        if writer.wait()!=0 or count!=len(indices):raise ValueError('Native background encoding failed')
    finally:
        cap.release()
        if writer.poll() is None:writer.kill();writer.wait()
    probe_clip=cv2.VideoCapture(clip['path'])
    try:
        if count!=int(probe_clip.get(cv2.CAP_PROP_FRAME_COUNT)):raise ValueError('Native background/crop frame mismatch')
    finally:probe_clip.release()
    return str(target)


def check_v_scene_joins(clip, background, background_video=None, evidence_dir=None):
    """Reject a newly visible edge before voice/avatar or final rendering."""
    import cv2
    from factory.media_background import scene_canvas, join_metrics

    scene = clip['crop']['scene']
    rect = scene['picture_xywh']
    if clip['mode'] not in ('V','S') or scene['background_mode'] in ('native_canvas','framed_white'):
        return
    cap = cv2.VideoCapture(clip['path'])
    backdrop = cv2.VideoCapture(background_video) if background_video else None
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total < 1:
            raise ValueError('Balanced V scene has no source frames')
        if backdrop is not None and int(backdrop.get(cv2.CAP_PROP_FRAME_COUNT))!=total:
            raise ValueError('Native background/crop frame mismatch')
        worst = None
        for frame_number in range(total):
            ok, picture = cap.read()
            if not ok:
                raise ValueError('Balanced V scene source frame cannot be decoded')
            if backdrop is not None:
                ok,background=backdrop.read()
                if not ok:raise ValueError('Native background truncated')
            canvas, _ = scene_canvas(picture, clip['mode'], background=background, rect=rect,
                                     feather_y=scene['feather_y'])
            for edge in join_metrics(canvas, rect):
                if edge['failed']:
                    severity=edge['fraction_over_16']
                    if worst is None or severity>worst[0]:
                        worst=(severity,frame_number,dict(edge),canvas.copy())
        if worst is not None:
            _,frame_number,edge,canvas=worst
            if evidence_dir is not None:
                root=Path(evidence_dir);raw=root/'join-failure.png';overlay=root/'join-failure-overlay.png'
                if not cv2.imwrite(str(raw),canvas):raise ValueError('Cannot save failed scene evidence')
                marked=canvas.copy();x,y,w,h=rect
                cv2.rectangle(marked,(x,y),(x+w-1,y+h-1),(0,0,255),3)
                cv2.putText(marked,f"shot {clip['shot_index']} frame {frame_number}: {edge['edge']}",
                    (24,40),cv2.FONT_HERSHEY_SIMPLEX,.8,(0,0,255),2)
                if not cv2.imwrite(str(overlay),marked):raise ValueError('Cannot save failure geometry')
                (root/'failure-evidence.json').write_text(json.dumps({'shot_index':clip['shot_index'],
                    'crop_frame':frame_number,'edge':edge,'picture_xywh':rect,
                    'images':[{'label':'failed actual composition','path':str(raw)},
                              {'label':'failed picture geometry','path':str(overlay)}]}))
            raise ValueError(
                f"{clip['mode']} shot {clip['shot_index']} has a visible {edge['edge']} "
                f"picture/background join at crop frame {frame_number}; revise the "
                'background or choose another V/S layout before paid media'
            )
    finally:
        cap.release()
        if backdrop is not None:backdrop.release()


def prepare_scenes(config):
    import cv2
    from factory.media_background import texture_plate,stationary_plate,framed_backdrop
    root=Path(config['output_dir']);result=[];references=[]
    for clip in config['clips']:
        scene=clip['crop'].get('scene')
        if not scene:raise ValueError('Explicit donor background required')
        index=clip['shot_index'];source=root/f'scene-source-{index:03}.png'
        saved=config.get('source_frames',{}).get(str(scene['background_frame']))
        if saved:
            # The caller verified this exact frame against the source/PTS manifest.
            import shutil
            shutil.copyfile(saved,source)
        else:
            subprocess.run(['ffmpeg','-nostdin','-v','error','-i',config['source'],'-vf',
                f"select=eq(n\\,{scene['background_frame']})",'-frames:v','1','-y',str(source)],check=True,timeout=180)
        frame=cv2.imread(str(source))
        if frame is None:raise ValueError('Source scene sample missing')
        x,y,w,h=scene['background_rect'];sample=frame[y:y+h,x:x+w]
        if sample.shape[:2]!=(h,w):raise ValueError('Background sample outside source')
        background=root/f'backdrop-{index:03}.png';sample_path=root/f'background-sample-{index:03}.png'
        px,py,pw,ph=scene['picture_xywh'];crop=clip['crop'];scale=pw/crop['width']
        transformed=cv2.resize(sample,(round(w*scale),round(h*scale)),interpolation=cv2.INTER_LANCZOS4)
        origin=(round(px+(x-crop['x'])*scale),round(py+(y-crop['y'])*scale))
        mode=scene.get('background_mode','reflected_texture')
        if mode=='framed_white':
            plate=framed_backdrop(scene['picture_xywh'],clip['mode'])
        else:plate=stationary_plate(transformed,origin) if mode in ('stationary_texture','source_texture') else texture_plate(transformed,origin)
        cv2.imwrite(str(background),plate);cv2.imwrite(str(sample_path),sample)
        extra={}
        if mode in ('native_canvas','source_texture'):extra['background_video_path']=native_background(config['source'],clip,root)
        check_v_scene_joins(clip,plate,extra.get('background_video_path'),root)
        references.append((f"shot {index} original background source f{scene['background_frame']}",frame))
        if mode!='framed_white':references.append((f"shot {index} clean background sample {scene['background_rect']}",sample))
        result.append(dict(clip,background_path=str(background),background_sample_path=str(sample_path),reference_path=str(source),**extra))
    return {'clips':result,'sheets':sheets_from_frames(references,root,'background-source-sheet')}


def crop_sample_indices(total):
    if total<1:raise ValueError('Empty source crop')
    return sorted({min(total-1,int(total*fraction)) for fraction in (0,.1,.5,.9,1)})


def source_sample_indices(shots,times):
    result=[]
    for index,shot in enumerate(shots):
        if shot['mode']=='A':continue
        first,stop=source_interval(times,shot['source_start'],shot['source_end'])
        for n in sorted({first,(first+stop-1)//2,stop-1}):
            result.append({'shot_index':index,'source_frame':n,'source_pts':times[n]})
    return result


def source_sample(config):
    import cv2
    directory=Path(config['output_dir'])
    data=json.loads(Path(config['source_pts']).read_text())
    times=[float(f['best_effort_timestamp_time']) for f in data['frames']]
    samples=source_sample_indices(config['shots'],times)
    if config.get('shot_indices') is not None:
        scope=set(config['shot_indices'])
        if not scope or not scope <= {s['shot_index'] for s in samples}:
            raise ValueError('Invalid crop source sample scope')
        samples=[s for s in samples if s['shot_index'] in scope]
    indexes=sorted({s['source_frame'] for s in samples})
    folder=directory/'source-frames';folder.mkdir()
    select='+'.join(f'eq(n,{n})' for n in indexes)
    subprocess.run(['ffmpeg','-nostdin','-v','error','-threads','2','-i',config['source'],
        '-vf',f"select='{select}',scale=320:560:force_original_aspect_ratio=decrease",
        '-fps_mode','vfr','-y',str(folder/'frame-%04d.png')],check=True,timeout=300)
    files=sorted(folder.glob('frame-*.png'))
    if len(files)!=len(indexes):raise ValueError('Source sample frame count mismatch')
    paths=dict(zip(indexes,files));frames=[]
    for s in samples:
        pic=cv2.imread(str(paths[s['source_frame']]))
        if pic is None:raise ValueError('Source sample decode failed')
        frames.append((f"shot {s['shot_index']} f{s['source_frame']} source {s['source_pts']:.6f}s",pic))
    return {'samples':samples,'sheets':sheets_from_frames(frames,directory,'shot-source-sheet')}


def norm(text):return re.sub(r'[^\w]+','',text.lower())


def safe_media_failure(message):
    """Only known deterministic diagnostics, never subprocess text or URLs."""
    if re.fullmatch(
        r'(?:Balanced )?[VS] shot [0-9]{1,4} has a visible (top|bottom|left|right) '
        r'picture/background join at crop frame [0-9]{1,7}; revise the '
        r'background or choose another V/S layout before paid media', message
    ):
        return {'code': 'visual_balance_join', 'message': message}
    if re.fullmatch(r'Cannot align beat boundary to the actual voice: [a-zA-Z0-9_-]{1,80}',message):
        return {'code':'beat_alignment','message':message}
    known={'Caption cannot be read at this cut; revise shot timing without retiming speech':'caption_readability',
           'Beat too short for planned cuts':'beat_duration','Timeline gap/overlap':'timeline_gap',
           'Timeline does not cover voice':'timeline_coverage','A/V/S main-body cadence missing':'layout_cadence',
           'Moving native canvas requires its reviewed unchanged V picture':'native_canvas_contract',
           'Voice/avatar audio drift or mismatch':'audio_sync','Audio loudness outside delivery range':'loudness'}
    if message in known:return {'code':known[message],'message':message}
    return None


def timed_shots(config,alignment):
    # Standalone punctuation is retained by forced alignment, but is not a word
    # in script matching. Apply the same normalization to both sides.
    words=[w for w in alignment['word_segments'] if norm(w['word'])]
    beats=config['script']['beats'];frames=math.ceil(config['duration']*30)
    starts=[];cursor=0
    for b in beats:
        tokens=[norm(t) for t in b['spoken_text'].split() if norm(t)]
        found=None
        for i in range(cursor,len(words)-len(tokens)+1):
            got=[norm(w['word']) for w in words[i:i+len(tokens)]]
            if got==tokens and got:
                found=i;break
        if found is None:raise ValueError('Cannot align beat boundary to the actual voice: '+b['id'])
        starts.append(round(words[found]['start']*30));cursor=found+len(tokens)
    starts[0]=0;starts.append(frames);shots=[]
    for i,b in enumerate(beats):
        indexed=[(index,s) for index,s in enumerate(config['direction']['shots']) if s['beat_id']==b['id']]
        rows=[s for _,s in indexed]
        if not rows or starts[i+1]-starts[i]<len(rows)*3:raise ValueError('Beat too short for planned cuts')
        weights=[s['source_end']-s['source_start'] for s in rows];total=sum(weights);used=0
        for j,(row,weight) in enumerate(zip(rows,weights)):
            st=starts[i]+round((starts[i+1]-starts[i])*used/total);used+=weight
            en=starts[i+1] if j==len(rows)-1 else starts[i]+round((starts[i+1]-starts[i])*used/total)
            index=indexed[j][0]
            shots.append({'id':f'shot{len(shots):02}','chapter':b['id'],'label':b['id'], 'mode':row['mode'],
                          'start_frame':st,'end_frame':en,'start':st/30,'end':en/30,'duration':(en-st)/30,
                          'source_start':row['source_start'],'source_end':row['source_end'],'plan_index':index,
                          'caption_y':874 if row['mode']=='S' else 1300 if row['mode']=='A' else 1410,
                          'caption_h':96 if row['mode']=='S' else 150})
    align_layout_cuts(shots,words)
    validate_timeline(shots,frames)
    return shots


def align_layout_cuts(shots,words):
    """Keep a layout change outside a spoken word where a nearby boundary exists.

    Only the picture cut moves, by at most 0.2 s; the voice clock is untouched.
    One-frame source transitions retain their timing rather than being stretched.
    """
    intervals=[(round(w['start']*30),round(w['end']*30)) for w in words if 'start' in w and 'end' in w]
    for left,right in zip(shots,shots[1:]):
        cut=left['end_frame']
        if left['mode']==right['mode'] or left['chapter']!=right['chapter']:continue
        if min(left['source_end']-left['source_start'],right['source_end']-right['source_start'])<.08:continue
        containing=[(a,b) for a,b in intervals if a<cut<b]
        if not containing:continue
        choices={n for interval in containing for n in interval if abs(n-cut)<=6 and left['start_frame']<n<right['end_frame']}
        if not choices:continue
        boundary=min(choices,key=lambda n:(abs(n-cut),n))
        left.update(end_frame=boundary,end=boundary/30,duration=(boundary-left['start_frame'])/30)
        right.update(start_frame=boundary,start=boundary/30,duration=(right['end_frame']-boundary)/30)


def validate_timeline(shots,frames):
    if not shots or shots[0]['start_frame']!=0 or shots[-1]['end_frame']!=frames:raise ValueError('Timeline does not cover voice')
    for i,s in enumerate(shots):
        if s['end_frame']<=s['start_frame'] or (i and s['start_frame']!=shots[i-1]['end_frame']):raise ValueError('Timeline gap/overlap')
    body=[s for s in shots if s['chapter']!=shots[-1]['chapter']]
    # owner 2026-11-02 («да, убирай»): 50/50 (S) is optional, V with short full-frame presenter inserts (A) is a whole body
    if set('AS')&set(s['mode'] for s in body) and (not set('AV')<=set(s['mode'] for s in body) or sum(a['mode']!=b['mode'] for a,b in zip(body,body[1:]))<1):raise ValueError('A/V/S main-body cadence missing')  # owner 2026-11-06: one presenter insert at the end, one switch is enough


def make_clean(config,shots,assets):
    import cv2,numpy as np
    from factory.media_background import scene_canvas, clip_backdrop, FRAME_POLICY
    byindex={c['shot_index']:c for c in config['clips']}
    writer=subprocess.Popen(['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920','-r','30','-i','-',
       '-an','-vf','scale=out_color_matrix=bt709:out_range=tv','-c:v','libx264','-preset','fast','-crf','12','-pix_fmt','yuv420p',
       '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-movflags','+faststart',str(assets/'donor-clean.mp4')],stdin=subprocess.PIPE)
    mapping=[]
    try:
        for s in shots:
            cap=None;backdrop=None;color=None;plate=None;placement=None;background_file=None;background_video_file=None;source_fps=30
            if s['mode']!='A':
                clip=byindex[s['plan_index']]
                if clip['crop'].get('caption_masks'):
                    from factory.caption_cleanup import mask_review_times
                    s['caption_masks']=clip['crop']['caption_masks']
                    s['source_review_times']=sorted(set(s.get('source_review_times',[])+mask_review_times(s['caption_masks'],s)))
                if clip.get('background_path'):
                    import shutil
                    plate=cv2.imread(clip['background_path'])
                    if plate is None:raise ValueError('Scene background cannot be decoded')
                    background_file='assets/backdrop-'+s['id']+'.png'
                    target=assets.parent/background_file
                    if Path(clip['background_path']).resolve()!=target.resolve():shutil.copyfile(clip['background_path'],target)
                    placement=clip['crop']['scene']['picture_xywh']
                    if clip.get('background_video_path'):
                        background_mode=clip['crop']['scene'].get('background_mode','native_canvas')
                        if background_mode not in ('native_canvas','source_texture') or clip.get('freeze_source_frame') is not None:
                            raise ValueError('Moving background requires an unfrozen reviewed source mode')
                        if background_mode=='native_canvas' and (s['mode']!='V' or placement!=[clip['crop'][k] for k in ('x','y','width','height')]):
                            raise ValueError('Moving native canvas requires its reviewed unchanged V picture')
                        background_video_file='assets/native-backdrop-'+s['id']+'.mp4'
                        target=assets.parent/background_video_file
                        if Path(clip['background_video_path']).resolve()!=target.resolve():shutil.copyfile(clip['background_video_path'],target)
                        backdrop=cv2.VideoCapture(str(target))
                elif config.get('require_scene'):
                    raise ValueError('Reviewed donor scene/background missing; do not synthesize from graphic edges')
                else:color=clip_backdrop(clip['path'])
                cap=cv2.VideoCapture(byindex[s['plan_index']]['path']);total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT));last=-1;pic=None
                source_fps=cap.get(cv2.CAP_PROP_FPS)
                if total<1:raise ValueError('Empty source crop')
                if clip.get('source_frame_pts') is not None and len(clip['source_frame_pts'])!=total:
                    raise ValueError('Source frame mapping/crop mismatch')
                if backdrop is not None and int(backdrop.get(cv2.CAP_PROP_FRAME_COUNT))!=total:
                    raise ValueError('Native background/crop frame mismatch')
            for n in range(s['start_frame'],s['end_frame']):
                sn=None;rect=None
                if cap:
                    sn=min(total-1,int((n-s['start_frame'])/ (s['end_frame']-s['start_frame'])*total))
                    while last<sn:
                        ok,pic=cap.read()
                        if not ok:raise ValueError('Source crop truncated')
                        if backdrop is not None:
                            good,plate=backdrop.read()
                            if not good:raise ValueError('Native background truncated')
                        last+=1
                    bg,rect=scene_canvas(pic,s['mode'],color,plate,placement,clip['crop']['scene'].get('feather_y',[0,0]) if plate is not None else (0,0),framed=clip['crop']['scene'].get('background_mode')=='framed_white')
                else:bg=np.full((1920,1080,3),238,np.uint8)
                writer.stdin.write(bg.tobytes());mapping.append({'output_frame':n,'crop_frame':sn,'shot':s['id'],'mode':s['mode'],'panel_xywh':rect,
                    'background_policy':FRAME_POLICY if cap and clip['crop']['scene'].get('background_mode')=='framed_white' else ('donor-source-texture-v1' if clip['crop']['scene'].get('background_mode')=='source_texture' else 'donor-native-canvas-v1') if background_video_file else 'donor-texture-v1' if plate is not None else 'static-scene-palette-v1',
                    'background_bgr':color,'background_file':background_file,
                    'background_video_file':background_video_file,'background_frame':sn if background_video_file else None,
                    'source_crop':[clip['crop'][k] for k in ('x','y','width','height')] if cap and clip.get('crop') else None,
                    'source_time':(clip['source_frame_pts'][sn] if clip.get('source_frame_pts') is not None else clip.get('freeze_source_pts',s.get('source_start',0)+sn/source_fps)) if sn is not None else None,
                    'freeze_source_frame':clip.get('freeze_source_frame') if sn is not None else None})
            if cap:cap.release()
            if backdrop is not None:backdrop.release()
        writer.stdin.close()
        if writer.wait()!=0:raise ValueError('Clean B-roll encoding failed')
    finally:
        if writer.poll() is None:writer.kill();writer.wait()
    (assets.parent/'source-frame-map.json').write_text(json.dumps(mapping))


def caption_runs(shots):
    runs=[]
    for shot in shots:
        if runs and all(runs[-1][k]==shot[k] for k in ('chapter','mode','caption_y','caption_h')) and abs(runs[-1]['end']-shot['start'])<1e-7:
            runs[-1]['end']=shot['end']
        else:runs.append(dict(shot))
    return runs


def make_captions(words,shots,fontpath):
    from PIL import ImageFont
    captions=[]
    # Same-layout B-roll cuts must not split a two-word speech caption.
    for s in caption_runs(shots):
        rows=[w for w in words if 'start' in w and 'end' in w and s['start']<=(w['start']+w['end'])/2<s['end']]
        groups=[];g=[]
        for w in rows:
            if g and (len(' '.join(z['word'] for z in g+[w]).split())>2 or len(' '.join(z['word'] for z in g+[w]))>24 or w['start']-g[0]['start']>.65 or g[-1]['word'].endswith('.')):
                groups.append(g);g=[]
            g.append(w)
        if g:groups.append(g)
        for i,g in enumerate(groups):
            # Display on the encoded frame containing the word onset. Speech is
            # untouched; fractional starts must not leave the first scene frame empty.
            tx=' '.join(w['word'] for w in g).strip(' ,.—:')
            st=max(s['start'],math.floor(g[0]['start']*30+1e-7)/30)
            en=min(s['end'],math.floor(groups[i+1][0]['start']*30+1e-7)/30 if i+1<len(groups) else s['end'])
            if not tx or en<=st:continue
            size=84 if s['mode']=='S' else 94;font=ImageFont.truetype(str(fontpath),size)
            if font.getlength(tx)>948:size=math.floor(size*948/font.getlength(tx))
            captions.append({'text':tx,'start':st,'end':en,'shot':s['id'],'chapter':s['chapter'],'mode':s['mode'],'y':s['caption_y'],'h':s['caption_h'],'font_size':size})
    return captions



def readable_caption_times(captions, run):
    """Borrow <=0.2s of adjacent caption display time inside one fixed layout.

    Speech, text, source media and picture cuts are immutable. Every caption
    keeps at least six encoded frames; impossible layouts still fail the gate.
    """
    rows=[dict(c) for c in captions]
    original=[(round(c['start']*30),round(c['end']*30)) for c in rows]
    times=[list(t) for t in original]
    for i,t in enumerate(times):
        needed=max(0,6-(t[1]-t[0]))
        if not needed:continue
        floor=round(run['start']*30) if i==0 else times[i-1][1]
        contiguous=i>0 and floor==t[0]
        if contiguous:floor=times[i-1][0]+6
        available=max(0,t[0]-max(floor,original[i][0]-6,original[i-1][1]-6 if contiguous else floor))
        take=min(needed,available)
        t[0]-=take;needed-=take
        if contiguous:times[i-1][1]=t[0]
        if needed:
            ceiling=round(run['end']*30) if i==len(times)-1 else times[i+1][0]
            contiguous=i+1<len(times) and ceiling==t[1]
            if contiguous:ceiling=times[i+1][1]-6
            available=max(0,min(ceiling,original[i][1]+6,original[i+1][0]+6 if contiguous else ceiling)-t[1])
            take=min(needed,available);t[1]+=take
            if contiguous:times[i+1][0]=t[1]
    for c,(a,b),(old_a,old_b) in zip(rows,times,original):
        if (b-a<6 or abs(a-old_a)>6 or abs(b-old_b)>6 or
            a<round(run['start']*30) or b>round(run['end']*30)):
            raise ValueError('Caption cannot be read at this cut; revise shot timing without retiming speech')
        c.update(start=a/30,end=b/30)
    return rows


def repair_short_captions(captions,words,shots,fontpath):
    repaired=list(captions)
    for run in caption_runs(shots):
        affected=[c for c in repaired if c['chapter']==run['chapter'] and run['start']<=c['start']<run['end']]
        if not any(c['end']-c['start']<.18 for c in affected):continue
        replacement=make_captions(words,[run],fontpath)
        replacement = readable_caption_times(replacement, run)
        if any(c['end']-c['start']<.18 for c in replacement):
            raise ValueError('Caption cannot be read at this cut; revise shot timing without retiming speech')
        repaired=[c for c in repaired if c not in affected]+replacement
    return sorted(repaired,key=lambda c:c['start'])


def compose(config):
    root=Path(config['output_dir'])/'composition';assets=root/'assets';sub=root/'compositions';sub.mkdir(exist_ok=True)
    alignment=json.loads(Path(config['alignment']).read_text());duration=math.ceil(config['duration']*30)/30
    shots=config['shots'] if config['replay'] else timed_shots(config,alignment)
    validate_timeline(shots,round(duration*30))
    if not config['replay']:make_clean(dict(config,require_scene=True),shots,assets)
    caps=config['captions'] if config['replay'] else make_captions(alignment['word_segments'],shots,assets/'Manrope.ttf')
    if caps:
        caps=repair_short_captions(caps,alignment['word_segments'],shots,assets/'Manrope.ttf')
    if any(len(c['text'].split())>2 for c in caps):raise ValueError('Caption exceeds two words')
    if not config['replay']:
        from factory.media_background import style_captions
        caps=style_captions(assets/'donor-clean.mp4',caps)
    slots=[]
    for number,cid in enumerate(dict.fromkeys(s['chapter'] for s in shots)):
        # IDs come from generated script, so use safe internal names rather than interpolating them into markup.
        compid=f'chapter{number:02}';rows=[s for s in shots if s['chapter']==cid];start=rows[0]['start'];end=rows[-1]['end'];dur=end-start
        body=[f'<video id="{compid}-broll" class="clip" src="assets/donor-clean.mp4" muted playsinline data-hf-media-start-basis="local" data-start="0" data-media-start="{start:.6f}" data-duration="{dur-.0001:.6f}" data-track-index="0" style="position:absolute;inset:0;width:1080px;height:1920px"></video>']
        for i,s in enumerate(rows):
            if s['mode'] in ('A','S'):
                src='avatar-rounded-scene.mp4' if s['mode']=='S' else 'avatar-iii.mp4'
                style='left:0;top:960px;width:1080px;height:960px' if s['mode']=='S' else 'left:-216px;top:-420px;width:1512px;height:2688px'
                local=s['start']-start;epsilon=min(local,.00001)
                body.append(f'<video id="{compid}-av{i}" class="clip" src="assets/{src}" muted playsinline data-hf-media-start-basis="local" data-start="{local-epsilon:.9f}" data-media-start="{s["start"]-epsilon:.9f}" data-duration="{s["duration"]-.0001+epsilon:.9f}" data-track-index="1" data-layout-allow-overflow style="position:absolute;{style}"></video>')
            if s.get('label')=='manus-result':body.append(f'<div id="{compid}-example" class="clip attribution" data-start="{s["start"]-start:.9f}" data-duration="{s["duration"]-.0001:.9f}" data-track-index="3">Пример автора</div>')
        for i,c in enumerate(c for c in caps if c['chapter']==cid):
            css='light' if c.get('ink','light' if c['mode']=='A' else 'dark')=='light' else 'ink'
            if c.get('outlined'):css+=' outlined'
            tx=html.escape(c['text'])
            body.append(f'<div id="{compid}-cap{i}" class="clip caption {css}" data-start="{c["start"]-start:.9f}" data-duration="{c["end"]-c["start"]-.0001:.9f}" data-track-index="4" style="top:{c["y"]}px;height:{c["h"]}px;font-size:{c["font_size"]}px"><span>{tx}</span></div>')
        css="""@font-face{font-family:Manrope;src:url('assets/Manrope.ttf')}#root{position:absolute;inset:0;overflow:hidden}.caption{position:absolute;left:46px;width:988px;display:flex;align-items:center;justify-content:center;text-align:center;font-family:Manrope;font-weight:800;line-height:1.08;letter-spacing:-1.5px;z-index:10}.caption span{max-width:970px;white-space:nowrap}.caption.light{color:white}.caption.ink{color:#14151a}.caption.light span{text-shadow:0 2px 5px #0008}.attribution{position:absolute;top:260px;left:90px;font-family:Manrope;font-size:32px;font-weight:600;line-height:1.2;color:#34353a}"""
        css+='.caption.outlined span{paint-order:stroke fill;-webkit-text-stroke:2.5px #14151a}.caption.ink.outlined span{-webkit-text-stroke-color:white}'
        (sub/f'{compid}.html').write_text(f'<!doctype html><html lang="ru"><head><meta charset="utf-8"></head><body><template><style>{css}</style><div id="root" data-composition-id="{compid}" data-width="1080" data-height="1920" data-duration="{dur}">{"".join(body)}</div><script>window.__timelines["{compid}"]=gsap.timeline({{paused:true}});</script></template></body></html>')
        # Keep the exact float value of frame / fps on top-level scenes. Decimal
        # rounding can move their activation past the intended encoded frame.
        slots.append(f'<div id="{compid}" data-composition-id="{compid}" data-composition-src="compositions/{compid}.html" data-start="{start}" data-duration="{dur-.0001}" data-track-index="1" data-width="1080" data-height="1920"></div>')
    css="@font-face{font-family:Manrope;src:url('assets/Manrope.ttf')}*{box-sizing:border-box;margin:0}html,body{width:1080px;height:1920px;overflow:hidden}#root{position:relative;width:100%;height:100%;overflow:hidden;background:#f1f2f5}#root>div[data-composition-src]{position:absolute;inset:0}"
    (root/'index.html').write_text(f'<!doctype html><html lang="ru"><head><meta charset="UTF-8"><script src="assets/gsap.min.js"></script><style>{css}</style></head><body><div id="root" data-composition-id="main" data-width="1080" data-height="1920" data-duration="{duration}">{"".join(slots)}<audio id="voice" class="clip" src="assets/narration-master.wav" data-start="0" data-duration="{duration}" data-track-index="10" data-volume="0.891251"></audio></div><script>window.__timelines["main"]=gsap.timeline({{paused:true}});</script></body></html>')
    (root/'montage.json').write_text(json.dumps(shots,ensure_ascii=False));(root/'captions.json').write_text(json.dumps(caps,ensure_ascii=False))
    return {'duration':duration,'shots':shots,'captions':caps}


def qa(config):
    import cv2,numpy as np
    from factory.media_background import join_metrics, background_metrics, FRAME_POLICY
    path=Path(config['video']);root=Path(config['composition']);shots=config['shots'];caps=config['captions']
    info=probe(path);vs=next(s for s in info['streams'] if s['codec_type']=='video');fps=float(Fraction(vs['avg_frame_rate']))
    if (vs['width'],vs['height'],fps)!=(1080,1920,30):raise ValueError('Encoded geometry differs')
    readers={k:cv2.VideoCapture(str(v)) for k,v in {'encoded':path,'clean':root/'assets/donor-clean.mp4','avatar':root/'assets/avatar-iii.mp4','matte':root/'assets/avatar-rounded-scene.mp4'}.items()}
    def frame(key,n):
        cap=readers[key];n=max(0,min(n,int(cap.get(cv2.CAP_PROP_FRAME_COUNT))-1));cap.set(cv2.CAP_PROP_POS_FRAMES,n);ok,f=cap.read()
        if not ok:raise ValueError('Pixel comparison source decode failed: '+key)
        return f
    small=lambda f:cv2.resize(f,(360,640),interpolation=cv2.INTER_AREA)
    checks=[];pictures=[]
    for s in shots:
        for n in sorted({s['start_frame'],(s['start_frame']+s['end_frame'])//2,s['end_frame']-1}):
            full=frame('encoded',n);actual=small(full);clean=small(frame('clean',n));mask=np.ones((640,360),bool)
            for c in caps:
                if c['start']-.04<=n/30<c['end']+.04:mask[max(0,c['y']//3-4):min(640,(c['y']+c['h'])//3+4),10:350]=False
            if s.get('label')=='manus-result':mask[82:107,20:180]=False
            errors=[]
            if s['mode'] in ('A','S'):
                key='avatar' if s['mode']=='A' else 'matte';sf=readers[key].get(cv2.CAP_PROP_FPS);target=n/30*sf
                for avn in sorted({math.floor(target),round(target),math.ceil(target)}):
                    av=frame(key,avn)
                    if s['mode']=='A':expected=small(cv2.resize(av,(1512,2688),interpolation=cv2.INTER_LINEAR)[420:2340,216:1296])
                    else:expected=clean.copy();expected[320:]=cv2.resize(av,(360,320),interpolation=cv2.INTER_AREA)
                    errors.append(float(np.mean((actual[mask].astype(float)-expected[mask])**2)))
            else:errors=[float(np.mean((actual[mask].astype(float)-clean[mask])**2))]
            err=min(errors);psnr=99 if err<.0001 else 10*math.log10(255*255/err)
            checks.append({'frame':n,'mode':s['mode'],'shot':s['id'],'psnr':psnr})
            pictures.append((f"{n/30:.2f}s {s['id']} {s['mode']} encoded",full))
    mapping_path=root/'source-frame-map.json'
    mapping=json.loads(mapping_path.read_text()) if mapping_path.exists() else None
    comparisons=[]
    if mapping and config.get('source'):
        from factory.visual_preservation import comparison_time
        for s in shots:
            points={(s['start_frame']+s['end_frame'])//2}
            for t in s.get('source_review_times', []):
                points.add(min(s['end_frame']-1, max(s['start_frame'], round(s['start_frame']+
                    (t-s['source_start'])/(s['source_end']-s['source_start'])*(s['end_frame']-s['start_frame'])))))
            for n in sorted(points):
                m=mapping[n];source_time=comparison_time(s,m,n)
                if source_time is None:continue
                raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-ss',str(source_time),'-i',config['source'],
                    '-frames:v','1','-f','image2pipe','-vcodec','png','-'],timeout=120)
                original=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
                if original is None:raise ValueError('Mapped donor comparison frame missing')
                comparisons.extend([(f"{s['id']} ORIGINAL {source_time:.3f}s ({s['mode']}; {'crop' if m.get('source_time') is not None else 'interval correspondence'})",original),
                                    (f"{s['id']} ENCODED {n/30:.3f}s",frame('encoded',n))])
    if not config.get('replay') and (not mapping or any('panel_xywh' not in m for m in mapping)):
        raise ValueError('New compositions require picture geometry for independent join QA')
    join_checks=0;join_failures=[];join_worst=None;designed_frame_checks=0;designed_frame_failures=[]
    background_checks=0;background_failures=[];background_worst=None;previous_background={};background_images={}
    cap=readers['encoded'];cap.set(cv2.CAP_PROP_POS_FRAMES,0);decoded=0;blank=[]
    while True:
        ok,f=cap.read()
        if not ok:break
        if cv2.cvtColor(cv2.resize(f,(180,320)),cv2.COLOR_BGR2GRAY).std()<2:blank.append(decoded)
        if mapping and decoded<len(mapping) and mapping[decoded].get('panel_xywh'):
            m=mapping[decoded];framed=m.get('background_policy') in ('rounded-white-frame-v1',FRAME_POLICY)
            if framed:
                from factory.media_background import frame_border_metrics
                check=frame_border_metrics(f,m['panel_xywh'],m['background_policy']);designed_frame_checks+=1
                if check['failed']:designed_frame_failures.append(dict(check,frame=decoded,shot=m['shot']))
            for check in ([] if framed else join_metrics(f,mapping[decoded]['panel_xywh'])):
                row=dict(check,frame=decoded,shot=mapping[decoded]['shot'])
                join_checks+=1
                if join_worst is None or row['fraction_over_16']>join_worst['fraction_over_16']:join_worst=row
                if row['failed']:join_failures.append(row)
            m=mapping[decoded]
            background_name=m.get('background_file')
            if background_name and background_name not in background_images:
                background_images[background_name]=cv2.imread(str(root/background_name))
                if background_images[background_name] is None:raise ValueError('Background QA source is missing')
            expected_background=background_images.get(background_name)
            if m.get('background_video_file'):
                key='native:'+m['background_video_file']
                if key not in readers:readers[key]=cv2.VideoCapture(str(root/m['background_video_file']))
                if m['background_frame']>=int(readers[key].get(cv2.CAP_PROP_FRAME_COUNT)):raise ValueError('Native background QA frame missing')
                expected_background=frame(key,m['background_frame'])
            check,median=background_metrics(f,m['panel_xywh'],m['mode'],caps,decoded/30,
                m.get('background_bgr'),previous_background.get(m['shot']),expected_background,framed=framed)
            if median is not None:previous_background[m['shot']]=median
            row=dict(check,frame=decoded,shot=m['shot']);background_checks+=1
            if background_worst is None or row.get('deviation_p95',0)>background_worst.get('deviation_p95',0):background_worst=row
            if row['failed']:background_failures.append(row)
        decoded+=1
    for cap in readers.values():cap.release()
    report={'video_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'decoded_frames':decoded,'blank_frames':blank,
       'pixel_checks':checks,'min_psnr':min(c['psnr'] for c in checks),'duration':decoded/30,
       'picture_joins':{'checks':join_checks,'failures':join_failures,'worst':join_worst,'historical_replay':bool(config.get('replay'))},
       'designed_frames':{'checks':designed_frame_checks,'failures':designed_frame_failures,'policy':'Owner-approved double contour on sunlight-blinds background, or recorded legacy white frame; encoded lines checked against their versioned design.'},
       'empty_background':{'checks':background_checks,'failures':background_failures,'worst':background_worst,
                           'scope':'all non-avatar frames, visible empty field excluding captions and lower avatar half'},
       'caption_contrast':[{'text':c['text'],'ink':c.get('ink'),'outlined':c.get('outlined',False),'background_contrast_p10':c.get('background_contrast_p10')} for c in caps if c['mode']!='A'],
       'mode_switches':sum(a['mode']!=b['mode'] for a,b in zip(shots,shots[1:])),
       'mode_seconds':{m:sum(s['duration'] for s in shots if s['mode']==m) for m in 'AVS'},
       'caption_count':len(caps),'max_caption_words':max(len(c['text'].split()) for c in caps),
       'source_comparison_pairs':len(comparisons)//2,
       'visual_details':save_review_details(comparisons,Path(config['output_dir'])),
       'sheets':sheets_from_frames(pictures,Path(config['output_dir']),'encoded-sheet')+sheets_from_frames(comparisons,Path(config['output_dir']),'donor-comparison')}
    (Path(config['output_dir'])/'qa-diagnostics.json').write_text(json.dumps(report))
    if decoded!=shots[-1]['end_frame'] or blank or report['min_psnr']<=24:raise ValueError('Encoded pixel/blank/frame-count gate failed; inspect qa-diagnostics.json')
    if join_failures:raise ValueError('Artificial picture/background boundary detected in encoded frames; inspect qa-diagnostics.json')
    if designed_frame_failures:raise ValueError('Approved rounded frame is missing or damaged in encoded frames; inspect qa-diagnostics.json')
    if background_failures:raise ValueError('Streaking or movement in empty background; inspect qa-diagnostics.json')
    validate_timeline(shots,decoded)
    return report


def audio_qa(config):
    import numpy as np
    from scipy.signal import correlate,correlation_lags
    rate=22050
    def pcm(path):return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-i',path,'-ac','1','-ar',str(rate),'-f','f32le','-']),np.float32)
    source=pcm(config['voice']);duration=len(source)/rate;window=min(7,max(1,duration/3));result={}
    for name,path in [('encoded',config['video']),('avatar',config['avatar'])]:
        signal=pcm(path);measure=[]
        for start in [.2,max(.2,duration/2-window/2),max(.2,duration-window-.1)]:
            end=min(duration-.05,start+window);x=signal[round(start*rate):round(end*rate)].astype(float);y=source[round(start*rate):round(end*rate)].astype(float)
            x-=x.mean();y-=y.mean();corr=correlate(x,y,method='fft');lags=correlation_lags(len(x),len(y));mask=np.abs(lags)<=.5*rate;shift=int(lags[mask][np.argmax(corr[mask])])
            xx=x[max(0,shift):len(x)+min(0,shift)];yy=y[max(0,-shift):len(y)-max(0,shift)];n=min(len(xx),len(yy))
            measure.append({'start':start,'lag_ms':shift/rate*1000,'correlation':float(np.corrcoef(xx[:n],yy[:n])[0,1])})
        result[name]={'windows':measure,'drift_ms':measure[-1]['lag_ms']-measure[0]['lag_ms']}
    for name,row in result.items():
        if abs(row['drift_ms'])>=50 or any(abs(w['lag_ms'])>=100 or w['correlation']<(.95 if name=='encoded' else .65) for w in row['windows']):raise ValueError('Voice/avatar audio drift or mismatch')
    loud=subprocess.run(['ffmpeg','-hide_banner','-i',config['video'],'-af','loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-f','null','-'],capture_output=True,check=True).stderr.decode()
    match=re.search(r'\{\s*"input_i".*?\}',loud,re.S)
    if not match:raise ValueError('Loudness measurement missing')
    levels=json.loads(match.group());result['loudness']=levels
    if not -23<=float(levels['input_i'])<=-12 or float(levels['input_tp'])>-.5:raise ValueError('Audio loudness outside delivery range')
    result['human_listening']=False;result['source_speed']=1.0
    return result


if __name__=='__main__':
    if sys.platform!='linux':raise SystemExit('Media processing is server-only')
    action=sys.argv[1];config=json.loads(Path(sys.argv[2]).read_text())
    from factory.media_revision import revise, restore_source, clean_source
    try:
        result={'sample':sample,'crop_sample':crop_sample,'pack_review':pack_review,'source_sample':source_sample,'extract_crop':extract_crop,'prepare_scenes':prepare_scenes,'compose':compose,'qa':qa,'audio_qa':audio_qa,'revise':revise,'restore_source':restore_source,'clean_source':clean_source}[action](config)
    except ValueError as error:
        diagnostic=safe_media_failure(str(error))
        if diagnostic:(Path(config['output_dir'])/(action+'-failure.json')).write_text(json.dumps(diagnostic))
        raise
    (Path(config['output_dir'])/(action+'-output.json')).write_text(json.dumps(result,ensure_ascii=False))
