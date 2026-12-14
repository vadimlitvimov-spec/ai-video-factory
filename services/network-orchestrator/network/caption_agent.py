"""Caption agent (owner 2026-10-23: «пусть отдельный агент пишет подписи к ютуб и инстаграмм, будь то карусель, будь
то видео»; ориентир — подписи Жильникова). A Codex role of its own: rules and his latest captions in caption_role/,
the order's material in the prompt. The program checks the answer, asks for one round of fixes and keeps the better
version; a fatal error left after that raises, and captions.build falls back to the old texts. Stdlib only.
"""
import json
import re
from pathlib import Path

from network import ai, captions, common

ROLE = Path(__file__).with_name('caption_role')
REFERENCES = ('zh-instagram.md', 'zh-youtube.md')
IG_LENGTH = (400, 950)
PARAGRAPH_MAX = 260
TITLE_LENGTH = (30, 100)
DESC_LENGTH = (200, 800)
SOURCES_MAX = 12000
COPY_RUN = 7  # this many words in a row from the references = a copied phrase
# A version with one of these does not go out: the word, the facts, a copied phrase, a broken format.
FATAL = {'WORD_FIRST', 'WORD_OTHER', 'WORD_INVENTED', 'PROMISE_NO_WORD', 'LINK', 'FACT_NAME', 'FACT_NUMBER', 'COPY',
         'TOO_LONG', 'EMPTY', 'YT_WORD'}
_GENERIC = {'ai', 'api', 'pdf', 'seo', 'ui', 'ux', 'it', 'mp4', 'url', 'ok', 'vs', 'pro', 'diy', 'shorts'}
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[.\-+'][A-Za-z0-9]+)*")
_NUMBER = re.compile(r'\d+(?:[   ]\d{3}(?!\d))*(?:[.,]\d+)*')
_EMOJI = re.compile('[\U0001F000-\U0001FAFF☀-➿⬀-⯿]')
_LINK = re.compile(r'https?://|www\.|\b[a-z0-9-]+\.(?:com|io|ai|dev|app|org|net|ru|so|gg|sh)\b', re.I)
_SELF_MALE = re.compile(r'\bя\s+(?:сам\s+|уже\s+|тоже\s+|лично\s+|просто\s+)?([а-яё]+л)\b', re.I)
_GENDERED = re.compile(r'\bты\s+(?:бы\s+|уже\s+|сам[аи]?\s+)?([а-яё]+л[аи]?)\b', re.I)
_PROMISE = re.compile(r'\b(?:пришлю|скину|отправлю|вышлю)\b|в\s+личк|в\s+директ', re.I)
_BANNED = [(re.compile(p, re.I), name) for p, name in (
    (r'в\s+этом\s+(?:ролике|видео)', '«в этом ролике»'), (r'в\s+карусели\s+показываю', '«в карусели показываю»'),
    (r'подписывайся|подпишись', 'призыв подписаться'), (r'ставь\s+лайк', '«ставь лайк»'),
    (r'\bсохрани\b', '«сохрани»'), (r'ссылк\w*\s+в\s+шапке', '«ссылка в шапке»'),
    (r'\bданн(?:ый|ая|ое|ые|ого|ой|ом)\b', 'канцелярит «данный»'), (r'\bявляется\b', 'канцелярит «является»'),
    (r'\bосуществ', 'канцелярит «осуществлять»'))]
# the speech is written for the voice: brand names in Russian letters go out in Latin, as in the sources
_TRANSLIT = re.compile(r'\b(?:клод\w*|клауд\w*|джемини|гитхаб\w*|чат\s?гпт|антропик\w*|опенэйай|твенти\s+ф[её]рст)\b',
                       re.I)
# owner 27.10 «в комменты и я пришлю тебе», numbers in digits as in Zhilnikov's captions
_FIRST_FORM = re.compile(r'в\s+комменты\s+и\s+я\s+(?:пришлю|скину|отправлю)\s+тебе', re.I)
_SPELLED = re.compile(r'\b\w*(?:десят|сорок|девяност|сот|двести|триста)\w*\s+(?:\w+\s+)?(?:тысяч|миллион|миллиард)\w*',
                      re.I)
_SMALL_DIGIT = re.compile(r'(?<![\d$.,:/\w])[1-9](?![\d.,:%/\w])(?=\s+[а-яё])', re.I)
_SKIP_KEYS = {'see', 'card', 'logo', 'cue', 'k', 'type', 'photo', 'layout', 'box', 'design', 'sample', 'size', 'kind',
              'word', 'promise'}


def _strip_tags(text):
    return re.sub(r'<[^>]+>', '', text)


def _texts(value, key=None):
    if key in _SKIP_KEYS:
        return []
    if isinstance(value, str):
        text = _strip_tags(value).strip()
        return [text] if text else []
    if isinstance(value, dict):
        return [t for k, v in value.items() for t in _texts(v, k)]
    if isinstance(value, list):
        return [t for v in value for t in _texts(v)]
    return []


def _carousel_material(release):
    job = captions._job(release)
    slides = (common.read_json(job / 'slides.json', {}) or {}).get('slides') or []
    if not slides:
        raise ValueError('Агент подписей: в карусели нет slides.json')
    cta = next((s for s in reversed(slides) if s.get('type') == 'cta'), {})
    word = (release.get('out') or {}).get('word') or cta.get('word') or ''
    plan = common.read_json(job / 'gift' / 'plan.json', {}) or {}
    texts = [' / '.join(_texts(s)) for s in slides]
    material = {'kind': 'carousel', 'slides': [t for t in texts if t], 'word': word,
                'promise': (cta.get('promise') or plan.get('promise') or '') if word else '',
                'gift_title': (plan.get('title') or '') if word else ''}
    sources = ''
    for name in ('gift/sources.md', 'donor-map.md'):
        try:
            sources += (job / name).read_text(encoding='utf-8') + '\n'
        except (OSError, UnicodeError):
            pass
    return material, sources


def _video_material(release):
    job = captions._job(release)
    speech, sources = captions._script(release)
    script = common.read_json(job / 'script' / 'script.json', {}) or {}
    line, word = captions._gift_cta(release)
    plan = common.read_json(job / 'gift' / 'plan.json', {}) or {}
    material = {'kind': 'video', 'title': script.get('title') or '', 'speech': speech, 'word': word or '',
                'cta_line': line if word else '', 'promise': (plan.get('promise') or '') if word else '',
                'gift_title': (plan.get('title') or '') if word else '', 'sources': sources[:SOURCES_MAX]}
    return material, sources


def material(release):
    """(material for the prompt, the whole text facts are checked against)."""
    kind = release.get('kind')
    if kind == 'carousel':
        found, sources = _carousel_material(release)
    elif kind == 'video':
        found, sources = _video_material(release)
    else:
        raise ValueError(f'Агент подписей: неизвестный вид выпуска {kind!r}')
    facts = json.dumps(found, ensure_ascii=False) + '\n' + sources
    return found, facts


def _schema(kind):
    instagram = captions._schema({'caption': {'type': 'string'}})
    if kind == 'carousel':
        return captions._schema({'instagram': instagram})
    youtube = captions._schema({'title': {'type': 'string'}, 'description': {'type': 'string'},
                                'hashtags': captions._strings(3, 6), 'tags': captions._strings(1, 10)})
    return captions._schema({'instagram': instagram, 'youtube': youtube})


def _prompt(found, previous=None, errors=()):
    parts = [(ROLE / 'AGENTS.md').read_text(encoding='utf-8')]
    parts += [(ROLE / name).read_text(encoding='utf-8') for name in REFERENCES]
    parts.append('## Материал\n' + json.dumps(found, ensure_ascii=False, indent=1))
    task = ('Карусель: заполни instagram.caption.' if found['kind'] == 'carousel' else
            'Ролик: заполни instagram.caption (Reels) и youtube (Shorts).')
    parts.append('## Задание\n' + task + (' Слово: «' + found['word'] + '».' if found['word'] else
                                          ' Слова нет — без призыва со словом.'))
    if previous is not None:
        parts.append('## Прошлый ответ\n' + json.dumps(previous, ensure_ascii=False, indent=1))
        parts.append('## Ошибки проверки — исправь их\n' + '\n'.join('- ' + e for e in errors))
    return '\n\n'.join(parts)


def _words(text):
    return re.findall(r'[a-zа-я0-9]+', text.lower().replace('ё', 'е'))


def _runs(text):
    words = _words(text)
    return {' '.join(words[i:i + COPY_RUN]) for i in range(len(words) - COPY_RUN + 1)}


_reference_runs = None


def _copied(text):
    global _reference_runs
    if _reference_runs is None:
        _reference_runs = set()
        for name in REFERENCES:
            _reference_runs |= _runs((ROLE / name).read_text(encoding='utf-8'))
    return sorted(_runs(text) & _reference_runs)


def _number(value):
    value = re.sub(r'[   ]', '', value)
    if re.fullmatch(r'\d{1,3}(?:[.,]\d{3})+', value):
        return re.sub(r'[.,]', '', value)
    return value.replace(',', '.')


def _rounded(value, known):
    """«63 тысячи» for 63,7 thousand or 63 728 on the page: the number said shorter, not invented."""
    try:
        wanted = float(value)
    except ValueError:
        return False
    for item in known:
        try:
            found = float(item)
        except ValueError:
            continue
        for scale in (1, 1000, 1_000_000):
            if found >= scale and wanted in (found // scale, round(found / scale)):
                return True
    return False


def _facts(text, facts, where):
    errors = []
    known = {_number(m.group()) for m in _NUMBER.finditer(facts)}
    for match in _NUMBER.finditer(text):
        value = _number(match.group())
        try:
            small = float(value) <= 10
        except ValueError:
            small = False
        if not small and value not in known and not _rounded(value, known):
            errors.append(f'FACT_NUMBER: {where}: числа «{match.group()}» нет в материале')
    lowered = facts.lower()
    for name in dict.fromkeys(m.group() for m in _LATIN.finditer(text)):
        if len(name) > 1 and name.lower() not in _GENERIC and name.lower() not in lowered:
            errors.append(f'FACT_NAME: {where}: названия «{name}» нет в материале')
    return errors


def _common(text, facts, where):
    errors, warnings = [], []
    if _LINK.search(text):
        errors.append(f'LINK: {where}: ссылка в тексте')
    for pattern, name in _BANNED:
        if pattern.search(text):
            errors.append(f'BANNED: {where}: {name}')
    for match in _TRANSLIT.finditer(text):
        errors.append(f'TRANSLIT: {where}: «{match.group()}» — название латиницей, как в первоисточниках')
    for match in _SELF_MALE.finditer(text):
        errors.append(f'GENDER: {where}: «{match.group()}» — о себе в женском роде')
    for match in _GENDERED.finditer(text):
        warnings.append(f'GENDERED: {where}: «{match.group()}» — к зрителю без рода')
    copied = _copied(text)
    if copied:
        errors.append(f'COPY: {where}: фраза из образцов Жильникова «{copied[0]}»')
    errors += _facts(text, facts, where)
    return errors, warnings


def _check_instagram(text, found, facts):
    errors, warnings = [], []
    text = (text or '').strip()
    if not text:
        return ['EMPTY: подпись Instagram пуста'], []
    if len(text) > 2200:
        errors.append(f'TOO_LONG: подпись Instagram {len(text)} знаков, максимум 2200')
    elif not IG_LENGTH[0] <= len(text) <= IG_LENGTH[1]:
        errors.append(f'LENGTH: подпись Instagram {len(text)} знаков, нужно {IG_LENGTH[0]}–{IG_LENGTH[1]}')
    if re.search(r'#\w', text):
        errors.append('LINK: хэштеги в подписи Instagram — без них')
    if re.search(r'(?<![\w@])@[A-Za-z0-9._]+', text):
        errors.append('LINK: @упоминание в подписи Instagram — без них')
    emoji = _EMOJI.findall(text)
    if len(emoji) > 1:
        errors.append(f'EMOJI: эмодзи {len(emoji)}, можно один 🔥 в последней строке')
    word = found['word']
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    asked = [m.group(1).strip() for m in captions._WORD.finditer(text)]
    if word:
        first = paragraphs[0].splitlines()[0]
        if not any(m.group(1).strip() == word for m in captions._WORD.finditer(first)):
            errors.append(f'WORD_FIRST: первая строка — «Напиши «{word}» в комменты и я пришлю тебе …»')
        elif not _FIRST_FORM.search(first):
            warnings.append(f'FIRST_FORM: первая строка как у Жильникова — «Напиши «{word}» в комменты и я пришлю '
                            'тебе …»')
        if any(value != word for value in asked):
            errors.append(f'WORD_OTHER: другое слово в призыве: {", ".join(sorted(set(asked) - {word}))}; '
                          f'слово только «{word}»')
        if len(paragraphs) > 1 and f'«{word}»' not in paragraphs[-1]:
            warnings.append(f'WORD_LAST: последняя строка — повтор призыва со словом «{word}»')
        body = '\n\n'.join(p for p in paragraphs if f'«{word}»' not in p)
    else:
        if asked:
            errors.append(f'WORD_INVENTED: слова нет, а в тексте «{asked[0]}» — без призыва со словом')
        if _PROMISE.search(text):
            errors.append('PROMISE_NO_WORD: слова нет — не обещай прислать или скинуть')
        body = text
    if len(paragraphs) < 4:
        warnings.append(f'SHAPE: абзацев {len(paragraphs)}, нужно крючок, 3–6 абзацев, итог'
                        + (' и призыв' if word else ''))
    for paragraph in paragraphs:
        if len(paragraph) > PARAGRAPH_MAX:
            warnings.append(f'LONG_PARAGRAPH: абзац {len(paragraph)} знаков: «{paragraph[:40]}…» — до 200, '
                            'оставь главное')
    closing = [p for p in paragraphs if not word or f'«{word}»' not in p]
    if closing and len(_words(closing[-1])) > 18:
        warnings.append(f'IMAGE: итог «{closing[-1][:50]}…» — одна фраза-образ до 15 слов')
    for match in _SMALL_DIGIT.finditer(text):
        warnings.append(f'SMALL_DIGIT: «{text[match.start():match.start() + 12]}…» — до десяти словами: «два мода», '
                        '«в одну строку»')
    for match in _SPELLED.finditer(body):
        warnings.append(f'DIGITS: «{match.group()}» — числа цифрами: «63 тысячи», «300 минут»')
    more_errors, more_warnings = _common(body, facts, 'Instagram')
    return errors + more_errors, warnings + more_warnings


def _check_youtube(item, facts):
    errors, warnings = [], []
    title = ' '.join(str(item.get('title') or '').split())
    description = str(item.get('description') or '').strip()
    if not title or not description:
        return ['EMPTY: YouTube без заголовка или описания'], []
    if not TITLE_LENGTH[0] <= len(title) <= TITLE_LENGTH[1]:
        errors.append(f'LENGTH: заголовок YouTube {len(title)} знаков, нужно 45–95')
    if '#' in title or _EMOJI.search(title):
        errors.append('TITLE_FORMAT: в заголовке без хэштегов и эмодзи')
    if re.search(r'[А-ЯЁ]{4,}', title):
        errors.append('CAPS: заголовок без капса')
    if not DESC_LENGTH[0] <= len(description) <= DESC_LENGTH[1]:
        errors.append(f'LENGTH: описание YouTube {len(description)} знаков, нужно 250–600')
    if re.search(r'#\w', description):
        errors.append('DESC_FORMAT: хэштеги — только в поле hashtags')
    if captions._WORD.search(description) or _PROMISE.search(description):
        errors.append('YT_WORD: на YouTube нет автоответа — без «напиши слово» и «пришлю»')
    for match in _SMALL_DIGIT.finditer(title + '\n' + description):
        warnings.append(f'SMALL_DIGIT: YouTube «{(title + chr(10) + description)[match.start():match.start() + 12]}…» — '
                        'до десяти словами')
    bad = [tag for tag in item.get('hashtags') or [] if not _hashtag(tag)]
    if bad:
        warnings.append(f'HASHTAG: неверные хэштеги {", ".join(map(str, bad))} — одно слово, без дефисов')
    for where, text in (('заголовок YouTube', title), ('описание YouTube', description)):
        more_errors, more_warnings = _common(text, facts, where)
        errors += more_errors
        warnings += more_warnings
    return errors, warnings


def check(found, answer, facts):
    """(errors, warnings) — lines «CODE: what», the agent gets them for the fix round."""
    if not isinstance(answer, dict) or not isinstance(answer.get('instagram'), dict):
        return ['EMPTY: нет instagram.caption'], []
    errors, warnings = _check_instagram(answer['instagram'].get('caption'), found, facts)
    if found['kind'] == 'video':
        if not isinstance(answer.get('youtube'), dict):
            return errors + ['EMPTY: нет youtube'], warnings
        more_errors, more_warnings = _check_youtube(answer['youtube'], facts)
        errors += more_errors
        warnings += more_warnings
    return errors, warnings


def _fatal(errors):
    return [e for e in errors if e.split(':', 1)[0] in FATAL]


def _hashtag(value):
    try:
        return (captions._hashtags([value]) or [None])[0]
    except ValueError:
        return None


def _title(value):
    title = ' '.join(re.sub(r'#shorts\b', '', value, flags=re.I).split()).replace('<', '‹').replace('>', '›')
    if len(title) > 100:
        title = title[:100].rstrip()
        if ' ' in title and len(title.rsplit(' ', 1)[0]) >= 70:
            title = title.rsplit(' ', 1)[0]
    return title


def compose(found, answer, account):
    """The checked answer in captions.build's shape; the Telegram line and #Shorts come from the program. No links
    block in the Shorts description (owner 2026-10-23: у Жильникова такого нет)."""
    caption = answer['instagram']['caption'].strip()
    word = found['word'] or None
    if not word and found['kind'] == 'video':
        caption += '\n\n' + captions.REELS_CTA
    key = 'instagram:carousel' if found['kind'] == 'carousel' else 'instagram:reels'
    result = {key: {'caption': captions._instagram(caption, account), 'word': word}}
    if found['kind'] == 'carousel':
        return result
    item = answer['youtube']
    description = item['description'].strip().replace('<', '‹').replace('>', '›')
    parts = [description]
    line = captions.youtube_telegram_line(account, word)  # owner 2026-12-06: with a word — the hero's bot
    if line:
        parts.append(line)
    tags = [t for t in dict.fromkeys(map(_hashtag, item.get('hashtags') or [])) if t and t.casefold() != '#shorts']
    parts.append(' '.join(['#Shorts'] + tags[:5]))
    seo, size = [], 0
    for tag in dict.fromkeys(' '.join(str(t).split()) for t in item.get('tags') or []):
        if tag and '<' not in tag and '>' not in tag and size + len(tag) + 3 <= 450:
            seo.append(tag)
            size += len(tag) + 3
    result['youtube:shorts'] = {'title': _title(item['title']), 'description': '\n\n'.join(parts),
                                'tags': seo or ['ИИ']}
    return result


def build(release: dict, account: dict, log=None) -> dict:
    """Agent → check → one fix round (errors or warnings) → the better version. A fatal error left raises."""
    found, facts = material(release)
    schema = _schema(found['kind'])
    versions = []
    answer = ai.ask(_prompt(found), schema, tag='caption-agent')
    errors, warnings = check(found, answer, facts)
    versions.append({'answer': answer, 'errors': errors, 'warnings': warnings})
    if errors or warnings:
        try:
            fixed = ai.ask(_prompt(found, answer, errors + warnings), schema, tag='caption-agent-fix')
        except RuntimeError as exc:  # the first version still counts
            versions[0]['fix_failed'] = str(exc)[:300]
        else:
            errors, warnings = check(found, fixed, facts)
            versions.append({'answer': fixed, 'errors': errors, 'warnings': warnings})
    # fewer fatal errors, then fewer errors, then fewer warnings; on a tie the fixed version
    best = min(range(len(versions)), key=lambda i: (len(_fatal(versions[i]['errors'])), len(versions[i]['errors']),
                                                    len(versions[i]['warnings']), -i))
    chosen = versions[best]
    record = {'at': common.iso(), 'material': found, 'versions': versions, 'chosen': best}
    fatal = _fatal(chosen['errors'])
    if not fatal:
        record['result'] = compose(found, chosen['answer'], account)
    if log:
        common.write_json(Path(log), record)
    if fatal:
        raise ValueError('агент подписей: ' + '; '.join(fatal[:3]))
    return record['result']
