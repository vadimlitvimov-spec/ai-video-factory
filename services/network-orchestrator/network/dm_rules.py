"""Hand the code word of every published Instagram post to the instant comment-DM service.

Owner 2026-10-17: «программа GPT лучше, так как отвечает сразу». The webhook service /opt/instagram-comment-dm
sends the gift within seconds and posts «Отправила в директ» under the comment. After each Instagram publication
with a code word the network writes a rule to network-rules.json beside the service config; the service rereads it
on every event, and a manual rule for the same post wins. The network's own polling autoreply is off for Instagram
(config autoreply_instagram: false), so one comment never gets two DMs. The service must already know the account
(its token and webhook); otherwise the caller warns the owner. Stdlib only.
"""
import grp
import json
import os
import re
import urllib.parse
from pathlib import Path

from network import autoreply, common

RULES_FILE = '/etc/instagram-comment-dm/network-rules.json'
SERVICE_CONFIG = '/etc/instagram-comment-dm/config.json'
SERVICE_GROUP = 'instagramdm'
MAX_CHARS = 1000  # Instagram text limit in characters: the 17.10 test DM of 737 characters (~1300 bytes) arrived
LINK = re.compile(r'https?://[^\s<>"«»\[\]`]+')


def _paths():
    config = common.config()
    return Path(config.get('dm_rules_file', RULES_FILE)), Path(config.get('dm_service_config', SERVICE_CONFIG))


def _plain(line):
    line = re.sub(r'\[([^\]]+)\]\((https?://[^)\s]+)\)', r'\1: \2', line.strip())
    line = re.sub(r'^#+\s*', '', line)
    line = re.sub(r'^[-*•]\s+', '— ', line)
    return line.replace('**', '').replace('__', '').replace('`', '')


def links(gift, limit=10):
    """[{title, subtitle, url}] from gift.md: a **bold** title, its first line of text, then the link.

    The DM service shows them as cards with an «Открыть» button after the gift-button tap (Instagram: ≤10 cards)."""
    entries, title, subtitle = [], None, None
    for line in gift.splitlines():
        bold = re.fullmatch(r'\s*(?:[-*•]\s+)?\*\*(.+?)\*\*\s*', line)
        if bold:
            title, subtitle = bold.group(1).strip(), None
            continue
        named = re.search(r'\[([^\]]+)\]\((https?://[^)\s]+)\)', line)
        if named:  # the gift agent's «N. [Название](ссылка) — ярлык» (owner 18.10)
            label = line[named.end():].strip(' —–-:')
            entries.append({'title': named.group(1).strip(), 'subtitle': _plain(label) if label else '',
                            'url': named.group(2)})
            title = subtitle = None
            continue
        found = [match.group().rstrip('.,;!)') for match in LINK.finditer(line)]
        if not found:
            if title and subtitle is None and line.strip() and not line.lstrip().startswith('#'):
                subtitle = _plain(line)
            continue
        for url in found:
            name = title or urllib.parse.urlsplit(url).hostname or url
            entries.append({'title': name, 'subtitle': subtitle or '', 'url': url})
            title = subtitle = None
    return entries[:limit] if limit else entries


def title(gift):
    """The gift's name for «Готово! Материал «…» — ниже»: its first heading, else its first line."""
    lines = [line.strip() for line in gift.splitlines() if line.strip()]
    heading = next((line for line in lines if line.startswith('#')), lines[0] if lines else '')
    # the gift agent's hook «3 проекта, с которыми…, — и все ссылки из карусели.» → «3 проекта, с которыми…»
    heading = re.split(r',?\s+[—–-]\s+и все ссылк', _plain(heading))[0]
    return heading.rstrip(' ,.;:')[:120]


def message(release):
    """gift.md as plain text; too long — titles with links; still too long — links only."""
    gift = autoreply.gift_path(release).read_text(encoding='utf-8')
    if not LINK.search(gift):
        raise ValueError('В out/gift.md нет ссылок')
    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(_plain(line) for line in gift.splitlines())).strip()
    full = 'Привет! 👋\n\n' + text
    if len(full) <= MAX_CHARS:
        return full
    entries = [f"{e['title']}\n{e['url']}" for e in links(gift, limit=None)]
    compact = 'Привет! Вот обещанные ссылки ✨\n\n' + '\n\n'.join(entries)
    if len(compact) <= MAX_CHARS:
        return compact
    return autoreply._gift_message(release)


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f'.{path.name}.{os.getpid()}.partial')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=1) + '\n')
    try:
        os.chown(temp, 0, grp.getgrnam(SERVICE_GROUP).gr_gid)
    except (KeyError, PermissionError):
        pass  # tests and machines without the service
    os.chmod(temp, 0o640)
    os.replace(temp, path)


def _plan_title(release):
    """The gift agent's own name of the material (gift/plan.json → title, owner 2026-10-21) for the bot's «Готово!
    Материал «…» — ниже»; none — the gift's first heading or line, as before."""
    try:
        plan = common.read_json(autoreply.gift_path(release).parents[1] / 'gift' / 'plan.json', {}) or {}
    except ValueError:
        return ''
    return str(plan.get('title') or '').strip()[:120]


def register(publication, release, account):
    """Add or replace the rule for this post; {'ok': False, 'reason'} when the service cannot answer it."""
    rules_file, service_config = _paths()
    ig = (account.get('platforms') or {}).get('instagram') or {}
    account_id = str(ig.get('user_id') or '')
    name = ig.get('username') or account.get('nick') or account.get('id')
    if not account_id:
        return {'ok': False, 'reason': 'в карточке нет user_id Instagram'}
    if not publication.get('word') or not publication.get('remote_id'):
        return {'ok': False, 'reason': 'у публикации нет кодового слова или id поста'}
    service = common.read_json(service_config, None)
    if not isinstance(service, dict):
        return {'ok': False, 'reason': 'программа автодиректа не найдена на сервере'}
    known = {str(a.get('id')) for a in service.get('accounts') or [] if isinstance(a, dict)}
    if account_id not in known:
        return {'ok': False, 'reason': f'аккаунт @{name} не подключён к программе автодиректа'}
    rule = {'account_id': account_id, 'media_id': str(publication['remote_id']),
            'post_url': publication.get('permalink'), 'keyword': publication['word'], 'reply': message(release),
            'links': links(autoreply.gift_path(release).read_text(encoding='utf-8')),
            # owner 2026-10-18: the gift is delivered whole in the Telegram bot (no 1000-character limit there)
            'gift': autoreply.gift_path(release).read_text(encoding='utf-8').strip(),
            'title': _plan_title(release) or title(autoreply.gift_path(release).read_text(encoding='utf-8')),
            'release_id': release['id'], 'publication_id': publication['id'], 'added_at': common.iso()}
    with common.lock('dm-rules', wait=True):
        data = common.read_json(rules_file, {}) or {}
        rules = [r for r in data.get('rules') or [] if isinstance(r, dict) and r.get('media_id') != rule['media_id']]
        _write(rules_file, {'version': 1, 'rules': rules + [rule]})
    return {'ok': True, 'media_id': rule['media_id'], 'keyword': rule['keyword'], 'chars': len(rule['reply'])}
