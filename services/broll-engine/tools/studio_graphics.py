"""The graphics of an order by the studio of @demo_creator_6 — owner 2026-11-14: «надо заменить агента графики (с возможностью
отката если что)… переделать пайплайн где создаётся собственно ролик», quality of the accepted «витрина» v10, made without the
owner. job.json → studio_graphics: true (engine profile studio-claude) turns it on for one order; without it nothing here runs
and lite.py goes the old way (tools/skill_broll.py or the builders).

The package /srv/video-factory/studio-graphics (Remotion 4.0.525 + three, the account's heroine, the crab, the studio's sound
and ending) is the studio's: ORDER-studio.md, STORYBOARD-REVIEW-studio.md and REVIEW-studio.md are its agents' rules, the
scripts/factory/*.sh are the only commands they run. The author (role studio, Claude Code) makes the whole video; instead of
the owner's «ок» on the storyboard and «принято» on the video — two separate calls: the storyboard critic (studio-storyboard)
and the reviewer (studio-review). Since 2026-11-16 (the video «новичок»: accepted from a chat with the owner, refused from here)
the storyboard is sketches of every scene on sheets (board.sh) that the author and the critic look at, the critic has three
rounds (after the third the session goes on with his remarks — the owner: «три круга но не остановка ролика»). The evening of
the same day, after a trial that spent two whole windows of an account on the storyboard alone while the same text had taken
168 requests for the whole video in a chat with the owner — «надо сделать так чтобы было как в чате»: every stage is a new
session (the storyboard with all the scenes written in full → one look of the critic → «поправь слабые сцены и собирай
ролик» → the reviewer's fixes), the critic looks once (STORYBOARD_ROUNDS), and a render
not yet accepted by the reviewer carries out/<slug>.not-reviewed.txt. The reviewer does not stop the order either (the owner
the same day about his third «брак»: «Убрать и там», «ролики не должны останавливаться»): three looks, after each «брак» a
fresh session of the author fixes it; after the third one the video is measured by the factory and delivered with the remarks
written down (studio-done.json → with_remarks, delivery/review.json → studio_review).

The voice goes to the studio already ×SPEED (words.txt on that clock); the studio renders the picture at speed 1, so the
published copy (PUBLISHED, the name the network takes) is the studio's MP4 as it is — no second speed-up.
2026-11-28 (owner: «вначале делается весь ролик на 1, а потом уже ускорять: девушки 1,1, парни 1,08»): an account with its own
tempo (ACCOUNT_SPEED / PAUSED_SPEED) goes as on the Сергей path — the voice ×1, the studio renders ×1, finish speeds the
whole MP4 (picture and sound) by order.json → whole_speed with obr.speed_copy into PUBLISHED. No presenter, captions, music, sounds or ending
of the factory: the studio's MP4 carries its own sound and ending. Stage names stay graphics and finish (the panel).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

STUDIO = Path('/srv/video-factory/studio-graphics')
ARCHIVE = Path('/srv/video-factory/studio-archive')   # delivered orders, outside the package (agents read only the package)
ACCOUNTS = Path('/srv/video-factory/network/accounts.json')
# owner 2026-11-27: «скорость ... до 1,1 у марка и артема» — Артём (creator-delta) ×1,1, остальные ×SPEED.
# Only a NEW order takes it: a prepared one keeps the tempo of its order.json (speed(run)).
# owner 2026-11-27: «наши женский голос и мужской приведем к 6,4» (слога/с, как Сергей ch4 на ×1,15). Медианы 12 последних
# заказов на ×1 (voice/words.txt, гласные / от первого до последнего слова): «бурят 2» 5,91, Mishki 5,52.
# owner 2026-11-27 («6,4 слога в секунду с паузами», «да, вноси»): Mishki keeps its pauses (VOICE_POST ratio) — a take
# tightened so (voice/tighten.json → config.ratio) is 5,34 слога/с на ×1 (12 дублей, паузы 8 %), ×1,2 → 6,4.
# A take cut the old way keeps ×1,16 of ACCOUNT_SPEED.
# owner 2026-11-28: «женский давай поставим 1,1, всё же слишком быстро идут» — Mishki ×1,1 и с паузами, и без.
PAUSED_SPEED = {}
ACCOUNT_SPEED = {'creator-alpha': 1.08, 'creator-delta': 1.08,   # «бурят 2»: 5,91 слога/с на ×1 → 6,4
                 'creator-gamma': 1.08, 'creator-beta': 1.08,
                 'miss': 1.08}   # 13.12: Ярослав («бурят 2», как остальные парни)
SPEED = 1.05            # owner 2026-11-25: «Студия» тоже ×1,05, как «скил + героиня» (с 16.11 было 1,1) — the voice of a NEW order is
                        # sped up by it before the studio (was 1.15 = obr.DELIVERY_SPEED). An order prepared earlier keeps
                        # the tempo written in its order.json: speed(run)
LEAD = 0.3              # владелец 24.11: «озвучку сдвинуть на 0,3с … первая картинка с фоновой музыкой уже будут идти»
LEAD_MARK = 'trimBefore={MUSIC_LEAD}'   # Film.tsx из шаблона с 24.11: трек в рендере идёт с 0,3 с и без нарастания
PUBLISHED = 'final-x1.15.mp4'   # the name network/producer.py publishes (obr's faster copy); here it is final.mp4 itself,
                                # whatever the voice tempo — the real factor is in delivery/review.json → speed.factor
TAIL = 1.0              # s after the voice's last word (the studio's render.sh)
VOICE_LUFS, VOICE_TP = -14.0, -1.5   # the voice level ORDER-studio.md promises the agent
LOUD_RANGE = (-15.0, -13.0)          # integrated LUFS of the delivered MP4 (the studio's own check is -14 ± 0.5)
MODEL, EFFORT = 'claude-opus-5-5', 'high'
SESSION_LIMIT = 6 * 3600   # one call of the studio session (the whole video is ~3 h by ORDER-studio.md)
CRITIC_LIMIT = 2 * 3600
# Owner 2026-11-19 (after ten «было → стало» pairs: «разницы особо нет вообще», then «Да, убирай»): no storyboard critic,
# no storyboard fixes, no reviewer and no reviewer's fixes — ~4.5 % of a Pro week a video (of ~10.7 %). The storyboard
# is accepted as the author hands it in and the video goes to the factory's own measured checks (problems(): zones,
# layout, motion, loudness, black frames — they still send it back, FIX_ROUNDS). The values of 2026-11-17 bring them back:
# PART1_FIX = True, STORYBOARD_ROUNDS = 1, REVIEW_ROUNDS = 1.
PART1_FIX = False       # was True (owner 2026-11-17: fixes by the critic's (only) look right after it, in part 1)
STORYBOARD_ROUNDS = 0   # was 1. Owner 2026-11-16, evening: «надо сделать так чтобы было как в чате» — in the chat he looked at the
                        # storyboard once («поправь слабые сцены», «ок, собирай дальше»; «правок по раскадровке не было
                        # вообще толком»): the critic looks once, his remarks go to the next session, which fixes the weak
                        # scenes in one pass and builds the video. Was 3 since that morning («лучше пусть будет три круга но
                        # не остановка ролика»): two rounds of them took two whole windows of the account. The order is
                        # never stopped by the critic either way; a number above 1 brings the rounds back (sb_fix)
REVIEW_ROUNDS = 0       # was 1. Owner 2026-11-17: «три круга будет слишком много тратить лимит … одного круга должно хватить»; was 3:
# the reviewer looks at most three times. Owner 2026-11-16 («Убрать и там», «ролики не должны
                        # останавливаться»): his third «брак» no longer stops the order — the author fixes it in one more
                        # fresh session without a new look, the factory measures the video and delivers it with the remarks
FIX_ROUNDS = 3          # returns for the factory's own measured problems, counted anew for every fix session (was: one
                        # count for the whole order, so a third fix session could start with nothing left)
RESTARTS = 2            # new sessions «продолжи по PROGRESS.md» after a session broke for good
FRESH_AFTER_WAIT = 50 * 60   # the author's session is not resumed after waiting for the account's limit longer than this:
                             # the prompt cache lives an hour, a resumed session re-writes its whole memory (trial
                             # 2026-11-16: 26 % of a Pro window by one request) — claude_run starts a new one with the
                             # same task instead (claude_run.FRESH_AFTER; the critics are short and are resumed as before)
# 2026-11-23: + 403 «organization has disabled Claude subscription access» — состояние аккаунта, новая сессия падает так же
SIGNIN = re.compile(r'\b401\b|\b403\b|authenticat|OAuth token|not logged in|log in again|verification_required'
                    r'|subscription access', re.I)
MARK = 'РАСКАДРОВКА ГОТОВА'
VIDEO_MARK = 'РОЛИК ГОТОВ'   # the last chapter's marker (chapters: 2026-11-14, «ГЛАВА N ГОТОВА» for the others)
BRAK = 'брак'
ASSETS = ['screens', 'clips', 'pages', 'github', 'logos', 'chat']
AGENT_SCRIPTS = ('tsc', 'still', 'board', 'render', 'check', 'cover')   # board: the sketch sheets of the storyboard (2026-11-16)
RULES = {'studio': 'ORDER-studio.md', 'studio-storyboard': 'STORYBOARD-REVIEW-studio.md', 'studio-review': 'REVIEW-studio.md'}
# the network's accounts → Instagram nick (2026-11-14); accounts.json wins when it has the account
NICKS = {'miss': 'demo_creator_4', 'creator-delta': 'demo_creator_5', 'creator-gamma': 'demo_creator_1',
         'creator-beta': 'demo_creator_3', 'creator-alpha': 'demo_creator_2'}


def enabled(run):
    return bool((run.load('job.json', {}) or {}).get('studio_graphics'))


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def episode(slug):
    return STUDIO / 'episodes' / slug


def mp4(slug):
    return STUDIO / 'out' / f'{slug}.mp4'


def history(slug):
    return STUDIO / 'out' / slug / 'reviews'


# ---------- the agents ----------

def _bash(slug, names):
    rows = []
    for s in names:
        rows += [f'Bash(bash scripts/factory/{s}.sh {slug}:*)', f'Bash(bash {STUDIO}/scripts/factory/{s}.sh {slug}:*)']
    return rows


def reads(slug):
    """Owner 2026-11-14 («да закрой»): the agent reads the package and its own order, not the other orders (the second
    trial read the first one's code). Finished orders leave the package for ARCHIVE (finish → archive)."""
    shared = [f'Read(/{STUDIO}/{d}/**)' for d in ('src', 'studio', 'kit', 'scripts', 'reference', 'public', 'node_modules')]
    own = [f'Read(/{STUDIO}/episodes/{slug}/**)', f'Read(/{STUDIO}/out/{slug}/**)', f'Read(/{STUDIO}/out/{slug}.*)',
           f'Read(/{STUDIO}/out/covers/**)']
    root = [f'Read(/{STUDIO}/{f})' for f in ('*.md', 'package.json', 'tsconfig.json', 'remotion.config.ts')]
    return shared + own + root + ['Glob', 'Grep']


def extra(role, slug):
    """claude_extra of lite.Run.agent: the role's tools and shell rules, its system text (claude_run.command → rules)."""
    read = reads(slug)
    if role == 'studio':
        tools = ['Read', 'Write', 'Edit', 'Glob', 'Grep', 'Bash']
        allowed = read + [f'{t}(/{STUDIO}/{p}/{slug}/**)' for t in ('Edit', 'Write') for p in ('episodes', 'public')] \
            + _bash(slug, AGENT_SCRIPTS)
    # the file rules of Claude Code are Edit(...): Write(path) alone was refused in dontAsk mode (trial 2026-11-14)
    elif role == 'studio-storyboard':
        tools = ['Read', 'Write', 'Glob', 'Grep']
        allowed = read + [f'{t}(/{STUDIO}/out/{slug}.storyboard-review.json)' for t in ('Edit', 'Write')]
    else:
        tools = ['Read', 'Write', 'Glob', 'Grep', 'Bash']
        allowed = read + [f'{t}(/{STUDIO}/out/{slug}.review.json)' for t in ('Edit', 'Write')] + _bash(slug, ('still', 'sha'))
    # 2026-11-23: Claude Code auto-memory off — agents wrote their own «lessons» there (incl. check thresholds) and they reached
    # the next sessions of the same account unreviewed, round the MEMORY-candidates.md quarantine
    env = {'BASH_DEFAULT_TIMEOUT_MS': '2700000', 'BASH_MAX_TIMEOUT_MS': '3000000', 'CLAUDE_CODE_DISABLE_AUTO_MEMORY': '1'}
    if role == 'studio':
        env['CLAUDE_RUNTIME_FRESH_AFTER_WAIT'] = str(FRESH_AFTER_WAIT)   # claude_run.FRESH_AFTER
    return {'tools': tools, 'allowed': allowed, 'model': MODEL, 'effort': EFFORT, 'rules': str(STUDIO / RULES[role]),
            'env': env}


# ---------- GPT instead of Claude (owner 2026-11-14: «мне интересно как с этой задачей справиться гпт… всю работу
# раскадровку ролик и тд сделает модель сол») ----------

GPT_DEFAULT = {'model': 'gpt-6.1-sol', 'studio': 'high', 'studio-storyboard': 'xhigh', 'studio-review': 'xhigh'}
GPT_HOME = Path('/var/tmp/studio-gpt-home')   # an empty HOME: the factory's own Codex skills stay out of the session
GPT_NOTE = """Ты работаешь в Codex (GPT), а не в Claude Code: инструментов Read, Write, Edit, Glob, Grep нет, правила ниже о них — про
твои средства. Файлы читай через shell (cat, sed -n, ls, rg), картинки (стоп-кадры, листы, образцы, позы) смотри инструментом
view_image, файлы создавай и правь через apply_patch или shell. Команды студии — те же bash scripts/factory/*.sh SLUG. Менять можно
только episodes/SLUG/, public/SLUG/ и свои файлы в out/ (SLUG*). Остальной пакет (src, studio, kit, scripts, reference) не меняй,
чужие заказы в episodes/ не открывай. Долгие команды (render.sh идёт 10–40 мин) дожидайся до конца.

"""


def gpt(run):
    """job.json → studio_gpt: true | {"model", "studio", "studio-storyboard", "studio-review"} — all three roles on Codex."""
    import codex_run
    forced = codex_run.forced(run.d)   # 2026-11-17: job.json → gpt_override — all three roles on that model and effort
    if forced:
        return {'model': forced[0], 'studio': forced[1], 'studio-storyboard': forced[1], 'studio-review': forced[1]}
    value = (run.load('job.json', {}) or {}).get('studio_gpt')
    if not value:
        return None
    return dict(GPT_DEFAULT, **(value if isinstance(value, dict) else {}))


def codex_extra(slug):
    GPT_HOME.mkdir(exist_ok=True)
    return {'enable': ['shell_tool', 'unified_exec'], 'env': {'HOME': str(GPT_HOME)},
            'args': ['-c', 'sandbox_mode="workspace-write"', '-c', 'sandbox_workspace_write.network_access=true',
                     # 2026-11-17: the studio scripts take a lock in /var/tmp/studio-render-slots (_env.sh cpu.lock)
                     '-c', 'sandbox_workspace_write.writable_roots=["/var/tmp/studio-render-slots"]']}


def window(run):
    """The order's Claude account and how full its windows are, in percent, as the CLI last reported them while the
    agents worked (claude_accounts.observe keeps the readings) — read from the factory's own file, no request is made.
    A window whose reset time has passed counts as empty. None when there is nothing to read; never raises."""
    try:
        import claude_accounts
        import claude_run
        settings = claude_run.settings()
        _, path = claude_accounts._assignment_path(settings, run.d)
        if not path.exists():
            return None
        name = json.loads(path.read_text())['account']
        with claude_accounts._limits(settings, write=False) as data:
            row = data.get(name) if isinstance(data.get(name), dict) else {}
        at, out = time.time(), {'account': name}
        if isinstance(row.get('observed_at'), (int, float)):
            out['reading_age_s'] = round(at - row['observed_at'])
        for kind in ('five_hour', 'seven_day'):
            w = (row.get('windows') or {}).get(kind)
            if isinstance(w, dict) and isinstance(w.get('used'), (int, float)):
                over = isinstance(w.get('resets_at'), (int, float)) and w['resets_at'] <= at
                out[kind] = 0.0 if over else round(float(w['used']), 1)
        return out
    except Exception:  # noqa: BLE001 — the accounting never stops the order
        return None


def _marks(run, tag):
    """Sizes of the tag's session logs before a call (lite.Run.agent appends to agent/lite/<tag>-<attempt>.jsonl)."""
    return {p: p.stat().st_size for p in run.logs.glob(f'{tag}-*.jsonl')
            if re.fullmatch(re.escape(tag) + r'-\d+\.jsonl', p.name)}


def spent(run, tag, marks):
    """What one call added to the tag's logs: seconds the account's limit was waited for (claude_run's account_wait
    events), requests to the model (one message id — one request; every request pays for the whole memory of the
    session again, so their number is the price of the call), the memory of the last request in tokens, sessions
    replaced after a long wait (claude_run fresh_session)."""
    out = {'waiting': 0.0, 'requests': 0, 'memory': 0, 'fresh': 0}
    seen = set()
    for path in sorted(_marks(run, tag)):
        try:
            with path.open('rb') as f:
                f.seek(marks.get(path, 0))
                for raw in f:
                    try:
                        e = json.loads(raw)
                    except ValueError:
                        continue
                    kind = e.get('type')
                    if kind == 'account_wait':
                        try:
                            out['waiting'] += max(0.0, float(e['retry_at']) - float(e['at']))
                        except (KeyError, TypeError, ValueError):
                            pass
                    elif kind == 'fresh_session':
                        out['fresh'] += 1
                    elif kind == 'assistant':
                        m = e.get('message') or {}
                        if m.get('id') and m['id'] not in seen:
                            seen.add(m['id'])
                            u = m.get('usage') or {}
                            size = sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_read_input_tokens',
                                                                    'cache_creation_input_tokens'))
                            if size:
                                out['requests'] += 1
                                out['memory'] = size
        except OSError:
            continue
    return out


def call_agent(run, role, tag, prompt, timeout, thread=None):
    """One call of a role (_call_agent) with its price in the order's log.jsonl — stage studio-usage: how full the
    account's windows were before and after, the seconds split into work and waiting for the limit (the «seconds» of
    lite's own «agent» line holds both: 15505 s for 30 minutes of work on 2026-11-16), requests and memory."""
    if gpt(run):
        return _call_agent(run, role, tag, prompt, timeout, thread)
    before, marks, began = window(run), _marks(run, tag), time.monotonic()
    try:
        return _call_agent(run, role, tag, prompt, timeout, thread)
    finally:
        try:
            total, use = time.monotonic() - began, spent(run, tag, marks)
            if use['requests'] or use['waiting']:   # an answer taken from a finished log costs nothing — no line
                waiting = min(total, use['waiting'])
                run.log('studio-usage', tag=tag, role=role, new_session=not thread, window_before=before,
                        window_after=window(run), seconds_working=round(total - waiting), seconds_waiting=round(waiting),
                        requests=use['requests'], memory_tokens=use['memory'], sessions_replaced=use['fresh'])
        except Exception:  # noqa: BLE001 — the accounting never stops the order
            pass


def _call_agent(run, role, tag, prompt, timeout, thread=None):
    """One call of a role: Claude Code (claude_extra) or, with job.json → studio_gpt, Codex (model, codex_extra); a new
    Codex session gets the role's rules in its first prompt (Codex has no --append-system-prompt-file)."""
    cfg = gpt(run)
    if not cfg:
        claude = extra(role, run.slug)
        # a trial of another Claude model on one order without touching the code (2026-11-16: the same text was accepted
        # from a chat on claude-fable-5-2 and refused from the factory on MODEL): job.json → studio_model / studio_effort
        job = run.load('job.json', {}) or {}
        if job.get('studio_model'):
            claude['model'] = str(job['studio_model'])
        if job.get('studio_effort'):
            claude['effort'] = str(job['studio_effort'])
        return run.agent(tag, prompt, cwd=str(STUDIO), timeout=timeout, thread=thread, claude_extra=claude)
    if not thread:
        prompt = (GPT_NOTE.replace('SLUG', run.slug) + (STUDIO / RULES[role]).read_text(encoding='utf-8')
                  + '\n\n---\n\nЗадание:\n' + prompt)
    return run.agent(tag, prompt, cwd=str(STUDIO), timeout=timeout, thread=thread, model=(cfg['model'], cfg[role]),
                     codex_extra=codex_extra(run.slug))


# ---------- the order's folder in the studio ----------

def words(run):
    """voice/words.txt: (number, start, end, word) on the voice clock ×1.0."""
    rows = []
    for line in (run.d / 'voice' / 'words.txt').read_text(encoding='utf-8').splitlines():
        parts = line.split('\t')
        if len(parts) >= 4:
            try:
                rows.append((parts[0], float(parts[1]), float(parts[2]), '\t'.join(parts[3:])))
            except ValueError:
                continue
    if not rows:
        raise RuntimeError('студия: voice/words.txt без слов')
    return rows


def speed(run):
    """The voice tempo of this order: the one its order.json was prepared with, SPEED for an order not prepared yet."""
    try:
        k = float(json.loads((episode(run.slug) / 'order' / 'order.json').read_text(encoding='utf-8'))['speed'])
        return k if k > 0 else new_speed(run)
    except (OSError, ValueError, TypeError, KeyError):
        return new_speed(run)


def account_speed(run):
    """The account's own tempo: PAUSED_SPEED for a take that kept its pauses, else ACCOUNT_SPEED; None — no own tempo."""
    account = (run.load('job.json', {}) or {}).get('account')
    if ((run.load('voice/tighten.json', {}) or {}).get('config') or {}).get('ratio') and account in PAUSED_SPEED:
        return PAUSED_SPEED[account]
    return ACCOUNT_SPEED.get(account)


def new_speed(run):
    """The voice tempo for an order not prepared yet. Owner 2026-11-28 («вначале весь ролик на 1, а потом ускорять»):
    an account with its own tempo — ×1 (finish speeds the whole MP4 by whole_speed); any other — SPEED as before."""
    return 1.0 if account_speed(run) else SPEED


def whole_speed(run):
    """The factor finish speeds the whole studio MP4 by: order.json → whole_speed (orders prepared from 28.11).
    0 — an order prepared the old way (the voice already sped, the published copy equals final.mp4)."""
    try:
        k = float(json.loads((episode(run.slug) / 'order' / 'order.json').read_text(encoding='utf-8')).get('whole_speed') or 0)
        return k if k > 0 else 0.0
    except (OSError, ValueError, TypeError, AttributeError):
        return 0.0


def voice_end(run, k=None):
    """The last word's end on the studio's clock (×the order's tempo; k — the tempo being prepared right now)."""
    return words(run)[-1][2] / (k or speed(run))


def nick(account):
    try:
        data = json.loads(ACCOUNTS.read_text(encoding='utf-8'))
        # 25.11: the network file is {"accounts": [...]}; the loop went over its keys and always fell to NICKS
        for a in (data.get('accounts', []) if isinstance(data, dict) else data):
            if isinstance(a, dict) and a.get('id') == account and a.get('nick'):
                return str(a['nick']).lstrip('@')
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return NICKS.get(account)


def voice(run, out):
    """voice/narration.mp3 → ×SPEED (atempo, as obr speed_copy speeds the sound), two-pass loudnorm to VOICE_LUFS, 48 kHz stereo."""
    src = str(run.d / 'voice' / 'narration.mp3')
    tempo = f'atempo={speed(run)}'
    p = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-i', src, '-af',
                        f'{tempo},loudnorm=I={VOICE_LUFS}:TP={VOICE_TP}:LRA=11:print_format=json', '-f', 'null', '-'],
                       capture_output=True, text=True, timeout=600)
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', p.stderr)
    if p.returncode or not m:
        raise RuntimeError('студия: замер громкости голоса не вышел: ' + p.stderr[-300:])
    k = json.loads(m.group())
    # 2026-11-23 (owner: «громкость голоса то вверх то вниз скачет»): the second loudnorm pass «linear=true» silently fell back
    # to its dynamic mode on every order — the takes come at about −22 LUFS with peaks about −4.6 dBTP, +8 dB of linear gain
    # would overshoot the peak target, so loudnorm rode the gain by 3–4 dB along the speech. Now: one constant gain to
    # VOICE_LUFS and a fast limiter on the peaks only — the speaker's own dynamics stay, nothing rides the level.
    gain = VOICE_LUFS - float(k['input_i'])
    norm = f'volume={gain:.2f}dB,alimiter=limit=0.79:attack=3:release=60:level=disabled'
    partial = out.with_name('vo.partial.wav')
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', src, '-af', f'{tempo},{norm}', '-ar', '48000', '-ac', '2',
                    '-c:a', 'pcm_s16le', str(partial)], check=True, timeout=600)
    os.replace(partial, out)


def order_json(run):
    import gift_cta
    job = run.load('job.json', {}) or {}
    plan = gift_cta.plan(run.d)
    beats = run.load('script/script.json')['beats']
    cta_line = (beats[-1].get('spoken_text') or '').strip()
    # owner 2026-11-20: no gift (gift/plan.json → type none) and the voice says the subscribe line — the studio's
    # template draws the «Подписывайся» ending (order.json → ending «subscribe», no word)
    subscribe = not plan and gift_cta.none(run.d) is not None and cta_line == gift_cta.SUBSCRIBE_LINE
    if not plan and not subscribe:
        raise RuntimeError('студия: нет слова подарка (gift/plan.json) — финал «Пиши „слово“» не из чего делать')
    account = job.get('account') or ''
    name = nick(account)
    if not name:
        raise RuntimeError(f'студия: нет ника Instagram у аккаунта «{account}»')
    k = speed(run)
    end = round(voice_end(run, k), 3)
    whole = (account_speed(run) or 0) if k == 1 else 0   # 28.11: the voice ×1 → the whole MP4 is sped at finish
    return {'slug': run.slug, 'account': account, 'nick': name, 'word': plan['word'] if plan else '',
            'promise': plan['promise'] if plan else '', 'ending': 'subscribe' if subscribe else 'word',
            'cta_line': cta_line, 'voice_end_s': end, 'total_s': round(end + TAIL, 3),
            'speed': k, 'whole_speed': whole, 'created_at': now()}


def prepare(run, v2=False):
    """episodes/<slug>/order/ and public/<slug>/ of the studio, then its scripts/factory-init.mjs (once per order).
    v2 (system v2, 2026-11-22): the template template-v2 — time and geometry of the scenes from spec.ts."""
    slug, ep = run.slug, episode(run.slug)
    if (ep / 'index.ts').is_file():
        return
    order = ep / 'order'
    order.mkdir(parents=True, exist_ok=True)
    pub = STUDIO / 'public' / slug
    (pub / 'assets' / 'order').mkdir(parents=True, exist_ok=True)
    # owner 2026-11-21 («установить и затестить»): the tool's own text (SKILL.md, prompt) — the author applies it for «до → после»
    for f in ('script/narration.txt', 'script/script.json', 'script/sources.md', 'script/assets.md', 'script/tool.md'):
        if (run.d / f).is_file():
            shutil.copy2(run.d / f, order / Path(f).name)
    # owner 2026-11-20 (prompt lists shown as the donor shows them): the donor's frame sheets for the author
    for n, sheet in enumerate(sorted((run.d / 'source').glob('sheet-*.jpg')), 1):
        shutil.copy2(sheet, order / f'donor-sheet-{n}.jpg')
    rows = words(run)
    (order / 'words-x1.txt').write_text(''.join(f'{n}\t{s:.3f}\t{e:.3f}\t{w}\n' for n, s, e, w in rows), encoding='utf-8')
    k = speed(run)
    (order / 'words.txt').write_text(''.join(f'{n}\t{s / k:.3f}\t{e / k:.3f}\t{w}\n' for n, s, e, w in rows),
                                     encoding='utf-8')
    for f in ASSETS:
        src = run.d / 'broll' / 'assets' / f
        if src.is_dir():
            shutil.copytree(src, pub / 'assets' / 'order' / f, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns('*-marked.png', '*.prev-*'))
    voice(run, pub / 'vo.wav')
    data = order_json(run)
    (order / 'order.json').write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    p = subprocess.run(['node', 'scripts/factory-init.mjs', slug] + (['--v2'] if v2 else []), cwd=str(STUDIO), capture_output=True,
                       text=True, timeout=300)
    if p.returncode or not (ep / 'index.ts').is_file():
        raise RuntimeError('студия: factory-init.mjs: ' + (p.stderr or p.stdout)[-400:])
    run.log('studio-prepare', nick=data['nick'], word=data['word'], ending=data['ending'], voice_end=data['voice_end_s'],
            note=p.stdout.strip()[-200:])


# ---------- the factory's own measures of the studio's MP4 ----------

def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                          'stream=codec_type,codec_name,width,height,avg_frame_rate,pix_fmt,sample_rate,channels:format=duration',
                          '-of', 'json', str(path)], capture_output=True, text=True, timeout=300)
    data = json.loads(out.stdout or '{}')
    v = next((s for s in data.get('streams', []) if s.get('codec_type') == 'video'), {})
    a = next((s for s in data.get('streams', []) if s.get('codec_type') == 'audio'), {})
    num, _, den = (v.get('avg_frame_rate') or '0/1').partition('/')
    fps = int(num) / int(den) if den and int(den) else 0.0
    return {'video': v.get('codec_name'), 'width': v.get('width'), 'height': v.get('height'), 'fps': round(fps, 3),
            'pix_fmt': v.get('pix_fmt'), 'audio': a.get('codec_name'), 'sample_rate': int(a.get('sample_rate') or 0),
            'channels': a.get('channels'), 'duration': float((data.get('format') or {}).get('duration') or 0)}


def loudness(path):
    p = subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-nostats', '-i', str(path), '-af', 'ebur128=peak=true',
                        '-f', 'null', '-'], capture_output=True, text=True, timeout=600)
    i = re.findall(r'I:\s+(-?[\d.]+) LUFS', p.stderr)
    tp = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', p.stderr)
    return (float(i[-1]) if i else None), (float(tp[-1]) if tp else None)


def blank(run, path, frames):
    """Uniform frames anywhere, measured as the factory's final pixel gate does (tools/broll_blank.py, std < 2)."""
    import obr as O
    wins = STUDIO / 'out' / run.slug / 'blank-windows.json'
    wins.write_text(json.dumps([[0, frames]]), encoding='utf-8')
    p = subprocess.run([O.MEDIA_PY, '-I', str(Path(__file__).with_name('broll_blank.py')), str(path), str(wins)],
                       capture_output=True, text=True, timeout=1800)
    if p.returncode:
        raise RuntimeError('студия: проверка пустых кадров: ' + (p.stderr or p.stdout)[-300:])
    return json.loads(p.stdout.strip().splitlines()[-1]).get('blank') or []


def problems(run, deep=True):
    """What the factory itself measures before the reviewer looks (and again before the delivery)."""
    slug, ep, video = run.slug, episode(run.slug), mp4(run.slug)
    if not video.is_file():
        return [f'нет out/{slug}.mp4: запусти bash scripts/factory/render.sh {slug}']
    errs, made = [], video.stat().st_mtime
    # cover.tsx is not part of the film (its own composition and cover.sh): an edit of the cover after the render must not
    # send the whole video to a re-render — 2026-11-16 that extra round was where the order «новичок» broke off
    code = [p for p in ep.rglob('*') if p.is_file() and p.suffix in ('.ts', '.tsx') and p.name != 'cover.tsx'
            and not {'order', 'voice', 'node_modules'} & set(p.relative_to(ep).parts)]
    newer = [p.relative_to(ep).as_posix() for p in code if p.stat().st_mtime > made + 1]
    # 2026-11-22 (system v2, owner: «исчерпание бюджета попыток не должно превращать плохой ролик в хороший»): no bypass when
    # the renders are spent — the check loop below grants one more render (.renders-cap) or stops the order with the reason
    if newer:
        errs.append('код новее рендера (' + ', '.join(sorted(newer)[:5]) + f'): перерендерь render.sh {slug}, потом check.sh')
    checks = STUDIO / 'out' / slug / 'checks.txt'
    checks_ok = checks.is_file() and checks.stat().st_mtime + 1 >= made and 'ИТОГ ✓' in checks.read_text(encoding='utf-8')
    if not checks_ok:
        errs.append(f'нет «ИТОГ ✓» в out/{slug}/checks.txt для этого рендера: bash scripts/factory/check.sh {slug} и исправь')
    info = probe(video)
    want = voice_end(run) + TAIL
    # 2026-11-14: render.sh gives yuv420p tv range since --color-space=bt709 (before: yuvj420p from Remotion's JPEG frames)
    if (info['video'], info['width'], info['height'], info['pix_fmt']) != ('h264', 1080, 1920, 'yuv420p') \
            or abs(info['fps'] - 30) > 0.01:
        errs.append(f'формат не тот: {info["video"]} {info["width"]}×{info["height"]} {info["pix_fmt"]} {info["fps"]} к/с — '
                    'нужно h264 1080×1920 yuv420p 30 к/с (render.sh)')
    if (info['audio'], info['sample_rate'], info['channels']) != ('aac', 48000, 2):
        errs.append(f'звук не тот: {info["audio"]} {info["sample_rate"]} Гц, каналов {info["channels"]} — нужно AAC 48 кГц стерео')
    if abs(info['duration'] - want) > 0.35:
        errs.append(f'длина {info["duration"]:.2f} с, нужно {want:.2f} (конец голоса + {TAIL:g} с)')
    cover, cover_code = STUDIO / 'out' / f'{slug}.cover.jpg', ep / 'cover.tsx'
    import codex_cover   # 28.11: обложку рисует Codex после сдачи
    if codex_cover.on_run(run):
        pass
    elif not cover.is_file():
        errs.append(f'нет обложки out/{slug}.cover.jpg: bash scripts/factory/cover.sh {slug}')
    elif cover_code.is_file() and cover_code.stat().st_mtime > cover.stat().st_mtime + 1:
        errs.append(f'cover.tsx новее обложки: bash scripts/factory/cover.sh {slug} (ролик перерендеривать не нужно)')
    if not (ep / 'REPORT.md').is_file():
        errs.append(f'нет episodes/{slug}/REPORT.md')
    if not deep or errs:
        return errs
    i, tp = loudness(video)
    if i is None or not LOUD_RANGE[0] <= i <= LOUD_RANGE[1] or tp is None or tp > -1.0:
        errs.append(f'громкость {i} LUFS, пик {tp} dBFS — нужно около {VOICE_LUFS:g} LUFS и пик не выше −1,5')
    frames = round(info['duration'] * 30)
    empty = blank(run, video, frames)
    if empty:
        errs.append('пустые (однотонные) кадры, секунды: ' + ', '.join(f'{k / 30:.2f}' for k in empty[:12]))
    return errs


# ---------- the critics ----------

def remarks_text(data, skip=()):
    rows = []
    for r in (data or {}).get('remarks') or []:
        if not isinstance(r, dict) or r.get('severity') in skip:
            continue
        where = r.get('scene') if r.get('scene') not in (None, '') else r.get('t')
        rows.append(f'- [{r.get("severity") or "?"}]{f" {where}:" if where not in (None, "") else ""} {r.get("what") or ""}'
                    + (f' → {r["fix"]}' if r.get('fix') else ''))
    return '\n'.join(rows)


def passed(data):
    return bool(data) and data.get('pass') is True and not any(
        isinstance(r, dict) and r.get('severity') == BRAK for r in data.get('remarks') or [])


def critic(run, role, n, task, name):
    """One call of a critic; its file is moved to out/<slug>/reviews/<name>-<n>.json once read."""
    path = STUDIO / 'out' / f'{run.slug}.{name}.json'
    kept = history(run.slug) / f'{name}-{n}.json'
    if kept.is_file():
        return json.loads(kept.read_text(encoding='utf-8'))
    tag = f'{role}-{n}'
    if not (run.logs / f'{tag}-1.jsonl').is_file():
        path.unlink(missing_ok=True)   # a copy left for the fix session must not pass for this round's answer
    call_agent(run, role, tag, task, CRITIC_LIMIT)
    data = None
    for attempt in range(2):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('pass'), bool):
                break
        except (OSError, ValueError):
            pass
        data = None
        if attempt == 0:
            call_agent(run, role, tag, f'Файл out/{run.slug}.{name}.json не записан или не по схеме из правил. Запиши его по схеме.',
                       CRITIC_LIMIT, thread=run.threads.get(tag))
    if data is None:
        raise RuntimeError(f'студия: {role} не записал out/{run.slug}.{name}.json')
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    return data


# ---------- the chapters ----------

def chapters_on():
    """Owner 2026-11-14 after the second trial («а так разницы особо нет», «Да, одной сессией»): the chapters cost more
    (~8 % of a Pro window a scene against ~5 %) without a visible gain — the whole video goes in the storyboard's
    session. engine.json → studio_chapters: true turns the chapters back on; nothing set = one session."""
    try:
        import codex_run
        return bool(codex_run.engine().get('studio_chapters'))
    except Exception:  # noqa: BLE001 — a broken engine.json must not stop the video: one session
        return False


def chapter_plan(ep):
    """PROGRESS.md → [[first, last], …] from the line <!-- chapters: 1-5 | 6-10 | 11-14 --> the storyboard's session
    writes (the studio's ORDER-studio.md); None when there is no such line or it is not a gapless run of scenes."""
    p = ep / 'PROGRESS.md'
    if not p.is_file():
        return None
    m = re.search(r'<!--\s*chapters:\s*(.*?)\s*-->', p.read_text(encoding='utf-8'))
    if not m:
        return None
    out = []
    for part in m.group(1).split('|'):
        nums = [int(x) for x in re.findall(r'\d+', part)]
        if not nums:
            return None
        first, end = nums[0], nums[-1]
        if end < first or (out and first != out[-1][1] + 1):
            return None
        out.append([first, end])
    return out or None


def chapter_done(ep, n, marker, message, since=0.0, lenient=False):
    """(done, why): the chapter's code episodes/<slug>/scenes-chN.tsx was written after the chapter began (the template
    has stubs of all chapters from the start) and the answer ends with its marker (lenient: after one reminder the file
    is enough)."""
    code = ep / f'scenes-ch{n}.tsx'
    if not code.is_file():
        return False, f'нет файла scenes-ch{n}.tsx'
    if code.stat().st_mtime <= since:
        return False, f'scenes-ch{n}.tsx не менялся с начала главы (в нём заготовка шаблона)'
    if marker not in (message or '') and not lenient:
        return False, f'в ответе нет строки {marker}'
    return True, ''


# ---------- the sketch sheets and the «not reviewed» note (2026-11-16) ----------

def boards(slug):
    """The sketch sheets of the storyboard, out/<slug>/board-N.jpg (the studio's scripts/factory/board.sh). Owner 2026-11-16:
    in the chat he judged the storyboard by pictures («присылай раскадровку картинками»), the factory's critic read a text —
    and refused it twice without one frame seen. Now the author and the critic both look at these sheets."""
    return sorted((STUDIO / 'out' / slug).glob('board-*.jpg'))


def unreviewed(slug, on):
    """out/<slug>.not-reviewed.txt lies beside the working render until the reviewer accepts the video: 2026-11-16 a render
    of an order that never reached the reviewer was taken from out/ by hand and shown to the owner as the result."""
    note = STUDIO / 'out' / f'{slug}.not-reviewed.txt'
    try:
        if on:
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text(f'Ролик заказа {slug} ещё не принят проверяющим цеха (роль studio-review).\n'
                            f'out/{slug}.mp4 и out/{slug}/final.mp4 — рабочий рендер: владельцу и в публикацию не отдавать.\n'
                            'Принятый ролик выдаёт цех: delivery/final.mp4 в папке задания. Заказ оборвался — возобнови его '
                            '(own-broll resume), он дойдёт до проверяющего сам.\n', encoding='utf-8')
        else:
            note.unlink(missing_ok=True)
    except OSError:
        pass


# ---------- the graphics ----------

SCENES_FRESH_MAX = 10.0   # % of the 5-hour window already used, above which the scenes wait for the window's reset
SCENES_NEXT_WINDOW_MAX = 50.0   # owner 2026-11-18: in the window after the storyboard's the scenes start at once unless
                                # the fixes already used more than this (then they wait one more reset)
WINDOW_SECONDS = 5 * 3600


RENDERS_PER_SESSION = 2   # owner 2026-11-17: «только 2 полных рендера» на сессию агента (их было 5–8 на ролик)
RENDER_NOTE = ('\n\nПолных рендеров (render.sh) на ВЕСЬ заказ — не больше двух вместе с прошлыми сессиями (счёт в out/<slug>/.renders-total), третий откажет. Правки между ними проверяй '
               'кадрами: bash scripts/factory/still.sh <slug> <сек> … (секунды на кадр); полный рендер — когда правки закончены.')


RENDER_CAP_V1_MAX = 3   # 2026-11-22: v1 — two renders plus one per factory return, at most three


def render_cap(slug, add=0):
    """out/<slug>/.renders-cap — the order's render ceiling render.sh reads (2 by default). Never raises."""
    try:
        path = STUDIO / 'out' / slug / '.renders-cap'
        try:
            n = int(path.read_text().strip())
        except (OSError, ValueError):
            n = 2
        n = min(RENDER_CAP_V1_MAX, n + add)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'{n}\n')
        return n
    except Exception:  # noqa: BLE001
        return 2


def status_v1(run, state, stage, reason=''):
    """broll/studio-status.json — what happened to the order and why (2026-11-22). Never raises."""
    try:
        rec = {'status': state, 'stage': stage, 'reason': reason, 'at': now(), 'pipeline': 'v1'}
        (run.d / 'broll' / 'studio-status.json').write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding='utf-8')
        run.log('studio-status', **{('at_stage' if k == 'stage' else k): v for k, v in rec.items() if k != 'at'})
    except Exception:  # noqa: BLE001
        pass


def renders_spent(slug):
    """Owner 2026-11-18: at most 2 full renders a whole order (render.sh counts them in out/<slug>/.renders-total)."""
    try:
        return int((STUDIO / 'out' / slug / '.renders-total').read_text().strip() or 0) >= 2
    except (OSError, ValueError):
        return False


def render_budget(slug, n=None, add=0):
    """out/<slug>/.renders-left, which render.sh reads: n sets it, add adds to what is left. Never raises."""
    try:
        path = STUDIO / 'out' / slug / '.renders-left'
        path.parent.mkdir(parents=True, exist_ok=True)
        if n is None:
            try:
                n = max(0, int(path.read_text().strip() or 0)) + add
            except (OSError, ValueError):
                n = RENDERS_PER_SESSION + add
        path.write_text(f'{n}\n')
    except Exception:  # noqa: BLE001
        pass


def _storyboard_seen_at(run):
    """When the critic's latest look at the storyboard began (log.jsonl → «agent» lines of studio-storyboard-N: at minus
    seconds). That look closes the storyboard; the scenes go in the first window after it. None without such a line."""
    best = None
    try:
        with (run.d / 'log.jsonl').open(encoding='utf-8', errors='ignore') as f:
            for line in f:
                if '"studio-storyboard-' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get('stage') != 'agent' or not str(r.get('tag', '')).startswith('studio-storyboard-'):
                    continue
                at = datetime.fromisoformat(r['at']).timestamp() - float(r.get('seconds') or 0)
                best = at if best is None else max(best, at)
    except Exception:  # noqa: BLE001
        return None
    return best


def scenes_fresh_window(run, handover=None, since=None):
    """Owner 2026-11-17: «надо было только полную раскадровку и потом в следующий сброс делать сцену с рендером».
    Owner 2026-11-18: the scenes go in the NEXT window after the storyboard, not «a window used at most 10 %»: on 18.11
    the critic's fixes ran out of the storyboard's window, were finished after the reset, and the 10 % rule made the
    scenes skip that fresh window and wait for one more (5 h lost on all five orders).
    So: the order waits only while its account is still in the window the storyboard's critic looked in. Once that
    window has reset — even if the fixes have already used part of the new one — the scenes start at once, unless the
    new window is already more than SCENES_NEXT_WINDOW_MAX % used (then one more reset). A window's start is taken as
    its resets_at minus 5 h (the readings the agents left; no request is made). Without the critic's line the old rule
    (wait while more than SCENES_FRESH_MAX % used) is kept. engine.json → claude.studio_scenes_next_window: false turns
    the waiting off (the old key studio_scenes_fresh_window is NOT read: on 18.11 it was set false for the five orders
    already running the old code). Never raises: without a reading the scenes start as before.
    Owner 2026-11-19: while it waits, handover() (hand_over below) may give part 2 to another account that is free now —
    then the order does not wait for its own account at all."""
    try:
        import claude_accounts
        import claude_run
        settings = claude_run.settings()
        if settings.get('studio_scenes_next_window') is False:
            return
        _, path = claude_accounts._assignment_path(settings, run.d)
        name = json.loads(path.read_text())['account']
    except Exception:  # noqa: BLE001
        return
    # owner 2026-11-19: without the critic the storyboard's hand-in (since) closes part 1 — the same «next window» rule
    seen = _storyboard_seen_at(run) or (float(since) if isinstance(since, (int, float)) else None)
    logged = False
    for _ in range(400):   # at most ~6.7 h of 60-second looks; a window is 5 h
        try:
            with claude_accounts._limits(settings, write=False) as data:
                row = data.get(name) if isinstance(data.get(name), dict) else {}
            w = (row.get('windows') or {}).get('five_hour') or {}
            used, reset = w.get('used'), w.get('resets_at')
        except Exception:  # noqa: BLE001
            return
        if not isinstance(used, (int, float)) or not isinstance(reset, (int, float)):
            return
        now = time.time()
        if seen is None:
            go = reset <= now or used <= SCENES_FRESH_MAX
            why = 'fresh-max'
        else:
            later = reset - WINDOW_SECONDS > seen + 60   # this window began after the critic's look
            go = reset <= now or used <= SCENES_FRESH_MAX or (later and used <= SCENES_NEXT_WINDOW_MAX)
            why = 'next-window'
        if go:
            if logged:
                run.log('studio-window-fresh', account=name, used=used, rule=why)
            return
        if handover is not None and handover():
            return
        if not logged:
            run.log('studio-window-wait', account=name, used=used, rule=why,
                    until=datetime.fromtimestamp(reset, timezone.utc).isoformat(timespec='seconds'))
            logged = True
        time.sleep(max(5.0, min(60.0, reset - now + 30)))


PART2_KEY = 'studio_part2_other_account'


def hand_over(run, st, save):
    """Owner 2026-11-19: «первую часть делать на одном аккаунте, вторую часть на другом аккаунте, сессии разные у нас не
    связанные», then «Добавлю аккаунты». While the order's own account is still in the storyboard's window, part 2 (the
    scenes, the render, the reviewer and its fixes) goes to another account that takes a new video now by the owner's
    rules of 2026-11-12 (claude_accounts.refusal: ≥80 % of the 5-hour window and ≥5 % of the week left, a Pro account
    not bound to another running order). Part 2 starts in NEW sessions only (say(fresh='studio-video')); part 1's
    sessions stay with the first account, and claude_run refuses to resume any of them on the second
    (claude-sessions.json). Once handed, the order stays on the second account to the end and is never handed back.
    engine.json → claude.studio_part2_other_account: false turns it off. True when handed over; never raises."""
    try:
        import claude_accounts
        import claude_run
        settings = claude_run.settings()
        if settings.get(PART2_KEY) is False or st.get('part2') or st.get('video_started') or st.get('phase') != 'video':
            return False
        configured = claude_accounts.accounts(settings)
        names = [a['name'] for a in configured]
        root, path = claude_accounts._assignment_path(settings, run.d)
        current = claude_accounts._read_assignment(path, root, names)
        if not current:
            return False
        own = current['account']
        others = [a for a in configured if a['name'] != own]
        if not others:
            return False
        running = claude_accounts.running_units()
        readings = claude_accounts.limit_readings(settings, others, timeout=45)   # outside the pool lock
        with claude_accounts._state(settings) as state:
            current = claude_accounts._read_assignment(path, root, names)
            if not current or current['account'] != own:
                return False
            choice = {}
            name = claude_accounts._choose(settings, others, state, readings, choice,
                                           at_work=claude_accounts.videos_at_work(settings, running, skip=str(root)),
                                           waits={})
            if not name:
                return False
            now = time.time()
            claude_accounts._write_assignment(path, {'job': str(root), 'account': name, 'assigned_at': now,
                                                     'handed_from': own, 'handed_at': now, 'handed_part': 2,
                                                     'choice': choice})
        st['part2'] = {'from': own, 'to': name, 'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        st['thread'] = None
        save()
        run.log('studio-part2-account', account=name, handed_from=own, choice=choice)
        return True
    except Exception as error:  # noqa: BLE001 — the order goes on with its own account
        try:
            run.log('studio-part2-error', error=str(error)[:300])
        except Exception:  # noqa: BLE001
            pass
        return False


def graphics(run):
    import studio_v2   # 2026-11-22: system v2 (job.json → studio_v2 / engine.json → claude.studio_pipeline: 2)
    if studio_v2.enabled(run):
        return studio_v2.graphics(run)
    done = run.d / 'broll' / 'studio-done.json'
    if done.is_file():
        return
    run.log('stage', name='graphics')
    prepare(run)
    taste(run)
    slug, ep = run.slug, episode(run.slug)
    unreviewed(slug, True)
    state_file = run.d / 'broll' / 'studio-state.json'
    st = run.load('broll/studio-state.json', {}) or {}

    def save():
        state_file.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding='utf-8')

    def call(prompt):
        tag = st.get('tag') or 'studio'
        message = call_agent(run, 'studio', tag, prompt, SESSION_LIMIT, thread=st.get('thread'))
        if run.threads.get(tag) and run.threads[tag] != st.get('thread'):
            st['thread'] = run.threads[tag]
            save()
        return message or ''

    def say(prompt, fresh=None):
        """The studio's session. fresh = a new session under that tag (owner 2026-11-14: the fixes after the reviewer
        start clean, the context of a long session makes them worse; since 2026-11-16 the fixes after the storyboard
        critic too — sb_fix below). A session that broke for good (claude_run's retries are over) — a new one «продолжи
        по PROGRESS.md», at most RESTARTS a video; a limit is waited out inside claude_run: the same session goes on
        after a short wait, a new one with the same task replaces it after FRESH_AFTER_WAIT."""
        if fresh:
            st.update(tag=fresh, thread=None)
            save()
            render_budget(slug, RENDERS_PER_SESSION)   # owner 2026-11-17: two full renders a session
            prompt += RENDER_NOTE
        try:
            return call(prompt)
        except RuntimeError as e:
            # a lost sign-in (401, revoked token) is not the session's fault: a new session would fail the same way
            if st.get('restarts', 0) >= RESTARTS or SIGNIN.search(str(e)):
                raise
            st['restarts'] = st.get('restarts', 0) + 1
            st.update(tag=f'studio-cont{st["restarts"]}', thread=None)
            save()
            run.log('studio-restart', round=st['restarts'], error=str(e)[:300])
            return call(f'заказ {slug}: продолжи по PROGRESS.md. Прошлая сессия оборвалась на задании:\n{prompt}')

    st.setdefault('phase', 'storyboard')
    if st['phase'] == 'storyboard':
        say(f'заказ {slug}, сделай ролик по правилам, сдай out/{slug}.mp4. Начни с замысла, раскадровки и сцен '
            f'(пункты 1–3 порядка: все сцены ролика целиком, по частям, board.sh с кадрами сцен части) и остановись: '
            f'закончи ответ строкой {MARK}.')
        st['phase'] = 'storyboard-review'
        save()

    def sb_fix(n):
        """The author's FRESH session on the remarks of the storyboard critic's round n (2026-11-16: by the handing-in
        of the storyboard the first session's memory is ~450 thousand tokens and every request pays for it again — the
        fixes inside it took two whole windows of the account and never reached the third round; a new session reads
        the order's files and the review, tens of thousands of tokens). st['sb_fix'] remembers it as st['fix'] does for
        the reviewer: a process restarted in the middle goes on with that session."""
        data = json.loads((history(slug) / f'storyboard-review-{n}.json').read_text(encoding='utf-8'))
        task = (f'заказ {slug}: правки раскадровки по замечаниям критика, круг {n} из {STORYBOARD_ROUNDS} '
                f'(out/{slug}/reviews/storyboard-review-{n}.json). Ты новая сессия: начни с файлов заказа и листов '
                f'out/{slug}/board-*.jpg. Замечания:\n' + remarks_text(data) +
                '\nИсправь названное (what) в сценах и в storyboard.md — fix критика подсказка, а не приказ; просит доснять '
                f'кадр — досними. Пересними только изменённые сцены: bash scripts/factory/board.sh {slug} <сцена>@<сек> … — '
                'кадры остальных сцен сохранятся, листы пересоберутся сами. Посмотри полосу новых кадров, после каждого '
                f'замечания допиши строку в REPORT.md, раздел «Правки раскадровки, круг {n}» (замечание → что сделано, какие '
                f'сцены менял), и закончи ответ строкой {MARK}.')
        if (st.get('sb_fix') or {}).get('round') == n:
            say(task)
        else:
            st['sb_fix'] = {'round': n, 'done': False}
            say(task, fresh=f'studio-sbfix{n}')
        st['sb_fix'] = {'round': n, 'done': True}
        save()

    def sb_accept(n, data, ok):
        """The storyboard goes on to the video after the critic's look n — accepted, or with his «брак» to be fixed by the
        next session in its one pass over the weak scenes (the order is never stopped by the critic)."""
        notes = remarks_text(data, skip=() if not ok else (BRAK,))
        if n == 0:
            # owner 2026-11-19 «убирай»: no critic — the storyboard goes on as handed in, the scenes start clean in a new
            # session without a pass over «weak scenes»; storyboard_done_at anchors «the next window» (scenes_fresh_window)
            st['accepted'] = 'раскадровка принята (критика раскадровки в цехе нет с 19.11)'
            st['storyboard_done_at'] = time.time()
            st['next'] = (f'заказ {slug}: {st["accepted"]}.\nСобирай ролик — пункты 5–7 порядка (прохода «слабые сцены», '
                          f'пункта 4, нет — решение владельца 20.11). Ты новая сессия: начни с PROGRESS.md, storyboard.md и '
                          f'REPORT.md; сцены не переписывай и не доснимай. '
                          'Потом ТЗ, звуки, рамки текста, cover.sh, render.sh, check.sh до «ИТОГ ✓» (правишь только то, что '
                          'назвала проверка; листы final-sheet и образцы после рендера не открываешь, второго рендера ради '
                          'вкуса нет — владелец 20.11), REPORT.md. Отмечай '
                          f'ход в PROGRESS.md после каждого шага. Закончи ответ строкой {VIDEO_MARK}.')
            st['phase'] = 'video'
            save()
            return
        if (st.get('sb_fix') or {}).get('round') == n and (st.get('sb_fix') or {}).get('done'):
            # owner 2026-11-17: «первая часть кончается после раскадровки с критиком и переделкой» — the fixes by the
            # critic's remarks were made right after his look, in the storyboard's window; the scenes start clean
            st['accepted'] = ('раскадровка принята: критик посмотрел её один раз, правки по его замечаниям уже сделаны '
                              f'отдельной сессией (episodes/{slug}/REPORT.md, раздел «Правки раскадровки, круг {n}»).'
                              + (f'\nЗамечания критика:\n{notes}' if notes else ''))
            st['next'] = (f'заказ {slug}: ' + st['accepted'] + '\nСобирай ролик — пункты 4–7 порядка. Ты новая сессия: '
                          f'начни с файлов заказа, REPORT.md и листов out/{slug}/board-*.jpg. Правки по замечаниям уже '
                          'сделаны — не переделывай их; если на листах видно, что какое-то замечание осталось, доделай его '
                          'одним ходом. Потом ТЗ, звуки, рамки текста, cover.sh, render.sh, check.sh до «ИТОГ ✓», листы рядом '
                          f'с образцами, REPORT.md. Отмечай ход в PROGRESS.md после каждого шага. Закончи ответ строкой {VIDEO_MARK}.')
            st['phase'] = 'video'
            save()
            return
        head = ('раскадровка принята' if ok else
                'раскадровка принята с замечаниями: критик посмотрел её ' + ('один раз' if n == 1 else f'{n} раза') +
                ' и назвал брак, заказ не останавливается, нового взгляда критика не будет. Каждый «брак» ниже исправь: '
                'пересобери сцену, сними кадр и посмотри, ушло ли названное; что не исправил — запиши в REPORT.md с причиной')
        st['accepted'] = head + (f'\nЗамечания критика:\n{notes}' if notes else '')
        st['next'] = (f'заказ {slug}: ' + st['accepted'] + '\nПоправь слабые сцены и собирай ролик — пункты 4–7 порядка. '
                      f'Ты новая сессия: начни с файлов заказа и листов out/{slug}/board-*.jpg. Сначала один проход по '
                      'слабым сценам (замечания выше и то, что сам видишь слабым на листах; правки — одним ходом, board.sh '
                      'только с изменёнными сценами), потом ТЗ, звуки, рамки текста, cover.sh, render.sh, check.sh до '
                      f'«ИТОГ ✓», листы рядом с образцами, REPORT.md. Закончи ответ строкой {VIDEO_MARK}.')
        st['phase'] = 'video'
        save()

    while st['phase'] == 'storyboard-review':
        board = ep / 'storyboard.md'
        if not board.is_file() or board.stat().st_size < 300:
            if st.get('nudged'):
                raise RuntimeError(f'студия: агент не сдал раскадровку episodes/{slug}/storyboard.md')
            st['nudged'] = True
            save()
            say(f'Раскадровки нет в episodes/{slug}/storyboard.md. Напиши её по пунктам 2–3 и закончи ответ строкой {MARK}.')
            continue
        rounds = st.setdefault('storyboard', [])
        if len(rounds) >= STORYBOARD_ROUNDS:
            # all the critic's looks are spent — a state written when there were more rounds, or a process restarted right
            # after his last look: on to the video with the remarks of that look, no fix session and no new look
            kept = history(slug) / f'storyboard-review-{len(rounds)}.json'
            data = json.loads(kept.read_text(encoding='utf-8')) if kept.is_file() else {'pass': True, 'remarks': []}
            fixed = st.get('sb_fix') or {}
            if PART1_FIX and data.get('remarks') and not (fixed.get('round') == len(rounds) and fixed.get('done')):
                sb_fix(len(rounds))
            sb_accept(len(rounds), data, passed(data))
            break
        fixed = st.get('sb_fix') or {}
        if rounds and not rounds[-1].get('pass') and not (fixed.get('round') == len(rounds) and fixed.get('done')):
            sb_fix(len(rounds))   # the critic's last look named «брак» and nobody has fixed it yet
            continue
        n = len(rounds) + 1
        last = n >= STORYBOARD_ROUNDS
        # the critic judges the sketch sheets, not the text alone: none, or older than his last remarks — one reminder a round
        # (board.sh rebuilds every sheet on each run, so a re-shoot of one changed scene makes all of them newer)
        sheets = boards(slug)
        prev = history(slug) / f'storyboard-review-{n - 1}.json'
        stale = bool(sheets) and prev.is_file() and max(p.stat().st_mtime for p in sheets) <= prev.stat().st_mtime
        if (not sheets or stale) and st.get('board_nudged') != n:
            st['board_nudged'] = n
            save()
            say('Листов эскизов нет' + f' (out/{slug}/board-*.jpg). Напиши сцены ролика по частям (пункт 3 порядка) '
                f'и сними их кадры: bash scripts/factory/board.sh {slug} <сцена>@<сек> … Посмотри кадры сам и закончи ответ '
                f'строкой {MARK}.' if not sheets else
                f'Листы эскизов старее замечаний критика (out/{slug}/board-*.jpg): после правок кадры не пересняты. Пересними '
                f'изменённые сцены: bash scripts/factory/board.sh {slug} <сцена>@<сек> … — кадры остальных сцен сохранятся, '
                f'листы пересоберутся. Посмотри полосу новых кадров и закончи ответ строкой {MARK}. Сцен не менял, потому что '
                f'не согласен с замечаниями, — напиши это в REPORT.md и закончи ответ строкой {MARK}.')
            continue
        if not sheets:
            raise RuntimeError(f'студия: агент не сдал листы эскизов out/{slug}/board-*.jpg')
        task = (f'заказ {slug}, проверь раскадровку (episodes/{slug}/storyboard.md и листы эскизов out/{slug}/board-*.jpg) '
                f'и запиши out/{slug}.storyboard-review.json. Круг {n} из {STORYBOARD_ROUNDS}')
        if STORYBOARD_ROUNDS == 1:
            task += (': взгляд единственный — назови слабые сцены, все сразу. Заказ ты не останавливаешь: новая сессия автора '
                     'один раз пройдёт по твоим замечаниям и соберёт ролик без нового взгляда, поэтому каждое замечание пиши '
                     'так, чтобы по нему можно было исправить сцену без тебя.')
        elif n == 1:
            task += (': первый, он исчерпывающий — назови всё, что не принял бы владелец, по всем сценам. На следующих кругах '
                     'новое в нетронутых сценах браком уже не станет.')
        else:
            task += ((', последний' if last else '') + f': автор правил по твоим прошлым замечаниям (out/{slug}/reviews/'
                     f'storyboard-review-{n - 1}.json); что он поменял — раздел «Правки раскадровки, круг {n - 1}» в '
                     f'episodes/{slug}/REPORT.md. «Брак» на этом круге — только неисправленное из прошлых замечаний, сломанное '
                     'правками и то, чего раньше не было на листах (новые кадры и сцены); остальное новое в нетронутых сценах — '
                     'не выше «заметно».')
            if last:
                task += (' После этого круга автор правит уже без тебя: каждое замечание пиши так, чтобы по нему можно было '
                         'исправить сцену без нового взгляда.')
        data = critic(run, 'studio-storyboard', n, task, 'storyboard-review')
        ok = passed(data)
        rounds.append({'round': n, 'pass': ok, 'remarks': len(data.get('remarks') or []), 'at': now()})
        run.log('studio-storyboard', round=n, ok=ok, remarks=len(data.get('remarks') or []), sheets=len(sheets))
        if ok or n >= STORYBOARD_ROUNDS:
            if PART1_FIX and data.get('remarks'):
                save()
                sb_fix(n)   # owner 2026-11-17: the fixes in the storyboard's window, the scenes in the next one
            sb_accept(n, data, ok)
            break
        save()   # «брак» and rounds are left: the top of the loop starts the author's fresh session on these remarks (sb_fix)

    # owner 2026-11-17: «до этапа сцен … после сброса лимита следующий этап» — job.json → studio_hold_video stops the order
    # once after the accepted storyboard; «Продолжить» goes on to the scenes in a new session (on the same account, or
    # since 2026-11-19 on another one that is free — hand_over)
    if (st['phase'] == 'video' and not st.get('video_started') and not st.get('hold_passed')
            and (run.load('job.json', {}) or {}).get('studio_hold_video')):
        st['hold_passed'] = True
        save()
        run.log('studio-hold', phase='video')
        raise RuntimeError('студия: раскадровка принята, сборка сцен ждёт «Продолжить» (studio_hold_video)')

    if st['phase'] == 'video' and not st.get('video_started') and not st.get('part2'):
        # owner 2026-11-17: the scenes and the render in a fresh window of the order's account; owner 2026-11-19: or at
        # once on another account that is free (hand_over)
        scenes_fresh_window(run, handover=lambda: hand_over(run, st, save), since=st.get('storyboard_done_at'))

    if st['phase'] == 'video':
        chapters = chapter_plan(ep) if chapters_on() else None
        if chapters:
            st.update(phase='chapters', chapters=chapters, chapter=1)
            run.log('studio-chapters', plan=chapters)
        else:   # no chapters: the whole video by ONE NEW session, as in the chat (owner 2026-11-16, evening: «как в чате» —
            # there every stage was a new chat: «поправь слабые сцены», «ок, собирай дальше»). The storyboard's session
            # ends with ~450 thousand tokens of memory and every request pays for it again: the video in it is ~1.6
            # windows of a Pro account against ~0.9 in a new one. This replaces «одной сессией» of 2026-11-14 (then
            # the storyboard was a text and its session small). video_started: a process restarted in the middle goes
            # on with the session that is at work (it may already be a «продолжи по PROGRESS.md» one)
            run.log('studio-chapters', plan=None, session='new')
            if st.get('video_started'):
                say(st['next'])
            else:
                st['video_started'] = True
                say(st['next'], fresh='studio-video')
            st['phase'] = 'check'
        save()

    while st['phase'] == 'chapters':
        chapters, n = st['chapters'], st['chapter']
        m, (a, b) = len(chapters), chapters[n - 1]
        last = n == m
        marker = VIDEO_MARK if last else f'ГЛАВА {n} ГОТОВА'
        task = (f'заказ {slug}: глава {n} из {m} (сцены {a}–{b}), {st.get("accepted") or "раскадровка принята"}\n' +
                ('Это последняя глава: после своих сцен render.sh, check.sh до «ИТОГ ✓», cover.sh, сравнение листов с '
                 f'образцами, REPORT.md. Закончи ответ строкой {marker}.' if last else f'Закончи ответ строкой {marker}.'))
        if st.get('ch_started') != n:   # each chapter a new session (owner 2026-11-14: the price and a clear head)
            st.update(ch_started=n, ch_nudged=False, ch_at=time.time())
            message = say(task, fresh=f'studio-ch{n}')
        else:                           # a restart of the process in the middle of the chapter: its session goes on
            message = say(task)
        since = st.get('ch_at') or 0.0
        done_ch, why = chapter_done(ep, n, marker, message, since)
        if not done_ch and not st.get('ch_nudged'):
            st['ch_nudged'] = True
            save()
            message = say(f'Глава {n} не сдана: {why}. Доделай сцены {a}–{b}, отметь их в PROGRESS.md и закончи ответ '
                          f'строкой {marker}.')
            done_ch, why = chapter_done(ep, n, marker, message, since, lenient=True)
        if not done_ch:
            if st.get('restarts', 0) >= RESTARTS:
                raise RuntimeError(f'студия: глава {n} не сдана: {why}')
            st['restarts'] = st.get('restarts', 0) + 1
            run.log('studio-restart', round=st['restarts'], chapter=n, error=why)
            message = say(f'заказ {slug}: продолжи главу {n} по PROGRESS.md.\n' + task, fresh=f'studio-cont{st["restarts"]}')
            done_ch, why = chapter_done(ep, n, marker, message, since, lenient=True)
            if not done_ch:
                raise RuntimeError(f'студия: глава {n} не сдана: {why}')
        run.log('studio-chapter', chapter=n, of=m, scenes=[a, b])
        st['chapter'] = n + 1
        if last:
            st['phase'] = 'check'
        save()

    def accept(n, remarks=False):
        """The video goes to the delivery. remarks — the reviewer named «брак» on his last look too and the author fixed it
        without a new look (owner 2026-11-16: the reviewer's third «брак» does not stop the order)."""
        done.write_text(json.dumps({'sha256': sha(mp4(slug)), 'storyboard_rounds': len(st.get('storyboard', [])),
                                    'review_rounds': n, 'with_remarks': remarks, 'at': now()}, ensure_ascii=False),
                        encoding='utf-8')
        unreviewed(slug, False)
        st['phase'] = 'done'
        save()

    def brak(row):
        """Did that look of the reviewer name «брак» (rows written before 2026-11-16 have no such key: not accepted = «брак»)."""
        return row.get('brak', not row.get('pass'))

    def fix(n):
        """The author's fresh session on the remarks of the reviewer's look n. st['fix'] remembers it: a process restarted in
        the middle goes on with that session instead of showing the reviewer a video nobody fixed."""
        shutil.copyfile(history(slug) / f'review-{n}.json', STUDIO / 'out' / f'{slug}.review.json')
        task = f'заказ {slug}: правки по out/{slug}.review.json (круг {n} из {REVIEW_ROUNDS}'
        task += (', последний: проверяющий больше не посмотрит, после твоих правок и замеров цеха ролик уходит в публикацию. '
                 'Каждый «брак» исправь и проверь сам: still.sh на его секундах, кадр в полный размер — ушло ли названное; '
                 'что исправить не вышло — запиши в REPORT.md с причиной)' if n >= REVIEW_ROUNDS else
                 '; после правок проверяющий посмотрит ролик заново)')
        if (st.get('fix') or {}).get('round') == n:
            say(task)
        else:
            st['fix'] = {'round': n, 'done': False}
            st['fixes_base'] = st.get('fixes', 0)   # this session's own FIX_ROUNDS returns
            say(task, fresh=f'studio-fix{n}')
        st['fix'] = {'round': n, 'done': True}
        save()

    while st['phase'] == 'check':
        reviews = st.setdefault('review', [])
        n = len(reviews)
        fixed = st.get('fix') or {}
        if n and brak(reviews[-1]) and not (fixed.get('round') == n and fixed.get('done')):
            fix(n)
            continue
        errs = problems(run)
        if errs:
            st['fixes'] = st.get('fixes', 0) + 1
            save()
            run.log('studio-check', round=st['fixes'], problems=errs[:12])
            if st['fixes'] - st.get('fixes_base', 0) > FIX_ROUNDS:
                status_v1(run, 'failed', 'check', 'проверка цеха не пройдена после исправлений — ролик не выдан: ' + '; '.join(errs)[:400])
                raise RuntimeError('студия: проверка цеха не прошла (ролик не выдан): ' + '; '.join(errs)[:500])
            render_budget(slug, add=1)   # a return of the factory's check brings one more render
            render_cap(slug, 1)          # 2026-11-22: and lifts the order's render ceiling by one (render.sh reads .renders-cap)
            say('Проверка цеха нашла брак, исправь названное (render.sh и check.sh до «ИТОГ ✓» — если пункт про ролик или код '
                'сцен; cover.sh — если про обложку):\n- ' + '\n- '.join(errs))
            continue
        if n >= REVIEW_ROUNDS:
            # all the looks are spent and the order is not stopped: the «брак» of the last one is fixed by the author and the
            # video is measured above («прошёл» about another file's sha on the last look — the same video, nothing to fix)
            late = brak(reviews[-1]) if reviews else False   # REVIEW_ROUNDS = 0 (owner 2026-11-19): no look at all
            run.log('studio-review', round=n, ok=False, delivered=('with-remarks' if late else 'sha-not-checked')
                    if reviews else 'no-reviewer')
            accept(n, remarks=late)
            return
        n += 1
        task = f'заказ {slug}, проверь ролик и запиши out/{slug}.review.json'
        if n > 1:
            task += (f'. Это круг {n}: агент исправлял по твоим прошлым замечаниям (out/{slug}/reviews/review-{n - 1}.json) '
                     '— проверь, исправлены ли они, и весь ролик заново.')
        if n >= REVIEW_ROUNDS:
            task += ('' if n > 1 else '.') + (' Круг последний: после него автор правит по твоим замечаниям уже без тебя и ролик уходит в публикацию — '
                                          'каждое замечание пиши так, чтобы по нему можно было исправить сцену без тебя.')
        data = critic(run, 'studio-review', n, task, 'review')
        same = data.get('sha256') == sha(mp4(slug))
        ok = passed(data) and same
        reviews.append({'round': n, 'pass': ok, 'sha_ok': same, 'brak': not passed(data),
                        'remarks': len(data.get('remarks') or []), 'at': now()})
        run.log('studio-review', round=n, ok=ok, sha_ok=same, remarks=len(data.get('remarks') or []))
        if ok:
            accept(n)
            return
        save()
        # «брак» — the top of the loop starts the author's fix session; «прошёл», but about another file — the reviewer
        # looks again, the agent is not bothered


# ---------- the delivery ----------

def lead_copy(run, video, out):
    """out = ролик студии с LEAD с перед ним (24.11): первый кадр стоит, играет начало того же трека (Film.tsx шаблона с 24.11
    берёт трек с 0,3 с без нарастания — музыка идёт без шва), голос, подписи, звуки и картинка — с LEAD. Картинка кодируется ещё
    раз (crf 14, slow). Эпизод из старого шаблона (нет LEAD_MARK) → False: выдача как была, без отступа."""
    film = episode(run.slug) / 'Film.tsx'
    try:
        src = film.read_text(encoding='utf-8')
    except OSError:
        return False
    track = re.search(r'staticFile\("(music/[^"]+)"\)', src)
    gain = re.search(r'const MUSIC_DB = (-?[0-9.]+)', src)
    if LEAD_MARK not in src or not track or not gain:
        return False
    before = probe(video)
    fps = before['fps'] or 30
    n = int(round(LEAD * fps))
    head = n / fps + 0.01   # 10 мс наплыва в звук рендера: те же сэмплы трека, щелчка на стыке нет
    graph = (f'[0:v]tpad=start={n}:start_mode=clone[v];'
             f'[1:a]atrim=0:{head:.3f},asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,'
             f'volume={float(gain.group(1)):g}dB,afade=t=in:st=0:d=0.1[m];'
             '[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a];[m][a]acrossfade=d=0.01[o]')
    p = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(video), '-i', str(STUDIO / 'public' / track.group(1)),
                        '-filter_complex', graph, '-map', '[v]', '-map', '[o]', '-c:v', 'libx264', '-crf', '14', '-preset', 'slow',
                        '-pix_fmt', 'yuv420p', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709',
                        '-color_range', 'tv', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', str(out)],
                       capture_output=True, text=True, timeout=1800)
    after = probe(out) if out.is_file() else {}
    want = before['duration'] + n / fps
    if p.returncode or not after.get('audio') or abs(after['duration'] - want) > 0.08 \
            or (after['width'], after['height']) != (before['width'], before['height']):
        out.unlink(missing_ok=True)
        raise RuntimeError(f'отступ голоса: ffmpeg {p.returncode}, {after}, ждали {want:.2f} с; ' + (p.stderr or '')[-300:])
    run.log('finish', step='lead', lead_s=round(n / fps, 3), duration=round(after['duration'], 3))
    return n / fps


def finish(run):
    """The studio's MP4 is the video: the factory's light qa, then delivery/final.mp4 and the same file as
    PUBLISHED (the network publishes that one), the studio's cover, the report, review.json."""
    import obr as O
    import studio_v2
    if studio_v2.enabled(run) and not getattr(studio_v2, '_in_finish', False):
        studio_v2._in_finish = True
        try:
            return studio_v2.finish(run)
        finally:
            studio_v2._in_finish = False
    dl = run.d / 'delivery'
    if (dl / 'final.mp4').is_file():
        return
    run.log('stage', name='finish')
    slug, video = run.slug, mp4(run.slug)
    accepted = run.load('broll/studio-done.json', {}) or {}
    errs = problems(run)
    if video.is_file() and accepted.get('sha256') != sha(video):
        errs.append('ролик изменился после приёмки проверяющего')
    if errs:
        raise RuntimeError('qa студии: ' + '; '.join(errs)[:500])
    run.log('finish', step='qa')
    dl.mkdir(exist_ok=True)
    final, faster, k = dl / 'final.mp4', dl / PUBLISHED, speed(run)
    partial = dl / 'final.partial.mp4'
    try:
        lead = lead_copy(run, video, partial)
    except Exception as e:  # noqa: BLE001 — отступ не должен останавливать выпуск: тогда ролик как есть
        lead = False
        run.log('finish', step='lead', error=str(e)[:400])
    if not lead:
        shutil.copyfile(video, partial)
    os.chmod(partial, 0o644)
    whole, sped = whole_speed(run), None
    if whole and whole != 1:
        # 28.11: the whole MP4 (picture and sound) sped as on the Сергей path; made before final.mp4 appears, so a crash
        # in between leaves no final.mp4 and finish redoes both
        faster.unlink(missing_ok=True)
        sped = O.speed_copy(run.d, partial, None, None, factor=whole, name=PUBLISHED)
    os.replace(partial, final)
    if not sped:
        O.link_or_copy(final, faster)
    video_sha = sha(final)
    cover = STUDIO / 'out' / f'{slug}.cover.jpg'
    if cover.is_file():
        shutil.copyfile(cover, dl / 'cover.jpg')
        os.chmod(dl / 'cover.jpg', 0o644)
        (dl / 'cover.json').write_text(json.dumps({'ok': True, 'source': 'studio-graphics', 'file': 'cover.jpg', 'at': now()},
                                                  ensure_ascii=False), encoding='utf-8')
    if (episode(slug) / 'REPORT.md').is_file():
        shutil.copyfile(episode(slug) / 'REPORT.md', dl / 'report.md')
    st = run.load('broll/studio-state.json', {}) or {}
    reviews = {}
    for name in ('storyboard-review', 'review'):
        kept = sorted(history(slug).glob(f'{name}-*.json'), key=lambda p: int(p.stem.rsplit('-', 1)[1]))
        if kept:
            reviews['studio-' + ('storyboard' if name == 'storyboard-review' else 'review')] = json.loads(kept[-1].read_text(encoding='utf-8'))
    job = run.load('job.json', {}) or {}
    info = probe(final)
    record = {'video_sha256': video_sha, 'edition': None, 'delivered_at': now(), 'source': 'studio-graphics',
              'qa': {'gate': 'studio-graphics', 'checks': 'out/' + slug + '/checks.txt: ИТОГ ✓', **info},
              'critics': reviews, 'rounds': {k: st.get(k) for k in ('storyboard', 'review', 'fixes')},
              # 'with-remarks': the reviewer named «брак» on his last look too, the author fixed it without a new look
              # (critics → studio-review holds those remarks, report.md — what was done about each)
              'studio_review': ('no-reviewer' if accepted.get('review_rounds') == 0 else
                                'with-remarks' if accepted.get('with_remarks') else 'accepted'),
              'sfx': None, 'paid': {'voice': run.load('paid/voice.json', {}), 'avatar': {}},
              'owner_acceptance': 'pending', 'created_at': job.get('created_at'),
              'speed': ({**sped, 'method': f'студия: ролик собран на ×1, потом весь (картинка и звук) ×{whole} — '
                                             + sped['method']
                                             + (f'; перед роликом {lead:.2f} с: первый кадр и музыка, голос — после' if lead else '')}
                        if sped else
                        {'factor': k, 'file': faster.name, 'sha256': video_sha, 'source_sha256': video_sha,
                         'duration': round(info['duration'], 3), 'made_at': now(),
                         'method': f'студия: голос уже ×{k}, картинка на скорости 1 — копия равна final.mp4'
                                   + (f'; перед роликом {lead:.2f} с: первый кадр и музыка, голос — после' if lead else '')}),
              'lead_s': round(lead or 0, 3)}
    (dl / 'review.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    O.event(run.d, 'deliver', sha256=video_sha, edition=None, source='studio-graphics')
    shutil.rmtree(STUDIO / 'out' / slug / 'stills', ignore_errors=True)
    run.log('finish', step='deliver')
    journal(run, slug)
    lessons(run, slug)
    archive(run, slug)


def taste(run):
    """Owner 2026-11-17 («можно сделать так чтобы видел и были мозги с памятью как в сессии?»): before the graphics the
    package's studio/TASTE.md is refreshed from the owner's own notes (the Brain vault on the Windows side of the laptop),
    so the agent and both critics read his live taste, not a stale copy. The vault unreachable — the last copy stays."""
    try:
        src = Path('/mnt/d/цех1/Мозг/Из разговоров')
        likes, dislikes = src / 'Что нравится.md', src / 'Что не нравится.md'
        if not (likes.is_file() and dislikes.is_file()):
            return
        text = ('# Вкусы владельца — копия из его заметок\n\n'
                'Живые слова владельца о роликах: с этим вкусом выбирают замысел и постановку. Правила заданий этот файл не отменяет.\n'
                'Ссылки вида [[имя]] ведут в его хранилище и из пакета не открываются — не ищи их.\n\n'
                + likes.read_text(encoding='utf-8') + '\n---\n\n' + dislikes.read_text(encoding='utf-8'))
        path = STUDIO / 'studio' / 'TASTE.md'
        if not path.is_file() or path.read_text(encoding='utf-8') != text:
            path.write_text(text, encoding='utf-8')
            run.log('studio-taste', refreshed=True)
    except Exception as e:  # noqa: BLE001
        run.log('studio-taste', ok=False, error=str(e)[:200])


def lessons(run, slug):
    """The factory's memory between orders (owner 2026-11-17, same ask as taste): the agent's own lessons — the section
    «## Выучено за ролик» of REPORT.md.
    2026-11-22 (system v2): they go to studio/MEMORY-candidates.md, NOT to studio/MEMORY-ceh.md the next agents read: a lesson
    is a hypothesis until it is checked (on 19–22.11 «толчок всего мира на 15 ударах» — a way round the energy threshold — spread
    from one order to the next this way). MEMORY-ceh.md holds checked lessons only; moving one there is a decision
    (tools/studio_trial.py memory). Never fails the delivery."""
    try:
        lines, inside = [], False
        for line in (episode(slug) / 'REPORT.md').read_text(encoding='utf-8').splitlines():
            if line.startswith('#'):
                inside = line.lstrip('# ').strip().lower().startswith('выучено за ролик')
            elif inside and line.strip().lstrip('-* ').strip():
                lines.append(line.strip().lstrip('-* ').strip()[:300])
        if not lines:
            run.log('studio-memory', lessons=0, note='в REPORT.md нет раздела «Выучено за ролик»')
            return
        path = STUDIO / 'studio' / 'MEMORY-candidates.md'
        head = ('# Кандидаты в память цеха — гипотезы, агенты их НЕ читают\n\n'
                'Дописывает цех при выдаче ролика из «Выучено за ролик» в REPORT.md. Проверенное переносят в MEMORY-ceh.md\n'
                '(python3 /opt/video-factory-own-broll/tools/studio_trial.py memory), обход проверки или случайность — не переносят.\n')
        entries, cur = [], None
        if path.is_file():
            for line in path.read_text(encoding='utf-8').splitlines():
                if line.startswith('## '):
                    cur = [line]
                    entries.append(cur)
                elif cur is not None:
                    cur.append(line)
        entries = [e for e in entries if not e[0].startswith(f'## {slug} ')]
        entries.append([f'## {slug} — {time.strftime("%Y-%m-%d", time.gmtime())}'] + [f'- {x}' for x in lines[:3]])
        body = head + '\n' + '\n\n'.join('\n'.join(e).rstrip() for e in entries[-30:]) + '\n'
        path.write_text(body, encoding='utf-8')
        run.log('studio-memory', lessons=len(lines[:3]), videos=len(entries[-30:]))
    except Exception as e:  # noqa: BLE001
        run.log('studio-memory', ok=False, error=str(e)[:300])


def journal(run, slug):
    """Owner 2026-11-16 («ролик должен быть уникальным, под текст придумываются сценки… а не копирование»): the scenes of a
    delivered video go to studio/USED-ceh.md of the package; the agent and both critics of the next orders read it and do not
    repeat them. Scenes — the table «Сцены» of PROGRESS.md (what is in the frame, 3–5 words). Never fails the delivery."""
    try:
        scenes, inside = [], False
        for line in (episode(slug) / 'PROGRESS.md').read_text(encoding='utf-8').splitlines():
            cells = [c.strip() for c in line.strip().strip('|').split('|')] if line.lstrip().startswith('|') else None
            if not cells:
                inside = False
            elif not inside:
                inside = cells[0].lower().startswith('сцена')
            elif len(cells) > 1 and cells[1] and not set(cells[0]) <= set('-: '):
                scenes.append(cells[0].split('(')[0].strip() + ' ' + cells[1].replace('|', '/')[:90])
        if not scenes:
            return
        path = STUDIO / 'studio' / 'USED-ceh.md'
        head = ['# Что уже было в роликах цеха (ролик → сцены и ходы)', '',
                'Дописывает цех при выдаче ролика. Начало, сценку или ход отсюда в новом ролике не повторять.', '',
                '| ролик | дата | сцены и ходы |', '| - | - | - |']
        old = path.read_text(encoding='utf-8').splitlines() if path.is_file() else []
        rows = [r for r in old if r.startswith('| ') and not r.startswith(('| ролик', '| -', f'| {slug} |'))]
        rows.append(f'| {slug} | {time.strftime("%Y-%m-%d", time.gmtime())} | ' + ' · '.join(scenes) + ' |')
        path.write_text('\n'.join(head + rows[-40:]) + '\n', encoding='utf-8')   # the last 40 videos: the file is read by every order
        run.log('studio-journal', scenes=len(scenes), videos=len(rows[-40:]))
    except Exception as e:  # noqa: BLE001
        run.log('studio-journal', ok=False, error=str(e)[:300])


def archive(run, slug):
    """A delivered order leaves the package (owner 2026-11-14 «да закрой»): the next agents do not read its code.
    ARCHIVE/<slug>/ keeps episodes, public and out as they were; moving them back restores the order in the studio."""
    dst = ARCHIVE / slug
    moved = []
    try:
        for src, sub in ((STUDIO / 'episodes' / slug, 'episodes'), (STUDIO / 'public' / slug, 'public'),
                         (STUDIO / 'out' / slug, 'out'), *[(p, 'out') for p in (STUDIO / 'out').glob(f'{slug}.*')],
                         (STUDIO / 'out' / 'covers' / f'{slug}.png', 'out/covers')):
            if src.exists():
                (dst / sub).mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst / sub / src.name))
                moved.append(f'{sub}/{src.name}')
        run.log('studio-archive', to=str(dst), moved=moved)
    except Exception as e:  # noqa: BLE001 — the delivery is done; a left folder is only seen by the next agents
        run.log('studio-archive', ok=False, error=str(e)[:300], moved=moved)
