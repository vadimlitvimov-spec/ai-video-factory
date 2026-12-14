"""Графика «Студии», система v2 (22.11.2026). Владелец: «ролики должны получаться качественными и предсказуемыми… хорошее
качество должно обеспечиваться устройством процесса, а не удачной случайной попыткой».

Чем отличается от v1 (tools/studio_graphics.py), коротко — и какую причину нестабильности убирает каждое:
  1. ЗАМЫСЕЛ ВЫБИРАЕТСЯ, а не берётся первым пришедшим: сессия studio-concept пишет три содержательно разных замысла
     (concepts.json), отдельная короткая сессия studio-judge оценивает их по одной рубрике (жёсткие отказы + баллы), код
     берёт лучший без отказов. Аудит 22.11: хит и брак одного дня различались только замыслом, а он решался одной попыткой.
  2. ОДНО ОПИСАНИЕ СЦЕНЫ: spec.ts (время, куски, рамки, тексты, события, паузы) — из него код сцен берёт место кусков,
     layout.ts — рамки, проверки — что мерить. Самоотчёта «таблица окон 29–34 %» больше нет: доли и длины считает код,
     а pixelcheck сверяет описание с настоящими пикселями.
  3. ПРЕДПРОСМОТР ДО ПОЛНОГО РЕНДЕРА: preview2.sh снимает ключевые кадры и куски движения из spec.ts, проверяет их; брак
     постановки возвращается сессии постановки (studio-stagefix, до двух раз), а не латается звуками на сборке.
  4. ДЕФЕКТ ЧИНИТ ТОТ ЭТАП, ЧТО ЕГО ПОРОДИЛ: замысел не ставится (автор пишет concept-problem.json или постановка дважды
     не проходит по композиции) — берётся следующий замысел из трёх (один раз); брак постановки на сборке — правится в
     spec.ts и сценах (в v1 часть 2 сцены трогать не могла).
  5. ИСЧЕРПАННЫЕ ПОПЫТКИ НЕ ДЕЛАЮТ ПЛОХОЙ РОЛИК ХОРОШИМ: нет обхода «рендеры кончились — выдать как есть». Проверка цеха
     вернула брак — +1 рендер (потолок RENDER_CAP_MAX), не вышло за FIX_ROUNDS — заказ останавливается со статусом и причиной.
  6. «ЖИВОСТЬ» — НЕ МЕРКА: энергия движения только справка; брак — настоящее зависание, пропавшее главное событие.
  7. ВОСПРОИЗВОДИМОСТЬ: в episodes/<slug>/order/versions.json — хэши правил, кода, шаблона, настроек; правила лежат
     в rules-archive/<хэш>/ навсегда.
Включение: job.json → studio_v2: true (на заказ) или engine.json → claude.studio_pipeline: 2 (для новых заказов сети).
Без этого заказ идёт по v1 как раньше. Пробы на архивных заказах — tools/studio_trial.py (ничего не публикует).
"""
import hashlib
import json
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import codex_cover as CC
import studio_graphics as S

STUDIO = S.STUDIO
RULES = {'studio': 'ORDER-v2.md', 'studio-concept': 'CONCEPT-v2.md', 'studio-judge': 'JUDGE-v2.md'}
MANIFEST = STUDIO / 'rules-v2.manifest.json'
ARCHIVE_RULES = STUDIO / 'rules-archive'
STATE = 'broll/studio-v2.json'
STATUS = 'broll/studio-status.json'
MODEL, EFFORT = S.MODEL, S.EFFORT
SESSION_LIMIT, SHORT_LIMIT = S.SESSION_LIMIT, 2 * 3600
CONCEPT_ROUNDS = 2          # замыслы → выбор; ни один не прошёл — второй круг с причинами судьи, потом владелец
STAGEFIX_ROUNDS = 2         # брак предпросмотра → сессия правки постановки, не больше двух раз
CONCEPT_SWITCHES = 1        # замысел не ставится → следующий из трёх, один раз
FIX_ROUNDS = 3              # возвраты проверки цеха на сборке
RENDER_CAP, RENDER_CAP_MAX = 2, 4
SIMILAR = 0.55              # замыслы «одинаковые», если их ключевые слова совпадают больше чем на 55 %
MARKS = {'concepts': 'ЗАМЫСЛЫ ГОТОВЫ', 'judge': 'ВЫБОР ГОТОВ', 'stage': 'РАСКАДРОВКА ГОТОВА', 'video': 'РОЛИК ГОТОВ'}
STAGE_SCRIPTS = ('tsc', 'still', 'spec2', 'preview2', 'render', 'check2', 'cover', 'cover-pose')
RENDER_NOTE = ('\n\nПолных рендеров (render.sh) на заказ — по потолку цеха (out/<slug>/.renders-cap, сначала 2; цех добавляет по одному, '
               'когда его проверка вернула брак). Правки между рендерами проверяй preview2.sh --scenes N и still.sh, полный рендер — когда правки закончены.')
CONCEPT_FIELDS = ('id', 'title', 'idea', 'core_action', 'frame0', 'arc', 'beats', 'world', 'real', 'risks', 'differs')
# 23.11: окна замысла — список { what, words, sec }: окно — всё, что ВЫГЛЯДИТ как интерфейс (страница, свой сайт, форма, чат,
# терминал, экран телефона), как бы его ни назвать. Код (не судья) отклоняет замысел, где окон больше доли ролика.
WINDOWS_SHARE, WINDOWS_SHARE_PROMPTS = 0.25, 0.5


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def enabled(run):
    job = run.load('job.json', {}) or {}
    if 'studio_v2' in job:
        return bool(job['studio_v2'])
    try:
        import claude_run
        return claude_run.settings().get('studio_pipeline') == 2
    except Exception:  # noqa: BLE001
        return False


# ---------- статус заказа: что с ним и почему (панель и владелец читают broll/studio-status.json) ----------

def status(run, state, stage, reason='', **extra):
    rec = {'status': state, 'stage': stage, 'reason': reason, 'at': now(), 'pipeline': 'v2', **extra}
    try:
        (run.d / STATUS).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding='utf-8')
    except OSError:
        pass
    run.log('studio-status', **{('at_stage' if k == 'stage' else k): v for k, v in rec.items() if k != 'at'})


class Stop(RuntimeError):
    """Заказ остановлен с причиной (держит владельца или не прошёл): lite покажет «Продолжить» с этим текстом."""


def stop(run, state, stage, reason):
    status(run, state, stage, reason)
    raise Stop(f'студия v2 [{state}, {stage}]: {reason}')


# ---------- версии: по чему сделан ролик ----------

def _sha(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]
    except OSError:
        return None


def _tree_sha(root, patterns):
    h = hashlib.sha256()
    for pat in patterns:
        for p in sorted(Path(root).glob(pat)):
            if p.is_file() and '__pycache__' not in p.parts:
                h.update(str(p.relative_to(root)).encode())
                h.update(p.read_bytes())
    return h.hexdigest()[:16]


def versions(run):
    tools = Path(__file__).parent
    rules = {name: _sha(STUDIO / f) for name, f in RULES.items()}
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8')) if MANIFEST.is_file() else {}
    bad = [f for f, h in (manifest.get('files') or {}).items() if _sha(STUDIO / f) != (h or '')[:16]]
    if bad:   # выложенные правила разошлись с манифестом сборки — та самая «вторая копия»: ролик по ним не начинаем
        stop(run, 'failed', 'versions', f'правила в пакете не совпадают с манифестом сборки ({", ".join(bad)}) — выложи заново '
             'v2/deploy.sh из C:\\studio, руками ORDER-v2.md не правят')
    import claude_run
    rec = {'at': now(), 'rules_version': manifest.get('version'), 'rules': rules,
           'code': {'studio_v2.py': _sha(tools / 'studio_v2.py'), 'studio_graphics.py': _sha(tools / 'studio_graphics.py'),
                    'scripts/factory': _tree_sha(STUDIO / 'scripts' / 'factory', ['*.sh', '*.mjs', '*.py']),
                    'template-v2': _tree_sha(STUDIO / 'studio' / 'factory' / 'template-v2', ['*', 'voice/*']),
                    'spec-lib': _tree_sha(STUDIO / 'studio' / 'spec', ['*.ts'])},
           'model': MODEL, 'effort': EFFORT,
           'engine': {k: v for k, v in claude_run.settings().items() if k.startswith('studio')}}
    for name, f in RULES.items():   # правила навсегда в архиве по хэшу: любую выдачу можно повторить по тем же правилам
        h = rules[name]
        if h:
            dst = ARCHIVE_RULES / h / f
            if not dst.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(STUDIO / f, dst)
    path = S.episode(run.slug) / 'order' / 'versions.json'
    old = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    rec['history'] = (old.get('history') or []) + ([{k: old.get(k) for k in ('at', 'rules', 'code')}] if old.get('rules') and old.get('rules') != rules else [])
    path.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding='utf-8')
    run.log('studio-versions', rules_version=rec['rules_version'], rules=rules, code=rec['code'])
    return rec


# ---------- агенты v2 ----------

def extra(role, slug):
    read = S.reads(slug)
    ep, out = f'/{STUDIO}/episodes/{slug}', f'/{STUDIO}/out/{slug}'
    if role == 'studio':
        tools = ['Read', 'Write', 'Edit', 'Glob', 'Grep', 'Bash']
        allowed = read + [f'{t}(/{STUDIO}/{p}/{slug}/**)' for t in ('Edit', 'Write') for p in ('episodes', 'public')] \
            + [f'{t}({out}/v2/concept-problem.json)' for t in ('Edit', 'Write')] + S._bash(slug, STAGE_SCRIPTS)
    elif role == 'studio-concept':
        tools = ['Read', 'Write', 'Edit', 'Glob', 'Grep']
        allowed = read + [f'{t}({ep}/concepts.json)' for t in ('Edit', 'Write')]
    else:   # studio-judge: только читает и пишет свой выбор
        tools = ['Read', 'Write', 'Glob', 'Grep']
        allowed = read + [f'{t}({ep}/concept-choice.json)' for t in ('Edit', 'Write')]
    # 2026-11-23: автопамять Claude Code выключена — агент писал туда «уроки» (в т.ч. пороги проверок), и они без проверки
    # попадали в задание следующих сессий на том же аккаунте, мимо карантина MEMORY-candidates.md
    env = {'BASH_DEFAULT_TIMEOUT_MS': '2700000', 'BASH_MAX_TIMEOUT_MS': '3000000',
           'CLAUDE_RUNTIME_FRESH_AFTER_WAIT': str(S.FRESH_AFTER_WAIT), 'CLAUDE_CODE_DISABLE_AUTO_MEMORY': '1'}
    return {'tools': tools, 'allowed': allowed, 'model': MODEL, 'effort': EFFORT, 'rules': str(STUDIO / RULES[role]), 'env': env}


def call(run, role, tag, prompt, timeout, thread=None):
    """Один вызов роли с ценой в log.jsonl (как у v1: окно до/после, запросы, память)."""
    if S.gpt(run):
        stop(run, 'failed', 'agents', 'система v2 сделана на Claude Code: studio_gpt / gpt_override для неё не поддержан')
    before, marks, began = S.window(run), S._marks(run, tag), time.monotonic()
    try:
        cfg = extra(role, run.slug)
        job = run.load('job.json', {}) or {}
        if job.get('studio_model'):
            cfg['model'] = str(job['studio_model'])
        return run.agent(tag, prompt, cwd=str(STUDIO), timeout=timeout, thread=thread, claude_extra=cfg) or ''
    finally:
        try:
            total, use = time.monotonic() - began, S.spent(run, tag, marks)
            if use['requests'] or use['waiting']:
                waiting = min(total, use['waiting'])
                run.log('studio-usage', tag=tag, role=role, new_session=not thread, window_before=before, window_after=S.window(run),
                        seconds_working=round(total - waiting), seconds_waiting=round(waiting), requests=use['requests'],
                        memory_tokens=use['memory'], sessions_replaced=use['fresh'])
        except Exception:  # noqa: BLE001
            pass


class Graphics:
    def __init__(self, run):
        self.run, self.slug, self.ep = run, run.slug, S.episode(run.slug)
        self.v2 = STUDIO / 'out' / self.slug / 'v2'
        self.st = run.load(STATE, {}) or {}

    def save(self):
        (self.run.d / STATE).write_text(json.dumps(self.st, ensure_ascii=False, indent=1), encoding='utf-8')

    # --- сессии: новая на каждом этапе, продолжение — после перезапуска процесса, замена — после обрыва
    def say(self, role, prompt, fresh=None, timeout=SESSION_LIMIT):
        st = self.st
        if fresh:
            st['tag'], st['thread'] = fresh, None
            self.save()
            if role == 'studio':
                S.render_budget(self.slug, 2)
                prompt += RENDER_NOTE
        for attempt in range(3):
            try:
                msg = call(self.run, role, st['tag'], prompt, timeout, thread=st.get('thread'))
                tid = self.run.threads.get(st['tag'])
                if tid and tid != st.get('thread'):
                    st['thread'] = tid
                    self.save()
                return msg
            except Stop:
                raise
            except RuntimeError as e:
                if attempt == 2 or S.SIGNIN.search(str(e)):
                    raise
                st['restarts'] = st.get('restarts', 0) + 1
                st['tag'], st['thread'] = f'{st["tag"].split("-cont")[0]}-cont{st["restarts"]}', None
                self.save()
                self.run.log('studio-restart', round=st['restarts'], error=str(e)[:300])
                prompt = f'заказ {self.slug}: продолжи по PROGRESS.md — прошлая сессия оборвалась на задании:\n{prompt}'
        return ''

    # ================= 1. замыслы и выбор =================

    def concepts_ok(self):
        path = self.ep / 'concepts.json'
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            return None, f'concepts.json не читается: {e}'
        cs = data.get('concepts') if isinstance(data, dict) else None
        if not isinstance(cs, list) or len(cs) != 3:
            return None, 'в concepts.json нужно ровно три замысла в списке concepts'
        for c in cs:
            miss = [f for f in CONCEPT_FIELDS if not c.get(f)]
            if miss:
                return None, f'у замысла {c.get("id", "?")} не заполнено: {", ".join(miss)}'
        for c in cs:   # 23.11: окна — списком с секундами (пустой список — окон нет)
            ws = c.get('windows')
            if not isinstance(ws, list) or any(not isinstance(w, dict) or not isinstance(w.get('sec'), (int, float))
                                              or not str(w.get('what', '')).strip() for w in ws):
                return None, (f'у замысла {c.get("id", "?")} windows — не список окон: нужен список '
                              '[{"what": "что за окно", "words": "на какой фразе", "sec": секунд}], пустой — если окон нет. '
                              'Окно — всё, что выглядит как интерфейс: страница, свой сайт или форма, чат, терминал, экран телефона, '
                              '«стройка сайта» — как его ни назови')
        # три способа показать, а не три формулировки одного: ключевые слова замысла, действия и мира не должны совпадать
        words = []
        for c in cs:
            text = ' '.join(str(c.get(k, '')) for k in ('idea', 'core_action', 'world', 'frame0'))
            words.append({w for w in re.findall(r'[а-яёa-z0-9]{5,}', text.lower())})
        for i in range(3):
            for j in range(i + 1, 3):
                a, b = words[i], words[j]
                sim = len(a & b) / max(1, min(len(a), len(b)))
                if sim > SIMILAR:
                    return None, (f'замыслы {cs[i]["id"]} и {cs[j]["id"]} — одно решение разными словами (общих ключевых слов '
                                  f'{round(sim * 100)} %): нужен другой способ показать — другое главное действие, другой мир или другой ход')
        return data, ''

    def concepts(self, round_n, reasons=''):
        tag = f'studio-concept-{round_n}'
        task = (f'заказ {self.slug}: этап «Замыслы» (правила — твоё задание). Прочитай order/narration.txt, order/script.json, '
                f'order/words.txt, order/sources.md, order/assets.md (и order/tool.md, order/donor-sheet-*.jpg, если есть), '
                f'studio/USED-ceh.md, studio/TASTE.md и лист поз героини. Запиши episodes/{self.slug}/concepts.json по схеме: '
                f'три содержательно разных способа показать смысл этого текста. Закончи ответ строкой {MARKS["concepts"]}.')
        if (self.ep / 'order' / 'opening.md').is_file():
            task += ('\n\nНачало ролика утвердил владелец: order/opening.md (кадры и код — order/opening/). Все три замысла '
                     'начинаются с него и продолжают его главный предмет; разные — в том, как ролик идёт дальше.')
        if reasons:
            task += ('\n\nПрошлые три замысла не прошли выбор. Почему (судья, по рубрике):\n' + reasons +
                     '\nПридумай заново, не перефразируя прошлые.')
        if (self.st.get('concept_round') or 0) != round_n:
            self.st['concept_round'] = round_n
            self.save()
            self.say('studio-concept', task, fresh=tag, timeout=SHORT_LIMIT)
        else:
            self.say('studio-concept', task, timeout=SHORT_LIMIT)
        data, why = self.concepts_ok()
        if data is None:
            self.say('studio-concept', f'concepts.json не принят цехом: {why}. Исправь файл и закончи ответ строкой {MARKS["concepts"]}.',
                     timeout=SHORT_LIMIT)
            data, why = self.concepts_ok()
            if data is None:
                stop(self.run, 'failed', 'concepts', why)
        self.run.log('studio-concepts', round=round_n, ids=[c['id'] for c in data['concepts']],
                     titles=[c['title'] for c in data['concepts']])
        return data

    def judge(self, round_n):
        path = self.ep / 'concept-choice.json'
        path.unlink(missing_ok=True)
        tag = f'studio-judge-{round_n}'
        self.say('studio-judge', f'заказ {self.slug}: выбери замысел. Прочитай order/narration.txt, order/script.json, order/assets.md и '
                 f'episodes/{self.slug}/concepts.json; оцени все три по рубрике из правил и запиши episodes/{self.slug}/concept-choice.json. '
                 f'Закончи ответ строкой {MARKS["judge"]}.', fresh=tag, timeout=SHORT_LIMIT)
        for attempt in range(2):
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
                if isinstance(data.get('ratings'), list) and len(data['ratings']) == 3:
                    return data
            except (OSError, ValueError):
                pass
            if attempt == 0:
                self.say('studio-judge', f'concept-choice.json не записан или не по схеме (ratings — три оценки). Запиши его по схеме '
                         f'и закончи ответ строкой {MARKS["judge"]}.', timeout=SHORT_LIMIT)
        stop(self.run, 'failed', 'judge', 'судья замыслов не записал concept-choice.json по схеме')

    def window_fails(self, data):
        """23.11: код считает окна замысла (concepts.json → windows[].sec) против длины голоса: больше доли — жёсткий отказ."""
        try:
            last = [l for l in (self.ep / 'order' / 'words.txt').read_text(encoding='utf-8').splitlines() if l.strip()][-1]
            dur = float(last.split('\t')[2])
        except (OSError, IndexError, ValueError):
            return {}
        out = {}
        for c in (data or {}).get('concepts') or []:
            ws = c.get('windows') if isinstance(c.get('windows'), list) else []
            sec = sum(float(w.get('sec') or 0) for w in ws if isinstance(w, dict))
            cap = WINDOWS_SHARE_PROMPTS if c.get('prompts') else WINDOWS_SHARE
            if dur > 0 and sec / dur > cap:
                out[c.get('id')] = (f'8. Ролик в окне (счёт цеха): окна {sec:.1f} с из {dur:.1f} — {round(100 * sec / dur)} %, '
                                    f'потолок {round(100 * cap)} % (окно — всё, что выглядит как интерфейс)')
        return out

    @staticmethod
    def rank(choice):
        """Код, а не судья, решает по рубрике: сначала без жёстких отказов, потом сумма баллов, при равенстве — выбор судьи."""
        rows = []
        for r in choice['ratings']:
            scores = r.get('scores') or {}
            total = sum(int(v) for v in scores.values() if isinstance(v, (int, float)))
            rows.append({'id': r.get('id'), 'fails': [f for f in (r.get('hard_fails') or []) if f], 'total': total,
                         'pref': 1 if r.get('id') == choice.get('choice') else 0})
        ok = sorted([x for x in rows if not x['fails']], key=lambda x: (-x['total'], -x['pref']))
        return ok, rows

    def choose(self):
        st = self.st
        if st.get('ranking') and st.get('choice'):   # уже выбрано (перезапуск, остановка «ждёт владельца») — заново не платим
            return
        reasons, data, choice = '', None, None
        for round_n in range(1, CONCEPT_ROUNDS + 1):
            if round_n < (st.get('concept_round') or 1):
                continue
            data = self.concepts(round_n, reasons)
            choice = self.judge(round_n)
            for r in choice.get('ratings') or []:   # 23.11: отказ по окнам считает код
                f = self.window_fails(data).get(r.get('id'))
                if f:
                    r['hard_fails'] = list(r.get('hard_fails') or []) + [f]
            ok, rows = self.rank(choice)
            (self.v2).mkdir(parents=True, exist_ok=True)
            self.run.log('studio-judge', round=round_n, ranking=rows, pick=ok[0]['id'] if ok else None)
            if ok:
                st['ranking'] = [x['id'] for x in ok]
                st['concepts'] = data
                st['choice'] = choice
                self.save()
                return
            reasons = '\n'.join(f'- {r["id"]}: ' + '; '.join(r['fails']) for r in rows)
        if data:
            self.summary_md(data, choice)
        stop(self.run, 'held', 'concepts', f'ни один из замыслов двух кругов не прошёл жёсткие отказы судьи — нужен владелец '
             f'(out/{self.slug}/v2/concepts.md). Причины:\n{reasons}'[:900])

    def summary_md(self, data, choice):
        lines = [f'# Замыслы заказа {self.slug}', '']
        rate = {r.get('id'): r for r in (choice or {}).get('ratings', [])}
        for c in data['concepts']:
            r = rate.get(c['id'], {})
            lines += [f'## {c["id"]}. {c["title"]}', f'- Замысел: {c["idea"]}', f'- Главное действие: {c["core_action"]}',
                      f'- Кадр 0: {c["frame0"]}', f'- Мир: {c["world"]}',
                      f'- Оценка судьи: {r.get("scores")} · отказы: {r.get("hard_fails") or "нет"}', f'- Почему: {r.get("why", "")}', '']
        self.v2.mkdir(parents=True, exist_ok=True)
        (self.v2 / 'concepts.md').write_text('\n'.join(lines), encoding='utf-8')
        return lines

    def adopt(self, cid):
        """Выбранный замысел → episodes/<slug>/order/concept.json (его читают постановка и сборка)."""
        st = self.st
        concept = next(c for c in st['concepts']['concepts'] if c['id'] == cid)
        rating = next((r for r in st['choice']['ratings'] if r.get('id') == cid), {})
        notes = {'keep': rating.get('keep') or [], 'fix': rating.get('fix') or []}
        doc = {'id': cid, 'concept': concept, 'judge': {'scores': rating.get('scores'), 'why': rating.get('why'), **notes},
               'alternatives': [c['id'] for c in st['concepts']['concepts'] if c['id'] != cid],
               'text_issues': concept.get('text_issues') or [], 'chosen_at': now()}
        (self.ep / 'order' / 'concept.json').write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
        st['concept'] = cid
        self.save()
        self.run.log('studio-concept', chosen=cid, title=concept['title'], scores=rating.get('scores'))
        blocking = [x for x in doc['text_issues'] if isinstance(x, dict) and x.get('severity') == 'cannot_show']
        if blocking and not (self.run.load('job.json', {}) or {}).get('studio_text_ok'):
            self.summary_md(st['concepts'], st['choice'])
            stop(self.run, 'held', 'text', 'выбранный замысел говорит, что часть текста нельзя честно показать — нужна правка текста '
                 '(и переозвучка) или слово владельца «оставить» (job.json → studio_text_ok: true). Что и почему: '
                 + '; '.join(f'«{x.get("line", "")[:60]}» — {x.get("why", "")[:120]}' for x in blocking)[:700])

    # ================= 2. постановка и предпросмотр =================

    def preview(self):
        p = subprocess.run(['bash', 'scripts/factory/preview2.sh', self.slug], cwd=str(STUDIO), capture_output=True, text=True,
                           timeout=3600, stdin=subprocess.DEVNULL)
        # 25.11: кэш сборки, записанный кем-то от root, цех не может перезаписать (EACCES) — это не брак постановки.
        # Кэш отодвигается в сторону (папка .cache цеха, переименование можно без прав на файлы внутри) и сборка — ещё раз.
        cache = STUDIO / 'node_modules' / '.cache' / 'webpack'
        if 'EACCES' in (p.stdout + p.stderr) and '.cache/webpack' in (p.stdout + p.stderr) and cache.is_dir():
            aside = cache.with_name(f'webpack-stale-{int(time.time())}')
            try:
                cache.rename(aside)
                self.run.log('studio-preview-cache', moved=str(aside), note='кэш сборки был не цеха (EACCES), отодвинут, сборка заново')
                p = subprocess.run(['bash', 'scripts/factory/preview2.sh', self.slug], cwd=str(STUDIO), capture_output=True,
                                   text=True, timeout=3600, stdin=subprocess.DEVNULL)
            except OSError as error:
                self.run.log('studio-preview-cache', error=str(error)[:200])
        try:
            res = json.loads((self.v2 / 'preview.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            res = {'ok': False, 'blocking': [{'code': 'preview', 'msg': 'предпросмотр не собрался: ' + (p.stdout + p.stderr)[-600:]}]}
        # 25.11: итог — по строке ИТОГ этого прогона и по preview.json вместе (раньше preview.json мог быть от прошлого прогона)
        if 'ИТОГ предпросмотр ✓' not in p.stdout:
            res['ok'] = False
            if not res.get('blocking'):
                res['blocking'] = [{'code': 'preview', 'msg': 'предпросмотр ✗: ' + (p.stdout + p.stderr)[-600:]}]
        self.run.log('studio-preview', ok=res.get('ok'), blocking=[b.get('msg', '')[:160] for b in res.get('blocking', [])][:12],
                     warn=len(res.get('warn', [])))
        return res

    def stage(self):
        st = self.st
        cid = st['concept']
        task = (f'заказ {self.slug}: постановка по выбранному замыслу {cid} (episodes/{self.slug}/order/concept.json — замысел, оценка '
                f'судьи и что сохранить/поправить). Шаги 1–4 порядка: storyboard.md и spec.ts (spec2.sh без брака), сцены по частям '
                f'с preview2.sh после каждой, весь ролик — preview2.sh до «ИТОГ предпросмотр ✓», все листы и полосы движения открыты. '
                f'Если замысел честно не ставится (не хватает настоящего материала, не читается в кадре 9:16) — не латай его: запиши '
                f'out/{self.slug}/v2/concept-problem.json {{"why": "…"}} и закончи ответ. Закончи ответ строкой {MARKS["stage"]}.')
        if (self.ep / 'order' / 'opening.md').is_file():
            task += ('\nНачало ставишь по order/opening.md (утвердил владелец): те же предметы, раскладка и события на тех же словах; '
                     'код можно перенести, картинки кадров в ролик не вставляешь. По замечаниям проверок задумку начала не меняешь — '
                     'только техническое (обрезка, читаемость, наложение).')
        n = st.get('switches', 0)
        tag = f'studio-stage{"" if not n else n + 1}'
        if st.get('stage_tag') != tag:
            st['stage_tag'] = tag
            self.save()
            self.say('studio', task, fresh=tag)
        else:
            self.say('studio', task)

    def concept_problem(self):
        p = self.v2 / 'concept-problem.json'
        if not p.is_file():
            return None
        try:
            return json.loads(p.read_text(encoding='utf-8')).get('why') or 'автор: замысел не ставится'
        except (OSError, ValueError):
            return 'автор: замысел не ставится'

    def switch_concept(self, why):
        st = self.st
        ranking = st.get('ranking') or []
        tried = st.setdefault('tried', [st['concept']])
        left = [c for c in ranking if c not in tried]
        if st.get('switches', 0) >= CONCEPT_SWITCHES or not left:
            stop(self.run, 'failed', 'staging', f'замысел {st["concept"]} не ставится, другого годного замысла не осталось: {why}'[:900])
        # прошлая постановка — в архив попытки, шаблон — заново: новый замысел ставится с чистого листа
        att = self.v2 / f'attempt-{len(tried)}'
        att.mkdir(parents=True, exist_ok=True)
        for f in ('storyboard.md', 'spec.ts', 'common.tsx', 'scenes-ch1.tsx', 'scenes-ch2.tsx', 'scenes-ch3.tsx', 'scenes-ch4.tsx',
                  'PROGRESS.md', 'REPORT.md', 'TZ.md'):
            src = self.ep / f
            if src.is_file():
                shutil.copy2(src, att / f)
                tpl = STUDIO / 'studio' / 'factory' / 'template-v2' / f
                if tpl.is_file():
                    src.write_text(tpl.read_text(encoding='utf-8').replace('__EP__', self.slug), encoding='utf-8')
                else:
                    src.unlink()
        (self.v2 / 'concept-problem.json').unlink(missing_ok=True)
        st['switches'] = st.get('switches', 0) + 1
        st['stagefix'] = 0
        tried.append(left[0])
        self.save()
        self.run.log('studio-concept-switch', from_=st['concept'], to=left[0], why=why[:300])
        self.adopt(left[0])

    def staging(self):
        st = self.st
        # 25.11: «Продолжить» после провала предпросмотра давал 0 правок: счётчик уже 2, а метки studio-stagefix1/2 заняты
        # прошлыми сессиями, и их ответ возвращался сразу. Теперь новый запуск процесса даёт ещё два круга с новыми метками.
        if st.get('stagefix', 0) >= STAGEFIX_ROUNDS or st.get('stagefix_reset'):
            st['stagefix'] = 0
            st['stagefix_epoch'] = st.get('stagefix_epoch', 0) + 1
            st.pop('stagefix_reset', None)
            self.save()
            self.run.log('studio-stagefix-reset', epoch=st['stagefix_epoch'],
                         note='продолжение после провала предпросмотра: ещё два круга правки, сессии с новыми метками')
        while True:
            if st.get('phase') == 'stage':
                self.stage()
                st['phase'] = 'preview'
                self.save()
            why = self.concept_problem()
            if why:
                self.switch_concept(why)
                st['phase'] = 'stage'
                self.save()
                continue
            res = self.preview()
            if res.get('ok'):
                st['phase'] = 'staged'
                st['staging_done_at'] = time.time()
                self.save()
                return
            items = res.get('blocking', [])
            if st.get('stagefix', 0) >= STAGEFIX_ROUNDS:
                comp = {b.get('code') for b in items} & {'crowd', 'windows-share', 'windows-3', 'picture', 'main-size', 'not-described', 'empty-half'}
                if len(comp) >= 2:   # композиция не сходится дважды подряд — дело в замысле, а не в мелочах
                    self.switch_concept('постановка дважды не прошла по композиции: ' + '; '.join(b.get('msg', '')[:120] for b in items[:6]))
                    st['phase'] = 'stage'
                    self.save()
                    continue
                stop(self.run, 'failed', 'staging', 'предпросмотр не прошёл после двух правок постановки: '
                     + '; '.join(b.get('msg', '')[:140] for b in items[:8]))
            st['stagefix'] = st.get('stagefix', 0) + 1
            self.save()
            tag = (f'studio-stagefix{st["stagefix"]}' + (f'-s{st.get("switches", 0)}' if st.get('switches') else '')
                   + (f'-e{st["stagefix_epoch"]}' if st.get('stagefix_epoch') else ''))
            self.say('studio', f'заказ {self.slug}: правка постановки, круг {st["stagefix"]} из {STAGEFIX_ROUNDS}. Ты новая сессия: начни с '
                     f'order/concept.json, storyboard.md, spec.ts, PROGRESS.md и out/{self.slug}/v2/preview.json. Предпросмотр цеха нашёл брак:\n- '
                     + '\n- '.join(b.get('msg', '') for b in items[:20]) +
                     f'\nИсправь в spec.ts и сценах (замысел не меняй; если брак от самого замысла — concept-problem.json, см. правила), '
                     f'проверь preview2.sh до «ИТОГ предпросмотр ✓» и закончи ответ строкой {MARKS["stage"]}.', fresh=tag)

    # ================= 3. сборка и проверка =================

    def problems(self):
        """Мерки цеха по готовому MP4 — без обходов: исчерпанные рендеры требований не снимают."""
        slug, video = self.slug, S.mp4(self.slug)
        if not video.is_file():
            return [f'нет out/{slug}.mp4: bash scripts/factory/render.sh {slug}']
        errs, made = [], video.stat().st_mtime
        code = [p for p in self.ep.rglob('*') if p.is_file() and p.suffix in ('.ts', '.tsx') and p.name != 'cover.tsx'
                and not {'order', 'voice', 'node_modules'} & set(p.relative_to(self.ep).parts)]
        newer = [p.relative_to(self.ep).as_posix() for p in code if p.stat().st_mtime > made + 1]
        if newer:
            errs.append('код новее рендера (' + ', '.join(sorted(newer)[:5]) + f'): перерендерь render.sh {slug}, потом check2.sh')
        checks = STUDIO / 'out' / slug / 'checks.txt'
        if not (checks.is_file() and checks.stat().st_mtime + 1 >= made and 'ИТОГ ✓' in checks.read_text(encoding='utf-8')):
            q = STUDIO / 'out' / slug / 'v2' / 'quality.json'
            detail = ''
            if q.is_file():
                d = json.loads(q.read_text(encoding='utf-8'))
                bad = [x.get('msg', '') for x in d['composition'].get('spec', []) + d['composition'].get('pixels', []) + d['technical'].get('freeze', [])]
                detail = (': ' + '; '.join(bad[:6])) if bad else ''
            errs.append(f'нет «ИТОГ ✓» в out/{slug}/checks.txt для этого рендера (check2.sh){detail}')
        info = S.probe(video)
        want = S.voice_end(self.run) + S.TAIL
        if (info['video'], info['width'], info['height'], info['pix_fmt']) != ('h264', 1080, 1920, 'yuv420p') or abs(info['fps'] - 30) > 0.01:
            errs.append(f'формат не тот: {info["video"]} {info["width"]}×{info["height"]} {info["pix_fmt"]} {info["fps"]} к/с')
        if (info['audio'], info['sample_rate'], info['channels']) != ('aac', 48000, 2):
            errs.append('звук не тот: нужно AAC 48 кГц стерео')
        if abs(info['duration'] - want) > 0.35:
            errs.append(f'длина {info["duration"]:.2f} с, нужно {want:.2f}')
        cover, cover_code = STUDIO / 'out' / f'{slug}.cover.jpg', self.ep / 'cover.tsx'
        if CC.on_run(self.run):   # 28.11: обложку рисует Codex после сдачи (tools/codex_cover.py)
            pass
        elif not cover.is_file():
            errs.append(f'нет обложки out/{slug}.cover.jpg: bash scripts/factory/cover.sh {slug}')
        elif cover_code.is_file() and cover_code.stat().st_mtime > cover.stat().st_mtime + 1:
            errs.append(f'cover.tsx новее обложки: bash scripts/factory/cover.sh {slug}')
        if not (self.ep / 'REPORT.md').is_file():
            errs.append(f'нет episodes/{slug}/REPORT.md')
        if errs:
            return errs
        i, tp = S.loudness(video)
        if i is None or not S.LOUD_RANGE[0] <= i <= S.LOUD_RANGE[1] or tp is None or tp > -1.0:
            errs.append(f'громкость {i} LUFS, пик {tp} dBFS')
        empty = S.blank(self.run, video, round(info['duration'] * 30))
        if empty:
            errs.append('пустые (однотонные) кадры, секунды: ' + ', '.join(f'{k / 30:.2f}' for k in empty[:12]))
        return errs

    def cap(self, add=0):
        path = STUDIO / 'out' / self.slug / '.renders-cap'
        try:
            n = int(path.read_text().strip())
        except (OSError, ValueError):
            n = RENDER_CAP
        n = min(RENDER_CAP_MAX, n + add)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'{n}\n')
        return n

    def assemble(self):
        st = self.st
        if not st.get('video_started'):
            st['video_started'] = True
            st['phase'] = 'video'
            self.save()
            self.cap()
            self.say('studio', f'заказ {self.slug}: постановка принята предпросмотром цеха. Сборка — шаги 5–7 порядка: ТЗ, KEY_IDX, звуки (CUES), '
                     f'{"" if CC.on_run(self.run) else "обложка (cover-pose.sh, cover.sh), "}render.sh, check2.sh до «ИТОГ ✓».'
                     f'{" Обложку не делаешь — её рисует цех после сдачи." if CC.on_run(self.run) else ""} Ты новая сессия: начни с order/concept.json, '
                     f'storyboard.md, spec.ts, PROGRESS.md, REPORT.md. Брак постановки, который назовёт check2.sh или который видишь на листах '
                     f'рендера, правишь в spec.ts и сценах (preview2.sh --scenes N), а не звуками и переходами; замысел не меняешь. '
                     f'Отмечай ход в PROGRESS.md. Закончи ответ строкой {MARKS["video"]}.', fresh='studio-video')
        while True:
            errs = self.problems()
            if not errs:
                return
            st['fixes'] = st.get('fixes', 0) + 1
            self.save()
            self.run.log('studio-check', round=st['fixes'], problems=errs[:12])
            if st['fixes'] > FIX_ROUNDS:
                stop(self.run, 'failed', 'check', 'проверка цеха не пройдена после исправлений — ролик не выдан: ' + '; '.join(errs)[:800])
            cap = self.cap(1)
            S.render_budget(self.slug, add=1)
            self.say('studio', f'Проверка цеха нашла брак (рендеров на заказ теперь до {cap}). Исправь названное там, где оно возникло: '
                     'постановка — spec.ts и сцены (preview2.sh --scenes N), техника — код'
                     + ('' if CC.on_run(self.run) else ', обложка — cover.sh') + '; потом render.sh и check2.sh '
                     f'до «ИТОГ ✓». Закончи ответ строкой {MARKS["video"]}.\n- ' + '\n- '.join(errs))

    # ================= весь этап =================

    def go(self):
        run, st = self.run, self.st
        st.setdefault('phase', 'concepts')
        status(run, 'running', st['phase'])
        if st['phase'] == 'concepts':
            job = run.load('job.json', {}) or {}
            self.choose()
            pick = job.get('studio_concept')
            if job.get('studio_concept_pick') == 'owner' and not pick:
                self.summary_md(st['concepts'], st['choice'])
                st['phase'] = 'concepts'
                self.save()
                stop(run, 'held', 'concepts', f'ждёт выбора замысла владельцем: out/{self.slug}/v2/concepts.md → '
                     f'python3 /opt/video-factory-own-broll/tools/studio_trial.py pick {self.slug} <A|B|C>, потом «Продолжить»')
            self.adopt(pick if pick in (st.get('ranking') or []) + [c['id'] for c in st['concepts']['concepts']] else st['ranking'][0])
            st['phase'] = 'stage'
            self.save()
        if st['phase'] in ('stage', 'preview'):
            status(run, 'running', 'staging', concept=st.get('concept'))
            self.staging()
        job = run.load('job.json', {}) or {}
        if st['phase'] == 'staged' and job.get('studio_hold_video') and not st.get('hold_passed'):
            st['hold_passed'] = True
            self.save()
            run.log('studio-hold', phase='video')
            stop(run, 'held', 'staged', 'постановка прошла предпросмотр, сборка ждёт «Продолжить» (studio_hold_video)')
        if st['phase'] in ('staged', 'video'):
            if not st.get('video_started') and not st.get('part2'):
                st['phase'] = 'video'   # S.hand_over ждёт этой фазы
                S.scenes_fresh_window(run, handover=lambda: S.hand_over(run, st, self.save), since=st.get('staging_done_at'))
            status(run, 'running', 'video')
            self.assemble()
            st['phase'] = 'done'
            self.save()
        return st


def graphics(run):
    done = run.d / 'broll' / 'studio-done.json'
    if done.is_file():
        return
    run.log('stage', name='graphics', pipeline='v2')
    prepare(run)
    S.taste(run)
    ver = versions(run)
    S.unreviewed(run.slug, True)
    g = Graphics(run)
    st = g.go()
    q = {}
    try:
        q = json.loads((g.v2 / 'quality.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    done.write_text(json.dumps({'sha256': S.sha(S.mp4(run.slug)), 'pipeline': 'v2', 'concept': st.get('concept'),
                                'concept_switches': st.get('switches', 0), 'stagefix_rounds': st.get('stagefix', 0),
                                'check_returns': st.get('fixes', 0), 'quality': q, 'rules_version': ver.get('rules_version'),
                                'storyboard_rounds': 0, 'review_rounds': 0, 'with_remarks': False, 'at': now()},
                               ensure_ascii=False, indent=1), encoding='utf-8')
    S.unreviewed(run.slug, False)
    status(run, 'done', 'graphics', 'техника и композиция пройдены; художественное качество — за владельцем')


def prepare(run):
    """Как у v1 (order/, голос, материалы), но шаблон v2: factory-init.mjs --v2."""
    ep = S.episode(run.slug)
    S.prepare(run, v2=True)
    if not (ep / 'spec.ts').is_file():
        stop(run, 'failed', 'prepare', 'шаблон v2 не лёг (нет spec.ts) — выложен ли template-v2 (v2/deploy.sh)?')


def finish(run):
    """Выдача как у v1 (delivery/, обложка, report, review.json), мерки — v2; журнал USED — из spec.json; уроки — в кандидаты."""
    import obr as O
    dl = run.d / 'delivery'
    if (dl / 'final.mp4').is_file():
        return
    g = Graphics(run)
    errs = g.problems()
    accepted = run.load('broll/studio-done.json', {}) or {}
    if S.mp4(run.slug).is_file() and accepted.get('sha256') != S.sha(S.mp4(run.slug)):
        errs.append('ролик изменился после приёмки')
    if errs:
        stop(run, 'failed', 'finish', 'qa студии v2: ' + '; '.join(errs)[:700])
    # дальше — выдача v1 без её проверок (они уже прошли выше): S.finish зовёт S.problems, поэтому подменяем его на время вызова
    real = S.problems
    S.problems = lambda run_, deep=True: []
    try:
        S.finish(run)
    finally:
        S.problems = real
    try:
        rv = dl / 'review.json'
        rec = json.loads(rv.read_text(encoding='utf-8'))
        rec['qa']['gate'] = 'studio-graphics-v2'
        rec['qa']['checks'] = f'out/{run.slug}/checks.txt: ИТОГ ✓ (check2.sh)'
        rec['quality'] = accepted.get('quality')
        rec['pipeline'] = 'v2'
        rec['concept'] = accepted.get('concept')
        rv.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding='utf-8')
    except (OSError, ValueError, KeyError):
        pass
