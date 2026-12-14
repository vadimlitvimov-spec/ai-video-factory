"""Checks of the carousel gift (owner 2026-10-18): the Telegram bot sends notes/gift.md as it is, so the program checks
what the gift agent wrote — every link opens, every command is word for word on its official page, as many items as
the ending promised, each item explained, one Telegram message. Run: python3 gift_check.py <slug> → JSON. Stdlib only.
"""
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_tools as at  # noqa: E402  (the agents' own safe fetch: public hosts only, every redirect re-checked)

JOBS = at.JOBS
NUMBERS = {'два': 2, 'две': 2, 'три': 3, 'четыре': 4, 'пять': 5, 'шесть': 6, 'семь': 7, 'восемь': 8, 'девять': 9,
           'десять': 10}
ITEM = re.compile(r'^(\d+)\.\s+\[([^\]]+)\]\((https?://[^)\s]+)\)\s*[—–-]\s*(\S.*)$')
LINK = re.compile(r'\[([^\]]+)\]\((https?://[^)\s]+)\)')
FENCE = re.compile(r'^```[^\n]*\n(.*?)^```[ \t]*$', re.S | re.M)
SOURCE = re.compile(r'^\|\s*`(.+?)`\s*\|\s*(https?://\S+?)\s*\|')
RETELL = re.compile(r'в ролике|автор ролика|донор', re.I)
LIMIT, HARD = 3800, 7000  # one Telegram message ~4096; two at most


def fetch(url, cache):
    """The page as text (HTML → text), or None if it does not open."""
    if not url:
        return None
    if url in cache:
        return cache[url]
    text, start = None, url
    for _ in range(6):
        parts = urllib.parse.urlsplit(url)
        try:
            at.public_host(parts.hostname or '')
        except at.Refused:
            break
        request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (carousel gift check)'})
        try:
            with at.NO_REDIRECT.open(request, timeout=30) as response:
                kind, data = response.headers.get('Content-Type', ''), response.read(3_000_001)
            text = data.decode('utf-8', errors='replace')
            if 'html' in kind.lower():
                text = at.page_text(text)
            break
        except urllib.error.HTTPError as error:
            if error.code in (301, 302, 303, 307, 308) and error.headers.get('Location'):
                url = urllib.parse.urljoin(url, error.headers['Location'])
                continue
            break
        except (urllib.error.URLError, TimeoutError, OSError):
            break
    cache[start] = text
    return text


def raw_readme(url):
    parts = urllib.parse.urlsplit(url or '')
    path = [p for p in parts.path.split('/') if p]
    if parts.hostname in ('github.com', 'www.github.com') and len(path) >= 2:
        return f'https://raw.githubusercontent.com/{path[0]}/{path[1]}/HEAD/README.md'
    return None


def norm(value):
    return re.sub(r'\s+', ' ', value).strip()


def promised(job):
    """The number the ending promised («Пришлю ссылки на все 5 наборов» → 5) and the promise itself."""
    try:
        slides = json.loads((job / 'slides.json').read_text(encoding='utf-8'))
        slides = slides.get('slides', slides) if isinstance(slides, dict) else slides
        promise = str(slides[-1].get('promise') or '')
    except (OSError, ValueError, AttributeError, IndexError, TypeError):
        return None, ''
    digits = re.search(r'\b(\d{1,2})\b', promise)
    if digits:
        return int(digits.group(1)), promise
    for word, number in NUMBERS.items():
        if re.search(rf'(?<!\w){word}(?!\w)', promise.lower()):
            return number, promise
    return None, promise


def check(job):
    job = Path(job)
    path = job / 'notes' / 'gift.md'
    if not path.is_file():
        return {'ok': False, 'errors': ['нет notes/gift.md'], 'warnings': []}
    gift = path.read_text(encoding='utf-8')
    count, promise = promised(job)
    if 'гайд' in promise.lower() and 'прокачать' in promise.lower():
        return {'ok': True, 'errors': [], 'warnings': ['запасной подарок — формат не проверяю'], 'chars': len(gift)}
    prompts = 'промпт' in promise.lower()
    errors, warnings, cache = [], [], {}
    lines = gift.splitlines()
    heads = [(i, m) for i, m in ((i, ITEM.match(line.strip())) for i, line in enumerate(lines)) if m]
    if not heads:
        errors.append('нет пунктов вида «N. [Название](ссылка) — ярлык»')
    if count and len(heads) != count:
        errors.append(f'пунктов {len(heads)}, а в концовке обещано {count} («{promise}»)')
    if [int(m.group(1)) for _, m in heads] != list(range(1, len(heads) + 1)):
        errors.append('пункты не по порядку: 1, 2, 3…')
    for i, m in heads:
        following = next((line.strip() for line in lines[i + 1:] if line.strip()), '')
        if not following or following.startswith('```') or ITEM.match(following):
            errors.append(f'у пункта {m.group(1)} ({m.group(2)}) нет абзаца, что он делает')
    for name, url in LINK.findall(gift):
        if fetch(url, cache) is None:
            errors.append(f'ссылка не открывается: {name} — {url}')
    sources = {}
    source_file = job / 'notes' / 'gift-sources.md'
    if source_file.is_file():
        for line in source_file.read_text(encoding='utf-8').splitlines():
            m = SOURCE.match(line.strip())
            if m:
                sources[norm(m.group(1))] = m.group(2)
    verified = 0
    if not prompts:
        for block in FENCE.findall(gift):
            for line in block.splitlines():
                command = norm(line)
                if not command:
                    continue
                source = sources.get(command)
                if not source:
                    errors.append(f'команды нет в notes/gift-sources.md: {command}')
                    continue
                pages = [fetch(source, cache), fetch(raw_readme(source), cache)]
                if any(page and command in norm(page) for page in pages):
                    verified += 1
                else:
                    errors.append(f'на странице {source} нет дословно команды: {command}')
    if RETELL.search(gift):
        errors.append('пересказ донора («в ролике», «автор ролика», «донор») — пиши от себя')
    if len(gift) > HARD:
        errors.append(f'подарок {len(gift)} знаков — больше двух сообщений Телеграма, сократи до 3500')
    elif len(gift) > LIMIT:
        warnings.append(f'подарок {len(gift)} знаков — уйдёт двумя сообщениями')
    return {'ok': not errors, 'errors': errors, 'warnings': warnings, 'items': len(heads), 'promised': count,
            'commands_verified': verified, 'chars': len(gift)}


if __name__ == '__main__':
    print(json.dumps(check(JOBS / sys.argv[1]), ensure_ascii=False, indent=1))
