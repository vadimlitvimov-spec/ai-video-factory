"""Program check of a gift (owner 2026-10-20 «отдельный агент, который формирует подарки… выполнял её качественно»).

What the gift agent wrote must be true, whole and match the promise:
  plan.json   the type, the code word people type under the post (one Russian word, no «ё», no spelling variants, not
              a reaction or a generic word, not taken — the comment-DM service forgives ё/е, forms and one typo, not
              synonyms), the promise of the ending («Пришлю…», ≤ 52 characters — the carousel ending's limit).
              A carousel's word and promise are already on its ending slide (context.json → fixed): the plan must
              keep them, and the word's own faults are only warnings there
  gift.md     numbered items with a label and their lines, ```cmd, ```prompt and ```agent blocks without blank lines
              (Telegram splits long messages at blank lines), size, no retelling of the donor, at least one link.
              Owner 23.10 «под подачу Жильникова»: no hook, no marks or emoji, no «1) …» steps, short items, the text
              outside the prompts ≤ OUTSIDE_MAX. Owner 23.10, variant Б: no ```cmd blocks — one ```agent line per tool
              and «вставь в Claude Code» after the items; «Нужно:» without the tooling Claude Code installs itself
  prompts     owner 22.10 «ты уверен в качестве промтов?»: a one-line demo prompt without [blanks] is not a gift — the
              agent builds a full one on it (what to attach, what result in what form, limits), openly «мой»
  sources.md  every link opens and shows the quoted phrase; every command is word for word on its page; every prompt
              is either the author's (a quote of the original found on its source: a page, YouTube speech, the donor's
              caption or speech) or openly our own («мой»), whole, its [blanks] explained
  promise     what it promises is there: N prompts → N prompt blocks, no «шаги», «ссылку на игру» → a play link
  review      owner 22.10 (the review of five types, «согласен» with every fault): one Telegram message, the promised
              thing first (a game's prompt or play link, a model's prompts from item 2), at most one «посмотреть» and
              never first, prompts without gender, no Claude Code install (23.10), X only once and with a VPN note,
              lines for the agent short with an opening link, «кнопки» as on the pages
Run: python3 gift_check.py <case dir> → JSON. Stdlib only.
"""
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gift_net as net  # noqa: E402

TYPES = ('game', 'prompt', 'repo', 'service', 'guide', 'model', 'collection')
# owner 2026-11-20 («если подарка объективно нормального нет и ролик чистые рассуждения или объяснения чего-то, то будет
# СТА по типу подписывайся»): {"type": "none", "reason": …} — no word, no gift; the video ends «Подписывайся — …»
NONE = 'none'
NONE_REASON = (20, 400)
REACTIONS = {'да', 'нет', 'хочу', 'надо', 'круто', 'класс', 'супер', 'огонь', 'спасибо', 'плюс', 'топ', 'жду', 'го',
             'вау', 'кайф', 'бомба', 'пушка', 'ого', 'привет', 'норм', 'дай', 'давай', 'интересно', 'полезно'}
GENERIC = {'ссылка', 'ссылку', 'ссылки', 'подарок', 'инфа', 'материал', 'разбор', 'гайд', 'бот', 'инструкция',
           'список', 'подборка', 'файл'}
AMBIGUOUS = {'промт', 'промпт', 'промты', 'промпты', 'промтов', 'промптов', 'скилы', 'скиллы', 'скил', 'скилл',
             'нейронка', 'нейросеть', 'нейросети', 'чатгпт', 'гпт', 'клод', 'клоуд'}
WORD = re.compile(r'^[а-я]{3,9}$')
ITEM = re.compile(r'^(\d+)\.\s+(\S.*)$')
STEP = re.compile(r'^\s*(\d+)\)\s+\S')
LINKED_HEAD = re.compile(r'^\[([^\]]+)\]\((https?://[^)\s]+)\)\s*[—–-]\s*(\S.*)$')
PLAIN_HEAD = re.compile(r'^(.+?)\s+[—–-]\s+(\S.*)$')
LINK = re.compile(r'\[([^\]]+)\]\((https?://[^)\s]+)\)')
BARE = re.compile(r'(?<![(\[\w/])https?://[^\s<>"«»\[\]`)]+')
INLINE_CODE = re.compile(r'`[^`\n]*`')
RETELL = re.compile(r'в ролике|автор(?:а|у|ом)? ролика|донор', re.I)
# the agent's own report in the gift (22.10, the game gift: «👉 Публичную ссылку поиграть не нашла.») — that goes to its
# last message; the person gets only what is there
NOT_FOUND = re.compile(r'не (?:нашла|нашёл|нашел|удалось найти|получилось найти)|нет в открытом доступе', re.I)
SEARCH_PAGE = re.compile(r'^https?://(?:www\.)?(?:google\.[a-z.]+/search|yandex\.[a-z]+/search|bing\.com/search|'
                         r'duckduckgo\.com/\?)', re.I)
SOCIAL = ('x.com', 'twitter.com', 'instagram.com', 'tiktok.com', 'facebook.com', 'threads.net', 'linkedin.com')
EXTERNAL_HIT = 'facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)'
CMD_TAGS = {'cmd', 'bash', 'sh', 'shell', 'console', 'powershell', 'команда'}
PROMPT_TAGS = {'prompt', 'промт', 'промпт'}
# owner 23.10 («под подачу Жильникова»): a line the person pastes into Claude Code or Codex so the agent installs or
# sets up the thing itself — «Установи мне API Anything: <INSTALL.md>»; its link must open
AGENT_TAGS = {'agent', 'агент'}
AGENT_MAX = 180  # one action (owner 23.10): «Установи мне X: <ссылка>», no «проверь версию», «исправь PATH»
NUMBERS = {'два': 2, 'две': 2, 'три': 3, 'четыре': 4, 'пять': 5, 'шесть': 6, 'семь': 7, 'восемь': 8, 'девять': 9,
           'десять': 10}
PROMPT_NOUNS = ('промт', 'промп', 'запрос')
LINK_NOUNS = ('набор', 'репозитор', 'проект', 'плагин', 'скилл', 'скил', 'навык', 'инструмент', 'сервис', 'сайт',
              'нейросет', 'приложен', 'ссыл', 'расширен', 'агент', 'модел', 'игр')
DONOR_FILES = ('source/transcript.txt', 'source/metadata.json', 'source/caption.txt', 'donor/transcript.txt',
               'donor/speech.txt', 'donor/meta.json', 'notes/donor-text.md', 'notes/donor-facts.md')
SOFT = {401, 403, 405, 429, 451, 503, 999}   # anti-bot answers: the page may open in a browser — the owner checks it
# where a prompt is run: the chats' front doors answer programs 403 (Cloudflare) — known, nothing to prove
KNOWN = {'claude.ai', 'chatgpt.com', 'chat.openai.com', 'gemini.google.com', 'grok.com', 'www.perplexity.ai',
         'perplexity.ai', 'chat.deepseek.com', 'aistudio.google.com', 'copilot.microsoft.com', 'claude.com'}
BLOCK_MAX = 3500
# owner 22.10 («надо докрутить агента», agreed with the review): the whole gift is one Telegram message — 4096 visible
# characters; the bot counts what the person sees (tags aside), a little room for its own lines
ONE_MAX, PROMPT_MAX = 3900, 1000
# the one way to install Claude Code in every gift (the review: winget in one gift, install.cmd in another), the
# «Native Install (Recommended)» commands of the official quickstart — checked once here, not on every gift
CLAUDE_CODE_PAGE = 'https://code.claude.com/docs/en/quickstart'
CLAUDE_CODE_CMDS = ('curl -fsSL https://claude.ai/install.sh | bash', 'irm https://claude.ai/install.ps1 | iex')
CLAUDE_CODE_USED = re.compile(r'Claude Code|`claude`|^\s*claude(?:\s|$)|^/plugin\s|claude mcp add', re.M)
OTHER_INSTALL = re.compile(r'brew install --cask claude-code|winget install Anthropic\.ClaudeCode|claude\.ai/install\.cmd|'
                           r'npm (?:install|i) -g @anthropic-ai/claude-code')
# the review: «я мог проверить» / «что я прислала» — a prompt is pasted by a man and a woman alike
GENDERED = re.compile(r'\bя\s+(?:[а-яё]+\s+){0,2}?(?:[а-яё]+л[аи]?|мог|сам[аи]?|готов[аы]?|рад[аы]?|долж(?:ен|на)|'
                      r'уверен[аы]?|соглас(?:ен|на))\b', re.I)
WATCH = re.compile(r'^посмотр|смотреть', re.I)
BLOCKED = ('x.com', 'twitter.com')  # need a VPN in Russia
QUOTED = re.compile(r'«([^«»\[\]]{2,60})»')
NAV = re.compile(r'нажми|выбери|открой|включи|кнопк|вкладк|меню|раздел|→', re.I)  # a line that names buttons
# owner 23.10 (agreed with the review of ten gifts on Zhilnikov's videos): «России нет в списке» pushes the viewer
# away — «Нужно: VPN» instead; one item is one thing; the page's numbers go into the use, as his do
RUSSIA = re.compile(r'[^.\n]*(?:Росси|\bРФ\b)[^.\n]*')
NEGATION = re.compile(r'\bне\b|\bнет\b|недоступ', re.I)
NUMBERED = ('repo', 'service', 'model', 'collection')
# owner 23.10, comparing our Antigravity with Zhilnikov's text («хуйня вышла»): a live text, not a reference card —
# no dates, quotas, version checks, PATH, age or «личный аккаунт»; «Нужно:» holds at most two conditions
REFERENCE = re.compile(r'\b\d{1,2}\s+(?:январ|феврал|март|апрел|ма[яй]|июн|июл|август|сентябр|октябр|ноябр|декабр)\w*'
                       r'|квот|\bPATH\b|--version|18\+|возраст\w* от|личн\w+ (?:Google-)?аккаунт'
                       # owner 27.10: the same small print came back in «You should know» after a hand fix
                       r'|расход\w* лимит|оплачива\w+ (?:через API|отдельно)|не во всех аккаунт', re.I)
# the heroine speaks to one person on «ты» (Zhilnikov too); «вы» slips in from English pages
FORMAL = re.compile(r'(?<![\w-])(?:вы|вас|вам|вами|ваш\w*)(?![\w-])', re.I)
NEED = re.compile(r'^Нужн[оы]:\s*(.+)$', re.I)
# owner 23.10, variant Б («текст рваный, не сгруппированный» about a gift with three command blocks per item): one
# line for Claude Code per tool, no ```cmd blocks, no Windows/Mac split; after the items «Каждую строку вставь в Claude
# Code…»; «Нужно:» holds only what Claude Code can't do for the person — the tooling it installs itself
CLOSING = re.compile(r'встав\w*[^\n]*Claude Code', re.I)
TOOLING = re.compile(r'\b(?:Node(?:\.js)?|Python|uv|npm|npx|pipx?|Git|Homebrew|brew|Rust|cargo|Bun|Deno)\b')
NEED_MAX = 2
PROMISE_MAX, TITLE_MAX = 52, 60
# owner 23.10 «переделай агента под подачу Жильникова» (his bot's gifts: 4 plugins in 1066 characters, one repo in
# 873): plain text — no hook, no marks or emoji, no «1) 2) 3)» steps; an item is its name-link, a sentence or two of
# use, a command or a line for the agent, «Нужно: …». AGENTS.md asks for 400 / 1500 — a little slack here
EMOJI = re.compile('[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]')
LINE_MAX, ITEM_TEXT_MAX, OUTSIDE_MAX = 330, 460, 1700
# owner 27.10, six more of Zhilnikov's gifts («сравни структуру»): a line or two before item 1 — what it is, where to
# start, the common condition; an item of one thing may list its commands («Что внутри», «- `/ig-reel` — …»)
INTRO_MAX, BULLETS_MAX = 300, 8
HOOKY = re.compile(r'^(?:вот\b|держи|лови|готово|привет)', re.I)
BULLET = re.compile(r'^[-•]\s+\S')
RICH_PROMPT = 200  # shorter and without [blanks] — a demo line, the person gets a generic answer
# owner 20.10 on carousel text («Salesforce или Snowflake» from an American donor) — the same list as crs.UNKNOWN_BRANDS
UNKNOWN_BRANDS = ('Salesforce', 'Snowflake', 'HubSpot', 'Calendly', 'Zapier', 'Stripe', 'Mailchimp', 'Zendesk',
                  'Intercom', 'Pipedrive', 'QuickBooks', 'Gusto', 'Klaviyo', 'Asana', 'Airtable', 'ClickUp', 'Monday.com')


def squash(text):
    """For comparing the plan with a carousel's ending slide: case, «ё», spaces aside."""
    return re.sub(r'\s+', ' ', str(text or '')).strip().casefold().replace('ё', 'е')


def table(path):
    """Rows of gift/sources.md: [что, вид, источник, доказательство]."""
    rows = []
    if not path.is_file():
        return rows
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line.startswith('|'):
            continue
        # «\|» is a pipe inside a cell (`irm … \| iex`), not a column border
        cells = [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', line.strip('|'))]
        if len(cells) < 4 or set(cells[0]) <= set('-: ') or cells[0].lower() in ('что', 'what'):
            continue
        rows.append(cells[:3] + [' | '.join(cells[3:])])
    return rows


def label(head):
    """An item's label — after the dash: «[Lumen Vale](…) — посмотри мир из кубиков» → «посмотри мир из кубиков»."""
    m = LINKED_HEAD.match(head) or PLAIN_HEAD.match(head)
    return (m.groups()[-1] if m else head).strip()


def _outside_prompts(lines):
    """The gift's lines without the ```prompt blocks (fences included) — what the person reads above the curtains."""
    inside = False
    for line in lines:
        if line.startswith('```'):
            if inside:
                inside = False
                continue
            if line[3:].strip().lower() in PROMPT_TAGS:
                inside = True
                continue
        if not inside:
            yield line


def visible(gift):
    """What the person reads: no fences, links as their names, no backticks — Telegram's 4096 is counted on this."""
    lines = [line for line in gift.strip().splitlines() if not line.startswith('```')]
    text = LINK.sub(lambda m: m.group(1), '\n'.join(lines)).replace('`', '')
    return len(re.sub(r'\n{3,}', '\n\n', text))


def _outside(lines):
    inside = False
    for line in lines:
        if line.startswith('```'):
            inside = not inside
            continue
        if not inside:
            yield line


def parse(gift):
    """Hook, items {n, head, line, body (lines outside blocks), blocks}, all blocks, steps, links outside blocks."""
    lines, items, blocks, fence, current = gift.splitlines(), [], [], None, None
    hook = next((line.strip() for line in lines if line.strip()), '')
    for i, line in enumerate(lines):
        if line.startswith('```'):
            if fence is None:
                fence = {'tag': line[3:].strip().lower(), 'lines': [], 'start': i}
            else:
                block = {'tag': fence['tag'], 'text': '\n'.join(fence['lines']), 'start': fence['start'],
                         'blank': any(not row.strip() for row in fence['lines']),
                         'item': current['n'] if current else None}
                blocks.append(block)
                if current:
                    current['blocks'].append(block)
                fence = None
            continue
        if fence is not None:
            fence['lines'].append(line)
            continue
        m = ITEM.match(line)
        if m:
            current = {'n': int(m.group(1)), 'head': m.group(2).strip(), 'line': i, 'body': [], 'blocks': []}
            items.append(current)
        elif current and line.strip():
            current['body'].append(line.strip())
    outside = '\n'.join(_outside(lines))
    links = list(LINK.findall(outside))
    named = {url for _, url in links}
    for url in BARE.findall(INLINE_CODE.sub(' ', LINK.sub(' ', outside))):
        url = url.rstrip('.,;:!')
        if url not in named:
            named.add(url)
            links.append((url, url))
    steps = [line for line in _outside(lines) if STEP.match(line)]
    return {'hook': hook, 'items': items, 'blocks': blocks, 'unclosed': fence is not None, 'links': links,
            'steps': steps}


def promised_counts(promise):
    """[(number, noun)] from the promise: «Пришлю все 3 запроса целиком» → [(3, 'запроса')]; an adjective between
    the number and the noun is skipped («5 бесплатных наборов» → 'наборов')."""
    out = []
    for m in re.finditer(r'(?<!\w)(\d{1,2}|' + '|'.join(NUMBERS) + r')\s+([а-яё]+)(?:\s+([а-яё]+))?', promise.lower()):
        number = int(m.group(1)) if m.group(1).isdigit() else NUMBERS[m.group(1)]
        words = [w for w in (m.group(2), m.group(3)) if w]
        noun = next((w for w in words if w.startswith(PROMPT_NOUNS + LINK_NOUNS + ('шаг',))), words[0])
        out.append((number, noun))
    return out


class Checker:
    def __init__(self, case, work='gift'):
        """case — the order (or a stand copy); work — the folder with plan.json, gift.md, sources.md: «gift» on the
        stand, «gift-work» in an order (gift_agent publishes to gift/ only what passed). The order's facts: case.json
        on the stand, <work>/context.json in an order."""
        self.case = Path(case)
        self.gift_dir = self.case / work
        self.errors, self.warnings, self.fatal = [], [], []
        self.pages, self.youtube = {}, {}
        info = next((p for p in (self.case / 'case.json', self.gift_dir / 'context.json') if p.is_file()), None)
        self.info = json.loads(info.read_text(encoding='utf-8')) if info else {}

    def stop(self, message):
        """An error the gift can't go out with even as the best version after the fix round (owner 2026-10-23
        «после одного круга исправлений выдавать лучшую версию»): the ending can't say the word or the promise, the
        bot can't send the gift, or a command is not the page's own."""
        self.errors.append(message)
        self.fatal.append(message)

    # ---------- sources ----------
    def page(self, url):
        if url not in self.pages:
            result = net.fetch(url)
            host = (urllib.parse.urlsplit(url).hostname or '').lower()
            if any(host == s or host.endswith('.' + s) for s in SOCIAL) and \
                    (not result.get('ok') or len(result.get('text') or '') < 400):
                again = net.fetch(url, agent=EXTERNAL_HIT)
                if again.get('ok'):
                    result = again
            name = net.repo_of(url) if host in ('github.com', 'www.github.com') else None
            if name and result.get('ok'):
                readme = net.fetch(f'https://raw.githubusercontent.com/{name}/HEAD/README.md')
                if readme.get('ok'):
                    result = dict(result, text=result['text'] + '\n' + readme['text'])
            self.pages[url] = result
        return self.pages[url]

    def yt(self, video_id):
        if video_id not in self.youtube:
            try:
                self.youtube[video_id] = net.youtube_text(video_id)
            except Exception as error:  # noqa: BLE001 — a dead tool is a warning, not a crash
                self.youtube[video_id] = ''
                self.warnings.append(f'не удалось прочитать ролик YouTube {video_id}: {str(error)[:200]}')
        return self.youtube[video_id]

    def donor_text(self):
        parts = []
        for name in DONOR_FILES:
            path = self.case / name
            if path.is_file():
                parts.append(path.read_text(encoding='utf-8', errors='replace'))
        donor = net.youtube_id(self.info.get('donor_url') or '')
        if donor:
            parts.append(self.yt(donor))
        parts.append(self.info.get('donor_caption') or '')
        return '\n'.join(parts)

    def source_text(self, source):
        """('page'|'youtube'|'donor'|'frame'|None, text, reachable-but-closed)"""
        found = re.search(r'https?://[^\s|)>\]]+', source or '')
        if found:
            url = found.group().rstrip('.,;')
            video = net.youtube_id(url)
            if video:
                text = self.yt(video)
                return 'youtube', text, not text
            result = self.page(url)
            if result.get('ok'):
                return 'page', result['text'], False
            return 'page', '', result.get('status') in SOFT
        low = (source or '').lower()
        if 'кадр' in low:
            return 'frame', self.donor_text(), False
        if any(word in low for word in ('донор', 'подпис', 'речь', 'описани')):
            return 'donor', self.donor_text(), False
        return None, '', False

    @staticmethod
    def link_row(rows, url):
        key = net.norm(url).rstrip('/')
        found = [row for row in rows if key and key in net.norm(row[0] + ' ' + row[2]).replace(key + '/', key)]
        return next((row for row in found if 'ссыл' in row[1].lower()), found[0] if found else None)

    # ---------- checks ----------
    def plan(self):
        path = self.gift_dir / 'plan.json'
        try:
            plan = json.loads(path.read_text(encoding='utf-8'))
            assert isinstance(plan, dict)
        except (OSError, ValueError, AssertionError):
            self.stop('нет gift/plan.json или это не JSON-объект {type, word, promise, title, items}')
            return {}
        if plan.get('type') == NONE:
            self.none(plan)
            return plan
        kind, word = plan.get('type'), str(plan.get('word') or '').strip()
        promise, title = str(plan.get('promise') or '').strip(), str(plan.get('title') or '').strip()
        if kind not in TYPES:
            self.stop(f'plan.json: type «{kind}» — нужен один из {", ".join(TYPES)}')
        low = word.lower()
        problems = []  # the word's own faults: errors, unless it is already on a carousel's ending slide
        hard = []      # of them: the ending can't say it, or another post has it — fatal
        if 'ё' in low:
            hard.append(f'слово «{word}» с «ё» — его пишут и так, и через «е»; возьми слово без «ё»')
        elif not WORD.match(word):
            hard.append(f'слово «{word}»: одно русское слово строчными, 3–9 букв')
        if low in REACTIONS:
            problems.append(f'слово «{word}» пишут и просто так — будут ложные срабатывания; возьми слово по теме')
        if low in GENERIC:
            problems.append(f'слово «{word}» слишком общее — совпадёт со словами других постов; возьми слово по теме')
        if low in AMBIGUOUS:
            problems.append(f'слово «{word}» пишут по-разному (промт/промпт, скилы/скиллы…) — автодирект прощает '
                            'одну опечатку только в словах от 6 букв; возьми слово по теме без вариантов')
        if low in {w.lower() for w in self.info.get('used_words') or []}:
            hard.append(f'слово «{word}» уже работает на другом посте — возьми другое')
        fixed = self.info.get('fixed') or {}
        if fixed.get('word'):
            if squash(word) != squash(fixed['word']):
                self.stop(f'слово «{word}» — на слайде карусели уже «{fixed["word"]}»: впиши его как есть')
            self.warnings += [f'{problem} (слово уже на слайде карусели — остаётся)' for problem in hard + problems]
        else:
            for problem in hard:
                self.stop(problem)
            self.errors += problems
        if fixed.get('promise') and squash(promise) != squash(fixed['promise']):
            self.stop(f'promise «{promise}» — на слайде карусели уже «{fixed["promise"]}»: впиши его как есть, '
                      'а подарок собери под него')
        if not promise.startswith('Пришлю'):
            self.stop('promise начинается с «Пришлю …» — что именно придёт за слово')
        if len(promise) > PROMISE_MAX:
            self.stop(f'promise {len(promise)} знаков — до {PROMISE_MAX} (одна строка концовки)')
        self.cta(plan, fixed)
        if not title:
            self.stop('нет title — название материала для бота («Готово! Материал «…» — ниже»)')
        elif len(title) > TITLE_MAX:
            self.warnings.append(f'title {len(title)} знаков — длинно для «Готово! Материал «…»», лучше до {TITLE_MAX}')
        return plan

    def none(self, plan):
        """Owner 2026-11-20: no gift — a video of pure reasoning or explanation ends «Подписывайся — тут много чего
        интересного.» (own-broll tools/gift_cta.py). Not in a carousel (its word is on the slide already). The donor's
        scorer saw a ready gift (feed card → points.gift 2) — an error, not fatal: the agent looks once more, and a none
        it keeps after the fix round goes out."""
        if self.info.get('fixed'):
            self.stop('в карусели type none нельзя: слово и обещание уже на слайде — собери подарок под них')
            return
        if self.info.get('mode', 'video') != 'video':
            self.stop('type none — только у ролика')
            return
        reason = re.sub(r'\s+', ' ', str(plan.get('reason') or '')).strip()
        if not NONE_REASON[0] <= len(reason) <= NONE_REASON[1]:
            self.errors.append(f'type none: reason {len(reason)} знаков — одна-две фразы ({NONE_REASON[0]}–'
                               f'{NONE_REASON[1]}): о чем ролик и почему подарить нечего')
        extra = [k for k in ('word', 'promise', 'cta', 'title', 'items') if plan.get(k)]
        if extra:
            self.warnings.append(f'type none: {", ".join(extra)} не нужны — у ролика без подарка слова нет')
        donor = self.info.get('donor_gift') or {}
        if donor.get('points') == 2:
            idea = str(donor.get('idea') or '').strip()
            self.errors.append('type none, а оценщик донора видел готовый подарок' + (f': «{idea}»' if idea else '') +
                               ' — проверь еще раз (AGENTS.md, «Подарка нет — none»). Есть что дарить — собери '
                               'подарок; правда нечего — оставь none и скажи в reason, почему идея оценщика не годится')

    def cta(self, plan, fixed):
        """Owner 2026-11-18: a video's ending says the gift agent's tail — «Пиши «слово» — <cta>.» (tools/gift_cta.py
        in own-broll says it only when it is valid; without it «пришлю всё» stays). Owner 2026-12-03: no «в директ»."""
        if fixed:
            return   # a carousel: its ending slide is drawn already
        raw = re.sub(r'\s+', ' ', str(plan.get('cta') or '')).strip().rstrip('.!').strip()
        if not raw:
            self.warnings.append('нет cta — ролик закончится общим «пришлю всё»; напиши хвост под смысл '
                                 'ролика: «пришлю, как настроить так же»')
            return
        low = raw[:1].lower() + raw[1:]
        if not re.match(r'пришлю[ ,]', low):   # «пришлю, как настроить так же» (без «в директ» с 03.12)
            self.errors.append(f'cta «{raw}» начинается с «пришлю …»: «пришлю, как настроить так же»')
        elif 'директ' in low or 'личк' in low:
            self.errors.append(f'cta «{raw}» — без «в директ» и «в личку» (владелец 03.12): «пришлю, как настроить так '
                               'же», «пришлю все три промта»')
        elif re.search(r'[^а-яё ,-]', low):
            self.errors.append(f'cta «{raw}» — только русские слова, без латиницы, цифр и названий: голос их не прочтет')
        elif len(low) > 40 or len(low.replace(',', ' ').split()) > 7:
            self.errors.append(f'cta «{raw}» — {len(low)} знаков: до 40 и до 7 слов, концовка должна быть короткой')
        elif re.fullmatch(r'пришлю (все|всё)', low):
            self.warnings.append('cta — общее «пришлю всё»; лучше под смысл ролика: «пришлю, как настроить так же»')

    def structure(self, gift, parsed):
        hook, items = parsed['hook'], parsed['items']
        intro = []
        for line in gift.splitlines():
            if ITEM.match(line.strip()) or line.startswith('```'):
                break
            if line.strip():
                intro.append(line.strip())
        if intro and (intro[0].startswith(('#', '**')) or HOOKY.match(intro[0])):
            self.errors.append(f'первая строка «{hook[:50]}» — без крючка и заголовка: вступление одной-двумя фразами '
                               '(что это и с чего начать) или сразу «1. [Название](ссылка) — ярлык» (бот сам пишет '
                               '«Готово! Материал «…»»)')
        elif intro and visible(' '.join(intro)) > INTRO_MAX:
            self.errors.append(f'вступление {visible(" ".join(intro))} знаков — до {INTRO_MAX - 40}: одна-две фразы, '
                               'что это, с чего начать и общее условие')
        if not items:
            self.errors.append('нет пунктов «N. [Название](ссылка) — ярлык» или «N. Название — ярлык»')
        if [item['n'] for item in items] != list(range(1, len(items) + 1)):
            self.errors.append('пункты не по порядку: 1., 2., 3.… (шаги внутри пункта — «1)», «2)»)')
        for item in items:
            head = item['head']
            if not (LINKED_HEAD.match(head) or (PLAIN_HEAD.match(head) and not head.startswith('['))):
                self.errors.append(f'пункт {item["n"]}: шапка «{head[:60]}» — нужен ярлык через тире: '
                                   '«N. [Название](ссылка) — ярлык» или «N. Название — ярлык»')
            if not item['body']:
                self.errors.append(f'у пункта {item["n"]} нет текста — одно предложение: что это даёт человеку')
            for line in item['body']:
                if STEP.match(line):
                    self.errors.append(f'пункт {item["n"]}: шаг «{line[:50]}» — без шагов: установку и настройку делает '
                                       'агент (строка ```agent со ссылкой на инструкцию), человеку — одно предложение')
                elif len(line) > LINE_MAX:
                    self.errors.append(f'пункт {item["n"]}: строка {len(line)} знаков («{line[:40]}…») — до '
                                       f'{LINE_MAX - 30}, одна-две мысли')
            bullets = [line for line in item['body'] if BULLET.match(line)]
            if len(bullets) > BULLETS_MAX:
                self.errors.append(f'пункт {item["n"]}: «Что внутри» {len(bullets)} строк — до {BULLETS_MAX}, самое '
                                   'полезное')
            text = sum(len(line) for line in item['body'] if not BULLET.match(line))
            if text > ITEM_TEXT_MAX:
                self.errors.append(f'пункт {item["n"]}: {text} знаков текста вне блоков — до {ITEM_TEXT_MAX - 60}: '
                                   'одно-два предложения пользы и «Нужно: …» (у Жильникова пункт — ~250 знаков)')
        sign = EMOJI.search('\n'.join(_outside(gift.splitlines())))
        if sign:
            self.errors.append(f'значок «{sign.group()}» — подача без значков и эмодзи (🎁 📎 👉 🔒 💡 тоже), чистый текст')
        outside = visible('\n'.join(line for line in _outside_prompts(gift.splitlines())))
        if outside > OUTSIDE_MAX:
            self.errors.append(f'текст вне промтов {outside} знаков на экране — до {OUTSIDE_MAX - 200}: у Жильникова 4 '
                               'плагина — 1066; меньше пунктов, по одному-два предложения')
        if parsed['unclosed']:
            self.stop('блок ``` не закрыт')
        for block in parsed['blocks']:
            where = f'блок в пункте {block["item"]}' if block['item'] else 'блок вне пунктов'
            if block['tag'] not in CMD_TAGS | PROMPT_TAGS | AGENT_TAGS:
                self.errors.append(f'{where}: пометь ```cmd (команды), ```prompt (промт) или ```agent (строка для '
                                   f'агента), сейчас «{block["tag"]}»')
            if block['blank']:
                self.errors.append(f'{where}: внутри блока пустая строка — Телеграм режет длинные сообщения по пустым '
                                   'строкам и блок развалится; убери пустые строки внутри')
            if not block['text'].strip():
                self.errors.append(f'{where}: пустой блок')
            elif len(block['text']) > BLOCK_MAX:
                self.stop(f'{where}: {len(block["text"])} знаков — один блок не влезет в сообщение Телеграма '
                          f'(до {BLOCK_MAX})')
        if RETELL.search(gift):
            self.errors.append('пересказ донора («в ролике», «автор ролика», «донор») — пиши от себя')
        missing = NOT_FOUND.search('\n'.join(_outside(gift.splitlines())))
        if missing:
            self.errors.append(f'в подарке «{missing.group()}» — чего нет, о том скажи в последнем сообщении, а из подарка '
                               'убери строку или пункт (и из обещания, если там)')
        if not parsed['links']:
            self.stop('в подарке нет ни одной ссылки — Инстаграм-часть автодиректа без ссылок не работает '
                      '(для промтов — где их запускать)')
        seen = visible(gift)
        if seen > ONE_MAX:
            self.errors.append(f'подарок {seen} знаков на экране — не влезет в одно сообщение Телеграма (до {ONE_MAX}); '
                               'сократи: меньше пунктов, промты плотнее (до 900 знаков), без лишних строк')
        if re.search(r't\.me/', gift):
            self.warnings.append('ссылка на Телеграм в подарке — бот добавляет канал сам')
        author = str(self.info.get('donor_author') or '').strip()
        names = [author] + [part.strip() for part in re.split(r'[|·,]', author) if len(part.strip()) >= 4]
        if any(name and name.lower() in gift.lower() for name in names):
            self.warnings.append(f'в подарке назван блогер-донор «{author}» — убери, если он не создатель того, '
                                 'что даришь (игры, проекта, промта)')
        brands = sorted({b for b in UNKNOWN_BRANDS if re.search(rf'(?<!\w){re.escape(b)}(?!\w)', gift)})
        if brands:
            self.warnings.append(f'{", ".join(brands)} у нас не знают — скажи по делу («твоя CRM или таблица '
                                 'продаж»), в промте — в [скобках]')

    def promise(self, plan, parsed):
        promise = str(plan.get('promise') or '').lower()
        kind = plan.get('type')
        prompts = [b for b in parsed['blocks'] if b['tag'] in PROMPT_TAGS]
        commands = [b for b in parsed['blocks'] if b['tag'] in CMD_TAGS]
        linked = [item for item in parsed['items'] if LINKED_HEAD.match(item['head'])]
        steps = parsed['steps']
        for number, noun in promised_counts(promise):
            if noun.startswith(PROMPT_NOUNS):
                have, what = len(prompts), 'блоков ```prompt'
            elif noun.startswith('шаг'):
                have, what = len(steps), 'шагов «1)»'
            elif noun.startswith(LINK_NOUNS):
                have, what = len(linked), 'пунктов со ссылкой'
            else:
                have, what = len(parsed['items']), 'пунктов'
            if have != number:
                self.errors.append(f'обещано {number} ({noun}), а в подарке {have} {what} («{plan.get("promise")}»)')
        if re.search(r'промт|промп|запрос', promise) and not prompts:
            self.errors.append('обещан промт/запрос — нет ни одного блока ```prompt')
        agents = [b for b in parsed['blocks'] if b['tag'] in AGENT_TAGS]
        if re.search(r'команд|установ|настро', promise) and not commands and not agents:
            self.errors.append('обещаны команды/установка — нет ни блока ```cmd, ни строки для агента ```agent')
        if re.search(r'команд', promise) and not commands:
            # owner 23.10, variant Б: the gift has lines for Claude Code, not commands
            fixed = bool((self.info.get('fixed') or {}).get('promise'))
            (self.warnings if fixed else self.errors).append(
                'в обещании «команды» — команд в подарке нет, установку делает Claude Code по строке: «Пришлю ссылки '
                'и установку в одну строку»' + (' (обещание уже на слайде карусели — остаётся)' if fixed else ''))
        if re.search(r'шаг', promise):
            # a carousel's promise is already on its ending slide — the agent can't change it, only fit the gift
            fixed = bool((self.info.get('fixed') or {}).get('promise'))
            (self.warnings if fixed else self.errors).append(
                'в обещании «шаги» — шагов в подарке нет (их делает агент): обещай «ссылку и настройку», «промт и '
                'запуск»' + (' (обещание уже на слайде карусели — остаётся; «шаги» здесь — строка для агента)'
                             if fixed else ''))
        if re.search(r'ссылк', promise) and not parsed['links']:
            self.errors.append('обещана ссылка — в подарке ссылок нет')
        if re.search(r'игр', promise) and re.search(r'ссылк|поигра|сыгра', promise):
            play = [item for item in linked if re.search(r'игр|поигра|сыгра|play', item['head'], re.I)]
            if not play:
                self.errors.append('обещана ссылка на игру — нет пункта «[Игра](ссылка) — играть…»; нет публичной '
                                   'ссылки — убери её из обещания')
        need = {'prompt': prompts, 'game': prompts, 'collection': parsed['links'], 'service': parsed['links'],
                'model': parsed['links']}
        if kind in need and not need[kind]:
            self.errors.append({'prompt': 'тип prompt — нет ни одного блока ```prompt',
                                'game': 'тип game — нет промта, чтобы повторить (```prompt)',
                                'collection': 'тип collection — нет ссылки на подборку',
                                'service': 'тип service — нет ссылки на сервис',
                                'model': 'тип model — нет ссылки, где попробовать'}[kind])
        for n, block in enumerate(prompts, 1):
            text = block['text'].strip()
            if len(text) < RICH_PROMPT and '[' not in text:
                short = (f'промт {n}: {len(text)} знаков и без [полей] — строчка из демо, человек получит общий ответ; '
                         'собери полную версию по разделу «Промт, который работает» (вид «мой», оригинал — в основу)')
                (self.errors if kind in ('prompt', 'model') else self.warnings).append(short)
        if kind == 'repo' and not commands and not agents:
            self.warnings.append('тип repo без установки — скилл, плагин, MCP или консольной программе нужна строка '
                                 'для Claude Code (```agent); программе с установщиком — нет, скажи, где скачать')

    def review(self, gift, parsed, plan):
        """The owner's 22.10 review of the five types («всё, что ты указал как плохо, — согласен») in Zhilnikov's look
        (23.10): the promised thing first, prompts without gender, no X links without a VPN note, no Claude Code
        install, lines for the agent short and with an opening link."""
        kind, items = plan.get('type'), parsed['items']
        prompts = [b for b in parsed['blocks'] if b['tag'] in PROMPT_TAGS]
        # the promised thing first
        if kind == 'game' and items:
            first = items[0]
            play = LINKED_HEAD.match(first['head']) and re.search(r'игра|поигра|сыгра|play', first['head'], re.I) \
                and not WATCH.search(label(first['head']))
            if not play and not any(b['tag'] in PROMPT_TAGS for b in first['blocks']):
                self.errors.append('игра: пункт 1 — то, ради чего написали слово: ссылка поиграть или промт; '
                                   'видео чужих игр — в конец, не больше одного')
        if kind == 'model' and prompts and (prompts[0]['item'] or 0) > 2:
            self.errors.append(f'модель: первый промт только в пункте {prompts[0]["item"]} — «где включить» сведи в '
                               'пункт 1 (одно-два предложения), промты — с пункта 2')
        watch = [i for i in items if WATCH.search(label(i['head']))]
        if len(watch) > 1:
            self.errors.append(f'{len(watch)} пункта «посмотреть» (пункты {", ".join(str(i["n"]) for i in watch)}) — '
                               'чужие видео не подарок; оставь один, по теме слова, последним')
        elif watch and items and watch[0] is items[0] and len(items) > 1:
            self.errors.append('пункт 1 — «посмотреть»: первым идёт то, что человек сделает сам (промт, ссылка)')
        # «России нет в списке» → «Нужно: VPN»
        outside = '\n'.join(_outside(gift.splitlines()))
        for phrase in RUSSIA.findall(outside):
            if NEGATION.search(phrase):
                self.errors.append(f'«{phrase.strip()[:90]}» — не пиши, что в России не работает (отталкивает): '
                                   'в «Нужно:» коротко «VPN» — «Нужно: VPN и аккаунт Google»')
        # a live text, not a reference card
        plain = '\n'.join(_outside_prompts(gift.splitlines()))
        for found in sorted({m.group() for m in REFERENCE.finditer(plain)}):
            self.errors.append(f'«{found}» — справочная мелочь (даты, квоты, версии, PATH, возраст, «личный '
                               'аккаунт»): не пиши — подарок живой, как у Жильникова, а не справка')
        formal = FORMAL.search(plain)
        if formal:
            self.errors.append(f'«{formal.group()}» — пиши на «ты», как героиня говорит одному человеку')
        for item in items:
            for line in item['body']:
                need = NEED.match(line)
                if need:
                    # «uv или pipx» is one condition with a choice
                    parts = [p for p in re.split(r',|;|\s+и\s+', need.group(1)) if p.strip(' .')]
                    if len(parts) > NEED_MAX:
                        self.errors.append(f'пункт {item["n"]}: «{line[:80]}» — в «Нужно:» не больше {NEED_MAX} '
                                           'условий, без которых не начать')
                    tooling = TOOLING.search(need.group(1))
                    if tooling:
                        self.errors.append(f'пункт {item["n"]}: «Нужно: … {tooling.group()}» — его поставит Claude Code '
                                           'вместе с инструментом; в «Нужно:» — только VPN, тариф, свой аккаунт или ключ')
        # one item — one thing
        names = {}
        for item in items:
            m = LINKED_HEAD.match(item['head'])
            name = (m.group(1) if m else re.split(r'\s+[—–-]\s+', item['head'])[0]).strip().casefold()
            names.setdefault(name, []).append(item['n'])
        for name, numbers in names.items():
            if len(numbers) > 1:
                self.errors.append(f'пункты {", ".join(map(str, numbers))} называются одинаково («{name}») — один '
                                   'пункт на одну вещь: вход, модели, квоту — одним предложением в том же пункте')
        # the page's numbers in the use (Zhilnikov: «в 1,5–2 раза быстрее», «73 000 звёзд»)
        if kind in NUMBERED:
            use = [line for item in items if LINKED_HEAD.match(item['head']) for line in item['body']
                   if not line.lower().startswith('нужно')]
            if use and not any(re.search(r'\d', line) for line in use):
                self.warnings.append('в пользе ни одной цифры — если на странице есть скорость, экономия, звёзды, '
                                     'лимиты, число шаблонов — самую сильную вставь в предложение пользы')
        # X needs a VPN in Russia
        blocked = [i for i in items if any((urllib.parse.urlsplit(u).hostname or '').lower().removeprefix('www.')
                                           in BLOCKED for _, u in LINK.findall(i['head'] + ' ' + ' '.join(i['body'])))]
        if len(blocked) > 1:
            self.errors.append(f'{len(blocked)} ссылки на X — без VPN у нас не открываются; возьми YouTube, сайт '
                               'проекта или GitHub, X — не больше одной')
        for item in blocked:
            if not re.search(r'VPN|ВПН', ' '.join(item['body']), re.I):
                self.errors.append(f'пункт {item["n"]}: ссылка на X — добавь «Открывается через VPN»')
        # prompts: no gender, compact
        for n, block in enumerate(prompts, 1):
            said = GENDERED.search(block['text'])
            if said:
                self.errors.append(f'промт {n}: «{said.group()}» — с родом; промт вставит и парень, и девушка: '
                                   '«все присланные отзывы», «чтобы можно было проверить»')
            if len(block['text']) > PROMPT_MAX:
                self.warnings.append(f'промт {n}: {len(block["text"])} знаков — плотнее, до 900: ограничения '
                                     'одной строкой, без повторов «не выдумывай»')
        # Claude Code is not installed in a gift (owner 23.10: Zhilnikov's viewer already uses it)
        other = OTHER_INSTALL.search(gift) or next((re.search(re.escape(c), gift) for c in CLAUDE_CODE_CMDS
                                                    if c in gift), None)
        if other:
            self.errors.append(f'установка Claude Code «{other.group()}» — не нужна: зритель им уже пользуется; '
                               'если без него никак — «Нужно: Claude Code»')
        # lines for the agent: short, with the official instructions' link
        for block in parsed['blocks']:
            if block['tag'] not in AGENT_TAGS:
                continue
            where = f'строка для агента в пункте {block["item"]}'
            if len(block['text']) > AGENT_MAX:
                self.errors.append(f'{where}: {len(block["text"])} знаков — до {AGENT_MAX}: «Установи мне X: <ссылка '
                                   'на инструкцию>»; длинное — это промт (```prompt)')
            found = re.findall(r'https?://[^\s<>"«»)\]]+', block['text'])
            if not found:
                self.errors.append(f'{where}: нет ссылки на официальную инструкцию — агент поставит по ней')
            for url in found:
                result = self.page(url.rstrip('.,;:'))
                if not result.get('ok') and result.get('status') not in SOFT:
                    self.errors.append(f'{where}: ссылка не открывается: {url} ({result.get("error")})')
        # owner 23.10, variant Б: one line for Claude Code per tool, no command blocks, the closing line after the items
        for where in dict.fromkeys(f'пункт {b["item"]}' if b['item'] else 'вне пунктов'
                                   for b in parsed['blocks'] if b['tag'] in CMD_TAGS):
            self.errors.append(f'{where}: блоки команд — без них (владелец 23.10, «одна строка на инструмент»): '
                               'установку — одной строкой ```agent «Установи X: <ссылка>», Claude Code сам '
                               'подберёт команды под Windows или Mac')
        for item in items:
            lines = [b for b in item['blocks'] if b['tag'] in AGENT_TAGS]
            if len(lines) > 1:
                self.errors.append(f'пункт {item["n"]}: {len(lines)} строки для агента — одна на инструмент, всё '
                                   'действие в ней: «Установи X и включи для Claude Code: <ссылка>»')
        if any(b['tag'] in AGENT_TAGS for b in parsed['blocks']) and not CLOSING.search(outside):
            self.errors.append('нет фразы, куда вставлять строки: во вступлении «Строки ниже вставляй в Claude Code — '
                               'он сам поставит под твой Windows или Mac» или над строкой «Установка — вставь в Claude '
                               'Code:»')

    def buttons(self, parsed, rows):
        """«Кнопки» in 👉 lines and steps — as on a page the gift links to or sources.md names (the review: «Integrations»,
        «ChatGPT» → «Work» nobody had checked; a wrong name stops the person at the first step)."""
        urls = {u for _, u in parsed['links']}
        for row in rows:
            urls |= {m.rstrip('.,;') for m in re.findall(r'https?://[^\s|)>\]]+', row[2])}
        texts, closed = [], False
        for url in sorted(urls):
            if net.youtube_id(url) or SEARCH_PAGE.match(url):
                continue
            result = self.page(url)
            if result.get('ok') and len(result.get('text') or '') >= 300:
                texts.append(result['text'])
            else:
                closed = True
        for item in parsed['items']:
            for line in item['body']:
                if not NAV.search(line):
                    continue
                for name in QUOTED.findall(line):
                    # «добавь…», «сделай…» — what to type, not a button
                    if re.match(r'[а-яё]', name) or any(net.contains(text, name) for text in texts):
                        continue
                    message = (f'пункт {item["n"]}: кнопки «{name}» нет на страницах подарка и sources.md — '
                               'название дословно со страницы (и её адрес строкой в sources.md, вид «кнопки»)')
                    (self.warnings if closed else self.errors).append(
                        message + (' — часть страниц не открылась, сверю глазами' if closed else ''))

    def provenance(self, parsed):
        rows = table(self.gift_dir / 'sources.md')
        if not rows:
            self.errors.append('нет gift/sources.md с таблицей «Что | Вид | Источник | Доказательство»')
        by_what = {}
        for row in rows:
            by_what.setdefault(net.norm(row[0].strip('` ')), row)
        stats = {'links_verified': 0, 'commands_verified': 0, 'prompts_original': 0, 'prompts_own': 0,
                 'to_check_by_eye': []}
        # links: open, and show the quoted phrase
        for name, url in parsed['links']:
            if SEARCH_PAGE.match(url):
                self.errors.append(f'ссылка на страницу поиска: {url} — дай саму страницу')
                continue
            parts = urllib.parse.urlsplit(url)
            if (parts.hostname or '').lower() in KNOWN and parts.path in ('', '/'):
                stats['links_verified'] += 1
                continue
            result = self.page(url)
            if not result.get('ok'):
                if result.get('status') in SOFT:
                    self.warnings.append(f'{url} не пускает программу ({result.get("error")}) — откроется ли у '
                                         'человека, проверю глазами')
                    stats['to_check_by_eye'].append(url)
                else:
                    self.errors.append(f'ссылка не открывается: {name} — {url} ({result.get("error")})')
                continue
            row = self.link_row(rows, url)
            if not row:
                self.errors.append(f'нет строки в sources.md для ссылки {url} (вид «ссылка», доказательство — фраза '
                                   'с этой страницы)')
                continue
            quote = row[3].strip(' «»"')
            if len(quote) < 8:
                self.errors.append(f'sources.md: у ссылки {url} нет доказательства — фразы с этой страницы')
            elif net.contains(result['text'], quote):
                stats['links_verified'] += 1
            elif len(result.get('text') or '') < 300:
                self.warnings.append(f'{url}: страница собирается скриптом, текста почти нет — фразу «{quote[:60]}» '
                                     'не сверить, проверю глазами')
                stats['to_check_by_eye'].append(url)
            else:
                self.errors.append(f'на {url} нет фразы «{quote[:80]}» — ссылка ведёт не туда или фраза не дословно')
        # commands: word for word on their page
        for block in parsed['blocks']:
            if block['tag'] not in CMD_TAGS:
                continue
            for line in block['text'].splitlines():
                command = net.norm(line)
                if not command or command.startswith('#'):
                    continue
                if command in {net.norm(c) for c in CLAUDE_CODE_CMDS}:  # checked once (CLAUDE_CODE_CMDS)
                    stats['commands_verified'] += 1
                    continue
                row = by_what.get(command)
                if not row:
                    self.stop(f'команды нет в sources.md: {line.strip()}')
                    continue
                kind, text, closed = self.source_text(row[2])
                # some sites' text comes with spaces inside addresses («https: // antigravity.google / cli / …»)
                if kind in ('page', 'youtube') and text and (command in net.norm(text) or re.sub(r'\s+', '', command)
                                                             in re.sub(r'\s+', '', net.norm(text))):
                    stats['commands_verified'] += 1
                elif closed:
                    self.warnings.append(f'источник команды не пускает программу: {row[2]} — сверю глазами')
                    stats['to_check_by_eye'].append(line.strip())
                else:
                    self.stop(f'команда не найдена дословно на {row[2] or "(нет источника)"}: {line.strip()}')
        # prompts: whole, and the author's (quoted from its source) or openly ours
        prompts = [b for b in parsed['blocks'] if b['tag'] in PROMPT_TAGS]
        prompt_rows = {}
        for row in rows:
            m = re.match(r'^\s*(?:промт|промпт|prompt)\s*(\d+)', row[0], re.I)
            if m:
                prompt_rows[int(m.group(1))] = row
        for n, block in enumerate(prompts, 1):
            text = block['text'].strip()
            if len(text) < 60:
                self.errors.append(f'промт {n}: {len(text)} знаков — это не промт целиком')
            if re.search(r'(…|\.\.\.|:|и так далее|и т\. ?д\.)\s*$', text):
                self.errors.append(f'промт {n} обрывается («{text[-30:]}») — дай его целиком')
            item = next((i for i in parsed['items'] if block in i['blocks']), None)
            if re.search(r'\[[^\]]+\]', text) and item and not re.search(
                    r'скобк|подстав|замени|впиши|вставь сво|свои данные|свой|свою|своё', ' '.join(item['body']), re.I):
                self.warnings.append(f'промт {n}: есть [поля] — в абзаце над ним скажи, что в них подставить')
            row = prompt_rows.get(n)
            if not row:
                self.errors.append(f'нет строки «Промт {n}» в sources.md (оригинал — источник и кусок оригинала; '
                                   'мой — на чём основан)')
                continue
            kind = row[1].lower()
            if 'мой' in kind or 'свой' in kind:
                stats['prompts_own'] += 1
                if len(row[3]) < 15:
                    self.errors.append(f'промт {n} (мой): в sources.md напиши, на чём он основан')
                around = (item['head'] + ' ' + ' '.join(item['body'])) if item else ''
                if re.search(r'промт автора|авторский промт|оригинальный промт|тот самый промт', around, re.I):
                    self.errors.append(f'промт {n} твой, а подан как авторский — так и скажи: «промт, чтобы собрать '
                                       'похожее»')
                continue
            if not re.search(r'ориг|перев', kind):
                self.errors.append(f'промт {n}: вид «{row[1]}» — оригинал или мой')
                continue
            quote = row[3].strip(' «»"')
            if len(quote) < 30:
                self.errors.append(f'промт {n} (оригинал): в доказательстве нужен кусок оригинала дословно, 30+ знаков')
                continue
            where, source, closed = self.source_text(row[2])
            if where is None:
                self.errors.append(f'промт {n} (оригинал): источник «{row[2]}» — адрес страницы или «донор»')
            elif net.contains(source, quote):
                stats['prompts_original'] += 1
            elif where == 'frame':
                stats['prompts_original'] += 1
                self.warnings.append(f'промт {n} переписан с кадра донора ({row[2]}) — сверю глазами')
                stats['to_check_by_eye'].append(f'промт {n} (кадр)')
            elif closed:
                self.warnings.append(f'промт {n}: источник {row[2]} не пускает программу — сверю глазами')
                stats['to_check_by_eye'].append(f'промт {n}')
            else:
                self.errors.append(f'промт {n}: кусок оригинала «{quote[:70]}» не найден в {row[2]} — дословно из '
                                   'источника или вид «мой»')
        return stats

    def run(self):
        plan = self.plan()
        if plan.get('type') == NONE:   # owner 2026-11-20: no gift — gift.md and sources.md are not needed
            return self.result(plan, {'none': True}, 0)
        path = self.gift_dir / 'gift.md'
        if not path.is_file():
            self.stop('нет gift/gift.md')
            return self.result(plan, {}, 0)
        gift = path.read_text(encoding='utf-8')
        parsed = parse(gift)
        self.structure(gift, parsed)
        if plan:
            self.promise(plan, parsed)
            self.review(gift, parsed, plan)
        stats = self.provenance(parsed)
        self.buttons(parsed, table(self.gift_dir / 'sources.md'))
        return self.result(plan, {**stats, 'items': len(parsed['items']),
                                  'prompts': sum(1 for b in parsed['blocks'] if b['tag'] in PROMPT_TAGS),
                                  'command_blocks': sum(1 for b in parsed['blocks'] if b['tag'] in CMD_TAGS),
                                  'steps': len(parsed['steps']), 'links': len(parsed['links'])}, len(gift))

    def result(self, plan, stats, chars):
        return {'ok': not self.errors, 'errors': self.errors, 'warnings': self.warnings, 'fatal': self.fatal,
                'type': plan.get('type'), 'word': plan.get('word'), 'promise': plan.get('promise'),
                'title': plan.get('title'), 'chars': chars, **stats}


def check(case, work='gift'):
    return Checker(case, work).run()


if __name__ == '__main__':
    print(json.dumps(check(sys.argv[1], *sys.argv[2:3]), ensure_ascii=False, indent=1))
