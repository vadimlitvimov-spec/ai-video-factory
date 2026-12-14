"""Early B-roll + production captions + paid voice, without avatar processing or final rendering."""
import copy
import json
import math
import re
import shutil
import sys
from pathlib import Path

from review_flow import policy_hash, sample_times


def binding(ob, d):
    files = ['broll/renders/broll.mp4', 'broll/index.html', 'broll/render.json', 'broll/timing-resolved.json',
             'montage.json', 'voice/alignment.json', 'voice/narration.mp3', 'script/script.json', 'job.json']
    return ob.digest({'version': 1, 'rules': policy_hash(),
                      'inputs': {p: ob.sha(d / p) for p in files},
                      'code': {str(p): ob.sha(p) for p in [Path(__file__), ob.CODE / 'tools' / 'obr.py',
                                  ob.CODE / 'tools' / 'caption_frames.py', ob.CODE / 'tools' / 'review_flow.py',
                                  ob.FACTORY / 'media_pipeline.py', ob.FACTORY / 'media_background.py', ob.PROFILE]}})


def current(ob, d):
    record = ob.load(d / 'reviews' / 'preview.json', {})
    return record if record.get('binding') == binding(ob, d) and ob.cached_outputs(d, record) else None


def build(ob, d):
    cached = current(ob, d)
    if cached:
        return dict(cached, reused=True)
    sys.path.insert(0, str(ob.APP))
    from factory.media_pipeline import compose
    from PIL import Image, ImageDraw
    alignment = ob.load(d / 'voice' / 'alignment.json')
    if alignment['provenance']['audio_sha256'] != ob.sha(d / 'voice' / 'narration.mp3'):
        raise ob.Fail('Выравнивание относится к другому голосу: сначала obr align')
    render = ob.load(d / 'broll' / 'render.json')
    source = d / 'broll' / 'renders' / 'broll.mp4'
    if not render.get('voice_bound') or render.get('sha256') != ob.sha(source) or render.get('index_sha256') != ob.sha(d / 'broll' / 'index.html'):
        raise ob.Fail('Ранний просмотр требует свежий B-roll по реальному голосу: retime → broll-render')
    key = binding(ob, d)
    out = d / 'review' / 'preflight' / key[:16]
    comp = out / 'composition'
    assets = comp / 'assets'
    assets.mkdir(parents=True, exist_ok=True)
    ob.link_or_copy(source, assets / 'donor-clean.mp4')
    profile = ob.load(ob.PROFILE)['production']['accepted_replays']['zhilnikov-v2']
    for name in ('Manrope.ttf', 'gsap.min.js'):
        ref = profile['composition/assets/' + name]
        if ob.sha(ref['path']) != ref['sha256']:
            raise ob.Fail('Общий ресурс изменился: ' + name)
        shutil.copyfile(ref['path'], assets / name)
    # Real paid narration, same duration and normalization as assembly. No provider call.
    ob.checked(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(d / 'voice' / 'narration.mp3'),
                '-af', 'loudnorm=I=-15:TP=-1.5:LRA=11', '-ar', '48000', '-ac', '2', '-y',
                str(assets / 'narration-master.wav')], out, 300, d / 'logs' / 'preview-voice.log')
    duration = alignment['provenance']['duration']
    shots, captions, fit = ob.caption_timeline(d, alignment, assets / 'Manrope.ttf', source)
    composed = compose({'output_dir': str(out), 'alignment': str(d / 'voice' / 'alignment.json'),
                        'duration': duration, 'replay': True, 'shots': copy.deepcopy(shots),
                        'captions': copy.deepcopy(captions), 'script': ob.load(d / 'script' / 'script.json')})
    # Only the unavailable presenter layer is removed. Caption HTML/CSS and its timing stay byte-identical.
    for path in (comp / 'compositions').glob('*.html'):
        text = path.read_text(encoding='utf-8')
        text = re.sub(r'<video\b[^>]*\bid="chapter\d+-av\d+"[^>]*></video>', '', text)
        path.write_text(text, encoding='utf-8')
    timing = ob.load(d / 'broll' / 'timing-resolved.json')
    samples = sample_times(timing, composed['captions'])
    times = sorted({t for values in samples.values() for t in values})
    if len(times) > 360:
        raise ob.Fail('Ранний просмотр требует больше 360 кадров; материал не урезан молча. Проверь дубли marks.')
    hf = ['npx', '--yes', 'hyperframes@' + ob.hf_version(d)]
    ob.checked(hf + ['lint'], comp, 120, d / 'logs' / 'preview-lint.log', env=ob.media_env())
    layout_times = [times[int(k*len(times)/min(10, len(times)))] for k in range(min(10, len(times)))]
    ob.checked(hf + ['inspect', '--at', ','.join(str(t) for t in layout_times)], comp, 180,
               d / 'logs' / 'preview-inspect.log', env=ob.media_env())
    # One decode pass, then the exact production caption markup on the real frame in Chromium.
    raw = out / 'raw'
    raw.mkdir(exist_ok=True)
    selection = '+'.join(f'eq(n,{round(t*30)})' for t in times)
    ob.checked(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(source), '-vf', f"select='{selection}'",
                '-fps_mode', 'vfr', '-q:v', '2', '-y', str(raw / 'frame-%04d.jpg')], out, 180,
               d / 'logs' / 'preview-decode.log')
    raw_frames = sorted(raw.glob('frame-*.jpg'))
    if len(raw_frames) != len(times):
        raise ob.Fail('Количество декодированных кадров раннего просмотра не совпало с планом')
    top_css = re.search(r'<style>(.*?)</style>', (comp/'index.html').read_text(), re.S)[1]
    chapter_css, caption_nodes = None, []
    chapters = list(dict.fromkeys(s['chapter'] for s in shots))
    for number, chapter in enumerate(chapters):
        markup = (comp/'compositions'/f'chapter{number:02}.html').read_text(encoding='utf-8')
        css = re.search(r'<style>(.*?)</style>', markup, re.S)[1]
        if chapter_css is not None and css != chapter_css:
            raise ob.Fail('Разные CSS титров по главам требуют отдельной обработки')
        chapter_css = css
        start = next(s['start'] for s in shots if s['chapter'] == chapter)
        for node in re.findall(r'<div\b[^>]*\bid="chapter\d+-cap\d+"[^>]*>.*?</div>', markup, re.S):
            at = float(re.search(r'data-start="([^"]+)"', node)[1]) + start
            length = float(re.search(r'data-duration="([^"]+)"', node)[1])
            caption_nodes.append((at, at+length, node))
    page = comp/'capture.html'
    page.write_text('<!doctype html><meta charset="utf-8"><style>'+top_css+chapter_css+
                    '</style><div id="root"><img id="backdrop" style="position:absolute;inset:0;width:1080px;height:1920px">'
                    '<div id="captions"></div></div>', encoding='utf-8')
    frames = {t: out/f'frame-{round(t*30):05}.jpg' for t in times}
    manifest = {'page': str(page), 'geometry': str(out/'caption-geometry.json'), 'frames': [
        {'time': t, 'source': str(raw_frames[n]), 'target': str(frames[t]),
         'html': ''.join(node for at, end, node in caption_nodes if at <= t+1e-8 < end)} for n, t in enumerate(times)]}
    ob.dump(out/'capture.json', manifest)
    ob.checked([ob.FACTORY_PY, str(ob.CODE/'tools/caption_frames.py'), str(out/'capture.json')], out, 180,
               d/'logs/preview-captions.log', env=dict(ob.media_env(), PLAYWRIGHT_BROWSERS_PATH=ob.BROWSERS))
    sheets, sheet_of = [], {}
    per_sheet = 6 if len(times) <= 180 else 12
    columns = 3 if per_sheet == 6 else 4
    mode_at = lambda t: next((s['mode'] for s in shots if s['start'] <= t < s['end']), '?')
    for offset in range(0, len(times), per_sheet):
        page = Image.new('RGB', (columns*540, (per_sheet//columns)*1000), '#eeeeee')
        draw = ImageDraw.Draw(page)
        path = out / f'sheet-{offset//per_sheet+1:02}.jpg'
        for n, t in enumerate(times[offset:offset+per_sheet]):
            x, y = n % columns * 540, n // columns * 1000
            with Image.open(frames[t]) as im:
                page.paste(im.resize((540, 960)), (x, y+40))
            sid = next(s for s, row in timing['scenes'].items() if row['start'] <= t < row['end'])
            draw.text((x+10, y+10), f'{sid} / {t:.3f}s / {mode_at(t)}', fill='black')
            sheet_of[t] = str(path.relative_to(d))
        page.save(path, quality=87)
        sheets.append(str(path.relative_to(d)))
    entries = []
    for sid, values in samples.items():
        scene = timing['scenes'][sid]
        entries.append({'id': sid, 'scene': sid, 'files': [str(frames[t].relative_to(d)) for t in values],
                        'read_sheets': list(dict.fromkeys(sheet_of[t] for t in values)),
                        'context': {'times': values, 'scene': scene, 'modes': [mode_at(t) for t in values],
                                    'captions': [c for c in composed['captions'] if c['start'] < scene['end'] and c['end'] > scene['start']]}})
    lines = ['# B-roll + настоящие титры и голос до сборки', '',
             'Титры и тайминги: общий генератор финальной сборки. В композиции играет оплаченный голос.',
             'Аватара, маски S, музыки/SFX и финальных акцентов здесь нет. Они остаются предметом финального QA.', '',
             'A: в финале эту графику закрывает полноэкранный ведущий; её отсутствие или вид под ним не дефект. S: нижнюю часть закрывает панель ведущего.', '',
             '| сцена | проверяемые секунды | обзорные листы |', '|---|---|---|']
    lines += [f"| {e['scene']} | {e['context']['times']} | {', '.join(e['read_sheets'])} |" for e in entries]
    index = out / 'index.md'
    index.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    outputs = [index, out/'caption-geometry.json', *frames.values(), *(d / s for s in sheets), comp / 'index.html', comp / 'captions.json',
               *(comp / 'compositions').glob('*.html'), assets / 'Manrope.ttf', assets / 'gsap.min.js', assets / 'narration-master.wav']
    result = {'binding': key, 'broll_sha256': render['sha256'], 'rules': policy_hash(),
              'composition': str(comp.relative_to(d)), 'index': str(index.relative_to(d)), 'sheets': sheets,
              'captions': str((comp / 'captions.json').relative_to(d)), 'entries': entries, 'frames': len(times),
              'captions_fit': fit, 'reused': False,
              'output_sha256': {str(p.relative_to(d)): ob.sha(p) for p in outputs}}
    ob.dump(d / 'reviews' / 'preview.json', result)
    ob.event(d, 'preview', frames=len(times), sheets=len(sheets))
    return result
