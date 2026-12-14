#!/usr/bin/env python3
"""Обложка рилса картинкой Codex (владелец 28.11: «чтобы вместо создания они в кодексе генерировались», «вот да только с
нашими персами», героя «чтобы позы эмоции были другие ни как в наборе а подходили по композиции», «героя с крабом как на
тех что ты прислал»; пробы — D:\\цех1\\Обложки Codex 28.11).

Стиль: светлый тёплый фон, сверху крупный заголовок капсом в 2–4 строки с одним цветным словом, ниже одна пластилиновая
сцена-действие: наш краб Clawd (силуэт по образцу) и герой аккаунта, нарисованный в своей аниме-рисовке, — внешность по
образцу, поза и эмоция новые, под сцену.

Каждые 5 минут (codex-cover.timer, root):
  1. выпуски video, own-broll, «ready», до слота больше SLOT_MARGIN, публикация Reels ещё не ушла, у заказа
     delivery/cover.json не наш (source != codex-cover), попыток меньше MAX_TRIES;
  2. от factory `make JOB`: Codex цеха (генерация картинок) рисует 1024×1536 → 1080×1920 с подложкой цвета фона →
     delivery/cover.jpg (прежняя — delivery/cover-before-codex.jpg) + delivery/cover.json;
  3. от root media_prep.prepare → media/cover.jpg выпуска. Если Reels уже загружен заранее, publisher сам перезальёт
     (отпечаток содержимого поменялся).
За проход до PARALLEL заказов. DRY=1 — только сказать. Выключатель — settings.json "enabled": false,
"accounts": [...] — каким аккаунтам (по умолчанию все в HEROES).

  codex_cover.py               проход таймера (root)
  codex_cover.py make JOB [ТЕМА]      от factory: нарисовать обложку заказа в delivery (JSON)
  codex_cover.py try JOB OUT [ТЕМА]   от factory: нарисовать в папку OUT, delivery не трогать (проба)
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

HERE = TOOLS / 'codex_cover'                 # образцы: crab.png, crab-laptop.png, heroes/<имя>.png
HOME = Path('/var/lib/video-factory/codex-cover')
STATE, SETTINGS, LOG = HOME / 'state.json', HOME / 'settings.json', HOME / 'cover.log'
WORK = Path('/var/tmp/codex-cover')
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
SOURCE = 'codex-cover'
MAX_TRIES = 2
PARALLEL = 2
SLOT_MARGIN = 40 * 60      # publisher stops staging 20 min before the slot; keep a margin for Codex (~1–2 min)
TIMEOUT = 900
# модель — engine.json producer (gpt-6.1-sol): gpt-6.2-astra у ChatGPT-аккаунта Codex цеха недоступна (400 model_not_found);
# вторая попытка — та же модель (сбой сети, как у предметов 07.11)
RETRY_WAIT = 30
DRY = os.environ.get('DRY') == '1'
W, H = 1080, 1920
DISABLE = ('apps', 'plugins', 'remote_plugin', 'browser_use', 'browser_use_external', 'computer_use', 'hooks',
           'multi_agent', 'tool_suggest', 'goals')

# account → (герой, как его зовут в задании, внешность словами — на случай, если образец прочитается плохо)
HEROES = {
    'miss': ('yaroslav', 'парень', 'тёплые каштановые слегка волнистые волосы средней длины на мягкий пробор, '
             'бирюзово-зелёные глаза, без очков, тёмно-изумрудный трикотажный свитер на короткой молнии (half-zip) '
             'поверх белой футболки, тёмные джинсы, кеды'),
    'creator-gamma': ('anton1', 'парень', 'короткая чёрная текстурная стрижка с лёгкой чёлкой и выбритыми висками, '
                       'янтарно-карие глаза, без очков, матовый чёрный бомбер поверх белой футболки, тёмные джинсы, кеды'),
    'creator-beta': ('anton2', 'парень', 'светло-русые золотистые волосы с объёмной укладкой вверх и назад, '
                     'голубые глаза, без очков, тёмно-серый стёганый жилет поверх светло-серого свитшота, тёмные джинсы, кеды'),
    'creator-delta': ('artem', 'парень', None),
    'creator-alpha': ('mark', 'парень', 'тёмно-каштановый зачёс, карие глаза, тонкие чёрные прямоугольные очки, '
                        'тёмно-синяя рубашка поверх белой футболки, тёмные брюки, кеды'),
}
ACCENTS = ('ярко-оранжевым #FF5A1F', 'ядовито-зелёным #3DBE29')

ALLOWED_LATIN_UPPER = frozenset({
    'AI', 'IT', 'PC', 'MAC', 'PRO', 'MAX', 'PLUS', 'ULTRA', 'MINI', 'FREE', 'VIP',
    'API', 'MCP', 'CLI', 'SDK', 'CSS', 'HTML', 'UI', 'UX', 'GPT', 'VEO', 'LLM', 'IDE',
    'RAM', 'GPU', 'CPU', 'SSD', 'GB', 'MB', 'TB', 'WI', 'FI', 'WIFI', 'USB', 'VPN',
    'DNS', 'SSH', 'IP', 'SQL', 'OS', 'IOS', 'PDF', 'CSV', 'X', '3D', '2D', '4K', 'HD',
    'VS', 'OK', 'JS', 'TS', 'CLAUDE', 'CHATGPT', 'GEMINI', 'GITHUB', 'CURSOR', 'CODEX',
    'FIGMA', 'CANVA', 'CAPCUT', 'NOTION', 'BLENDER', 'UNITY', 'GROK', 'SORA', 'KLING',
})
CONFUSABLE_ONLY_LATIN = re.compile(r'^[ABCEHKMOPTX0-9+-]+$')
MIXED_SCRIPT_TOKEN = re.compile(r'(?:[А-ЯЁ].*[A-Z]|[A-Z].*[А-ЯЁ])')
STAMP_HEADLINE = re.compile(
    r'\b(?:ПРОКАЧА\w*|МОЩН\w*|КРУТ\w*|СЕКРЕТН\w*|ШОК\w*|ВЗОРВ\w*|НЕ\s+ПОВЕРИШ\w*|'
    r'СДЕЛАЕТ\s+ВС[ЕЁ]\s+ЗА\s+ТЕБЯ|ТОП(?:[-\s]+\d+)?)\b',
    re.I,
)
GENERIC_COMPILATION = re.compile(
    r'^(?:\d+|ПАРА|ДВА|ТРИ|ЧЕТЫРЕ|ПЯТЬ|ШЕСТЬ|СЕМЬ|ВОСЕМЬ|ДЕВЯТЬ|ДЕСЯТЬ)\s+'
    r'(?:БЕСПЛАТНЫХ\s+)?(?:ИНСТРУМЕНТОВ|ПРОЕКТОВ|СКИЛЛОВ|ПЛАГИНОВ|НЕЙРОСЕТЕЙ|САЙТОВ|СЕРВИСОВ)'
    r'(?:\s+(?:НА\s+GITHUB|БЕСПЛАТНО))*$'
)

CANDIDATE_SCHEMA = {
    'type': 'object',
    'properties': {
        'candidates': {
            'type': 'array',
            'minItems': 3,
            'maxItems': 5,
            'items': {
                'type': 'object',
                'properties': {
                    'lines': {'type': 'array', 'minItems': 2, 'maxItems': 4, 'items': {'type': 'string'}},
                    'accent': {'type': 'string'},
                },
                'required': ['lines', 'accent'],
                'additionalProperties': False,
            },
        },
    },
    'required': ['candidates'],
    'additionalProperties': False,
}

OCR_SCHEMA = {
    'type': 'object',
    'properties': {
        'lines': {'type': 'array', 'items': {'type': 'string'}},
    },
    'required': ['lines'],
    'additionalProperties': False,
}


def normalize_headline_lines(raw):
    if isinstance(raw, str):
        items = raw.splitlines()
    elif isinstance(raw, (list, tuple)):
        items = [str(x) for x in raw]
    else:
        return []
    out = []
    for item in items:
        s = re.sub(r'\s+', ' ', item.strip().strip('«»"`*')).strip().upper()
        if s:
            out.append(s)
    return out


def recent_headlines(limit=15, exclude_job=None, jobs_root=None):
    root = Path(jobs_root) if jobs_root else JOBS
    if not root.is_dir():
        return []
    files = []
    try:
        for jp in root.iterdir():
            if exclude_job and jp.name == exclude_job:
                continue
            cf = jp / 'delivery' / 'cover.json'
            if cf.is_file():
                files.append(cf)
    except OSError:
        return []
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    seen, out = set(), []
    for cf in files[:limit * 3]:
        h = str((load(cf, {}) or {}).get('headline') or '').strip()
        if h and h not in seen:
            seen.add(h)
            out.append(h)
            if len(out) >= limit:
                break
    return out


def _headline_stems(text):
    words = re.findall(r'[А-ЯЁA-Z0-9]+', str(text or '').upper().replace('Ё', 'Е'))
    stems = set()
    for w in words:
        if len(w) <= 1:
            continue
        stems.add(w[:5] if len(w) >= 5 else w)
    return stems


def validate_headline(lines, accent='', source_text='', recent=()):
    """Deterministic headline validator: rejects mixed-script homoglyphs (В CLAUDE CAM), stamps, generic
    'N инструментов бесплатно', bad line/word counts, and recent duplicates."""
    norm_lines = normalize_headline_lines(lines)
    if not 2 <= len(norm_lines) <= 4:
        return False, f'нужно 2–4 строки, сейчас {len(norm_lines)}'
    joined = ' '.join(norm_lines)
    if any(len(ln) > 28 for ln in norm_lines) or len(joined) > 85:
        return False, 'слишком длинная строка для крупного заголовка обложки'
    tokens = re.findall(r"[А-ЯЁA-Z0-9][А-ЯЁA-Z0-9+'’.-]*", joined)
    if not 3 <= len(tokens) <= 8:
        return False, f'нужно 3–8 слов, сейчас {len(tokens)}'
    source_latin = {w.upper() for w in re.findall(r'[A-Za-z][A-Za-z0-9+.-]*', str(source_text or ''))}
    for tok in tokens:
        if MIXED_SCRIPT_TOKEN.search(tok):
            return False, f'смешаны латиница и кириллица в слове «{tok}»'
        clean = tok.strip(".'’-")
        if re.fullmatch(r'[A-Z0-9+-]+', clean) and any('A' <= c <= 'Z' for c in clean):
            subwords = [s for s in re.findall(r'[A-Z0-9]+', clean) if any('A' <= c <= 'Z' for c in s)]
            for sw in subwords:
                if sw in ALLOWED_LATIN_UPPER:
                    continue
                if CONFUSABLE_ONLY_LATIN.fullmatch(sw):
                    return False, f'подозрительная латиница-гомоглиф «{sw}» (пиши по-русски кириллицей)'
                if source_latin and sw not in source_latin:
                    return False, f'незнакомое латинское слово «{sw}» (нет в сценарии/теме)'
    if STAMP_HEADLINE.search(joined):
        return False, f'заголовок содержит штамп ({joined})'
    plain = re.sub(r'[!?:.,—–-]+', ' ', joined)
    plain = re.sub(r'\s+', ' ', plain).strip()
    if GENERIC_COMPILATION.fullmatch(plain):
        return False, 'слишком общий шаблон «N инструментов / бесплатно» без конкретной пользы'
    cur_stems = _headline_stems(joined)
    for prev in recent or ():
        prev_lines = normalize_headline_lines(prev)
        prev_joined = re.sub(r'\s+', ' ', ' '.join(prev_lines)).strip()
        if not prev_joined:
            continue
        if prev_joined == joined:
            return False, f'полный повтор недавней обложки («{prev_joined}»)'
        prev_stems = _headline_stems(prev_joined)
        union = cur_stems | prev_stems
        if union and (len(cur_stems & prev_stems) / len(union)) >= 0.72:
            return False, f'слишком похож на недавнюю обложку («{prev_joined}»)'
    if accent is not None:
        acc = re.sub(r'\s+', ' ', str(accent or '').strip().strip('«»"`*')).upper()
        if acc and acc not in joined:
            return False, f'акцент «{acc}» не найден в строках заголовка'
    return True, 'ok'


def ocr_matches_headline(expected_lines, ocr_lines):
    """Compare expected vs OCR'd headline strictly by script (no Latin/Cyrillic homoglyph folding) and spelling."""
    exp = normalize_headline_lines(expected_lines)
    got = normalize_headline_lines(ocr_lines)
    if not exp or not got:
        return False, 'пустой заголовок или пустой OCR'
    tok_re = r'[А-ЯЁA-Z0-9]+'
    exp_toks = [t.replace('Ё', 'Е') for ln in exp for t in re.findall(tok_re, ln)]
    got_toks = [t.replace('Ё', 'Е') for ln in got for t in re.findall(tok_re, ln)]
    if not got_toks:
        return False, 'на верхней части картинки не прочитано ни одного слова'
    if ''.join(exp_toks) == ''.join(got_toks):
        return True, 'ok'
    return False, f'расхождение текста: ожидали «{" / ".join(exp)}», прочитано «{" / ".join(got)}»'


def crop_headline_region(src_png, dst_png, ratio=0.45):
    from PIL import Image
    im = Image.open(src_png).convert('RGB')
    h = max(1, round(im.height * ratio))
    dst = Path(dst_png)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.crop((0, 0, im.width, h)).save(dst, 'PNG')
    return dst


def _parse_agy_result(jsonl_path):
    result = {}
    for line in Path(jsonl_path).read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get('event') == 'result' and isinstance(event.get('result'), dict):
            result = event['result']
    return result


def _agy_call(prompt_text, cwd, allow_dirs, acc, level, schema=None, log_stem='call', timeout=180):
    import agy_run
    model = f'gemini-4-neon-{level}'
    env = agy_run.base_env(acc)
    rules = {
        'agentMode': 'accept-edits', 'enableTerminalSandbox': False, 'toolPermission': 'request-review',
        'artifactReviewPolicy': 'always-proceed', 'allowNonWorkspaceAccess': False,
        'trustedWorkspaces': [str(cwd)],
        'permissions': {'allow': [f'read_file({p})' for p in allow_dirs]},
        'disableSlashCommands': True, 'showTips': False, 'showFeedbackSurvey': False, 'notifications': False,
    }
    cmd = [str(agy_run.binary()), '-p', prompt_text, '--output-format', 'stream-json', '--disable-slash-commands',
           '--model', model, '--effort', level, '--settings', json.dumps(rules, ensure_ascii=False)]
    if schema is not None:
        cmd += ['--json-schema', json.dumps(schema, ensure_ascii=False)]
    jsonl = Path(cwd) / f'{log_stem}.jsonl'
    err = Path(cwd) / f'{log_stem}.err'
    with open(jsonl, 'wb') as out_f, open(err, 'wb') as err_f:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out_f, stderr=err_f,
                                start_new_session=True)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, 9)
    return _parse_agy_result(jsonl), env, model


def pick_headline(narration, topic='', title='', recent=(), work_dir=None):
    """Choose and deterministically validate cover headline before drawing."""
    import agy_run
    import claude_run
    acc = next((a for a in claude_run.settings().get('accounts') or [] if agy_run.is_agy(a)), None)
    if not acc or not agy_run.has_login(acc):
        return None, '', 'нет аккаунта Antigravity со входом'
    level = str(settings().get('agy_level') or 'medium')
    source_text = f'{topic}\n{title}\n{narration}'
    cwd = Path(work_dir) if work_dir else (WORK / '_headline-pick')
    cwd.mkdir(parents=True, exist_ok=True)
    recent_block = ('\nНедавние заголовки обложек (НЕ повторяй и не перефразируй близко):\n- '
                    + '\n- '.join(r.replace('\n', ' / ') for r in recent)) if recent else ''
    rejected_notes = []
    for attempt in range(1, 3):
        retry_hint = ('\nОтклонённые варианты предыдущей попытки (исправь причины):\n- '
                      + '\n- '.join(rejected_notes)) if rejected_notes else ''
        prompt = (
            'Придумай 4 РАЗНЫХ коротких цепляющих заголовка для обложки вертикального рилса про ИИ-инструменты.\n'
            'Требования к КАЖДОМУ варианту:\n'
            '- 2–4 короткие строки КАПСОМ на русском, всего 3–7 слов, максимум 28 знаков в строке.\n'
            '- Главное обещание, контраст, деньги/время или боль из ролика (что зритель получит или от чего избавится).\n'
            '- ЗАПРЕЩЕНЫ штампы: «ПРОКАЧАЙ», «МОЩНЫХ», «КРУТЫХ», «ТОП», «СЕКРЕТНЫХ», «НЕ ПОВЕРИШЬ», '
            'а также пустые общие заголовки вроде «5 БЕСПЛАТНЫХ ИНСТРУМЕНТОВ». Если подборка — назови конкретную пользу или нишу.\n'
            '- Латиницей пиши ТОЛЬКО реальные названия/бренды из сценария (например CLAUDE, CHATGPT, WI-FI). '
            'Русские слова («В», «САМ», «НА», «ОН», «ОТ», «НЕ», «КАК») пиши СТРОГО кириллицей, никогда не подменяй русские буквы латиницей.\n'
            '- Поле accent — ОДНО главное слово или короткая фраза точно из этих же строк (для окраски акцентным цветом).\n'
            f'\nТема из плана: {topic}\nНазвание сценария: {title}'
            f'{recent_block}{retry_hint}\n\nТекст ролика:\n---\n{narration[:2500]}\n---'
        )
        res, _, _ = _agy_call(prompt, cwd, [cwd], acc, level, schema=CANDIDATE_SCHEMA, log_stem=f'head-{attempt}')
        try:
            data = json.loads(str(res.get('response') or '{}'))
        except ValueError:
            data = {}
        cands = data.get('candidates') if isinstance(data, dict) else None
        if not isinstance(cands, list):
            rejected_notes.append('пустой JSON от модели')
            continue
        for c in cands:
            if not isinstance(c, dict):
                continue
            lines = normalize_headline_lines(c.get('lines'))
            acc_word = str(c.get('accent') or '').strip().upper()
            ok, reason = validate_headline(lines, accent=acc_word, source_text=source_text, recent=recent)
            if ok:
                if not acc_word:
                    acc_word = max(re.findall(r'[А-ЯЁA-Z0-9-]+', ' '.join(lines)), key=len)
                return lines, acc_word, 'ok'
            rejected_notes.append(f'«{" / ".join(lines)}»: {reason}')
    return None, '', '; '.join(rejected_notes[-4:]) or 'не удалось подобрать валидный заголовок'


def verify_cover_crop(png_path, expected_lines, work_dir):
    """Blind OCR of only the top 45% crop (cover headline area), isolated from prompt/headline files."""
    import agy_run
    import claude_run
    acc = next((a for a in claude_run.settings().get('accounts') or [] if agy_run.is_agy(a)), None)
    if not acc or not agy_run.has_login(acc):
        return None, [], 'no agy account'
    level = str(settings().get('agy_level') or 'medium')
    ocr_dir = Path(work_dir) / 'ocr-check'
    if ocr_dir.exists():
        shutil.rmtree(ocr_dir)
    ocr_dir.mkdir(parents=True, exist_ok=True)
    crop = crop_headline_region(png_path, ocr_dir / 'crop.png')
    prompt = (
        f'Прочитай картинку {crop} с помощью read_file. '
        'Перепиши В ТОЧНОСТИ символ в символ (буква в букву, сохраняя где латиница A-Z, а где кириллица А-Я, '
        'и все лишние значки/опечатки если они нарисованы) крупный заголовок на картинке, построчно в JSON.'
    )
    res, _, _ = _agy_call(prompt, ocr_dir, [ocr_dir], acc, level, schema=OCR_SCHEMA, log_stem='ocr', timeout=150)
    try:
        data = json.loads(str(res.get('response') or '{}'))
        got_lines = normalize_headline_lines(data.get('lines'))
    except ValueError:
        got_lines = []
    if res.get('status') != 'SUCCESS' or not got_lines:
        return None, got_lines, 'ocr unavailable'
    matched, reason = ocr_matches_headline(expected_lines, got_lines)
    return matched, got_lines, reason

PROMPT = """Используй генерацию изображений (image generation). Нарисуй ОДНУ картинку 1024x1536 (вертикальную) — обложку рилса про ИИ-инструменты — и сохрани её файлом ./out/cover.png (папку создай). Заголовок, который ты написал на картинке, запиши в ./out/headline.txt (строки как на картинке). Больше ничего не делай.

О чём ролик (текст закадрового голоса, только для понимания темы, на картинку его не переносить):
---
{narration}
---
Тема из плана: {topic}

ЗАГОЛОВОК (ТОЧНЫЙ ТЕКСТ — не меняй ни одного слова и ни одной буквы!):
{headline_lines}
- Разбей ровно на эти строки, ВСЕ ЗАГЛАВНЫЕ, без опечаток, без лишних диакритических значков («Й» вместо «И» и т.п.) и БЕЗ подмены русских букв латиницей (русские слова строго кириллицей!).
- Выдели цветом {accent} слово/фразу: «{accent_word}», остальной текст почти чёрным #141414.
- Очень жирный рубленый гротеск (как Druk / Bebas Neue Bold / Montserrat Black), плотный межстрочный, крупно, по ширине почти во весь кадр. Заголовок — верхние ~40 % кадра, сверху отступ не меньше 8 % высоты.

СЦЕНА (нижние ~60 %):
- Одна объёмная сцена-действие в стиле пластилин/клей 3D (claymation, мягкий студийный свет, матовая фактура, следы лепки, сочные цвета). Снизу отступ не меньше 8 % высоты — ничего важного у нижнего края, у левого и правого края тоже не меньше 5 %.
- Показывай прямо то, о чём ролик: настоящие вещи темы (ноутбук, телефон, окно чата, страница сайта, ценник, график, документ…). Никаких придуманных метафор и машин-заменителей, никаких вещей с лицами. Если в теме есть ИИ-агенты, виртуальные люди или покупатели — их играет толпа маленьких пластилиновых крабов Clawd.
- Наш краб Clawd — по образцам crab.png и crab-laptop.png: низкое широкое прямоугольное оранжевое тело (#D97757), по бокам короткие квадратные выступы-клешни, снизу четыре короткие прямые ножки, два квадратных чёрных глаза, без рта. Повтори именно этот силуэт и пропорции, только вылепленный из пластилина: высота тела заметно меньше ширины, не делай его высоким, не давай ему руки-палочки. Он что-то делает по теме, а не просто стоит.
- Герой: {hero_word} с образца hero.png. Из образца бери ТОЛЬКО внешность: лицо, причёску, цвет волос и глаз, одежду, обувь{looks}. Он остаётся НАРИСОВАННЫМ в своей аниме-рисовке (2D, cel-shading, чистые линии), НЕ пластилин. ПОЗУ И ЭМОЦИЮ из образца НЕ повторяй — придумай новую, живую, под действие сцены (герой взаимодействует с крабом или предметами). В кадре по колено или в полный рост, крупно — не меньше трети высоты кадра.
- Фон — ровный светлый тёплый, почти белый с лёгким персиковым оттенком (#FBF3EE), без комнат и полос пола, только мягкие тени под предметами.
- Никакого мелкого текста, логотипов брендов, водяных знаков, рамок. Допустимы максимум две короткие надписи на предметах (одно-два слова или число), если без них не понять сцену.
"""


def stamp():
    return time.strftime('%d.%m %H:%M:%S UTC', time.gmtime())


def load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def settings():
    s = load(SETTINGS, {})
    return s if isinstance(s, dict) else {}


def on(account):
    """Обложку этого аккаунта рисует Codex (владелец 28.11 «Да, выключи»): тогда «Студия», «скил + героиня» и запасная
    обложка цеха (lite.cover) свою не делают — не тратят сессию на обложку, которую всё равно заменит наша."""
    s = settings()
    return s.get('enabled') is not False and account in (s.get('accounts') or list(HEROES))


def on_run(run):
    """on() по заказу (lite.Run или что угодно с .d): аккаунт из job.json. Сбой чтения — False (как было)."""
    try:
        return on((load(Path(run.d) / 'job.json', {}) or {}).get('account'))
    except Exception:  # noqa: BLE001
        return False


# ---------------- as factory ----------------

def _codex(engine_bin, home, model, d):
    cmd = [str(engine_bin), 'exec', '--skip-git-repo-check', '--ignore-user-config', '--ignore-rules',
           '--model', model, '-c', 'model_reasoning_effort="medium"', '-c', 'sandbox_mode="workspace-write"',
           '-c', 'approval_policy="never"', '-c', 'check_for_update_on_startup=false', '--json',
           '-i', 'crab.png', '-i', 'crab-laptop.png', '-i', 'hero.png']
    for f in DISABLE:
        cmd += ['--disable', f]
    cmd.append('-')
    env = {'HOME': '/home/factory', 'USER': 'factory', 'LANG': 'C.UTF-8', 'PATH': '/usr/local/bin:/usr/bin:/bin',
           'CODEX_HOME': str(home)}
    with open(d / 'prompt.md', 'rb') as stdin, open(d / 'run.jsonl', 'ab') as out, open(d / 'run.err', 'ab') as err:
        p = subprocess.Popen(cmd, cwd=d, env=env, stdin=stdin, stdout=out, stderr=err)
        try:
            p.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            p.kill()
    return d / 'out' / 'cover.png'


AGY_HEAD = ('''Нарисуй ОДНУ вертикальную картинку 2:3 — обложку рилса про ИИ-инструменты — через встроенного субагента '''
            '''image-generator. Обязательно передай ему как образцы-картинки файлы {d}/crab.png, {d}/crab-laptop.png и '''
            '''{d}/hero.png. Напиши НА КАРТИНКЕ СТРОГО утверждённый заголовок без изменения слов и букв. Файлы не копируй и не пиши. '''
            '''Проверь результат глазами: каждая буква без ошибок и подмены кириллицы/латиницы, краб по силуэту образца, '''
            '''герой узнаётся; брак — одна правка тем же субагентом. Последним сообщением ответь ТОЛЬКО заголовком, который '''
            '''вышел на картинке, строками как на картинке, без кавычек и пояснений.''')
IMAGES = ('.jpg', '.jpeg', '.png', '.webp')


def _extract_agy_image(result, env, dst_png):
    cid = str(result.get('conversation_id') or '')
    folder = Path(env['HOME']) / '.gemini' / 'antigravity-cli' / 'brain' / cid
    pics = sorted((x for x in folder.glob('*') if cid and x.suffix.lower() in IMAGES), key=lambda x: x.stat().st_mtime)
    if result.get('status') != 'SUCCESS' or not pics:
        return None
    from PIL import Image
    Image.open(pics[-1]).convert('RGB').save(dst_png, 'PNG')
    return dst_png


def _agy_fix_image(d, expected_lines, got_lines, accent, accent_word, acc, level):
    expected_str = ' / '.join(expected_lines)
    got_str = ' / '.join(got_lines)
    fix_prompt = (
        f'Отредактируй обложку {d}/out/cover.png через субагента image-generator (передай {d}/out/cover.png, '
        f'{d}/crab.png и {d}/hero.png). Ошибка в заголовке: на картинке прочиталось «{got_str}» вместо правильного '
        f'«{expected_str}». Исправь ТОЛЬКО верхний заголовок — напиши строго по строкам:\n'
        + '\n'.join(expected_lines)
        + f'\nСлово/фразу «{accent_word}» выдели цветом {accent}, остальное #141414. Строго без подмены русских '
        'букв латиницей и без лишних значков над буквами. Сцену, фон и персонажей сохрани.'
    )
    result, env, model = _agy_call(fix_prompt, d, [d], acc, level, log_stem='run-fix', timeout=TIMEOUT)
    return _extract_agy_image(result, env, d / 'out' / 'cover-fixed.png'), model


def _agy(d, expected_lines=(), accent='', accent_word=''):
    """Antigravity (Nano Banana 2) cover generation + blind top-45% OCR check with 1 repair turn on text errors."""
    import agy_run
    import claude_run
    acc = next((a for a in claude_run.settings().get('accounts') or [] if agy_run.is_agy(a)), None)
    if not acc or not agy_run.has_login(acc):
        (d / 'run.err').write_text('нет аккаунта Antigravity со входом', encoding='utf-8')
        return None, '', None
    level = str(settings().get('agy_level') or 'medium')
    text = AGY_HEAD.format(d=d) + chr(10) + (d / 'prompt.md').read_text(encoding='utf-8').split(chr(10), 1)[1]
    result, env, model = _agy_call(text, d, [d], acc, level, log_stem='run', timeout=TIMEOUT)
    png = _extract_agy_image(result, env, d / 'out' / 'cover.png')
    if not png:
        return None, '', model
    if expected_lines:
        matched, got_lines, reason = verify_cover_crop(png, expected_lines, d)
        if matched is False:
            fixed, _ = _agy_fix_image(d, expected_lines, got_lines, accent, accent_word, acc, level)
            if fixed:
                shutil.copyfile(fixed, png)
                matched2, got2, reason2 = verify_cover_crop(png, expected_lines, d)
                if matched2 is False:
                    (d / 'run.err').write_text(f'OCR брак после правки: {reason2}', encoding='utf-8')
                    return None, chr(10).join(expected_lines), model
            else:
                (d / 'run.err').write_text(f'OCR брак и правка не вышла: {reason}', encoding='utf-8')
                return None, chr(10).join(expected_lines), model
        return png, chr(10).join(expected_lines), model
    lines = [x.strip().strip('«»"`*') for x in str(result.get('response') or '').splitlines() if x.strip()]
    tail = []
    for x in reversed(lines):
        if any(ch.isalpha() for ch in x) and x == x.upper():
            tail.insert(0, x)
        elif tail:
            break
    headline = chr(10).join(tail or lines[-4:])
    return png, headline, model


def fit(src, dst):
    """1024×1536 → 1080×1920: по ширине, сверху и снизу подложка цвета фона (цвет — среднее по верхней и нижней кромке)."""
    from PIL import Image
    im = Image.open(src).convert('RGB')
    if not 0.55 <= im.width / im.height <= 0.8:
        raise ValueError(f'картинка {im.width}×{im.height} — не вертикальная 2:3')
    im = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS)
    if im.height > H:
        top = (im.height - H) // 2
        im = im.crop((0, top, W, top + H))
    edge = [im.getpixel((x, y)) for y in (3, im.height - 4) for x in range(8, W - 8, 53)]
    bg = tuple(sorted(c[i] for c in edge)[len(edge) // 2] for i in range(3))
    can = Image.new('RGB', (W, H), bg)
    can.paste(im, (0, (H - im.height) // 2))
    can.save(dst, 'JPEG', quality=92, optimize=True)
    return bg


def draw(job, out, topic=''):
    """Нарисовать обложку заказа в папку out: out/cover.jpg (1080×1920), out/headline.txt. → dict."""
    import codex_run
    job = Path(job)
    data = load(job / 'job.json', {}) or {}
    account = data.get('account') or data.get('net_account') or ''
    if account not in HEROES:
        for name in HEROES:
            if f'-{name}-' in job.name:
                account = name
                break
    if account not in HEROES:
        return {'ok': False, 'error': f'аккаунт заказа не найден: {account or job.name}'}
    hero, word, looks = HEROES[account]
    narration = (job / 'script' / 'narration.txt').read_text(encoding='utf-8').strip()
    script_title = str((load(job / 'script' / 'script.json', {}) or {}).get('title') or '')
    topic = topic or data.get('topic') or ''
    accent = ACCENTS[int(hashlib.md5(job.name.encode()).hexdigest(), 16) % len(ACCENTS)]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    engine = codex_run.engine()
    t0 = time.time()
    tries = []
    head_lines, accent_word, pick_err = pick_headline(
        narration, topic=topic, title=script_title,
        recent=recent_headlines(exclude_job=job.name), work_dir=WORK / job.name / 'headline-pick',
    )
    if not head_lines:
        return {'ok': False, 'error': f'заголовок обложки не подобран: {pick_err}', 'hero': hero,
                'account': account, 'sec': round(time.time() - t0)}
    prompt_body = PROMPT.format(
        narration=narration[:2500], topic=topic, accent=accent, accent_word=accent_word,
        headline_lines='\n'.join(head_lines), hero_word=word, looks=f' ({looks})' if looks else '',
    )
    if settings().get('engine') == 'agy':   # owner 03.12: Nano Banana 2 in Antigravity; Codex below — the fallback
        d = WORK / job.name / f'{time.strftime("%Y%m%dT%H%M%S")}-agy'
        (d / 'out').mkdir(parents=True, exist_ok=True)
        for _src, _dst in ((HERE / 'crab.png', d / 'crab.png'),
                           (HERE / 'crab-laptop.png', d / 'crab-laptop.png'),
                           (HERE / 'heroes' / f'{hero}.png', d / 'hero.png')):
            if _src.is_file():
                shutil.copyfile(_src, _dst)
        (d / 'prompt.md').write_text(prompt_body, encoding='utf-8')
        try:
            png, headline, model = _agy(d, expected_lines=head_lines, accent=accent, accent_word=accent_word)
        except Exception as e:  # noqa: BLE001
            png, headline, model = None, '', f'agy: {e}'[:200]
        if png and png.is_file():
            try:
                bg = fit(png, out / 'cover.jpg')
                (out / 'headline.txt').write_text(headline, encoding='utf-8')
                shutil.copyfile(png, out / 'cover-codex.png')
                return {'ok': True, 'model': f'{model} + nano-banana-2', 'hero': hero, 'account': account,
                        'headline': headline, 'bg': bg, 'work': str(d), 'sec': round(time.time() - t0)}
            except Exception as e:  # noqa: BLE001
                tries.append(f'agy: {e}')
        else:
            tries.append(f'agy {model}: картинки нет ({(d / "run.err").read_text(errors="replace")[-200:].strip()})')
    if codex_run.gpt_off():   # owner 2026-12-03 «Всё, без запасного GPT»: no Codex cover; cover-catchup tries again later
        return {'ok': False, 'error': 'GPT выключен, Antigravity не нарисовал: ' + '; '.join(tries)[:400],
                'hero': hero, 'account': account, 'sec': round(time.time() - t0)}
    for n, model in enumerate((engine['producer']['model'],) * 2, 1):
        if n > 1:
            time.sleep(RETRY_WAIT)
        d = WORK / job.name / f'{time.strftime("%Y%m%dT%H%M%S")}-{n}'
        (d / 'out').mkdir(parents=True, exist_ok=True)
        for _src, _dst in ((HERE / 'crab.png', d / 'crab.png'),
                           (HERE / 'crab-laptop.png', d / 'crab-laptop.png'),
                           (HERE / 'heroes' / f'{hero}.png', d / 'hero.png')):
            if _src.is_file():
                shutil.copyfile(_src, _dst)
        (d / 'prompt.md').write_text(prompt_body, encoding='utf-8')
        png = _codex(codex_run.codex_bin(), codex_run.codex_home(), model, d)
        if png.is_file():
            try:
                bg = fit(png, out / 'cover.jpg')
            except Exception as e:  # noqa: BLE001
                tries.append(f'{model}: {e}')
                continue
            headline = (d / 'out' / 'headline.txt').read_text(encoding='utf-8').strip() \
                if (d / 'out' / 'headline.txt').is_file() else ''
            (out / 'headline.txt').write_text(headline, encoding='utf-8')
            shutil.copyfile(png, out / 'cover-codex.png')
            return {'ok': True, 'model': model, 'hero': hero, 'account': account, 'headline': headline, 'bg': bg,
                    'work': str(d), 'sec': round(time.time() - t0)}
        tries.append(f'{model}: картинки нет ({(d / "run.err").read_text(errors="replace")[-200:].strip()})')
    return {'ok': False, 'error': '; '.join(tries), 'sec': round(time.time() - t0)}


def make(job, topic=''):
    job = Path(job)
    delivery = job / 'delivery'
    tmp = WORK / job.name / 'result'
    if tmp.exists():
        shutil.rmtree(tmp)
    r = draw(job, tmp, topic)
    if not r.get('ok'):
        return r
    old = delivery / 'cover.jpg'
    if old.is_file() and not (delivery / 'cover-before-codex.jpg').exists():
        shutil.copyfile(old, delivery / 'cover-before-codex.jpg')
    if (delivery / 'cover.json').is_file() and not (delivery / 'cover-before-codex.json').exists():
        shutil.copyfile(delivery / 'cover.json', delivery / 'cover-before-codex.json')
    part = delivery / 'cover.jpg.part'
    shutil.copyfile(tmp / 'cover.jpg', part)
    os.replace(part, old)
    sha = hashlib.sha256(old.read_bytes()).hexdigest()
    meta = {'source': SOURCE, 'file': 'cover.jpg', 'sha256': sha, 'made_at': datetime.now(timezone.utc).isoformat(),
            **{k: r.get(k) for k in ('model', 'hero', 'account', 'headline', 'work', 'sec')}}
    (delivery / 'cover.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'ok': True, 'sha256': sha, **{k: r.get(k) for k in ('model', 'hero', 'headline', 'sec')}}


# ---------------- as root ----------------

def as_factory(*args, timeout=TIMEOUT * 2 + 120):  # noqa: D103
    p = subprocess.run(['/usr/sbin/runuser', '-u', 'factory', '--', '/usr/bin/python3', '-B', str(Path(__file__).resolve()),
                        *args], capture_output=True, text=True, timeout=timeout, cwd=str(TOOLS.parent),
                       env={'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/factory', 'LANG': 'C.UTF-8'})
    lines = [line for line in p.stdout.strip().splitlines() if line.startswith('{')]
    try:
        return json.loads(lines[-1])
    except (ValueError, IndexError):
        raise RuntimeError((p.stderr or p.stdout or '').strip()[-400:] or f'exit {p.returncode}')


_log_lock = threading.Lock()


def say(text):
    line = f'{stamp()} {text}'
    print(line, flush=True)
    if not DRY:
        with _log_lock, open(LOG, 'a', encoding='utf-8') as stream:
            stream.write(line + '\n')


def candidates(accounts):
    os.environ.setdefault('NET_DATA', '/srv/video-factory/network')
    sys.path.insert(0, '/opt/video-factory-network')
    from network import registry
    now = datetime.now(timezone.utc)
    out = []
    for r in registry.releases(states=['ready']):
        if r.get('kind') != 'video' or r.get('order_mode') != 'own-broll' or r.get('account') not in accounts:
            continue
        try:
            slot = datetime.fromisoformat(r['slot_at'])
        except (TypeError, ValueError, KeyError):
            continue
        if (slot - now).total_seconds() < SLOT_MARGIN:
            continue
        reels = [p for p in registry.publications(release_id=r['id']) if p['platform'] == 'instagram']
        if not reels or any(p['state'] != 'pending' for p in reels):
            continue
        video = Path(((r.get('out') or {}).get('video')) or '')
        d = video.parent.parent
        if video.parent.name != 'delivery' or not (d / 'script' / 'narration.txt').is_file():
            continue
        cover = load(d / 'delivery' / 'cover.json', None)
        if isinstance(cover, dict) and cover.get('source') == SOURCE and (d / 'delivery' / 'cover.jpg').is_file():
            continue
        out.append((r, d, slot))
    out.sort(key=lambda x: x[2])
    return out


def refresh_media(release_id):
    from network import media_prep, registry
    media = media_prep.prepare(registry.get_release(release_id), None)
    return (media.get('instagram:reels') or {}).get('cover')


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    s = settings()
    if s.get('enabled') is False:
        return
    accounts = s.get('accounts') or list(HEROES)
    state = load(STATE, {})
    todo = []
    for r, d, _ in candidates(accounts):
        seen = state.get(d.name) or {}
        if int(seen.get('tries') or 0) >= MAX_TRIES:
            continue
        todo.append((r, d))
        if len(todo) >= PARALLEL:
            break
    if not todo:
        return
    if DRY:
        for r, d in todo:
            say(f'DRY {d.name}: нарисовал бы обложку Codex для выпуска {r["id"]} ({r["account"]}, слот {r["slot_at"]})')
        return
    lock = threading.Lock()

    def one(r, d):
        with lock:
            seen = state.get(d.name) or {}
            tries = int(seen.get('tries') or 0) + 1
            state[d.name] = {**seen, 'tries': tries, 'started_at': time.time(), 'release': r['id']}
            STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
        say(f'{d.name}: рисую обложку Codex (попытка {tries})')
        try:
            made = as_factory('make', str(d), r.get('topic') or '')
        except Exception as error:  # noqa: BLE001
            say(f'{d.name}: обложка не вышла: {error}')
            return
        if not made.get('ok'):
            say(f'{d.name}: обложка не вышла: {made.get("error")}')
            return
        try:
            cover = refresh_media(r['id'])
            say(f'{d.name}: обложка Codex на месте за {made.get("sec")} с ({made.get("model")}, {made.get("hero")}, '
                f'«{(made.get("headline") or "").replace(chr(10), " / ")}»), выпуск {r["id"]} обновлён ({cover})')
            with lock:
                state[d.name] = {**state[d.name], 'done_at': time.time(), 'sha256': made.get('sha256')}
        except Exception as error:  # noqa: BLE001
            say(f'{d.name}: обложка в выдаче, но выпуск не обновился: {error}')

    threads = [threading.Thread(target=one, args=x) for x in todo]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, STATE)


if __name__ == '__main__':
    if len(sys.argv) in (3, 4) and sys.argv[1] == 'make':
        print(json.dumps(make(*sys.argv[2:]), ensure_ascii=False))
    elif len(sys.argv) in (4, 5) and sys.argv[1] == 'try':
        print(json.dumps(draw(*sys.argv[2:]), ensure_ascii=False))
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit(__doc__)
