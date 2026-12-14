"""Deterministic application of a validated edit; original speech clocks stay fixed."""
import copy
import math
import subprocess
from pathlib import Path


def cleanup_clip(clip, shot, masks, root):
    import cv2
    from factory.caption_cleanup import blur_file, mask_review_times
    target=root/f"speech-clean-{shot['id']}.mp4"
    blur_file(clip['path'],target,masks,shot['source_start'],clip['crop'],clip.get('freeze_source_pts'))
    clip['path']=str(target)
    if clip.get('background_video_path'):
        backdrop=root/f"speech-backdrop-{shot['id']}.mp4"
        blur_file(clip['background_video_path'],backdrop,masks,shot['source_start'])
        clip['background_video_path']=str(backdrop)
        cap=cv2.VideoCapture(str(backdrop));ok,frame=cap.read();cap.release()
        if not ok:raise ValueError('Cleaned native background cannot be decoded')
        still=root/f"speech-backdrop-{shot['id']}.png"
        if not cv2.imwrite(str(still),frame):raise ValueError('Cannot save cleaned background')
        clip['background_path']=str(still)
    clip['crop']['caption_masks']=clip['crop'].get('caption_masks',[])+masks
    shot['caption_masks']=clip['crop']['caption_masks']
    shot['source_review_times']=sorted(set(shot.get('source_review_times',[])+mask_review_times(masks,shot)))


def clean_source(config):
    """Cleanup only; current paid assets, layout and captions remain exactly fixed."""
    from factory.media_pipeline import compose, make_clean
    root=Path(config['composition']);shots=copy.deepcopy(config['shots']);clips=copy.deepcopy(config['clips'])
    for edit in config['plan']['shots']:
        shot=next(s for s in shots if s['id']==edit['id'])
        clip=next(c for c in clips if c['shot_index']==shot['plan_index'])
        cleanup_clip(clip,shot,edit['caption_masks'],root)
    make_clean(dict(clips=clips,require_scene=True),shots,root/'assets')
    if any(s['mode']=='S' and s.get('caption_masks') for s in shots):
        subprocess.run(['/srv/video-factory/projects/stage5/venv/bin/python',str(Path(__file__).with_name('media_matte.py')),
            '--input',str(root/'assets/avatar-iii.mp4'),'--output',str(root/'assets/avatar-rounded-scene.mp4'),
            '--backdrop',str(root/'assets/donor-clean.mp4'),'--overwrite'],check=True,timeout=2400)
    result=compose(dict(output_dir=config['output_dir'],alignment=config['alignment'],replay=True,
                        duration=config['duration'],shots=shots,captions=copy.deepcopy(config['captions'])))
    if result['captions'] != config['captions']:raise ValueError('Source cleanup must preserve our captions')
    result.update(clips=clips,source_cleanup=config['plan'])
    return result


def restore_source(config):
    """Restore reviewed native donor intervals without moving any speech clock."""
    import cv2
    from factory.media_pipeline import compose, extract_crop, make_clean, probe, validate_timeline
    from factory.media_background import style_captions
    root = Path(config['composition']); assets = root/'assets'
    info = next(s for s in probe(Path(config['source']))['streams'] if s['codec_type']=='video')
    if (info['width'], info['height']) != (1080, 1920):
        raise ValueError('Native restoration requires the reviewed 1080x1920 donor')
    shots = copy.deepcopy(config['shots']); caps = copy.deepcopy(config['captions'])
    clips = copy.deepcopy(config['clips']); plan = config['plan']
    changed = set()
    for edit in plan['shots']:
        shot = next(s for s in shots if s['id']==edit['id'])
        if shot['mode'] != 'A':
            raise ValueError('Only specified missing visuals can be restored')
        shot.update(mode='V', source_start=edit['source_start'], source_end=edit['source_end'],
                    caption_y=plan['caption_y'], caption_h=150, source_review_times=edit['review_times'])
        changed.add(shot['id'])
        crop = dict(shot_index=shot['plan_index'], x=0, y=0, width=1080, height=1920,
                    preserves_action=edit['reason'], excluded_host_captions='No source presenter; harmless source text retained.',
                    freeze_frame=None, scene=dict(background_frame=round(edit['source_start']*30),
                    background_rect=[0,0,1080,1920], picture_xywh=[0,0,1080,1920], feather_y=[0,0],
                    rationale='Unchanged complete source canvas; no synthesized background or erased text.',
                    background_mode='native_canvas', caption_band=None))
        target = root/f"restored-{shot['id']}.mp4"
        extract_crop(dict(source=config['source'], crop=crop, target=str(target),
                          source_start=edit['source_start'], source_end=edit['source_end']))
        capture = cv2.VideoCapture(str(target))
        ok, frame = capture.read(); capture.release()
        if not ok: raise ValueError('Restored source cannot be decoded')
        background = root/f"restored-{shot['id']}.png"
        if not cv2.imwrite(str(background), frame): raise ValueError('Cannot save source provenance')
        clips.append(dict(shot_index=shot['plan_index'], crop=crop, path=str(target),
                          background_path=str(background), background_video_path=str(target)))
    for cap in caps:
        overlapping = [s for s in shots if cap['start']<s['end'] and cap['end']>s['start']]
        affected = [s for s in overlapping if s['id'] in changed]
        if affected:
            if any(s['id'] not in changed for s in overlapping):
                raise ValueError('Caption crosses a restored/unchanged layout boundary')
            cap.update(mode='V', y=plan['caption_y'], h=150)
    validate_timeline(shots, round(config['duration']*30))
    make_clean({'clips':clips,'require_scene':True}, shots, assets)
    # S intervals and their source pixels are untouched; reuse the existing matte.
    style_captions(assets/'donor-clean.mp4', [c for c in caps if c['shot'] in changed])
    result = compose(dict(output_dir=config['output_dir'], alignment=config['alignment'], replay=True,
                          duration=config['duration'], shots=shots, captions=caps))
    if [(c['text'],c['start'],c['end']) for c in result['captions']] != [(c['text'],c['start'],c['end']) for c in config['captions']]:
        raise ValueError('Source restoration must preserve the existing caption text and timing')
    result.update(clips=clips, restored_shots=sorted(changed), source_restoration=plan)
    return result


def revise(config):
    from factory.media_pipeline import compose, make_clean, validate_timeline, probe
    from factory.media_background import style_captions, panel_geometry
    from PIL import ImageFont
    root = Path(config['composition']); assets = root/'assets'
    shots = copy.deepcopy(config['shots']); caps = copy.deepcopy(config['captions'])
    plan = config['plan']; clips = copy.deepcopy(config['clips'])
    for edit in plan['shots']:
        shot = next(s for s in shots if s['id'] == edit['id'])
        old_mode=shot['mode']
        clip = next((c for c in clips if c['shot_index'] == shot['plan_index']), None)
        if not clip: raise ValueError('Нет отдельного подготовленного клипа для правки этой вставки.')
        if not clip.get('background_path') or not clip.get('crop',{}).get('scene'):
            raise ValueError('Для изменения вставки сначала требуется проверенный фон из исходной сцены донора.')
        if edit.get('caption_masks'):
            cleanup_clip(clip,shot,edit['caption_masks'],root)
        inset = [edit['inset_'+k] for k in ('left','top','right','bottom')]
        if any(inset):
            info = next(s for s in probe(Path(clip['path']))['streams'] if s['codec_type']=='video')
            w,h = info['width'],info['height']; x,y = int(w*inset[0])//2*2,int(h*inset[1])//2*2
            cw,ch = int(w*(1-inset[0]-inset[2]))//2*2,int(h*(1-inset[1]-inset[3]))//2*2
            if cw<160 or ch<120: raise ValueError('Вставка станет слишком мелкой после кадрирования.')
            target = root/f'revision-crop-{shot["id"]}.mp4'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-i',clip['path'],'-vf',f'crop={cw}:{ch}:{x}:{y}',
                '-an','-c:v','libx264','-crf','14','-preset','fast','-y',str(target)],check=True,timeout=240)
            clip['path'] = str(target)
            crop=clip['crop']
            crop.update(x=crop['x']+round(x*crop['width']/w),y=crop['y']+round(y*crop['height']/h),
                        width=round(cw*crop['width']/w),height=round(ch*crop['height']/h))
        if edit['mode'] is not None:
            shot['mode'] = edit['mode']; shot['caption_y'] = {'A':1300,'V':1410,'S':874}[edit['mode']]
            shot['caption_h'] = 96 if edit['mode']=='S' else 150
            for cap in caps:
                if cap['start'] < shot['end'] and cap['end'] > shot['start']:
                    if cap['start'] < shot['start']-1e-6 or cap['end'] > shot['end']+1e-6:
                        raise ValueError('Титр пересекает границу сцены; сначала уточните компоновку без смены режима.')
                    cap.update(mode=shot['mode'], y=shot['caption_y'], h=shot['caption_h'])
                    if shot['mode']=='S':cap['font_size']=min(cap['font_size'],84)
                    if shot['mode']=='A':cap.update(ink='light',outlined=False)
        if any(inset) or (edit['mode'] is not None and edit['mode']!=old_mode):
            info=next(s for s in probe(Path(clip['path']))['streams'] if s['codec_type']=='video')
            clip['crop']['scene']['picture_xywh']=panel_geometry(info['width'],info['height'],shot['mode'])
            clip['crop']['scene']['feather_y']=[0,0]
        clip['mode']=shot['mode']
    validate_timeline(shots, round(config['duration']*30))
    refresh_background = bool(config.get('refresh_background'))
    if plan['shots'] or refresh_background:
        make_clean({'clips':clips,'require_scene':True}, shots, assets)
        subprocess.run(['/srv/video-factory/projects/stage5/venv/bin/python',str(Path(__file__).with_name('media_matte.py')),
            '--input',str(assets/'avatar-iii.mp4'),'--output',str(assets/'avatar-rounded-scene.mp4'),
            '--backdrop',str(assets/'donor-clean.mp4'),'--overwrite'],check=True,timeout=2400)
    for edit in plan['captions']:
        cap = caps[edit['index']]
        for field in ('text','font_size','y'):
            if edit[field] is not None: cap[field] = edit[field]
        font = ImageFont.truetype(str(assets/'Manrope.ttf'), cap['font_size'])
        if font.getlength(cap['text'])>948 or cap['font_size']*1.08>cap['h']:
            raise ValueError('Титр не помещается. Уменьшите размер или уточните текст.')
    # Reassess the actual new background; unrelated caption styling stays unchanged.
    affected = {e['index'] for e in plan['captions']}
    affected |= {i for i,c in enumerate(caps) if any(c['start']<s['end'] and c['end']>s['start'] for s in shots if s['id'] in {e['id'] for e in plan['shots']})}
    if refresh_background: affected.update(i for i,c in enumerate(caps) if c['mode']!='A')
    changed = [caps[i] for i in sorted(affected)]
    style_captions(assets/'donor-clean.mp4', changed)
    for edit in plan['captions']:
        if edit['outline'] is True: caps[edit['index']]['outlined'] = True
        # A required contrast stroke cannot be removed by a textual request.
    result = compose({'output_dir':config['output_dir'], 'alignment':config['alignment'], 'replay':True,
        'duration':config['duration'], 'shots':shots, 'captions':caps})
    if not refresh_background and result['shots']==config['shots'] and result['captions']==config['captions'] and not any(any(e[k] for k in e if k.startswith('inset_')) for e in plan['shots']):
        raise ValueError('Правка не меняет результат. Уточните замечание.')
    result['clips'] = clips
    if refresh_background: result['background_repair'] = 'donor-texture-v1'
    return result
