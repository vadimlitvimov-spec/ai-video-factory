"""Owner 2026-11-20 «мы же вроде под конец договорились показывать инструмент»: the tool the video is about — the
first Latin name at the head of script.json → title — is said in the last chapters before the call to action (the
studio shows its real page at that moment). Two texts of 19–20.11 (Graphify, AI Design Skills) never named it and the
text critic let them through, so obr script checks it. Lists (a number in the title, «Первый — …» in the text) name
each item in place and are not checked; neither is a title with no Latin name of its own."""
import re

GENERIC = frozenset({
    'claude', 'code', 'chatgpt', 'chat', 'gpt', 'gemini', 'deepseek', 'instagram', 'reels', 'youtube', 'shorts',
    'telegram', 'whatsapp', 'google', 'tiktok', 'android', 'tv', 'iphone', 'mac', 'macbook', 'windows', 'ios', 'excel',
    'word', 'github', 'ai', 'skill', 'skills', 'plugin', 'plugins', 'mcp', 'api', 'app', 'apps', 'pro', 'free', 'cli',
    'agent', 'agents', 'repo', 'open', 'source', 'codex', 'cursor', 'anthropic', 'openai', 'microsoft', 'apple', 'meta',
    'pdf', 'powerpoint', 'outlook', 'linkedin', 'facebook', 'notion', 'figma', 'photoshop', 'adobe', 'chrome',
    'safari', 'the', 'for', 'and', 'with', 'of', 'to', 'in', 'on', 'by', 'a', 'an'})
LIST_TITLE = re.compile(r'^\s*(\d+|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять)\b', re.I)
LIST_ITEM = re.compile(r'(?:^|[.!?…]\s+)(?:перв(?:ый|ая|ое)|втор(?:ой|ая|ое))\b', re.I)
LATIN_WORD = r"[A-Za-z][A-Za-z0-9.+'’-]*"
RUN = re.compile(LATIN_WORD + r"(?:[ ]" + LATIN_WORD + r")*")


def norm(s):
    return re.sub(r'[^a-z0-9]', '', str(s).lower())


def tool_name(title):
    """(the name as written, its own words) — the first run of Latin words at the head of the title that is not just
    a known brand or a generic word («Claude Code», «AI», «skill»)."""
    head = re.split(r'\s*[:—–]\s*', str(title or ''), maxsplit=1)[0]
    for m in RUN.finditer(head):
        words = re.findall(LATIN_WORD, m.group(0))
        keys = [w for w in words if norm(w) and norm(w) not in GENERIC]
        if keys:
            return m.group(0).strip(), keys
    return None, []


def problem(script, beats):
    """None when fine, else (name, missing words) — the name is not said in the last two chapters before the call."""
    title = str(script.get('title') or '')
    texts = [str(b.get('spoken_text') or '') for b in beats]
    if LIST_TITLE.match(title) or LIST_ITEM.search(' '.join(texts)):
        return None
    name, keys = tool_name(title)
    if not keys:
        return None
    body = texts[:-1] if len(texts) > 1 else texts   # the last chapter is the call to action
    tail = norm(' '.join(body))   # owner 2026-11-20 short rules: the name may sound anywhere in the story
    missing = [k for k in keys if norm(k) not in tail]
    return (name, missing) if missing else None
