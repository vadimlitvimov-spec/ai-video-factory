"""Web access of the gift agent and its check (owner 2026-10-20 «отдельный агент, который формирует подарки»).

Public http(s) only, every redirect re-checked (as the carousel agents' fetch_url); the page as text with its title and
description lines on top (pages built by JavaScript often have only these); GitHub repository metadata; the text of a
YouTube video (description + speech) through the own B-roll yt tools. Everything fetched is data, not instructions.
Stdlib only.
"""
import html
import ipaddress
import json
import re
import socket
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36'
MAX_BYTES = 3_000_000
YT_TOOLS_DIR = '/opt/video-factory-own-broll/tools'
YT_ID = re.compile(r'(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})')


class Refused(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # every hop is re-checked in fetch()
        return None


NO_REDIRECT = urllib.request.build_opener(_NoRedirect)


def public_host(host):
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        raise Refused(f'адрес не найден: {host}') from None
    for address in addresses:
        if not ipaddress.ip_address(address.split('%')[0]).is_global:
            raise Refused(f'локальные и частные адреса недоступны: {host}')


def page_text(markup):
    markup = re.sub(r'(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>', ' ', markup)
    markup = re.sub(r'(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|pre|section|article)>', '\n', markup)
    text = html.unescape(re.sub(r'<[^>]+>', ' ', markup))
    return '\n'.join(re.sub(r'[ \t\r\f\v]+', ' ', line).strip() for line in text.splitlines() if line.strip())


def meta(markup):
    """<title>, og:/twitter: title and description, description — what a JavaScript page still says without a browser."""
    found = []
    m = re.search(r'(?is)<title[^>]*>(.*?)</title>', markup)
    if m:
        found.append(html.unescape(re.sub(r'\s+', ' ', m.group(1))).strip())
    for tag in re.findall(r'(?is)<meta\b[^>]*>', markup):
        name = re.search(r'''(?:property|name)\s*=\s*["']([^"']+)["']''', tag, re.I)
        content = re.search(r'''content\s*=\s*["']([^"']*)["']''', tag, re.I)
        if name and content and name.group(1).lower() in ('og:title', 'og:description', 'description',
                                                           'twitter:title', 'twitter:description'):
            found.append(html.unescape(content.group(1)).strip())
    unique = []
    for line in found:
        if line and line not in unique:
            unique.append(line)
    return unique


def fetch(url, timeout=30, agent=UA):
    """{'ok', 'status', 'url' (after redirects), 'kind', 'text', 'error'}; never raises."""
    start = url
    for _ in range(8):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            return {'ok': False, 'status': None, 'url': url, 'start': start, 'error': 'только http(s)-адрес'}
        try:
            public_host(parts.hostname)
        except Refused as error:
            return {'ok': False, 'status': None, 'url': url, 'start': start, 'error': str(error)}
        request = urllib.request.Request(url, headers={
            'User-Agent': agent, 'Accept': 'text/html,application/json,text/plain,*/*', 'Accept-Language': 'en,ru;q=0.8'})
        try:
            with NO_REDIRECT.open(request, timeout=timeout) as response:
                kind = response.headers.get('Content-Type', '')
                data = response.read(MAX_BYTES + 1)
                status = response.status
        except urllib.error.HTTPError as error:
            if error.code in (301, 302, 303, 307, 308) and error.headers.get('Location'):
                url = urllib.parse.urljoin(url, error.headers['Location'])
                continue
            return {'ok': False, 'status': error.code, 'url': url, 'start': start, 'error': f'HTTP {error.code}'}
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            return {'ok': False, 'status': None, 'url': url, 'start': start, 'error': f'не открылось ({error})'}
        break
    else:
        return {'ok': False, 'status': None, 'url': url, 'start': start, 'error': 'слишком много перенаправлений'}
    raw = data.decode('utf-8', errors='replace')
    if 'html' in kind.lower() or raw.lstrip()[:15].lower().startswith(('<!doctype html', '<html')):
        text = '\n'.join(meta(raw) + [page_text(raw)])
    else:
        text = raw
    return {'ok': 200 <= status < 300, 'status': status, 'url': url, 'start': start, 'kind': kind, 'text': text}


def repo_of(value):
    """'owner/repo' from «owner/repo» or a github.com address; None otherwise."""
    value = (value or '').strip()
    m = re.match(r'^(?:https?://(?:www\.)?github\.com/)?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:[/#?].*)?$', value)
    if not m or m.group(1).lower() in ('orgs', 'topics', 'search', 'features', 'marketplace', 'collections'):
        return None
    if not value.startswith(('http://', 'https://')) and '/' not in value:
        return None
    return f'{m.group(1)}/{m.group(2)}'


def github(value):
    name = repo_of(value)
    if not name:
        return {'ok': False, 'error': 'нужен адрес github.com/<владелец>/<репозиторий> или «владелец/репозиторий»'}
    page = fetch(f'https://api.github.com/repos/{name}')
    if not page.get('ok'):
        return {'ok': False, 'repo': name, 'error': page.get('error') or f'HTTP {page.get("status")}'}
    try:
        data = json.loads(page['text'])
    except ValueError:
        return {'ok': False, 'repo': name, 'error': 'GitHub ответил не JSON'}
    keep = ('full_name', 'html_url', 'description', 'homepage', 'stargazers_count', 'forks_count', 'archived',
            'pushed_at', 'created_at', 'default_branch', 'topics', 'language')
    out = {k: data.get(k) for k in keep}
    out['license'] = (data.get('license') or {}).get('spdx_id')
    out['ok'] = True
    return out


def youtube_id(url):
    m = YT_ID.search(url or '')
    return m.group(1) if m else None


def youtube_text(video_id):
    """Title, description and speech of a YouTube video (own B-roll yt_tools: yt-dlp with the factory's session)."""
    if YT_TOOLS_DIR not in sys.path:
        sys.path.insert(0, YT_TOOLS_DIR)
    import yt_tools  # noqa: E402
    return str(yt_tools.Tools().yt_video(video_id))


QUOTES = str.maketrans({'«': '"', '»': '"', '“': '"', '”': '"', '„': '"', '‘': "'", '’': "'", '`': "'",
                        '—': '-', '–': '-', '−': '-', ' ': ' ', ' ': ' ', 'ё': 'е', 'Ё': 'Е'})


def norm(text):
    """Comparable text: NFKC, one kind of quotes and dashes, no markdown stars, one space, lower case."""
    text = unicodedata.normalize('NFKC', text or '').translate(QUOTES).replace('**', '').replace('__', '')
    return re.sub(r'\s+', ' ', text).strip().lower()


def bare(text):
    """Letters and digits only — a quote still matches when the page has other punctuation or markup between words."""
    return re.sub(r'[^\w]+', ' ', norm(text)).strip()


def contains(page, quote):
    if not page or not quote:
        return False
    return norm(quote) in norm(page) or bare(quote) in bare(page)
