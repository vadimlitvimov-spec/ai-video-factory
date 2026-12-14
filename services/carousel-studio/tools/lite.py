"""Light mode of the carousel mode (owner 2026-10-10: «по такой же структуре, как у нас в лайт-режиме: сценарист,
потом агент, который думает, как распределить и что добавить, потом агент, который это всё собирает… и убрать этих
чертовых критиков»). One link → a rendered carousel, no critic. run.py hands an order over here (job.json or
engine.json → pipeline: lite).
Owner 2026-10-12: read an optional network brief before writing; no logo on the CTA slide.

    lite.py <slug>

Stages (each skipped when its result is there, so «Продолжить» goes on from the last finished one):
  fetch      a video donor: download, speech, frame sheets (crs fetch)
  write      the scriptwriter (GPT-6.1 Sol xhigh, agent-lite/writer): text, see/content per slide, gift, caption,
  edit       the editor (agent-lite/editor) rewrites the language; then seams (owner 13.10): every slide put together
             as it is read goes back to the editor once — the cover lines are one sentence, «с ними» names its noun
  materials  at the same time the scout (agent-lite/scout): logos, product screens, GitHub, donor clips, live pages
  plan       the director over the insert library (catalog + contact sheets) and the crab motions -> review/lite-plan.json;
             a program check returns it while a sample, a family or a crab motion repeats or a file is missing
  regions    the plan into slides.json, the photo and the place of every insert (crs regions)
  build      one builder a slide, all at once: inserts/sNN.html (the adapted sample) and inserts/sNN-crab.html
  gift       owner 18.10: at the same time as plan…build, the gift agent (agent-lite/gift, tools/gift_lite.py) rewrites
             notes/gift.md the Zhilnikov way and gift_check checks it; still failing after one fix — the writer's gift
             (notes/gift-writer.md) comes back, so unverified commands never reach the Telegram bot.
             Owner 22.10 «переводи карусели на нового агента подарков»: first the videos' gift agent
             (/opt/video-factory-gift, by gift type: prompts whole, a game to play, commands from the page) for the
             word and promise already on the ending slide; only if its gift fails the check — the old agent as above.
             job.json or engine.json gift_agent: false — the old agent only
  finish     crs preview; errors go back to their slide's builder (or to the scriptwriter for the text) once; render
The insert library: /srv/video-factory/projects/carousel-mode/library (samples, media, index, crab).
Owner 2026-10-20 («да внедряй вариант 1»): new orders are cards (job.json layout "cards") — the heroine on the cover and
the ending, cream cards inside with up to three paragraphs and the window under them, the crab in the footer.
"""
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_run  # noqa: E402
from lite_agent import Agents, parallel  # noqa: E402

CODE = Path(__file__).resolve().parents[1]
JOBS = Path('/srv/video-factory/projects/carousel-mode/jobs')
LIB = Path('/srv/video-factory/projects/carousel-mode/library')
OBR_LIB = Path('/srv/video-factory/projects/own-broll-mode/library')
ROLES = CODE / 'agent-lite'
CRS = str(CODE / 'bin' / 'crs')
WATER_SECONDS = 75
BODY = ('item', 'bridge')
EDITOR = ('gpt-6.1-sol', 'high')  # owner 10.10: every agent on GPT-6.1 Sol high
# owner 10.10 «да, давай переведём»: the builders fill a ready window's P and place the crab — 55–60% of the fresh input
# on GPT-6.1 Sol xhigh; the quality lives in the writer, editor and director, who stay on Sol
BUILDER = ('gpt-6.1-sol', 'high')
# owner 22.10: the gift agent of the videos builds the carousels' gifts too; a process of its own — its gift_check and
# codex_run are other modules than this mode's
GIFT_AGENT = Path('/opt/video-factory-gift/tools/gift_agent.py')
GIFT_TIMEOUT = 2700  # its task (≤ 30 min) and one round of fixes; the carousel waits for it before the render


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class Run:
    def __init__(self, slug):
        self.slug = slug
        self.d = JOBS / slug
        self.lock = threading.Lock()
        self.agents = Agents(self.d / 'agent' / 'lite', self.log, limit=10)
        self.threads = self.load('agent/lite/threads.json', {})  # role -> Codex thread, to send fixes into its context

    def keep(self, role, thread):
        with self.lock:
            self.threads[role] = thread
            (self.d / 'agent' / 'lite' / 'threads.json').write_text(json.dumps(self.threads), encoding='utf-8')

    # ---------- plumbing ----------
    def log(self, stage, **data):
        line = json.dumps({'at': now(), 'event': f'lite-{stage}', **data}, ensure_ascii=False)
        with self.lock:
            with (self.d / 'log.jsonl').open('a', encoding='utf-8') as f:
                f.write(line + '\n')
            print(line, flush=True)

    def job(self):
        return json.loads((self.d / 'job.json').read_text(encoding='utf-8'))

    def state(self, state, **extra):
        with self.lock:
            data = self.job()
            data.update(state=state, **extra)
            tmp = self.d / '.job.json.partial'
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
            tmp.replace(self.d / 'job.json')

    def crs(self, *args, timeout=900):
        p = subprocess.run([CRS, *args], capture_output=True, text=True, timeout=timeout, env=codex_run.env(),
                           stdin=subprocess.DEVNULL)
        try:
            return json.loads(p.stdout)
        except ValueError:
            return {'ok': False, 'error': (p.stdout + p.stderr)[-1500:]}

    def read(self, rel, limit=None):
        p = self.d / rel if not str(rel).startswith('/') else Path(rel)
        if not p.is_file():
            return '(нет)'
        t = p.read_text(encoding='utf-8', errors='replace').strip()
        return t if limit is None or len(t) <= limit else t[:limit] + '\n… обрезано'

    def load(self, rel, default=None):
        try:
            return json.loads((self.d / rel).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return default

    def video(self):
        data = self.job()
        return data if data.get('donor_kind') == 'video' else None

    def cards(self):
        """Owner 20.10: the heroine on the cover and the ending, cards inside (crs: job.json layout "cards")."""
        return self.job().get('layout') == 'cards'

    # ---------- fetch ----------
    def fetch(self):
        if not self.video() or (self.d / 'donor' / 'meta.json').is_file():
            return
        self.state('fetching', note='скачиваю ролик и распознаю речь')
        r = self.crs('fetch', self.slug, timeout=3700)
        self.log('fetch', ok=bool(r.get('ok')), error=r.get('error'))
        if not r.get('ok'):
            raise RuntimeError('Ролик не скачался: ' + str(r.get('error'))[:400])

    # ---------- write + materials ----------
    def written(self):
        c = self.load('review/checks.json')
        long = (self.video() or {}).get('duration', 0) > WATER_SECONDS
        missing = [n for n in ('slides.json', 'donor-map.md', 'notes/donor-facts.md', 'notes/draft.md', 'notes/gift.md',
                               'caption.md', 'report.md') + (('notes/water.md',) if long else ())
                   if not (self.d / n).is_file()]
        problems = []
        if c is None:
            problems.append('crs preview ещё не запускался')
        elif not c.get('ok'):
            problems.append('crs preview с ошибками: ' + '; '.join(c.get('errors', [])[:12]))
        if missing:
            problems.append('нет файлов: ' + ', '.join(missing))
        spec = self.load('slides.json', {})
        no_see = [str(i) for i, s in enumerate(spec.get('slides') or [], 1) if not s.get('see')]
        if no_see:
            problems.append('нет see у слайдов ' + ', '.join(no_see))
        return problems

    def thin(self):
        """Owner 10.10 «чисто справка в пару слов»: item slides with one short paragraph (a soft check: one fix round).
        Cards (owner 20.10 «намного содержательнее посты могут быть, места больше») — under 200 characters is thin."""
        if self.cards():  # 27.10 style Б1 (owner after @kirill.leeks: «нет огромного конспекта»): short on purpose
            return []
        out, least = [], 110
        for i, s in enumerate(self.load('slides.json', {}).get('slides') or [], 1):
            if s.get('type') not in BODY:
                continue
            body = s.get('body') if isinstance(s.get('body'), list) else [s.get('body')]
            body = [re.sub(r'<[^>]+>', '', str(x)) for x in body if x]
            if len(body) < 2 or sum(len(x) for x in body) < least:
                out.append(str(i))
        return out

    def write(self):
        if (self.d / 'review' / 'lite-written.json').is_file():
            return
        data, v = self.job(), self.video()
        if v:
            long = (v.get('duration') or 0) > WATER_SECONDS
            prompt = (f'Заказ {self.slug}. Донор — ролик: {data["donor_url"]} — {data.get("author")}, «{data.get("title")}», '
                      f'{round(data.get("duration") or 0)} с, просмотров {data.get("views")}. Напиши текст карусели по '
                      'AGENTS.md (раздел «Донор — ролик»): речь уже в notes/donor-text.md (не переписывай), кадры — '
                      'donor/sheet-*.jpg, крупный кадр — crs frame. '
                      + (f'Ролик длиннее {WATER_SECONDS} с: сначала notes/water.md — суть и вода с отрезками времени. '
                         if long else f'Ролик до {WATER_SECONDS} с: вся речь — суть, кроме призывов, рекламы и связок. ')
                      + 'Дальше по шагам AGENTS.md: donor-facts (с «## На экране») → donor-map → draft → slides.json (с see '
                      'и content) → gift и caption → crs preview до ok:true → перечитать глазами подписчика → report.md. '
                      'Вопросов не задавай.')
        else:
            prompt = (f'Заказ {self.slug}. Донор: {data["donor_url"]} — {data.get("author")}, {data.get("donor_slides")} '
                      f'слайдов, лайков {data.get("likes")}, комментариев {data.get("comments")}. Напиши текст карусели по '
                      'AGENTS.md: текст слайдов = текст донора, сокращённый до места и пересказанный; придумываешь только '
                      'обложку (если крючок слабый) и подарок (если у донора нет практичного). По шагам: donor-text и '
                      'donor-facts (с «## На экране») → donor-map → draft → slides.json (с see и content) → gift и caption '
                      '→ crs preview до ok:true → перечитать глазами подписчика → report.md. Вопросов не задавай.')
        if (self.d / 'notes' / 'network-brief.md').is_file():
            prompt += ('\nДо написания текста прочитай notes/network-brief.md и не повторяй темы, подборки и '
                       'инструменты из него.')
        self.log('stage', name='write')
        msg, thread = self.agents.run('writer', prompt, role='writer', slug=self.slug, cwd=ROLES / 'writer', timeout=3600)
        self.keep('writer', thread)
        for rnd in range(2):
            problems = self.written()
            if not problems:
                break
            self.log('write-check', round=rnd + 1, problems=problems)
            msg, thread = self.agents.run(f'writer-fix{rnd + 1}', f'Заказ {self.slug} ещё не готов: ' + ' '.join(problems)
                                          + '. Исправь, запусти crs preview до ok:true и закончи по AGENTS.md.',
                                          role='writer', slug=self.slug, cwd=ROLES / 'writer', thread=thread, timeout=2400)
            self.keep('writer', thread)
        problems = self.written()
        if problems:
            raise RuntimeError('сценарист не довёл текст: ' + ' '.join(problems)[:400])
        thin = self.thin()
        if thin:  # one round: explain, not list (the slide may still keep one paragraph if the photo has no room)
            self.log('write-thin', slides=thin)
            ask = (f'На слайдах {", ".join(thin)} текста меньше 200 знаков — на карточке места много, а это справка, а не '
                   'объяснение (владелец 20.10: «намного содержательнее посты могут быть»). Раскрой мысль по разделу '
                   '«Объясняй, а не перечисляй»: 2–3 абзаца, всего 220–400 знаков — что это и что делает, что получишь и как '
                   'это выглядит в жизни, деталь или доказательство — по донору или официальному источнику '
                   '(notes/sources.md); без воды и повторов.' if self.cards() else
                   f'На слайдах {", ".join(thin)} один короткий абзац — это справка, а не объяснение (владелец 10.10). '
                   'Допиши второй абзац по разделу «Объясняй, а не перечисляй»: зачем это подписчику, пример или с чего '
                   'начать — по донору или официальному источнику (notes/sources.md).')
            msg, thread = self.agents.run('writer-explain', ask + ' Затем crs preview до ok:true и строка в report.md.',
                                          role='writer', slug=self.slug, cwd=ROLES / 'writer', thread=thread, timeout=1800)
            self.keep('writer', thread)
            if self.written():
                raise RuntimeError('сценарист сломал текст, дописывая объяснения: ' + ' '.join(self.written())[:400])
        self.snapshot(force=True)
        (self.d / 'review' / 'lite-written.json').write_text(json.dumps({'at': now(), 'thread': thread}), encoding='utf-8')

    # ---------- edit ----------
    def snapshot(self, force=False):
        """The scriptwriter's slides.json as it went to the editor: review/slides-written.json (for seams())."""
        snap = self.d / 'review' / 'slides-written.json'
        if force or not snap.is_file():
            snap.write_text((self.d / 'slides.json').read_text(encoding='utf-8'), encoding='utf-8')

    @staticmethod
    def plain(x):
        return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', str(x or ''))).strip()

    def as_read(self, s):
        """A slide as the subscriber reads it: the cover lines make one sentence, the title runs into the body."""
        p, kind = self.plain, s.get('type')
        if kind == 'cover':
            line = ' '.join(p(x.get('t')) for x in s.get('lines') or [] if p(x.get('t')))
            return f'обложка «{line}»' + (f' + подпись «{p(s.get("aside"))}»' if p(s.get('aside')) else '')
        if kind == 'cta':
            parts = [p(s.get('kicker')), f'пиши [{p(s.get("word"))}] в комментариях' if p(s.get('word')) else '',
                     p(s.get('promise'))]
            return 'концовка ' + ' / '.join(f'«{x}»' for x in parts if x)
        body = s.get('body') if isinstance(s.get('body'), list) else [s.get('body')]
        head = ' '.join(x for x in (p(s.get('kicker')), p(s.get('accent'))) if x)
        return ' / '.join(f'«{x}»' for x in [head] + [p(b) for b in body] if x)

    def seams(self, thread):
        """Owner 13.10 «на первом слайде написано на ломаном русском» (net-20261013-miss-carousel): the editor swapped
        two of the three cover lines («сделают твой ИИ [полезнее]» → «твой ИИ сможет [больше]»), kept «Эти 3 проекта с
        GitHub», and replaced the paragraph that named the projects, leaving «С ними…» hanging. Point edits are never
        read as one sentence again and nobody reads the text after the editor, so one round on the editor's own thread
        with every slide put together as it is read. A failure here does not stop the order."""
        before = (self.load('review/slides-written.json', {}) or {}).get('slides') or []
        after = self.load('slides.json', {}).get('slides') or []
        rows = [f'{i}. {self.as_read(s)}' for i, s in enumerate(after, 1)]
        warn = ''
        if before and after and before[0].get('type') == after[0].get('type') == 'cover':
            old = [self.plain(x.get('t')) for x in before[0].get('lines') or []]
            new = [self.plain(x.get('t')) for x in after[0].get('lines') or []]
            kept = [i + 1 for i, x in enumerate(new) if i < len(old) and x == old[i]]
            if kept and len(kept) < len(new):
                which = (f'строка {kept[0]} осталась' if len(kept) == 1 else
                         f'строки {", ".join(map(str, kept))} остались')
                warn = (f'Внимание: на обложке ты поменял часть строк, а {which} от сценариста — проверь, что вместе с '
                        'новыми это одно согласованное предложение.\n')
        prompt = ('Последний шаг — склейки. Правки по кусочкам ломают фразу: строки обложки и абзацы читаются подряд. '
                  'Вот карусель так, как её читает подписчица (строки обложки — одно предложение, заголовок перетекает в '
                  'текст):\n' + '\n'.join(rows) + '\n' + warn +
                  'Прочитай каждый слайд одним куском и найди только ошибки языка: (1) обложка с подписью — одно '
                  'согласованное предложение: падеж, число, род («Эти 3 проекта с GitHub / сделают твой ИИ / [полезнее]» '
                  'или «С этими 3 проектами / твой ИИ сможет / [больше]», но не «Эти 3 проекта с GitHub / твой ИИ сможет '
                  '/ [больше]»); (2) «он / она / они / их / с ними / это / там» — ясно, к чему относится, и оно названо на '
                  'этом же слайде раньше; (3) обрывки и слова, оставшиеся от прошлой версии. Сломанное перепиши целиком: '
                  'обложку — все строки lines одной правкой, абзац — целым предложением; не влезает в лимит строки — '
                  'перестрой фразу, а не оставляй старую строку. Факты и лимиты — как в AGENTS.md. Что читается — не '
                  'трогай и стиль заново не шлифуй. Если правил — crs preview до ok:true. В конец notes/editor.md допиши '
                  'строку «Склейки: …» (что исправил или «всё читается»). Ответь одной строкой.')
        try:
            msg, thread = self.agents.run('editor-seams', prompt, role='editor', slug=self.slug, cwd=ROLES / 'editor',
                                          thread=thread, timeout=600, model=EDITOR)
        except RuntimeError as e:
            self.log('seams-failed', error=str(e)[:300])
            return thread
        changed = (self.load('slides.json', {}).get('slides') or []) != after
        self.log('seams', changed=changed, cover_kept=bool(warn), message=(msg or '')[:300])
        return thread

    def edit(self):
        """The editor (owner 10.10: «текст составлял прямолинейный робот»): rewrites the language itself — no scores,
        no returns — by the owner's examples bank; facts, numbers, names and the slide order stay."""
        if (self.d / 'review' / 'lite-edited.json').is_file():
            return
        self.log('stage', name='edit')
        self.state('editing', note='редактор шлифует текст')
        self.snapshot()  # orders written before 13.10 have none
        msg, thread = self.agents.run('editor', f'Заказ {self.slug}. Отредактируй текст карусели по AGENTS.md: банк примеров '
                                      'владельца, обложка — одна тема, живые полные предложения, без инструкций и '
                                      'терминов; факты и порядок не трогай. Затем crs preview до ok:true и notes/editor.md.',
                                      role='editor', slug=self.slug, cwd=ROLES / 'editor', timeout=1200, model=EDITOR)
        thread = self.seams(thread)
        c = self.load('review/checks.json') or {}
        if not c.get('ok'):  # the scriptwriter's clean text stays clean: one more short round, else stop
            msg, thread = self.agents.run('editor-fix', 'crs preview с ошибками: ' + '; '.join(c.get('errors', [])[:10]) +
                                          '. Исправь в slides.json (обложку — всеми строками lines разом, абзац — '
                                          'целым предложением, и перечитай слайд одним куском) и запусти crs preview '
                                          'до ok:true.', role='editor',
                                          slug=self.slug, cwd=ROLES / 'editor', thread=thread, timeout=900, model=EDITOR)
            if not (self.load('review/checks.json') or {}).get('ok'):
                raise RuntimeError('после редактора preview не чистый: ' + '; '.join((self.load('review/checks.json') or {})
                                                                                      .get('errors', [])[:5])[:400])
        (self.d / 'review' / 'lite-edited.json').write_text(json.dumps({'at': now(), 'thread': thread}), encoding='utf-8')
        self.log('edit-done', message=(msg or '')[:300])

    def materials(self):
        if (self.d / 'materials' / 'assets.md').is_file():
            return
        self.log('stage', name='materials')
        (self.d / 'materials').mkdir(exist_ok=True)
        kind = 'ролик (речь notes/donor-text.md, кадры donor/sheet-*.jpg)' if self.video() else 'карусель Instagram (donor/slide-NN.jpg)'
        msg, _ = self.agents.run('scout', f'Заказ {self.slug}. Донор — {kind}. Собери материалы по AGENTS.md.',
                                 role='scout', slug=self.slug, cwd=ROLES / 'scout', timeout=2400)
        if not (self.d / 'materials' / 'assets.md').is_file():
            (self.d / 'materials' / 'assets.md').write_text(msg or 'материалов нет', encoding='utf-8')

    # ---------- plan ----------
    PLAN_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['slides'], 'properties': {
        'slides': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': [
            'n', 'sample', 'size', 'adapt', 'media', 'logo', 'crab', 'row'], 'properties': {
            'n': {'type': 'integer'}, 'sample': {'type': 'string'}, 'size': {'type': 'string', 'enum': ['S', 'M', 'L']},
            'adapt': {'type': 'string'}, 'media': {'type': 'array', 'items': {'type': 'string'}}, 'logo': {'type': 'string'},
            'crab': {'type': 'object', 'additionalProperties': False, 'required': ['motion', 'note'], 'properties': {
                'motion': {'type': 'string'}, 'note': {'type': 'string'}}},
            # Б1 (27.10): the row under the window — «задача → инструмент → результат»; [] — no row
            'row': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                                               'required': ['icon', 'logo', 'label', 'hot'], 'properties': {
                'icon': {'type': 'string'}, 'logo': {'type': 'string'}, 'label': {'type': 'string'},
                'hot': {'type': 'boolean'}}}}}}}}}
    ROW_ICONS = {'globe', 'file', 'zap', 'palette', 'chat', 'tool', 'eye', 'loop', 'store', 'spark', 'search', 'table', 'mail',
                 'calendar', 'code', 'image', 'video', 'user', 'check', 'clock', 'folder', 'phone', 'money', 'chart', 'lock',
                 'star'}  # crs.ICONS

    @staticmethod
    def samples():
        """Usable library samples: id -> its passport (card.md)."""
        out = {}
        for d in sorted((LIB / 'samples').glob('*')):
            card = d / 'card.md'
            if (d / 'insert.html').is_file() and card.is_file():
                text = card.read_text(encoding='utf-8').strip()
                if not text.upper().startswith('НЕ ПОДХОДИТ'):
                    out[d.name] = text
        return out

    @staticmethod
    def families():
        fam = {}
        try:
            for f in json.loads((OBR_LIB / 'index' / 'families.json').read_text())['families']:
                for m in f['members']:
                    fam[m] = f['id']
        except (OSError, ValueError, KeyError):
            pass
        return fam

    @staticmethod
    def motions():
        return sorted(p.stem for p in (LIB / 'crab' / 'cards').glob('*.md'))

    def keys(self):
        k = {'logo': sorted(p.name[:-len('-logo.png')] for p in (self.d / 'shots').glob('*-logo.png')),
             'shot': sorted(p.name[:-len('-card.jpg')] for p in (self.d / 'shots').glob('*-card.jpg')),
             'clip': sorted(p.name[:-len('-clip.jpg')] for p in (self.d / 'media').glob('*-clip.jpg')),
             'live': sorted(p.name[:-len('-live.jpg')] for p in (self.d / 'media').glob('*-live.jpg'))}
        return k

    @staticmethod
    def norm(value):
        return re.sub(r'[^a-zа-я0-9]+', '', str(value or '').lower().replace('ё', 'е'))

    def check(self, plan, slides):
        errs, have, names, keys = [], self.samples(), set(self.motions()), self.keys()
        media = set(keys['logo']) | set(keys['shot']) | set(keys['clip']) | set(keys['live'])
        rows = plan.get('slides') or []
        if [r['n'] for r in rows] != list(range(1, len(slides) + 1)):
            errs.append(f'нужно ровно {len(slides)} строк, n = 1…{len(slides)} по порядку')
        seen_c = {}
        used = [r['sample'] for r in rows]
        # owner 27.10: in a selection each product gets its own GitHub card or site — those windows may repeat
        free = ('w-prompt', 'w-github', 'w-site', 'w-video', 'w-pair')
        for k, smp in enumerate(used):  # owner 10.10 «вставка дублируется»: a window twice at most, never side by side
            if not smp or smp in free:
                continue
            if used[:k + 1].count(smp) == 3:
                errs.append(f'слайд {rows[k]["n"]}: окно {smp} уже дважды — возьми другое окно')
            if k and used[k - 1] == smp:
                errs.append(f'слайд {rows[k]["n"]}: окно {smp} как на соседнем слайде {rows[k - 1]["n"]} — возьми другое')
        assets = self.d / 'materials' / 'assets.md'
        github = set(re.findall(r'^github\s+([\w.-]+)\s*:', assets.read_text(encoding='utf-8'), flags=re.M)
                     ) if assets.is_file() else set()
        material = set(keys['shot']) | set(keys['clip']) | set(keys['live']) | github
        media |= github  # a w-github window names its project's data key (27.10 the director did, and was refused)
        # owner 28.10 «вставки должны быть понятными, а не просто строка»: a project with its own clip shows it
        repos = dict((k, (o, rp)) for k, o, rp in re.findall(r'^github\s+([\w.-]+)\s*:\s*owner=([\w.-]+),\s*repo=([\w.-]+)',
                                                            assets.read_text(encoding='utf-8'), flags=re.M)
                     ) if assets.is_file() else {}
        planned = {k for r in rows for k in r.get('media') or []}
        seen_m = {}
        for r in rows:
            n = r['n']
            s = slides[n - 1] if 1 <= n <= len(slides) else {}
            for k in r['media']:
                if k in seen_m:
                    errs.append(f'слайд {n}: материал {k} уже в окне слайда {seen_m[k]} — один материал один раз')
                seen_m.setdefault(k, n)
            # owner 27.10: «хоть что-нибудь, после чего человек поймёт, о чём речь» — a tool with material gets a window
            lk = self.norm(r['logo'])
            if r['sample'] in ('', 'w-list') and s.get('type') not in ('cover', 'cta') and len(lk) >= 3:
                own = sorted(k for k in material if lk in self.norm(k))
                if own:
                    errs.append(f'слайд {n}: про {r["logo"]} есть материал ({", ".join(own)}) — поставь окно с ним, а не список и не пустую карточку: '
                                'карточку GitHub, первый экран сайта или отрезок с продуктом')
            smp = r['sample']
            if smp in ('', 'w-github', 'w-tiles', 'w-list') and s.get('type') not in ('cover', 'cta'):
                said = self.norm(r.get('adapt'))
                named = [k for k, (o, rp) in repos.items()
                         if k in r['media'] or (len(self.norm(rp)) >= 4 and self.norm(rp) in said)]
                shown = [m for m in r['media'] if m in keys['clip']]  # a project already showing its clip (or a qa
                # variant of it, «<key>-readable») is fine
                own = [c for k in named if not any(m == k or m.startswith(k + '-') for m in shown)
                       for c in keys['clip'] if (c == k or c.startswith(k + '-')) and c not in planned]
                if own:
                    errs.append(f'слайд {n}: у проекта есть отрезок {", ".join(own)} — покажи его: w-github с clip '
                                f'(media [{own[0]}])' + (', два проекта — w-pair' if len(named) > 1 else '') +
                                ' (владелец 28.10: «вставки должны быть понятными, а не просто строка не пойми чего»)')
            if smp == 'w-pair' and len([k for k in r['media'] if k in keys['clip'] or k in keys['live']]) != 2:
                errs.append(f'слайд {n}: w-pair — два проекта, у каждого свой отрезок: в media ровно два ключа отрезков')
            if s.get('type') == 'cta' and smp:
                errs.append(f'слайд {n}: у концовки вставки нет (карточка комментария) — sample пустой')
            elif s.get('type') == 'cover' and smp:  # owner 10.10: «на первом слайде вставку лучше не делать»
                errs.append(f'слайд {n}: на обложке окна нет — sample пустой (иконка главного инструмента и краб)')
            if r['size'] == 'L' and smp != 'w-prompt':  # owner 10.10: large only for a prompt to be read in full
                errs.append(f'слайд {n}: размер L — только у окна промпта (w-prompt); остальным S или M')
            if smp and smp not in have:
                errs.append(f'слайд {n}: окна {smp!r} нет в библиотеке (есть: {", ".join(sorted(have))})')
            if s.get('type') == 'cta' and r['logo']:
                errs.append(f'слайд {n}: на концовке логотипа нет — logo пустой')
            # owner 10.10: «иконок почему-то нет» — a slide that names a tool shows its real logo
            if s.get('type') != 'cta' and not r['logo']:
                text = self.norm(' '.join(str(s.get(k) or '') for k in ('kicker', 'accent', 'title', 'body', 'aside'))
                                 + ' '.join(str(x.get('t', '')) for x in s.get('lines') or []))
                named = [k for k in keys['logo'] if len(self.norm(k)) >= 3 and self.norm(k) in text]
                if named:
                    errs.append(f'слайд {n}: на слайде есть {", ".join(named)} — поставь логотип (logo)')
            for k in r['media']:
                if k not in media:
                    errs.append(f'слайд {n}: материала {k!r} нет (есть: {", ".join(sorted(media)) or "ничего"})')
            row = r.get('row') or []  # Б1 (27.10): the row under the window
            if row and s.get('type') in ('cover', 'cta'):
                errs.append(f'слайд {n}: на обложке и концовке строки-цепочки нет — row пустой')
            if len(row) > 4 or len(row) == 1:
                errs.append(f'слайд {n}: в цепочке 2–4 узла (сейчас {len(row)}) или row пустой')
            if sum(1 for i in row if i.get('hot')) > 1:
                errs.append(f'слайд {n}: в цепочке выделен один узел (hot) — главный')
            for i in row:
                if i.get('logo') and i['logo'] not in keys['logo']:
                    errs.append(f'слайд {n}: в цепочке логотипа {i["logo"]!r} нет (есть: {", ".join(keys["logo"]) or "ничего"})')
                elif not i.get('logo') and i.get('icon') not in self.ROW_ICONS:
                    errs.append(f'слайд {n}: в цепочке иконки {i.get("icon")!r} нет (есть: {", ".join(sorted(self.ROW_ICONS))})')
                if not str(i.get('label') or '').strip() or len(str(i.get('label'))) > 14:
                    errs.append(f'слайд {n}: подпись узла цепочки «{i.get("label")}» — 1–14 знаков')
            if r['logo'] and r['logo'] not in keys['logo']:
                errs.append(f'слайд {n}: логотипа {r["logo"]!r} нет (есть: {", ".join(keys["logo"]) or "ничего"})')
            m = r['crab']['motion']
            if m not in names:
                errs.append(f'слайд {n}: движения краба {m!r} нет')
            elif m in seen_c:
                errs.append(f'слайд {n}: движение краба {m} уже на слайде {seen_c[m]}')
            else:
                seen_c[m] = n
        return errs

    def catalog(self):
        fam = self.families()
        rows = []
        for sid, card in self.samples().items():
            rows.append(f'### {sid} (семейство {fam.get(sid, "своё")})\n' + card[:900])
        return '\n\n'.join(rows)

    def plan(self):
        if (self.d / 'review' / 'lite-plan.json').is_file():
            return
        self.log('stage', name='plan')
        self.state('planning', note='режиссёр выбирает вставки и краба')
        slides = self.load('slides.json')['slides']
        text = json.dumps([{'n': i, **{k: s.get(k) for k in ('type', 'lines', 'kicker', 'accent', 'title', 'body', 'see',
                                                             'content', 'word') if s.get(k)}}
                           for i, s in enumerate(slides, 1)], ensure_ascii=False, indent=1)
        crabs = '\n'.join(f'- {n}: ' + self.read(LIB / 'crab' / 'cards' / f'{n}.md', 260).replace('\n', ' ')
                          for n in self.motions())
        keys = self.keys()
        images = sorted((LIB / 'index').glob('sheet-*.jpg')) + [LIB / 'crab' / 'sheet-crab.jpg']
        base = (self.read(ROLES / 'director.md') +
                f'\n\n## Слайды (сценарист)\n```json\n{text}\n```' +
                f'\n\n## Что донор показывает на экране (donor-facts.md)\n{self.read("notes/donor-facts.md", 8000)}' +
                f'\n\n## Материалы (сборщик материалов)\n{self.read("materials/assets.md", 12000)}\n\nКлючи файлов: '
                + json.dumps(keys, ensure_ascii=False) +
                f'\n\n## Каталог библиотеки вставок (паспорта образцов; кадры — на листах, номер на каждом)\n{self.catalog()}' +
                f'\n\n## Движения краба (лист движений — последняя картинка)\n{crabs}')
        msg, _ = self.agents.run('director', base + f'\n\nПриложено листов: {len(images)}.', images=[i for i in images if i.is_file()],
                                 schema=self.PLAN_SCHEMA, timeout=2400)
        plan = json.loads(re.search(r'\{.*\}', msg, re.S).group())
        for rnd in range(3):
            errs = self.check(plan, slides)
            if not errs:
                break
            self.log('plan-check', round=rnd + 1, errors=errs[:12])
            msg, _ = self.agents.run(f'director-fix{rnd + 1}', base + '\n\nПрограмма нашла нарушения правил. Исправь их и '
                                     'верни ПОЛНЫЙ план тем же JSON:\n- ' + '\n- '.join(errs) + '\n\nТвой план:\n' +
                                     json.dumps(plan, ensure_ascii=False), schema=self.PLAN_SCHEMA, timeout=1800)
            plan = json.loads(re.search(r'\{.*\}', msg, re.S).group())
        errs = self.check(plan, slides)
        (self.d / 'review' / 'lite-plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding='utf-8')
        self.log('plan-done', slides=len(plan['slides']), errors=errs)

    # ---------- regions ----------
    def regions(self):
        if (self.d / 'review' / 'regions.json').is_file() and self.load('review/lite-regions.json'):
            return
        self.log('stage', name='regions')
        plan = self.load('review/lite-plan.json')
        spec = self.load('slides.json')
        have = self.samples()
        for r in plan['slides']:
            if not 1 <= r['n'] <= len(spec['slides']):
                continue
            s = spec['slides'][r['n'] - 1]
            if r['sample'] and r['sample'] in have and s.get('type') != 'cta':
                s['card'] = {'kind': 'lib', 'sample': r['sample'], 'size': r['size']}
            elif s.get('type') != 'cta':
                s.pop('card', None)
            if s.get('type') != 'cta' and r['logo'] and (self.d / 'shots' / f'{r["logo"]}-logo.png').is_file():
                s['logo'] = r['logo']
            else:
                s.pop('logo', None)
            row = [{k: v for k, v in (('icon', i.get('icon')), ('logo', i.get('logo')), ('label', i.get('label')),
                                      ('hot', i.get('hot'))) if v}
                   for i in r.get('row') or []
                   if not i.get('logo') or (self.d / 'shots' / f'{i["logo"]}-logo.png').is_file()]
            if row and s.get('type') not in ('cover', 'cta') and r['sample'] != 'w-prompt':  # 28.10: the prompt takes
                s['row'] = row                                                                # the whole place
            else:
                s.pop('row', None)
            s.pop('shot', None)
        tmp = self.d / '.slides.json.partial'
        tmp.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(self.d / 'slides.json')
        r = self.crs('regions', self.slug)
        if not r.get('ok'):
            raise RuntimeError('места вставок: ' + str(r.get('error'))[:400])
        (self.d / 'review' / 'lite-regions.json').write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
        self.log('regions', smaller=r.get('smaller'), changed=r.get('changed'), dropped=r.get('dropped'))

    # ---------- build ----------
    def builder_prompt(self, n, s, row, reg):
        sample = (s.get('card') or {}).get('sample')
        lines = [f'slug: {self.slug}. Каталог заказа: {self.d}. Твой слайд: {n} (файлы inserts/s{n:02d}.html и '
                 f'inserts/s{n:02d}-crab.html).',
                 'Слайд (текст уже стоит):\n```json\n' + json.dumps({k: v for k, v in s.items() if k not in ('card', 'photo')},
                                                                  ensure_ascii=False, indent=1) + '\n```',
                 'План режиссёра:\n```json\n' + json.dumps(row, ensure_ascii=False, indent=1) + '\n```',
                 'Место и кадр (координаты слайда): ' + json.dumps({k: reg.get(k) for k in ('photo', 'insert', 'heroine', 'cat', 'text')
                                                                    + (('design', 'crab') if self.cards() else ())},
                                                                   ensure_ascii=False)]
        if self.cards() and s.get('type') in BODY:  # owner 20.10: cards — the window under the text, the crab in the footer
            c = reg.get('crab') or {'x': 620, 'y': 1182, 'px': 7}
            lines.append(f'Слайд — карточка без фото (раздел «Карточки» в AGENTS.md): окно стоит под текстом во всю ширину '
                         f'(insert); код окна раскладывается в месте design {reg.get("design")} и на слайде увеличен в '
                         f'~{round((reg.get("insert") or [0, 0, 960])[2] / max(1, (reg.get("design") or [640])[0]), 2)} раза. '
                         f'Краб — в подвале между ником и «листай»: Crab(tl, \'#crab-{n}\', {{x: {c["x"]}, y: {c["y"]}, '
                         f'px: {c["px"]}, …}}) — эти x, y, px не меняй, движение — на месте (в подвале ~240 px по ширине).')
        if sample:
            lines.append(f'Образец {sample}: {LIB / "samples" / sample}/insert.html, card.md, m-still.png')
        else:
            lines.append('Вставки на этом слайде нет — только краб (inserts/s%02d-crab.html).' % n)
        lines.append(f'Движение краба: {LIB / "crab" / "cards" / (row["crab"]["motion"] + ".md")}')
        lines.append('Материалы — materials/assets.md; файлы shots/ и media/ заказа.')
        return '\n'.join(lines)

    def build(self, only=None):
        plan = self.load('review/lite-plan.json')
        spec = self.load('slides.json')
        regions = {r['n']: r for r in self.load('review/regions.json', [])}
        todo = {}
        for row in plan['slides']:
            n = row['n']
            if only is not None and n not in only:
                continue
            if only is None and (self.d / 'inserts' / f's{n:02d}-crab.html').is_file() and (
                    not (spec['slides'][n - 1].get('card') or {}).get('kind') == 'lib'
                    or (self.d / 'inserts' / f's{n:02d}.html').is_file()):
                continue
            todo[n] = row
        if not todo:
            return
        self.log('stage', name='build', slides=sorted(todo))
        self.state('building', note=f'сборщики собирают слайды: {len(todo)}')

        def one(n, row):
            s = spec['slides'][n - 1]
            msg, thread = self.agents.run(f'builder-{n:02d}', self.builder_prompt(n, s, row, regions.get(n, {})),
                                          role='builder', slug=self.slug, cwd=ROLES / 'builder', timeout=2400,
                                          model=BUILDER)
            self.keep(f'builder-{n}', thread)
            return msg

        results = parallel({n: (lambda n=n, r=r: one(n, r)) for n, r in todo.items()})
        failed = {k: str(v)[:200] for k, v in results.items() if isinstance(v, BaseException)}
        self.log('build-done', failed=failed)

    # ---------- gift ----------
    def gift(self):
        """The gift agent while the slides are built (owner 18.10 «подключай агента подарка в сборку»); never raises."""
        try:
            import gift_check
            import gift_lite
            if self.gift_kept():
                return  # «Продолжить» or a rework: done already
            count, promise = gift_check.promised(self.d)
            if 'гайд' in promise.lower() and 'прокачать' in promise.lower():
                self.log('gift', skipped='запасной подарок — остаётся как у сценариста')
                return
            gift, backup = self.d / 'notes' / 'gift.md', self.d / 'notes' / 'gift-writer.md'
            if gift.is_file() and not backup.is_file():
                backup.write_text(gift.read_text(encoding='utf-8'), encoding='utf-8')
            self.log('stage', name='gift')
            if self.new_gift_agent():
                result = self.gift_agent()
                if result.get('ok') and (self.d / 'gift' / 'gift.md').is_file():
                    gift.write_text((self.d / 'gift' / 'gift.md').read_text(encoding='utf-8'), encoding='utf-8')
                    check = result.get('check') or {}
                    (self.d / 'notes' / 'gift-check.json').write_text(json.dumps(
                        {'ok': True, 'agent': 'new', 'errors': [], 'warnings': result.get('warnings') or [],
                         'type': result.get('type'), 'word': result.get('word'), 'promise': result.get('promise'),
                         'items': check.get('items'), 'prompts': check.get('prompts'),
                         'commands_verified': check.get('commands_verified'), 'chars': result.get('chars'),
                         'seconds': result.get('seconds'), 'fix_rounds': result.get('fix_rounds')},
                        ensure_ascii=False, indent=1), encoding='utf-8')
                    self.log('gift-done', ok=True, agent='новый', type=result.get('type'), seconds=result.get('seconds'),
                             commands=check.get('commands_verified'), prompts=check.get('prompts'), kept='агент')
                    return
                self.log('gift-new-failed', errors=(result.get('errors') or [])[:6])
            try:
                result = gift_lite.run(self.slug, agents=self.agents)
            except Exception as e:  # noqa: BLE001 — the writer's gift is still there
                result = {'ok': False, 'errors': ['агент подарка: ' + str(e)[:200]]}
            if not result.get('ok') and backup.is_file():
                gift.write_text(backup.read_text(encoding='utf-8'), encoding='utf-8')
            self.log('gift-done', ok=bool(result.get('ok')), errors=(result.get('errors') or [])[:6],
                     seconds=result.get('seconds'), commands=result.get('commands_verified'),
                     kept='агент' if result.get('ok') else 'сценарист')
        except Exception as e:  # noqa: BLE001 — a gift problem must never stop the carousel
            self.log('gift-failed', error=str(e)[:300])

    def gift_kept(self):
        """The gift is done already (notes/gift-check.json) — unless the ending's word or promise changed since. Owner
        27.10: a rework ran the writer again, it wrote its own gift over the agent's notes/gift.md and that went to the
        bot; the agent's checked gift comes back to notes/. A changed ending — the gift is made again for it."""
        if not (self.d / 'notes' / 'gift-check.json').is_file():
            return False
        done = self.load('notes/gift-check.json', {}) or {}
        rows = self.load('slides.json', []) or []
        rows = rows.get('slides', []) if isinstance(rows, dict) else rows
        row = next((r for r in reversed(rows) if isinstance(r, dict) and r.get('type') == 'cta'), {})
        now = (str(row.get('word') or '').strip(), str(row.get('promise') or '').strip())
        gift, agent = self.d / 'notes' / 'gift.md', self.d / 'gift' / 'gift.md'
        if done.get('agent') != 'new' or not all(now) or now == (done.get('word'), done.get('promise')):
            if done.get('agent') == 'new' and agent.is_file() and (
                    not gift.is_file() or gift.read_text(encoding='utf-8') != agent.read_text(encoding='utf-8')):
                gift.write_text(agent.read_text(encoding='utf-8'), encoding='utf-8')
                self.log('gift-restored', note='сценарист переписал notes/gift.md — вернула подарок агента')
            return True
        (self.d / 'notes' / 'gift-check.json').unlink()
        if gift.is_file():  # the writer's gift of the new ending is the fallback now
            (self.d / 'notes' / 'gift-writer.md').write_text(gift.read_text(encoding='utf-8'), encoding='utf-8')
        self.log('gift-redo', was=[done.get('word'), done.get('promise')], now=list(now))
        return False

    def new_gift_agent(self):
        """job.json, else engine.json → gift_agent: false — the old agent only (as before 22.10)."""
        job = self.job()
        if job.get('gift_agent') is not None:
            return job['gift_agent'] is not False
        try:
            engine = json.loads((CODE / 'engine.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            engine = {}
        return engine.get('gift_agent', True) is not False

    def gift_agent(self):
        """The videos' gift agent on this carousel: its result (gift-work/gift.json); passed — the checked gift is in
        gift/. Its attempts go to this log as lite-gift-agent."""
        logs = self.d / 'agent' / 'gift'
        logs.mkdir(parents=True, exist_ok=True)
        (self.d / 'gift-work' / 'gift.json').unlink(missing_ok=True)
        shutil.rmtree(self.d / 'gift', ignore_errors=True)  # a resumed order: no plan.json of a gift not in notes/
        with (logs / 'cli.stderr.log').open('w', encoding='utf-8') as err:
            p = subprocess.Popen(['/usr/bin/python3', str(GIFT_AGENT), str(self.d), 'carousel'], stdout=subprocess.PIPE,
                                 stderr=err, stdin=subprocess.DEVNULL, text=True, env=codex_run.env())
            timer = threading.Timer(GIFT_TIMEOUT, p.kill)
            timer.start()
            try:
                for line in p.stdout:
                    try:
                        data = json.loads(line)
                    except ValueError:
                        continue  # the closing result is printed across lines; it is read from gift.json below
                    if isinstance(data, dict) and data.get('stage') in ('gift-agent', 'gift-inputs-late'):
                        self.log(data.pop('stage'), **data)
                p.wait()
            finally:
                timer.cancel()
        result = self.load('gift-work/gift.json')
        if isinstance(result, dict):
            return result
        tail = (logs / 'cli.stderr.log').read_text(encoding='utf-8', errors='replace').strip()[-300:]
        return {'ok': False, 'errors': [f'агент подарков не закончил (код {p.returncode}): {tail}']}

    # ---------- finish ----------
    QA_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['slides'], 'properties': {
        'slides': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                                              'required': ['n', 'ok', 'window', 'text'], 'properties': {
            'n': {'type': 'integer'}, 'ok': {'type': 'boolean'}, 'window': {'type': 'string'}, 'text': {'type': 'string'}}}}}}
    QA_ROUNDS = 2
    INSERT_WORDS = ('вставк', 'краб', 'карточк', 'скрипт', 'окн', 'focus', 'плашк')

    def qa(self, rnd):
        """Owner 27.10 «главное чтобы качество было как у тебя»: the finished stills seen as the subscriber sees them —
        cut, unclear, tiny, harmful or off-topic windows, broken headlines (agent-lite/qa.md). [{n, window, text}] to
        fix; review/qa-<rnd>.json keeps the whole answer."""
        spec = self.load('slides.json')['slides']
        shots = [self.d / 'review' / 'preview' / f'slide-{n:02d}.png' for n in range(1, len(spec) + 1)]
        if not all(x.is_file() for x in shots):
            return []
        keys = ('type', 'tag', 'kicker', 'accent', 'mark', 'body', 'lines', 'aside', 'word', 'promise', 'row')
        text = json.dumps([{'n': i, **{k: s.get(k) for k in keys if s.get(k)}, 'окно': (s.get('card') or {}).get('sample')}
                           for i, s in enumerate(spec, 1)], ensure_ascii=False, indent=1)
        msg, _ = self.agents.run(f'qa-{rnd}', self.read(ROLES / 'qa.md') + f'\n\n## Слайды (текст и окно)\n```json\n{text}\n```'
                                 f'\n\n## Материалы разведчика (что нашёл и что закрыто или недоступно)\n'
                                 f'{self.read("materials/assets.md", 6000)}'
                                 f'\n\nПриложено кадров: {len(shots)}, по порядку слайдов.', images=shots,
                                 schema=self.QA_SCHEMA, timeout=1500)
        data = json.loads(re.search(r'\{.*\}', msg, re.S).group())
        (self.d / 'review' / f'qa-{rnd}.json').write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        bad = [x for x in data.get('slides') or [] if not x.get('ok') and (str(x.get('window') or '').strip()
                                                                          or str(x.get('text') or '').strip())]
        self.log('qa', round=rnd, bad=[x['n'] for x in bad], notes=[f'{x["n"]}: {x.get("window") or ""} {x.get("text") or ""}'[:200]
                                                                    for x in bad])
        return bad

    def repair(self, fix_builders, text_errs, tag='fix', who='Общая проверка карусели нашла на твоём слайде: ', how=''):
        """Builders fix their slides' windows, the writer — the text (in parallel)."""
        jobs = {}
        plan = {row['n']: row for row in self.load('review/lite-plan.json')['slides']}
        spec = self.load('slides.json')
        regions = {x['n']: x for x in self.load('review/regions.json', [])}
        for n, es in fix_builders.items():
            thread = self.threads.get(f'builder-{n}')
            text = (who + '; '.join(es) + (how or f'. Исправь inserts/s{n:02d}.html / s{n:02d}-crab.html и проверь crs slide.'))
            if not thread and n in plan:  # a resumed order: the builder's context is gone, give it the task again
                text = self.builder_prompt(n, spec['slides'][n - 1], plan[n], regions.get(n, {})) + '\n\n' + text
            jobs[f'b{n}'] = (lambda n=n, text=text, thread=thread: self.agents.run(
                f'builder-{n:02d}-{tag}', text, role='builder', slug=self.slug, cwd=ROLES / 'builder', thread=thread,
                timeout=1500, model=BUILDER))
        if text_errs:
            jobs['writer'] = lambda: self.agents.run(
                f'writer-{tag}', 'Вставки и краб уже стоят. Проверка нашла в тексте: ' + '; '.join(text_errs[:10]) +
                '. Исправь только текст в slides.json через edit_file (tag, kicker, accent, mark, body, строку-цепочку row; '
                'поля card, logo, photo не трогай) и запусти crs preview — окна исправляют другие.', role='writer',
                slug=self.slug, cwd=ROLES / 'writer', thread=self.threads.get('writer'), timeout=1500)
        if jobs:
            parallel(jobs)

    def checked(self, r, rnd=0):
        """A preview with errors: its findings go to the builders and the writer, then a fresh preview."""
        if r.get('ok') and not [x for x in r.get('todo', []) if 'вставку' in x]:
            return r
        errs = r.get('errors') or [r.get('error') or '']
        self.log('preview', ok=False, errors=errs[:12], todo=r.get('todo'))
        by_slide = {}
        for e in errs + [x for x in r.get('todo', []) if 'вставку' in x]:
            m = re.match(r'слайд (\d+)', e)
            if m:
                by_slide.setdefault(int(m.group(1)), []).append(e)
        words = self.INSERT_WORDS
        fix_builders = {n: es for n, es in by_slide.items() if any(any(w in e for w in words) for e in es)}
        text_errs = [e for n, es in by_slide.items() for e in es if not any(w in e for w in words)]
        text_errs += [e for e in errs if not re.match(r'слайд \d+', e)]
        self.repair(fix_builders, text_errs, tag=f'fix{rnd or ""}')
        return self.crs('preview', self.slug)

    def finish(self):
        self.log('stage', name='finish')
        self.state('checking', note='проверка всех слайдов')
        r = self.checked(self.crs('preview', self.slug))
        for rnd in range(1, self.QA_ROUNDS + 1):  # owner 27.10: the finished stills seen with eyes, as the owner does
            if not r.get('ok'):
                break
            self.state('checking', note=f'взгляд на готовые кадры, круг {rnd}')
            try:
                bad = self.qa(rnd)
            except Exception as e:  # noqa: BLE001 — the look is a help, never a stop
                self.log('qa-failed', round=rnd, error=str(e)[:300])
                break
            if not bad:
                break
            self.repair({x['n']: [str(x['window'])] for x in bad if str(x.get('window') or '').strip()},
                        [f'слайд {x["n"]}: {x["text"]}' for x in bad if str(x.get('text') or '').strip()], tag=f'qa{rnd}',
                        who='Взгляд на готовый кадр твоего слайда (как его увидит подписчица) нашёл: ',
                        how='. Исправь inserts/sNN.html: поправь P окна, а если снимок мелкий, пустой, обрезанный или '
                            'непонятный — замени окно схемой из библиотеки по тексту слайда (w-chat, w-check, w-tiles, '
                            'w-list, w-ba или w-github: скопируй код образца целиком и заполни P); проект — не плитками '
                            'и не строкой названия: есть его отрезок — w-github с clip, два проекта — w-pair (владелец '
                            '28.10). Потом crs slide и '
                            'посмотри кадр глазами: всё ли видно целиком и понятно ли за секунду.')
            r = self.checked(self.crs('preview', self.slug), rnd)
        self.log('preview', ok=bool(r.get('ok')), errors=(r.get('errors') or [])[:12], warnings=len(r.get('warnings') or []))
        if not r.get('ok'):
            raise RuntimeError('после правок preview не чистый: ' + '; '.join((r.get('errors') or [r.get('error') or ''])[:5])[:500])
        self.state('rendering', note=None)
        r = self.crs('render', self.slug, timeout=4 * 3600)
        self.log('render', ok=bool(r.get('ok')), error=r.get('error'))
        if not r.get('ok'):
            raise RuntimeError('рендер: ' + str(r.get('error'))[:400])


def main():
    slug = sys.argv[1]
    run = Run(slug)
    (run.d / 'inserts').mkdir(exist_ok=True)  # marks the order as light for crs (lite())
    began = time.monotonic()
    try:
        run.state('producing', pipeline='lite', started=now(), note='сценарист и сборщик материалов')
        run.fetch()
        run.state('producing', note='сценарист и сборщик материалов')
        results = parallel({'write': lambda: (run.write(), run.edit()), 'materials': run.materials})
        for k, v in results.items():
            if isinstance(v, BaseException):
                if k == 'write':
                    raise v
                run.log('materials-failed', error=str(v)[:300])
        if os.environ.get('LITE_UNTIL') == 'materials':  # a test run: text and materials only
            run.log('stopped', until='materials')
            run.state('paused', note='остановлено после текста и материалов (тест)')
            return 0
        gift = threading.Thread(target=run.gift, name='gift', daemon=True)  # beside plan…build, done before render
        gift.start()
        run.plan()
        run.regions()
        run.build()
        gift.join()
        run.finish()
        minutes = round((time.monotonic() - began) / 60, 1)
        run.log('done', minutes=minutes)
        run.state('done', finished=now(), note=f'готово за {minutes} мин')
        return 0
    except BaseException as e:  # noqa: BLE001 — the panel shows «Продолжить» with the reason
        run.log('failed', error=str(e)[:500])
        run.state('stuck', note=str(e)[:500])
        return 1


if __name__ == '__main__':
    sys.exit(main())
