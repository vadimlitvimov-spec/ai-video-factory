"""An order whose whole B-roll is made by one Claude agent working by the skill audio-to-broll.

Owner 2026-11-01 after the cleanyourtv trial («да делай потому что вышло хорошо»): scriptwriter (GPT) → voice → the presenter's
places → the graphics by the skill → the factory's ending, music, sounds, assembly. job.json → broll_skill: true turns it on for
one order; without it nothing here runs. Director and builders do not run in such an order. Stage names stay plan, graphics
and finish: the panel follows them (controlroom/own_broll/store.py).
"""
import json
import os
import re
import shutil
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path

CODE = Path('/opt/video-factory-own-broll')
SKILL = CODE / 'skills' / 'audio-to-broll'
SCRIPTS = SKILL / 'scripts'
STUDIO = Path('/srv/video-factory/skill-studio')
STUDIO_LINKS = ('node_modules', 'src', 'public', '.whisper', 'package.json', 'tsconfig.json', 'remotion.config.ts', 'stills.mjs', 'out')
KIT = ['ui.tsx', 'motion.tsx', 'acts.tsx', 'logos.tsx', 'screens.tsx', 'sfx.tsx', 'real.tsx', 'brands.ts', 'zones.tsx']
ASSETS = ['screens', 'clips', 'pages', 'github', 'logos', 'chat']
PROGRESS_LIMIT = 6 * 3600
SKILL_MODEL, SKILL_EFFORT = 'claude-opus-5-5', 'xhigh'   # owner 03.12: graphics on Gemini 4 Neon xhigh (trial test-20261203-creator-delta-xhigh)
NEON_PIPELINE = False  # owner 04.12 («закрепляем её на постоянной основе»): pure audio-to-broll skill xhigh
HOLD = 4   # frames: the ending starts on an empty background, the factory's pixel gate reads such a frame as blank

# one video at a time per order, shell only through the skill's own scripts
ALLOWED = [f'Read(/{STUDIO}/**)', f'Read(/{SKILL}/**)', 'Glob', 'Grep', f'Edit(/{STUDIO}/videos/**)', f'Write(/{STUDIO}/videos/**)',
           'WebSearch', 'WebFetch', 'Bash(npx tsc:*)',
           *[f'Bash(bash {SCRIPTS}/{s}:*)' for s in ('stills.sh', 'stills_big.sh', 'fetch.sh', 'order_render.sh')]]
TOOLS = ['Read', 'Write', 'Edit', 'Glob', 'Grep', 'Bash', 'WebSearch', 'WebFetch']


# Owner 2026-11-07 («да на одном заказе на завтра который на алису через коллегу 1», after the pixel-props trial): the props of
# the cartoon scenes are drawn by GPT (Codex image generation) in our crab's style; the world (white sheet, dot grid) and
# CrabRig stay ours («надо элементы отдельные чисто генерировать а не весь кадр»). Only for job.json → gpt_props: true.
PROPS = CODE / 'tools' / 'props'
PROPS_ALLOWED = [f'Bash(bash {PROPS}/props.sh:*)']
PROPS_RULES = """

Проба владельца на этом заказе: реквизит мультик-сцен рисует GPT картинками, а не ты кодом. Мир остаётся нашим: белый лист с точечной сеткой, подписи, краб CrabRig.
1. После раскадровки составь список предметов в файле videos/SLUG/props.txt, по строке на предмет: «имя.png — что нарисовать». Имя пиши латиницей. Нужно 6–14 предметов: всё, что в мультик-сценах ты нарисовал бы кодом (мебель, стойки, техника, еда, бумаги, инструменты, здания, транспорт, коробки, деньги и т. п.). Описание конкретное: что это, вид (спереди, сбоку, сверху, изометрия), состояние (открыт, пустой, что внутри), основной цвет.
2. Запусти: bash /opt/video-factory-own-broll/tools/props/props.sh SLUG props.txt — это 5–10 минут. Готовые картинки лягут в videos/SLUG/public/kit/, обзор всех — в public/kit/_обзор.png, открой его через Read. Если предмет не вышел или вышел плохо, можно один раз повторить эти строки отдельным списком с флагом --redo. Всего не больше трёх запусков на заказ.
3. Нельзя заказывать у GPT: краба и других персонажей (краб — CrabRig), фон или комнату на весь кадр, интерфейсы и логотипы настоящих продуктов (они берутся из материалов заказа и kit), текст и цифры (их пиши кодом поверх).
4. В сцене ставь так: import {Prop, Floor} from './kit/props'; <Prop src="cup.png" x={…} y={…} w={…} />. У предмета белая обводка и мягкая тень, как у краба. Под стоящим предметом ставь <Floor x={центр} y={линия пола} w={…} />. Предмет крупный, как главный предмет кадра. Предмет из набора не перерисовывай SVG-примитивами.
5. Движение делай кодом: падение, подпрыгивание, поворот, сжатие на ударе, полёт по дуге, появление по одному. Мелкие эффекты (пар, искры, крошки, пыль) рисуй квадратиками по сетке. Краб взаимодействует с предметами: несёт, толкает, прыгает на них.
6. Настоящие материалы заказа (экраны, страницы, клипы) по-прежнему идут первыми. GPT нужен только для того, что ты раньше рисовал бы кодом с нуля; это правило для этого заказа важнее строк скила «реквизит рисуй с нуля»."""


def props_on(run):
    return bool((run.load('job.json', {}) or {}).get('gpt_props'))


def enabled(run):
    return bool((run.load('job.json', {}) or {}).get('broll_skill'))


def extra(props=False, work=None, slug=None):
    if work and slug:
        allow = [f'Read({STUDIO}/**)', f'Read({work}/**)', f'Read({SKILL}/**)', 'Glob', 'Grep',
                 f'Edit({work}/videos/{slug}/**)', f'Write({work}/videos/{slug}/**)',
                 f'Edit({STUDIO}/videos/{slug}/**)', f'Write({STUDIO}/videos/{slug}/**)',
                 'WebSearch', 'WebFetch', 'Bash(npx tsc:*)',
                 *[f'Bash(bash {SCRIPTS}/{s}:*)' for s in ('stills.sh', 'stills_big.sh', 'fetch.sh', 'order_render.sh')]]
    else:
        allow = ALLOWED
    return {'tools': TOOLS, 'allowed': allow + (PROPS_ALLOWED if props else []), 'model': SKILL_MODEL, 'effort': SKILL_EFFORT,
            'env': {'BROLL_STUDIO': str(STUDIO), 'BASH_DEFAULT_TIMEOUT_MS': '900000', 'BASH_MAX_TIMEOUT_MS': '1200000'}}


# ---------- the presenter's places ----------

MONTAGE_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['rows'], 'properties': {'rows': {
    'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['chapter', 'mode', 'anchor', 'reason'],
                               'properties': {'chapter': {'type': 'string'}, 'mode': {'type': 'string', 'enum': ['V', 'A']},
                                              'anchor': {'type': 'string'}, 'reason': {'type': 'string'}}}}}}

# Owner 2026-11-02 («да, убирай»): no 50/50 (S) and no presenter before PRESENTER_FROM s of the ×1.15 copy, as lite.py
PRESENTER_FROM = 10.0
# Owner 2026-11-06 («давай сделаем чтобы у нас была всего одна вставка с ведущей и то под конец ролика»; YouTube 02–03.11:
# each switch B-roll → presenter ×1.5–1.8 loss for ~3 s, cuts inside B-roll cost nothing): one presenter insert, late.
PRESENTER_INSERTS = 1
PRESENTER_AT = 0.6     # share of the voice before which there is no presenter
PRESENTER_MAX = 3.5    # s of voice one insert lasts at most (≈ 3 s of the ×1.15 copy)

MONTAGE_RULES = """Ты расставляешь ведущую в коротком вертикальном ролике. Режимы:
V — только графика на весь кадр. A — ведущая на весь кадр. Режима 50/50 (графика сверху, ведущая снизу) нет: на нём зрители уходят быстрее, чем на чистой графике.

Как выбирать:
- Ведущая (A) — ровно ОДНА вставка на весь ролик, 1,5–3 с, под конец: она начинается не раньше 60 % речи по таймингам голоса и стоит перед концовкой — лучше всего на финальной фразе перед призывом (сильный довод попробовать, личное «попробуй сам»). Владелец 06.11: на каждой смене графики на ведущую зрители уходят в 1,5–1,8 раза быстрее, а склейки внутри графики ничего не стоят.
- Всё остальное — V: продукт, страница, история, мультик, факт, шаг, а также связки и причины своими словами.
- Глава концовки — один отрезок V, он идёт последним.

Смена режима только на начале фразы. anchor — первые 2–3 слова фразы дословно из текста главы, как написаны. У самой первой строки anchor пустой. Строки идут в порядке речи, chapter — id главы.
Ответь JSON по схеме, reason — несколько слов зачем."""


def norm(s):
    return re.sub(r'[^\w]+', ' ', s.lower().replace('ё', 'е')).strip()


def montage_errors(run, rows):
    beats = {b.get('id') or b.get('chapter'): norm(b['spoken_text']) for b in run.load('script/script.json')['beats']}
    errs, last, pos = [], list(beats)[-1], {}
    if not rows or rows[0]['anchor'] or rows[-1]['chapter'] != last or rows[-1]['mode'] != 'V':
        errs.append('первая строка без anchor, последняя строка — глава концовки в режиме V')
    for i, r in enumerate(rows):
        if r['chapter'] not in beats:
            errs.append(f'{r["chapter"]}: такой главы нет, главы: {", ".join(beats)}')
            continue
        if r['anchor']:
            at = beats[r['chapter']].find(norm(r['anchor']), pos.get(r['chapter'], 0))
            if at < 0:
                errs.append(f'«{r["anchor"]}» нет в главе {r["chapter"]} после прошлой смены')
            pos[r['chapter']] = max(at, 0) + 1
        elif i:
            errs.append(f'строка {i + 1}: нужен anchor')
    if errs:
        return errs
    import obr as O
    if any(r['mode'] not in ('V', 'A') for r in rows):
        errs.append('режимы только V и A: 50/50 (S) больше не ставим')
    inserts = sum(1 for i, r in enumerate(rows) if r['mode'] == 'A' and (i == 0 or rows[i - 1]['mode'] != 'A'))
    if inserts != PRESENTER_INSERTS:
        errs.append(f'ведущая — ровно одна вставка A (1,5–3 с) под конец ролика (владелец 06.11), сейчас вставок {inserts}: '
                    + ('поставь её на финальную фразу перед концовкой' if not inserts else
                       'оставь одну, ближе к концу, остальные сделай V'))
    try:
        starts = O.resolve(run.d, [{}] + [{'anchor': r['anchor']} for r in rows[1:]])[0]
    except O.Fail as e:
        return errs + [f'якоря не найти в речи: {e}']
    total = voice_end(run)
    for r, t, e in zip(rows, starts, starts[1:] + [total]):
        if r['mode'] == 'V':
            continue
        if t < max(PRESENTER_FROM * O.DELIVERY_SPEED, PRESENTER_AT * total):
            errs.append(f'ведущая на «{r["anchor"] or "начале"}» — {t:.1f} с голоса из {total:.1f}: вставка ведущей только под '
                        f'конец, не раньше {PRESENTER_AT * total:.1f} с ({PRESENTER_AT:.0%} речи), лучше финальная фраза перед '
                        'концовкой')
        if e - t > PRESENTER_MAX:
            errs.append(f'вставка ведущей на «{r["anchor"]}» длится {e - t:.1f} с голоса, нужно не больше {PRESENTER_MAX:g} с: '
                        'поставь её на более короткую фразу или раньше верни V')
    return errs


def voice_end(run):
    """The last word's end in voice/words.txt (number, start, end, word; the voice clock ×1.0)."""
    for line in reversed((run.d / 'voice' / 'words.txt').read_text(encoding='utf-8').splitlines()):
        parts = line.split('\t')
        if len(parts) >= 4:
            try:
                return float(parts[2])
            except ValueError:
                continue
    raise RuntimeError('voice/words.txt без слов')


def plan(run):
    """script/lite-plan.json: one scene per block of the montage, the picture comes from the skill."""
    if (run.d / 'script' / 'lite-plan.json').is_file():
        return
    run.log('stage', name='plan')
    import skill_heroine as H   # 2026-11-23 скил + героиня сбоку: ведущей нет, все главы V (как у Сергея)
    if H.on(run) or no_presenter(run):   # владелец 25.11, путь Сергея: job.json presenter false — без ведущей
        rows, errs = H.montage_rows(run), []
    prompt = (MONTAGE_RULES + run.block('Главы и текст', json.dumps(
        [{'id': b.get('id') or b.get('chapter'), 'text': b['spoken_text']} for b in run.load('script/script.json')['beats']],
        ensure_ascii=False, indent=1)) + run.block('Тайминги слов: номер, начало, конец, слово', run.read(run.d / 'voice' / 'words.txt')))
    for attempt in range(1, 4) if not (H.on(run) or no_presenter(run)) else ():
        rows = json.loads(re.search(r'\{.*\}', run.agent(f'director-montage-{attempt}', prompt, schema=MONTAGE_SCHEMA, timeout=1200), re.S).group())['rows']
        errs = montage_errors(run, rows)
        if not errs:
            break
        run.log('plan-check', round=attempt, errors=errs[:12])
        prompt += run.block('Прошлый ответ не прошёл проверку, исправь', '\n'.join(errs))
    if errs:
        raise RuntimeError('места ведущей: ' + '; '.join(errs)[:500])
    last = rows[-1]['chapter']
    scenes = [{'id': f'E{i:02d}', 'chapter': r['chapter'], 'anchor': r['anchor'], 'mode': r['mode'],
               'sample': 'cta' if r['chapter'] == last else '' if r['mode'] == 'A' else 'skill', 'donor': '', 'show': r['reason'],
               'adapt': '', 'clips': [], 'shots': [], 'events': [], 'fx': [],
               'crab': {'motion': 'none', 'box': [850, 1270, 1070, 1550], 'zone': 'скрыт', 'note': ''},
               'venue': 'cta' if r['chapter'] == last else 'presenter' if r['mode'] == 'A' else 'app'}
              for i, r in enumerate(rows, 1)]
    data = {'idea': 'Графика по скилу audio-to-broll', 'story': {'app': 'скил', 'items': []}, 'scenes': scenes, 'montage': rows}
    (run.d / 'script' / 'lite-plan.json').write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    run.log('plan-done', scenes=len(scenes), errors=[])


def no_presenter(run):
    """владелец 25.11, путь Сергея (как у Сергея, make_overlay набор 4): job.json → presenter: false — ролик без ведущей и аватара."""
    return (run.load('job.json', {}) or {}).get('presenter') is False


OPENING_V2_FROM = '2026-12-05T18:50:00+00:00'


NO_PRESENTER_RULES = ('\n\nВедущей и аватара в этом ролике нет: весь ролик — твоя графика, все главы в segments.ts — V. '
                      'Весь кадр: x 80–1000, важное в y 440–1600. Режимов S и A здесь нет — правила про место ведущей '
                      'из ORDER.md к этому заказу не относятся. В 0–3 с без заглушек «ПУСТО», без веера иконок и без '
                      'штампов «БЕСПЛАТНО/$0»; до 10.00 с — НИ ОДНОГО окна (только мультик-истории, без звёздных трофеев). '
                      'Окна — не больше 30 % времени ролика (и только с 10.00 с), мультик-истории — не меньше 60 %.')


# ---------- the agent's workplace ----------

def video_dir(run):
    return STUDIO / 'videos' / run.slug


def _own(path):
    if os.geteuid() == 0:
        import pwd
        u = pwd.getpwnam('factory')
        try:
            os.chown(path, u.pw_uid, u.pw_gid)
        except OSError:
            pass


def work_dir(run):
    return STUDIO / '.work' / run.slug


def _ensure_link(link, target):
    if link.is_symlink():
        if os.readlink(link) == str(target):
            return
        link.unlink()
    elif link.exists():
        return
    link.symlink_to(target)


def prepare_work(run):
    w = work_dir(run)
    (STUDIO / '.work').mkdir(exist_ok=True)
    _own(STUDIO / '.work')
    w.mkdir(parents=True, exist_ok=True)
    _own(w)
    for name in STUDIO_LINKS:
        src = STUDIO / name
        if src.exists():
            _ensure_link(w / name, src)
    (w / 'videos').mkdir(exist_ok=True)
    _own(w / 'videos')
    _ensure_link(w / 'videos' / run.slug, video_dir(run))
    return w


def agents_md(work=None):
    text = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
    text = re.sub(r'\A---\n.*?\n---\n', '', text, flags=re.S).replace('~/.claude/skills/audio-to-broll', str(SKILL))
    target = (work or STUDIO) / 'AGENTS.md'
    target.write_text(text + '\n' + (SKILL / 'ORDER.md').read_text(encoding='utf-8'), encoding='utf-8')
    _own(target)


def ending_by_factory(run):
    import skill_heroine as H
    if H.on(run):   # 2026-11-23: концовка — финал «Студии», цех подклеивает её сам
        return True
    import gift_cta
    p = gift_cta.plan(run.d)
    said = ((run.load('script/script.json', {}).get('beats') or [{}])[-1].get('spoken_text') or '').strip()
    return bool(p) and said in gift_cta.said_lines(p)


def prepare(run, by_factory):
    v = video_dir(run)
    if not (v / 'index.ts').is_file():
        (v / 'kit').mkdir(parents=True, exist_ok=True)
        (v / 'order').mkdir(exist_ok=True)
        (v / 'public' / 'assets' / 'order').mkdir(parents=True, exist_ok=True)
        kit = KIT if neon_pipeline_on(run) else [f for f in KIT if f != 'craft.tsx']
        for f in kit:
            shutil.copy2(STUDIO / 'src' / f, v / 'kit' / f)
        for f in ('sfx', 'crabs'):
            shutil.copytree(STUDIO / 'public' / f, v / 'public' / f, dirs_exist_ok=True)
        for f in ASSETS:
            src = run.d / 'broll' / 'assets' / f
            if src.is_dir():
                shutil.copytree(src, v / 'public' / 'assets' / 'order' / f, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns('*-marked.png', '*.prev-*', '*.ico', '*.ICO', '*.icns', '*.ICNS'))
        for f in ('script/narration.txt', 'script/script.json', 'script/sources.md', 'script/assets.md'):
            if (run.d / f).is_file():
                shutil.copy2(run.d / f, v / 'order' / Path(f).name)
        shutil.copy2(run.d / 'voice' / 'words.txt', v / 'words.txt')
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(run.d / 'voice' / 'narration.mp3'), '-ac', '2', '-ar', '48000',
                        '-c:a', 'pcm_s16le', str(v / 'public' / 'vo.wav')], check=True)
        total = run.load('broll/timing-resolved.json')['total']
        frames = int(total * 30) + 1
        (v / 'tsconfig.json').write_text('{"extends": "../../tsconfig.json", "include": ["./"]}\n')
        (v / 'index.ts').write_text("import {registerRoot} from 'remotion';\nimport {Root} from './Root';\nregisterRoot(Root);\n")
        (v / 'Root.tsx').write_text(ROOT.replace('SLUG', run.slug), encoding='utf-8')
        (v / 'Video.tsx').write_text(VIDEO.replace('FRAMES', str(frames)), encoding='utf-8')
        (v / 'раскадровка.md').write_text('# Раскадровка\n', encoding='utf-8')
        if str((run.load('job.json', {}) or {}).get('created_at') or '') >= OPENING_V2_FROM:
            mark = v / '.opening_v2'
            mark.write_text(OPENING_V2_FROM + '\n', encoding='utf-8')
            _own(mark)
        subprocess.run([str(STUDIO / '.whisper' / 'bin' / 'python'), '-I', str(SCRIPTS / 'etalon.py'), 'init', run.slug], check=True,
                       env={**os.environ, 'BROLL_STUDIO': str(STUDIO)}, stdout=subprocess.DEVNULL)
    segs = run.load('broll/segments.json')
    # 2026-11-01 (net-20261101-creator-beta-video): broll/segments.json holds the voice clock (6.083), the assembly cuts on
    # the frame grid (obr.build_shots: round(t * 30) → frame 182 = 6.067). A scene written from 6.083 starts on frame 183,
    # so the first full-screen frame after the presenter was the empty white page and the final pixel gate stopped the
    # order. The skill gets each switch half a frame before the assembly's cut: a scene started there, even rounded to
    # 0.01 s, is on the same frame as the cut.
    for i, seg in enumerate(segs):
        for k in ('start', 'end'):
            if not (k == 'end' and i == len(segs) - 1):
                f = round(seg[k] * 30)
                seg[k] = round((f - 0.5) / 30, 3) if f else 0.0
    if by_factory:
        segs[-1]['ending'] = True
    (v / 'segments.json').write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding='utf-8')
    plain = [{k: s[k] for k in ('mode', 'start', 'end')} for s in segs]
    plain[-1]['end'] += 1
    (v / 'segments.ts').write_text('// Presenter plan of the order, voice clock.\nexport const SEGMENTS = ' + json.dumps(plain) + ';\n', encoding='utf-8')
    if props_on(run):
        shutil.copy2(PROPS / 'props_kit.tsx', v / 'kit' / 'props.tsx')
    import skill_heroine as H   # 2026-11-23 скил + героиня сбоку
    if H.on(run):
        tr = run.load('broll/timing-resolved.json')
        last = run.load('script/lite-plan.json')['scenes'][-1]['id']
        run.log('skill-heroine', **H.prepare(run, v, tr['scenes'][last]['start']))
    work = prepare_work(run)
    agents_md(work)


ROOT = """import React from 'react';
import {Composition} from 'remotion';
import {Video, DURATION} from './Video';

export const Root: React.FC = () => (
	<Composition id="SLUG" component={Video} width={1080} height={1920} fps={30} durationInFrames={DURATION} defaultProps={{voice: true, sfx: true, guides: true}} />
);
"""

VIDEO = """import React from 'react';
import {AbsoluteFill, Audio, staticFile} from 'remotion';
import {SANS} from './kit/ui';
import {AvatarGuide} from './kit/zones';

// Word timings: ./words.txt, presenter: ./segments.ts. Scenes go to ./scenes*.tsx, sounds to ./sfx.json.
export const DURATION = FRAMES; // frames @30fps

export const Video: React.FC<{voice?: boolean; sfx?: boolean; guides?: boolean}> = ({voice = true, guides = true}) => (
	<AbsoluteFill style={{background: '#FFFFFF', fontFamily: SANS, overflow: 'hidden'}}>
		{/* сцены */}
		{voice ? <Audio src={staticFile('vo.wav')} /> : null}
		{!voice && guides ? <AvatarGuide /> : null}
	</AbsoluteFill>
);
"""


# ---------- the graphics ----------

# Owner 2026-12-03 («запусти ещё один ролик Spec Kit … он на 3 часа сегодня только без проверок»): job.json →
# skill_no_checks: true — the agent skips its own critique rounds and frame sheets (they are most of the cost and time);
# the factory's own check after the agent (checked(): render, zones, blank frames) stays.
NO_CHECKS_RULES = """

В этом заказе по слову владельца проверки не делаешь: круг критики (шаг 7) и второй круг пропусти, листы кадров (stills.sh, stills_big.sh) не снимай, файл критика.md не пиши. Сделай раскадровку и сцены сразу начисто, проверь типы одним npx tsc и один раз запусти order_render.sh. Если order_render.sh или tsc сообщили ошибку, исправь только её и запусти снова; без ошибки ничего не переделывай."""


def no_checks(run):
    return (run.load('job.json', {}) or {}).get('skill_no_checks') is True


def task(run, by_factory):
    start = run.load('broll/timing-resolved.json')['scenes']
    last = run.load('script/lite-plan.json')['scenes'][-1]['id']
    ending = (f'Концовку рисует цех: она начинается на {start[last]["start"]:.2f} с, после этого времени ничего не рисуй.'
              if by_factory else 'Концовка твоя: последняя глава, призыв по голосу.')
    return (f'Заказ: {run.slug}. Папка ролика: videos/{run.slug}. Сделай всю графику ролика по правилам из системного текста, '
            f'начиная с шага 3. {ending} Когда закончишь, ролик должен лежать в out/{run.slug}.mp4 после order_render.sh, а звуки в sfx.json.'
            + (PROPS_RULES.replace('SLUG', run.slug) if props_on(run) else '')
            + (__import__('skill_heroine').rules(run) if __import__('skill_heroine').on(run) else '')
            + (NO_PRESENTER_RULES if no_presenter(run) and not __import__('skill_heroine').on(run) else '')
            + (NO_CHECKS_RULES if no_checks(run) else ''))


def checked(run):
    v = video_dir(run)
    out = STUDIO / 'out' / f'{run.slug}.mp4'
    report = STUDIO / 'out' / f'{run.slug}.check.json'
    scenes = [p.stat().st_mtime for p in v.glob('*.tsx')] + [p.stat().st_mtime for p in v.glob('kit/*')]
    if not out.is_file() or out.stat().st_mtime < max(scenes):
        subprocess.run(['bash', str(SCRIPTS / 'order_render.sh'), run.slug], check=False, timeout=1500, cwd=str(STUDIO),
                       env={**os.environ, 'BROLL_STUDIO': str(STUDIO)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    problems = []
    if not out.is_file():
        return ['нет рендера: out/' + out.name + ', запусти order_render.sh и исправь ошибки']
    data = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else {}
    zones = data.get('zones') or {}
    if zones:
        problems.append('Ниже y 960 в режиме S что-то стоит на секундах: ' + ', '.join(sorted(zones, key=int)))
    if data.get('blank'):
        problems.append('Пустые кадры, цех такие не примет, секунды: ' + ', '.join(str(x) for x in data['blank'][:12]))
    if not (v / 'sfx.json').is_file():
        problems.append('Нет sfx.json')
    import skill_heroine as H
    if H.on(run):
        problems += H.check(v)
    return problems


def neon_pipeline_on(run):
    j = run.load('job.json', {}) or {}
    if j.get('neon_pipeline') is False:
        return False
    return bool(NEON_PIPELINE) and not no_checks(run)


def graphics(run):
    done = run.d / 'broll' / 'skill-done.json'
    if done.is_file():
        return
    run.log('stage', name='graphics')
    plan_data = run.load('script/lite-plan.json')
    run.groups = run.scene_groups(plan_data['scenes'])
    run.drop_copies()
    by_factory = ending_by_factory(run)
    prepare(run, by_factory)
    prompt, thread = task(run, by_factory), None
    import skill_heroine as H
    use_neon = neon_pipeline_on(run) and not H.on(run)
    if H.concepts_on(run):   # 2026-11-23 ночь: три замысла → судья → лучший (как «Студия» v2), он — в задание агента
        prompt += H.concept_stage(run, extra(props_on(run)))
    elif use_neon:
        import neon_director as ND
        saved_props = ND.director_stage(run, video_dir(run), extra(props_on(run)))
        prompt += ND.builder_rules(run.slug, saved_props)
    work = prepare_work(run)
    skill_cfg = extra(props_on(run), work=work, slug=run.slug)
    for attempt in range(3):
        run.agent('skill', prompt, cwd=str(work), timeout=PROGRESS_LIMIT, thread=thread, reuse_completed=True, claude_extra=skill_cfg)
        if attempt == 0 and use_neon:
            upgraded = video_dir(run) / 'critic-upgraded.json'
            if not upgraded.is_file():
                # Ensure first render + motion sheets exist before independent fresh-eyes critique
                m1 = STUDIO / 'out' / 'sheets' / f'{run.slug}-motion-1.jpg'
                if not m1.is_file():
                    checked(run)
                import neon_director as ND
                end_at = (run.load("broll/timing-resolved.json")["scenes"][plan_data["scenes"][-1]["id"]]["start"] if by_factory else None)
                if ND.critic_stage(run, video_dir(run), extra(props_on(run)), ending_at=end_at):
                    t_id = run.threads.get('skill')
                    run.agent('skill-upgrade', ND.upgrade_prompt(run.slug), cwd=str(work), timeout=PROGRESS_LIMIT,
                              thread=t_id, reuse_completed=True, claude_extra=skill_cfg)
                    if run.threads.get('skill-upgrade'):
                        run.threads['skill'] = run.threads['skill-upgrade']
                    upgraded.write_text(json.dumps({'ok': True}), encoding='utf-8')
        problems = checked(run)
        if not problems:
            done.write_text(json.dumps({'by_factory': by_factory}), encoding='utf-8')
            return
        run.log('skill-check', round=attempt + 1, problems=problems)
        thread, prompt = run.threads.get('skill'), 'Проверка цеха нашла брак, исправь и снова запусти order_render.sh:\n- ' + '\n- '.join(problems)
    raise RuntimeError('графика по скилу не прошла проверку: ' + '; '.join(problems)[:500])


# ---------- the ending, sounds and assembly ----------

def splice(run):
    """broll/renders/broll.mp4: the skill's picture, then the factory's ending from its own render of the same page."""
    import obr as O
    tr = run.load('broll/timing-resolved.json')
    plan_data = run.load('script/lite-plan.json')
    last = plan_data['scenes'][-1]
    row = dict(last, start=tr['scenes'][last['id']]['start'], end=tr['scenes'][last['id']]['end'])
    skill = STUDIO / 'out' / f'{run.slug}.mp4'
    renders = run.d / 'broll' / 'renders'
    renders.mkdir(exist_ok=True)
    work = renders / 'broll.partial.mp4'
    import skill_heroine as H
    if H.on(run):   # 2026-11-23: финал «Студии» на той же шкале голоса ×1.0
        run.obr('retime', run.slug)
        H.splice(run, skill, tr['total'], renders)
    elif run.load('broll/skill-done.json', {}).get('by_factory') and run.gift_scene([row], run.slug):
        run.obr('retime', run.slug)
        run.obr('hf', run.slug, 'lint', check=False)
        run.obr('broll-render', run.slug, timeout=5400)
        own = renders / 'broll-order.mp4'
        shutil.copy2(renders / 'broll.mp4', own)
        at, total = row['start'], tr['total']
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(skill), '-i', str(own), '-filter_complex',
                        f'[0:v]trim=0:{at},setpts=PTS-STARTPTS,fps=30[a];[1:v]trim={at + HOLD / 30}:{total + 0.2},setpts=PTS-STARTPTS,fps=30,tpad=start={HOLD}:start_mode=clone[b];[a][b]concat=n=2:v=1[v]',
                        '-map', '[v]', '-c:v', 'libx264', '-crf', '17', '-preset', 'medium', '-pix_fmt', 'yuv420p', '-r', '30', '-an', str(work)], check=True)
    else:
        run.obr('retime', run.slug)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(skill), '-an', '-c:v', 'copy', str(work)], check=True)
    info = O.video_info(work)
    work.replace(renders / 'broll.mp4')
    rec = {'sha256': O.sha(renders / 'broll.mp4'), 'index_sha256': O.sha(run.d / 'broll' / 'index.html'), **info, 'voice_bound': True,
           'rendered_at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'seconds': 0, 'source': 'skill audio-to-broll'}
    (run.d / 'broll' / 'render.json').write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')


def blank_guard(run):
    """The final pixel gate (media_pipeline.qa) stops an order on one uniform frame, after the whole assembly and render
    (2026-11-01: 35 min for one white frame at 6.07 s). The same measure runs on broll.mp4 before the assembly, on the
    assembly's own V blocks: a short run at a block edge takes the nearest picture of that block, any other stops now."""
    import obr as O
    renders = run.d / 'broll' / 'renders'
    video = renders / 'broll.mp4'
    total = O.video_info(video)['frames']
    shots = O.build_shots(run.d, run.load('montage.json'), total)
    wins = renders / 'blank-windows.json'
    wins.write_text(json.dumps([[x['start_frame'], x['end_frame']] for x in shots if x['mode'] == 'V']), encoding='utf-8')
    fix = renders / 'broll.fixed.mp4'
    out = subprocess.run([O.MEDIA_PY, '-I', str(Path(__file__).with_name('broll_blank.py')), str(video), str(wins), '--fix', str(fix)],
                         capture_output=True, text=True, timeout=1800)
    if out.returncode:
        raise RuntimeError('проверка пустых кадров B-roll: ' + (out.stderr or out.stdout)[-300:])
    res = json.loads(out.stdout.strip().splitlines()[-1])
    if res['left']:
        raise RuntimeError('B-roll: пустые кадры в режиме V, финальная проверка их не примет, секунды: '
                           + ', '.join(f'{k / 30:.2f}' for k in res['left'][:12]))
    if not res['fixed']:
        return
    fix.replace(video)
    rec = run.load('broll/render.json')
    rec.update(O.video_info(video), sha256=O.sha(video), blank_fixed=res['fixed'])
    (run.d / 'broll' / 'render.json').write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')
    run.log('blank-fix', frames=res['fixed'])


def sounds(run):
    """videos/<order>/sfx.json → broll/sfx.json; what breaks the pack's rules is dropped, the assembly's mix check does the rest."""
    import obr as O
    path = run.d / 'broll' / 'sfx.json'
    rows = json.loads((video_dir(run) / 'sfx.json').read_text(encoding='utf-8'))
    pack = O.load(O.SFX_PACK)['sounds']
    cues = [{'sound': s, 'time': float(t), 'why': 'скил', 'gain_db': max(-6.0, min(2.0, float(g))), **({'trim': 0.9} if s.startswith('typing') else {})}
            for t, s, g in rows if s in pack and not s.startswith(('ping', 'chime', 'notification'))]
    path.write_text(json.dumps({'source': 'audio-to-broll', 'cues': cues}, ensure_ascii=False, indent=1), encoding='utf-8')
    run.sfx_fit()
    for _ in range(40):
        try:
            O.resolve_sfx(run.d)
            return
        except O.Fail as e:
            err = str(e)
        sfx = run.load('broll/sfx.json')
        close = re.match(r'Звуки (\d+) и (\d+) начинаются', err)
        many = re.match(r'«([^»]+)» не чаще', err)
        if close:
            a, b = int(close[1]), int(close[2])
            del sfx['cues'][b if sfx['cues'][a]['sound'].startswith('impact') or not sfx['cues'][b]['sound'].startswith(('whoosh', 'impact')) else a]
        elif many:
            del sfx['cues'][max(i for i, c in enumerate(sfx['cues']) if c['sound'] == many[1])]
        else:
            raise RuntimeError('звуки: ' + err[:300])
        path.write_text(json.dumps(sfx, ensure_ascii=False, indent=1), encoding='utf-8')
        run.sfx_fit()
    raise RuntimeError('звуки: не сошлись правила набора')


def finish(run):
    import obr as O
    if (run.d / 'delivery' / 'final.mp4').is_file():
        if O.delivery_gap(run.d):   # 27.11: упал во время копии для сети — доделать её, ролик не пересобирать
            run.log('stage', name='finish')
            import skill_heroine as H
            if H.on(run):
                H.finish_copy(run)
            else:
                run.obr('deliver', run.slug, timeout=5400)   # повтор obr deliver той же выдачи доделывает копию ×1.15
                run.log('finish', step='deliver', why='копия для сети после сбоя')
        return
    run.log('stage', name='finish')
    if not (run.d / 'broll' / 'render.json').is_file() or run.load('broll/render.json').get('source') != 'skill audio-to-broll':
        splice(run)
    import skill_heroine as H
    cover = None
    import codex_cover as CC
    if H.on(run) and not CC.on_run(run):   # 2026-11-23 владелец «11»: обложка «Студии» — агент скила в своей сессии; с 28.11 — Codex
        cover = threading.Thread(target=H.cover, args=(run, extra(props_on(run))), daemon=True)
        cover.start()
    if not (run.d / 'broll' / 'sfx.json').is_file():
        sounds(run)
    blank_guard(run)
    if H.on(run):   # 2026-11-23 вечер: без ведущей obr assemble не собирает (аватар, вырезка фона, синхрон губ) — своя выдача, как у «Студии»
        H.deliver(run)
    else:
        for step in ('assemble', 'render', 'qa', 'deliver'):
            if step == 'assemble':
                run.assemble()
            else:
                run.obr(step, run.slug, timeout=5400)
            run.log('finish', step=step)
    if cover:   # обложка «Студии» — в выдачу, тогда lite.cover свою не делает; не вышла или не успела — обложка цеха, как раньше
        cover.join(timeout=1800)
        if cover.is_alive():
            run.log('skill-heroine-cover', ok=False, error='обложка не готова через 30 мин после выдачи — обложка цеха')
        else:
            H.cover_out(run)
