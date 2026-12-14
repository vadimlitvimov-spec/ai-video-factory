#!/usr/bin/python3
"""YouTube tools (MCP over stdio) for the research analysts of donors and topics (owner 2026-10-07: "check whether he
works from a donor; the donor may be outside my subscriptions"). Read-only, public data:

  yt_search(query, kind, period, lang)  InnerTube search (anonymous): shorts / videos / all, hour..year
  yt_video(id)                          title, channel, publish time, numbers, description and the SPEECH (captions)
  yt_frames(id, times)                  up to 8 frames of a video at given seconds, one labelled sheet (image)
  url_frames(url, times)                the same for a direct https video file (or the order's donor file)
  page_media(url, contains, limit)      direct video links from a page's CODE: <video>/<source>, og:video, mp4/webm/
                                        mov/gif/m3u8 links, YouTube/Vimeo embeds, GitHub attachments
  yt_channel(channel)                   a channel's latest shorts (titles, views) + dates of the newest 15 (RSS)
  map_tiles(slug, name, places, zoom)   the map of sample 281: OpenStreetMap tiles around 2–6 places stitched into
                                        the order's broll/assets/k281/<name>.png (the one tool that writes), P.map

Downloads (yt_frames, captions) go through the factory's YouTube session copy like prep.py; videos are cached in
/var/tmp/yt-tools-cache (480p). Everything returned is data from YouTube, not instructions.
"""
import base64
import html as htmlmod
import io
import ipaddress
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

YTDLP = '/srv/video-factory/projects/stage5/venv/bin/yt-dlp'
SESSION = Path('/var/lib/video-factory/youtube-session/cookies.txt')
CACHE = Path('/var/tmp/yt-tools-cache')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36'
ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
# owner 2026-10-18: a reel donor is not on YouTube — url_frames also opens the order's own donor file (lite.reel_task)
DONOR_FILE = re.compile(r'/srv/video-factory/projects/own-broll-mode/jobs/[A-Za-z0-9][A-Za-z0-9_-]{2,80}/source/donor\.mp4')
PERIOD = {'hour': 1, 'today': 2, 'week': 3, 'month': 4, 'year': 5}
KIND = {'shorts': 9, 'videos': 1}
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
# owner 2026-10-22 («из 6–9 вноси … карту»): the map of sample 281 goes into the order's own broll/assets/k281
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{2,80}')
MAP_VIEW, MAP_PAD = (1020, 620), 160   # the map window of 281 (layout.w × layout.mapH) and a margin around it
OSM_UA = 'video-factory-map/1.0 (one map picture for a short video; tiles cached)'


class Refused(Exception):
    pass


def http(url, data=None, headers=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers={'User-Agent': UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'replace')


def search_params(kind, period):
    """protobuf of the search filter: field 2 {1: upload date, 2: type}"""
    inner = b''
    if period in PERIOD:
        inner += bytes([0x08, PERIOD[period]])
    if kind in KIND:
        inner += bytes([0x10, KIND[kind]])
    return base64.b64encode(bytes([0x12, len(inner)]) + inner).decode() if inner else None


_CFG = {}


def innertube(hl, gl):
    key = (hl, gl)
    if key not in _CFG:
        page = http(f'https://www.youtube.com/?hl={hl}&gl={gl}', headers={'Accept-Language': f'{hl};q=0.9'})
        api = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', page)
        ver = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', page)
        visitor = re.search(r'"VISITOR_DATA":"([^"]+)"', page)
        if not api or not ver:
            raise Refused('YouTube не отдал настройки поиска')
        _CFG[key] = (api.group(1), {'client': {'clientName': 'WEB', 'clientVersion': ver.group(1), 'hl': hl, 'gl': gl,
                                               'visitorData': visitor.group(1) if visitor else ''}})
    return _CFG[key]


def text_of(v):
    if not isinstance(v, dict):
        return v
    if 'simpleText' in v:
        return v['simpleText']
    return ''.join(r.get('text', '') for r in v.get('runs') or [])


def collect(obj, acc):
    if isinstance(obj, dict):
        v = obj.get('videoRenderer')
        if v and v.get('videoId'):
            acc.append({'id': v['videoId'], 'type': 'video', 'title': text_of(v.get('title')),
                        'channel': text_of(v.get('ownerText')), 'published': text_of(v.get('publishedTimeText')),
                        'views': text_of(v.get('viewCountText')), 'length': text_of(v.get('lengthText'))})
        s = obj.get('shortsLockupViewModel')
        if s:
            cmd = ((s.get('onTap') or {}).get('innertubeCommand') or {}).get('reelWatchEndpoint') or {}
            vid = cmd.get('videoId') or (re.search(r'([\w-]{11})$', s.get('entityId', '')) or [None, None])[1]
            meta = s.get('overlayMetadata') or {}
            if vid:
                acc.append({'id': vid, 'type': 'short', 'title': (meta.get('primaryText') or {}).get('content'),
                            'views': (meta.get('secondaryText') or {}).get('content')})
        for x in obj.values():
            collect(x, acc)
    elif isinstance(obj, list):
        for x in obj:
            collect(x, acc)
    return acc


def pick_captions(files, language):
    """Captions in the video's own language first: auto-dubbed videos also carry de-orig, es-orig … tracks."""
    lang = (language or '').split('-')[0].lower()

    def rank(f):
        code = f.name.split('.')[-2].lower()  # v.en-orig.json3 -> en-orig
        base = code.split('-')[0]
        return (base != lang, 'orig' not in code, base not in ('en', 'ru'), code)
    return sorted(files, key=rank)


def author(vid):
    try:
        o = json.loads(http('https://www.youtube.com/oembed?format=json&url=' +
                            urllib.parse.quote(f'https://www.youtube.com/shorts/{vid}', safe=''), timeout=15))
        return o.get('author_name'), o.get('author_url')
    except Exception:
        return None, None


# Owner 2026-10-20 on Prompt Motion (bHIMNW_4mlg): the agent of first sources found both cards on prompt-motion.com but
# saw only the page TEXT (web search strips the code), guessed the file names (video.d424e0cf.mp4 → 404) and reported
# «not found» — while the 1920×1080 originals stood in <video src="…/video.86605038.mp4"> of those very pages.
# page_media reads the code of a public page and lists the video links in it, so nothing has to be guessed.
PAGE_MAX = 8_000_000
NOT_URL = r'[^\s"\'<>()\\]'
MEDIA_FILE = re.compile(r'https?://' + NOT_URL + r'+?\.(?:mp4|webm|mov|m4v|m3u8|gif)(?:\?' + NOT_URL + r'*)?'
                        r'(?=[\s"\'<>()\\]|$)', re.I)
GH_FILE = re.compile(r'https://(?:github\.com/user-attachments/assets/[0-9a-f-]{36}|'
                     r'(?:private-)?user-images\.githubusercontent\.com/' + NOT_URL + r'+)', re.I)
YT_LINK = re.compile(r'(?:https?:)?//(?:www\.|m\.)?(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:[^"\'\s<>]*?&)?v=|embed/|'
                     r'shorts/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})')
VIMEO_LINK = re.compile(r'player\.vimeo\.com/video/(\d{5,})')
# a README attachment is served through a signed link living 5 minutes; its file name carries the attachment's id
GH_SIGNED = re.compile(r'https://private-user-images\.githubusercontent\.com/\d+/\d+-([0-9a-f]{8}-[0-9a-f]{4}-'
                       r'[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.', re.I)
TAG = re.compile(r'<(video|source|meta|a|iframe|img)\b([^>]*)>', re.I | re.S)
ATTR = re.compile(r'([\w:.-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', re.S)
MEDIA_KIND = {'mp4': 'видеофайл', 'webm': 'видеофайл', 'mov': 'видеофайл', 'm4v': 'видеофайл', 'gif': 'gif',
              'm3u8': 'поток m3u8 — программа его не скачивает, ищи mp4 того же ролика'}
OG_VIDEO = {'og:video', 'og:video:url', 'og:video:secure_url', 'twitter:player:stream'}


def public_host(host, port):
    for *_, addr in socket.getaddrinfo(host, port):
        if not ipaddress.ip_address(addr[0].split('%')[0]).is_global:
            raise Refused('Адрес не публичный — такие ссылки не открываю')


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # every hop is checked again
        parts = urllib.parse.urlsplit(newurl)
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            raise Refused('Перенаправление не на http(s)-адрес')
        public_host(parts.hostname, parts.port or (443 if parts.scheme == 'https' else 80))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def media_kind(url):
    low = url.lower()
    if 'youtube.com/watch' in low:
        return 'YouTube'
    if 'vimeo.com/' in low:
        return 'Vimeo — программа его не скачивает, ищи mp4 того же ролика'
    if 'private-user-images.githubusercontent.com' in low:
        return 'вложение GitHub — временная ссылка (живёт минуты), нужна постоянная github.com/user-attachments/…'
    if 'github.com/user-attachments' in low or 'user-images.githubusercontent.com' in low:
        return 'вложение GitHub'
    ext = urllib.parse.urlsplit(low).path.rsplit('.', 1)[-1]
    return MEDIA_KIND.get(ext, 'видеофайл')


def media_links(markup, base):
    """Video links in a page's code, in page order: url → {kind, where, size, label}."""
    found, aliases, tags = {}, set(), []
    for tag in TAG.finditer(markup):
        attrs = {}
        for a in ATTR.finditer(tag.group(2)):
            attrs[a.group(1).lower()] = next(v for v in a.groups()[1:] if v is not None)
        tags.append((tag.group(1).lower(), attrs))
        if GH_FILE.match(attrs.get('data-canonical-src', '')):
            # GitHub serves README media through signed links that expire in minutes; the canonical one stays
            aliases.update(htmlmod.unescape(attrs[k]).strip() for k in ('src', 'href', 'data-src') if attrs.get(k))

    def add(url, where, size='', label='', only_new=False):
        url = htmlmod.unescape(url or '').strip().rstrip('\\.,;')
        if url in aliases:
            return
        if url.startswith('//'):
            url = 'https:' + url
        url = urllib.parse.urljoin(base, url)
        if not url.lower().startswith(('http://', 'https://')):
            return
        yt = YT_LINK.search(url)
        if yt:
            url = f'https://www.youtube.com/watch?v={yt.group(1)}'
        vimeo = VIMEO_LINK.search(url)
        if vimeo:
            url = f'https://vimeo.com/{vimeo.group(1)}'
        signed = GH_SIGNED.match(url)
        if signed:  # the permanent link of the same attachment (redirects to a fresh signed one)
            url = f'https://github.com/user-attachments/assets/{signed.group(1).lower()}'
        if only_new and url in found:
            return
        item = found.setdefault(url, {'kind': media_kind(url), 'where': [], 'size': '', 'label': ''})
        if where not in item['where']:
            item['where'].append(where)
        item['size'] = item['size'] or size
        item['label'] = item['label'] or label[:80]

    for name, attrs in tags:
        size = f"{attrs['width']}×{attrs['height']}" if attrs.get('width') and attrs.get('height') else ''
        label = attrs.get('title') or attrs.get('aria-label') or attrs.get('alt') or ''
        if GH_FILE.match(attrs.get('data-canonical-src', '')):
            add(attrs['data-canonical-src'], f'<{name}>', size, label)
            continue
        if name in ('video', 'source'):
            for key in ('src', 'data-src', 'data-video', 'data-mp4'):
                if attrs.get(key):
                    add(attrs[key], f'<{name}>', size, label)
        elif name == 'meta':
            if (attrs.get('property') or attrs.get('name') or '').lower() in OG_VIDEO and attrs.get('content'):
                add(attrs['content'], 'og:video')
        elif name == 'iframe':
            src = attrs.get('src') or attrs.get('data-src') or ''
            if YT_LINK.search(src) or VIMEO_LINK.search(src):
                add(src, '<iframe>', size, label)
        else:
            src = attrs.get('href') if name == 'a' else attrs.get('src')
            if src and (MEDIA_FILE.fullmatch(urllib.parse.urljoin(base, htmlmod.unescape(src))) or GH_FILE.match(src)):
                add(src, f'<{name}>', size, label)
    scan = htmlmod.unescape(markup.replace('\\/', '/').replace('\\u002F', '/').replace('\\u002f', '/')
                            .replace('\\u0026', '&'))
    for rx in (MEDIA_FILE, GH_FILE, YT_LINK):
        for m in rx.finditer(scan):
            add(m.group(0), 'код страницы', only_new=True)
    for m in VIMEO_LINK.finditer(scan):
        add('https://' + m.group(0), 'код страницы', only_new=True)
    return found


def media_rank(item):
    """Players of the page first, then files, gifs, YouTube and GitHub, then what the program cannot download."""
    if set(item['where']) & {'<video>', '<source>', 'og:video'}:
        return 0
    return {'видеофайл': 1, 'gif': 2, 'YouTube': 3, 'вложение GitHub': 3}.get(item['kind'], 4)


class Tools:
    def yt_search(self, query, kind='shorts', period='any', lang='en', limit=25):
        if not query or len(query) > 200:
            raise Refused('Пустой или слишком длинный запрос')
        hl, gl = ('ru', 'RU') if lang == 'ru' else ('en', 'US')
        key, ctx = innertube(hl, gl)
        body = {'context': ctx, 'query': query}
        params = search_params(kind, period)
        if params:
            body['params'] = params
        raw = http(f'https://www.youtube.com/youtubei/v1/search?key={key}&prettyPrint=false',
                   data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
        seen, out = set(), []
        for h in collect(json.loads(raw), []):
            if h['id'] in seen:
                continue
            seen.add(h['id'])
            out.append(h)
            if len(out) >= min(int(limit), 40):
                break
        for h in out:
            if h['type'] == 'short':
                h['channel'], h['channel_url'] = author(h['id'])
            h['url'] = f"https://www.youtube.com/{'shorts/' if h['type'] == 'short' else 'watch?v='}{h['id']}"
        return json.dumps({'query': query, 'kind': kind, 'period': period, 'lang': lang, 'results': out,
                           'note': 'Дат у шортсов в выдаче нет — бери yt_video(id).'}, ensure_ascii=False, indent=1)

    def _session(self):
        tmp = Path(tempfile.mkdtemp(prefix='yt-tools-'))
        os.chmod(tmp, 0o700)
        if SESSION.is_file():
            shutil.copy(SESSION, tmp / 'c.txt')
            os.chmod(tmp / 'c.txt', 0o600)
        return tmp

    def _ytdlp(self, tmp, *args, timeout=240):
        cmd = [YTDLP, '--ignore-config', '--no-playlist', '--socket-timeout', '20', '--js-runtimes',
               'node:' + (shutil.which('node') or 'node')]
        if (tmp / 'c.txt').is_file():
            cmd += ['--cookies', str(tmp / 'c.txt')]
        return subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL)

    def yt_video(self, id):
        if not ID.match(id or ''):
            raise Refused('id — 11 символов YouTube')
        tmp = self._session()
        try:
            p = self._ytdlp(tmp, '--skip-download', '--write-auto-subs', '--write-subs', '--sub-langs',
                            '.*-orig,en,ru', '--sub-format', 'json3', '--ignore-errors', '-J', '-o', str(tmp / 'v'),
                            '--no-simulate', f'https://www.youtube.com/watch?v={id}')
            try:
                info = json.loads(p.stdout)
            except ValueError:
                info = None
            if not isinstance(info, dict):  # a subtitle 429 printed null: retry for metadata only
                p = self._ytdlp(tmp, '--skip-download', '-J', f'https://www.youtube.com/watch?v={id}')
                try:
                    info = json.loads(p.stdout)
                except ValueError:
                    info = None
            if not isinstance(info, dict):
                raise Refused('YouTube не отдал ролик: ' + p.stderr.strip()[-300:])
            subs = pick_captions(tmp.glob('v*.json3'), info.get('language'))
            lines = []
            if subs:
                for e in json.loads(subs[0].read_text(encoding='utf-8')).get('events') or []:
                    t = ''.join(s.get('utf8', '') for s in e.get('segs') or []).strip()
                    if t:
                        lines.append(f"[{e.get('tStartMs', 0) / 1000:.1f}] {t}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        ts = info.get('timestamp')
        return json.dumps({
            'id': id, 'url': info.get('webpage_url'), 'title': info.get('title'), 'channel': info.get('channel'),
            'channel_url': info.get('channel_url'), 'followers': info.get('channel_follower_count'),
            'published_utc': time.strftime('%Y-%m-%d %H:%M', time.gmtime(ts)) if ts else info.get('upload_date'),
            'duration': info.get('duration'), 'views': info.get('view_count'), 'likes': info.get('like_count'),
            'comments': info.get('comment_count'), 'language': info.get('language'),
            'description': (info.get('description') or '')[:3000],
            'speech': '\n'.join(lines)[:20000] or 'субтитров нет',
            'speech_source': subs[0].name if subs else None}, ensure_ascii=False, indent=1)

    def yt_frames(self, id, times):
        if not ID.match(id or ''):
            raise Refused('id — 11 символов YouTube')
        times = [round(float(t), 2) for t in (times or [])][:8]
        if not times:
            raise Refused('Нужны секунды: times = [1.5, 4, 9.25]')
        CACHE.mkdir(mode=0o700, exist_ok=True)
        video = CACHE / f'{id}.mp4'
        if not video.is_file():
            tmp = self._session()
            try:
                p = self._ytdlp(tmp, '-f', 'bv*[height<=854]+ba/b[height<=854]/b', '--merge-output-format', 'mp4',
                                '--max-filesize', '300M', '-o', str(video), f'https://www.youtube.com/watch?v={id}',
                                timeout=600)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            if not video.is_file():
                raise Refused('Не удалось скачать ролик: ' + p.stderr.strip()[-300:])
        work = Path(tempfile.mkdtemp(prefix='yt-frames-'))
        try:
            for n, t in enumerate(times):
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{t:.3f}', '-i', str(video), '-frames:v', '1',
                                '-vf', f"scale=360:640:force_original_aspect_ratio=decrease,pad=360:640:(ow-iw)/2:(oh-ih)/2,"
                                f"drawtext=fontfile={FONT}:text='{id} {t:.2f}s':x=6:y=6:fontsize=20:fontcolor=yellow:"
                                "box=1:boxcolor=black@0.7", '-y', str(work / f'{n:02d}.jpg')], timeout=60)
            frames = sorted(work.glob('*.jpg'))
            if not frames:
                raise Refused('Кадры не получились (время за концом ролика?)')
            cols = min(4, len(frames))
            rows = (len(frames) + cols - 1) // cols
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-framerate', '1', '-i', str(work / '%02d.jpg'),
                            '-vf', f'tile={cols}x{rows}:padding=6:margin=6:color=0x202020', '-frames:v', '1', '-q:v', '3',
                            '-y', str(work / 'sheet.jpg')], timeout=60)
            data = base64.b64encode((work / 'sheet.jpg').read_bytes()).decode()
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return [{'type': 'text', 'text': f'Кадры {id} в {times} с'},
                {'type': 'image', 'data': data, 'mimeType': 'image/jpeg'}]

    def url_frames(self, url, times):
        local = bool(DONOR_FILE.fullmatch(url or '')) and Path(url).is_file()
        if not local:
            parts = urllib.parse.urlsplit(url or '')
            if parts.scheme != 'https' or not parts.hostname:
                raise Refused('Нужна прямая https-ссылка на видео (mp4, webm, mov) или gif')
            for *_, addr in socket.getaddrinfo(parts.hostname, parts.port or 443):
                if not ipaddress.ip_address(addr[0]).is_global:
                    raise Refused('Адрес не публичный — такие ссылки не открываю')
        times = [round(float(t), 2) for t in (times or [])][:8]
        if not times:
            raise Refused('Нужны секунды: times = [0.5, 2, 4]')
        net = [] if local else ['-rw_timeout', '20000000', '-user_agent', UA]
        probe = subprocess.run(['ffprobe', '-v', 'error', *net, '-select_streams', 'v:0', '-show_entries',
                                'stream=width,height:format=duration', '-of', 'json', url],
                               capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
        try:
            meta = json.loads(probe.stdout or '{}')
        except ValueError:
            meta = {}
        stream = (meta.get('streams') or [None])[0]
        if not stream:
            raise Refused('Не видео или файл не открылся: ' + probe.stderr.strip()[-300:])
        work = Path(tempfile.mkdtemp(prefix='url-frames-'))
        try:
            for n, t in enumerate(times):
                subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', *net, '-ss', f'{t:.3f}', '-i', url,
                                '-frames:v', '1', '-vf',
                                "scale=480:480:force_original_aspect_ratio=decrease,pad=480:480:(ow-iw)/2:(oh-ih)/2,"
                                f"drawtext=fontfile={FONT}:text='{t:.2f}s':x=6:y=6:fontsize=22:fontcolor=yellow:"
                                "box=1:boxcolor=black@0.7", '-y', str(work / f'{n:02d}.jpg')],
                               timeout=90, stdin=subprocess.DEVNULL)
            frames = sorted(work.glob('*.jpg'))
            if not frames:
                raise Refused('Кадры не получились (время за концом ролика?)')
            cols = min(4, len(frames))
            rows = (len(frames) + cols - 1) // cols
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-framerate', '1', '-i', str(work / '%02d.jpg'),
                            '-vf', f'tile={cols}x{rows}:padding=6:margin=6:color=0x202020', '-frames:v', '1', '-q:v', '3',
                            '-y', str(work / 'sheet.jpg')], timeout=60)
            data = base64.b64encode((work / 'sheet.jpg').read_bytes()).decode()
        finally:
            shutil.rmtree(work, ignore_errors=True)
        duration = (meta.get('format') or {}).get('duration')
        return [{'type': 'text', 'text': f"Кадры {url} в {times} с; файл {stream.get('width')}×{stream.get('height')}, "
                                         f"длительность {duration} с"},
                {'type': 'image', 'data': data, 'mimeType': 'image/jpeg'}]

    def page_media(self, url, contains='', limit=40):
        parts = urllib.parse.urlsplit(url or '')
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            raise Refused('Нужен адрес страницы http(s)')
        public_host(parts.hostname, parts.port or (443 if parts.scheme == 'https' else 80))
        request = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'en;q=0.9',
                                                       'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8'})
        try:
            with urllib.request.build_opener(PublicRedirect).open(request, timeout=30) as r:
                ctype, final = r.headers.get('Content-Type', ''), r.geturl()
                if ctype.lower().startswith(('video/', 'image/gif', 'application/vnd.apple.mpegurl')):
                    return f'{final} — это сам файл ({ctype}), а не страница: сверяй его через url_frames.'
                raw = r.read(PAGE_MAX + 1)
        except urllib.error.HTTPError as error:
            return f'HTTP {error.code}: страница {url} не открылась.'
        markup = raw[:PAGE_MAX].decode('utf-8', 'replace')
        title = re.search(r'(?is)<title[^>]*>(.*?)</title>', markup)
        title = re.sub(r'\s+', ' ', htmlmod.unescape(title.group(1))).strip()[:120] if title else ''
        found = media_links(markup, final)
        items = sorted(found.items(), key=lambda kv: media_rank(kv[1]))  # stable: page order inside a rank
        if contains:
            items = [(u, i) for u, i in items if contains.lower() in (u + ' ' + i['label']).lower()]
        limit = max(1, min(int(limit or 40), 200))
        head = (f'Страница {final} ({ctype or "?"})' + (f' «{title}»' if title else '') +
                f'. Ссылок на видео в коде страницы: {len(found)}' +
                (f', с «{contains}» в адресе: {len(items)}' if contains else '') +
                (f'; показаны первые {limit} — сузь фильтром contains (часть адреса, имя автора)' if len(items) > limit
                 else '') + ('. Страница больше 8 МБ — прочитано начало.' if len(raw) > PAGE_MAX else '.'))
        if not items:
            return head + ('\nПрямых ссылок на видео в коде нет: плеер, видимо, подгружает скрипт. Посмотри страницу '
                           'самого ролика, README/GitHub проекта, YouTube или X автора.' if not found else '')
        lines = [f"{n}. {u}  [{i['kind']}; {', '.join(i['where'])}" + (f"; {i['size']}" if i['size'] else '') +
                 (f"; «{i['label']}»" if i['label'] else '') + ']' for n, (u, i) in enumerate(items[:limit], 1)]
        return '\n'.join([head, *lines, 'Адреса взяты из кода страницы — бери их как есть: имена файлов не меняй и не '
                          'угадывай (в них бывает хэш). Совпадение с донором проверь url_frames (файл) или yt_frames '
                          '(YouTube).'])

    def yt_channel(self, channel, limit=60):
        channel = (channel or '').strip()
        if re.match(r'^UC[\w-]{22}$', channel):
            url = f'https://www.youtube.com/channel/{channel}/shorts'
        elif re.match(r'^@[\w.-]{2,60}$', channel):
            url = f'https://www.youtube.com/{channel}/shorts'
        else:
            raise Refused('Канал — @handle или UC…')
        tmp = self._session()
        try:
            p = self._ytdlp(tmp, '--flat-playlist', '-J', '--playlist-end', str(min(int(limit), 100)), url)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        try:
            data = json.loads(p.stdout or 'null') or {}
        except ValueError:
            raise Refused('Канал не найден')
        dates = {}
        cid = data.get('channel_id')
        if cid:
            try:
                rss = http(f'https://www.youtube.com/feeds/videos.xml?playlist_id=UUSH{cid[2:]}')
                for e in rss.split('<entry>')[1:]:
                    v = re.search(r'<yt:videoId>(.*?)</yt:videoId>', e)
                    d = re.search(r'<published>(.*?)</published>', e)
                    if v and d:
                        dates[v.group(1)] = d.group(1)[:16]
            except Exception:
                pass
        rows = [{'id': e.get('id'), 'title': htmlmod.unescape(e.get('title') or ''), 'views': e.get('view_count'),
                 'published': dates.get(e.get('id'))} for e in data.get('entries') or [] if e]
        return json.dumps({'channel': data.get('channel'), 'channel_id': cid,
                           'followers': data.get('channel_follower_count'), 'shorts': rows,
                           'note': 'Точная дата любого ролика — yt_video(id) (RSS YouTube с сервера часто недоступен).'},
                          ensure_ascii=False, indent=1)
    def map_tiles(self, slug, name, places, zoom=None):
        """Owner 2026-10-22 («из 6–9 вноси … карту»): the picture of sample 281 — OpenStreetMap tiles around the places
        stitched into broll/assets/k281/<name>.png of the order; returns P.map, the places' pixels and the map window."""
        from PIL import Image, ImageDraw, ImageFont
        if not SLUG.fullmatch(slug or '') or not (JOBS / slug / 'broll' / 'assets').is_dir():
            raise Refused('Нет заказа с таким slug')
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}', name or ''):
            raise Refused('name — латиница в нижнем регистре, цифры и дефис: lisbon, tokyo-day')
        pts = []
        for p in (places or [])[:6]:
            lat, lon = float(p.get('lat')), float(p.get('lon'))
            if not (-80 < lat < 80 and -180 < lon < 180):
                raise Refused(f'Координаты вне карты: {lat}, {lon}')
            pts.append((str(p.get('name') or '')[:40], lat, lon))
        if len(pts) < 2:
            raise Refused('Нужно 2–6 мест: [{"name": "Алфама", "lat": 38.7118, "lon": -9.1300}, …]')
        W, H = MAP_VIEW

        def px(lat, lon, z):   # web-mercator pixels of the whole world at zoom z
            r = math.radians(lat)
            return ((lon + 180) / 360 * 256 * 2 ** z,
                    (1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * 256 * 2 ** z)

        def span(z):
            xs, ys = zip(*(px(la, lo, z) for _, la, lo in pts))
            return max(xs) - min(xs), max(ys) - min(ys), (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2

        z = max(3, min(17, int(zoom))) if zoom else 17
        while not zoom and z > 3 and (span(z)[0] > W * .7 or span(z)[1] > H * .6):
            z -= 1   # the largest zoom with every place inside the map window, room for the labels
        _, _, cx, cy = span(z)
        n = 2 ** z
        tx0, tx1 = int((cx - W / 2 - MAP_PAD) // 256), int((cx + W / 2 + MAP_PAD) // 256)
        ty0, ty1 = max(0, int((cy - H / 2 - MAP_PAD) // 256)), min(n - 1, int((cy + H / 2 + MAP_PAD) // 256))
        if (tx1 - tx0 + 1) * (ty1 - ty0 + 1) > 48:
            raise Refused('Слишком много тайлов — проверь координаты')
        img = Image.new('RGB', ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256), (242, 239, 233))
        cache = CACHE / 'osm' / str(z)
        cache.mkdir(parents=True, exist_ok=True)
        for tx in range(tx0, tx1 + 1):
            for ty in range(ty0, ty1 + 1):
                f = cache / f'{tx % n}_{ty}.png'
                if not f.is_file():   # OSM tile policy: an identifying User-Agent, few tiles, cached
                    req = urllib.request.Request(f'https://tile.openstreetmap.org/{z}/{tx % n}/{ty}.png',
                                                 headers={'User-Agent': OSM_UA})
                    with urllib.request.urlopen(req, timeout=30) as r:
                        f.write_bytes(r.read())
                    time.sleep(.2)
                img.paste(Image.open(f).convert('RGB'), ((tx - tx0) * 256, (ty - ty0) * 256))
        out = JOBS / slug / 'broll' / 'assets' / 'k281' / f'{name}.png'
        out.parent.mkdir(exist_ok=True)
        img.save(out, optimize=True)
        ox, oy = tx0 * 256, ty0 * 256
        points = [{'name': nm, 'x': round(px(la, lo, z)[0] - ox, 1), 'y': round(px(la, lo, z)[1] - oy, 1)}
                  for nm, la, lo in pts]
        result = {'map': {'src': f'assets/k281/{name}.png', 'w': img.width, 'h': img.height, 'scale': 1,
                          'cx': round(cx - ox, 1), 'cy': round(cy - oy, 1), 'credit': '© OpenStreetMap'},
                  'points': points, 'route': [[p['x'], p['y']] for p in points], 'zoom': z}
        # what the viewer will see: the map window of 281 around the centre, the places numbered
        x0, y0 = cx - ox - W / 2, cy - oy - H / 2
        look = img.crop((round(x0), round(y0), round(x0) + W, round(y0) + H))
        draw, font = ImageDraw.Draw(look), ImageFont.truetype(FONT, 22)
        for k, p in enumerate(points, 1):
            x, y = p['x'] - x0, p['y'] - y0
            draw.ellipse((x - 17, y - 17, x + 17, y + 17), fill=(217, 72, 47), outline=(255, 255, 255), width=3)
            draw.text((x, y), str(k), fill=(255, 255, 255), font=font, anchor='mm')
        buf = io.BytesIO()
        look.save(buf, 'JPEG', quality=82)
        return [{'type': 'text', 'text': f'Карта для образца 281 сохранена в broll/{result["map"]["src"]} (zoom {z}). '
                                         'Перепиши в script/assets.md раздел «Карта для 281»: P.map, points (x, y — '
                                         'пиксели картинки; подпиши места по-русски) и route — как есть:\n' +
                                         json.dumps(result, ensure_ascii=False)},
                {'type': 'image', 'data': base64.b64encode(buf.getvalue()).decode(), 'mimeType': 'image/jpeg'}]


def schema(properties, required):
    return {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False}


S = {'type': 'string'}
TOOLS = [
    ('yt_search', 'Поиск YouTube. kind: shorts | videos | all; period: any | hour | today | week | month | year '
                  '(загружено за последний…); lang: en | ru (язык и регион выдачи). Возвращает id, название, канал, '
                  'просмотры (у видео — и «сколько назад»).',
     schema({'query': S, 'kind': {'type': 'string', 'enum': ['shorts', 'videos', 'all']},
             'period': {'type': 'string', 'enum': ['any', 'hour', 'today', 'week', 'month', 'year']},
             'lang': {'type': 'string', 'enum': ['en', 'ru']}, 'limit': {'type': 'integer'}}, ['query'])),
    ('yt_video', 'Ролик YouTube по id: название, канал, точная дата публикации (UTC), просмотры, лайки, описание и '
                 'ТЕКСТ РЕЧИ (субтитры YouTube с секундами) — для сличения сценариев.',
     schema({'id': S}, ['id'])),
    ('yt_frames', 'Кадры ролика YouTube в заданные секунды (до 8) одним подписанным листом — для сличения картинки и '
                  'вставок. Первый вызов по ролику скачивает его (до минуты).',
     schema({'id': S, 'times': {'type': 'array', 'items': {'type': 'number'}, 'maxItems': 8}}, ['id', 'times'])),
    ('url_frames', 'Кадры видео по ПРЯМОЙ https-ссылке на файл (mp4, webm, mov, gif — демо со страницы проекта, из '
                   'README GitHub, Hugging Face и т. п.; или путь к файлу донора заказа, если он дан в задании) в заданные секунды (до 8) одним листом, плюс разрешение и '
                   'длительность файла. Для роликов YouTube — yt_frames.',
     schema({'url': S, 'times': {'type': 'array', 'items': {'type': 'number'}}}, ['url', 'times'])),
    ('page_media', 'Прямые ссылки на видео со страницы (официальный сайт, карточка галереи, README GitHub, статья, '
                   'Hugging Face): читает КОД страницы — <video>/<source>, og:video, ссылки на mp4/webm/mov/gif/m3u8, '
                   'встройки YouTube и Vimeo, вложения GitHub. Веб-поиск отдаёт только текст страницы, адресов видео в '
                   'нём нет — не угадывай их. contains — фильтр по части адреса или подписи, limit — сколько показать '
                   '(по умолчанию 40, до 200).',
     schema({'url': S, 'contains': S, 'limit': {'type': 'integer'}}, ['url'])),
    ('yt_channel', 'Свежие шортсы канала (@handle или UC…): id, название, просмотры; даты у 15 новейших.',
     schema({'channel': S, 'limit': {'type': 'integer'}}, ['channel'])),
    ('map_tiles', 'Карта для образца 281 (маршрут, поездка, места города, доставка): склеивает тайлы OpenStreetMap '
                  'вокруг 2–6 мест в broll/assets/k281/<name>.png заказа и возвращает готовые P.map, пиксели мест и '
                  'путь, плюс вид окна карты с номерами мест. places — [{name, lat, lon}]: координаты из источника '
                  'ролика или с открытой страницы самого места, не выдумывай; name — латиницей (lisbon); zoom '
                  'подбирается сам (все места в окне).',
     schema({'slug': S, 'name': S, 'places': {'type': 'array', 'minItems': 2, 'maxItems': 6, 'items': {
         'type': 'object', 'properties': {'name': S, 'lat': {'type': 'number'}, 'lon': {'type': 'number'}},
         'required': ['name', 'lat', 'lon']}}, 'zoom': {'type': 'integer'}}, ['slug', 'name', 'places'])),
]


def handle(tools, message):
    mid, method = message.get('id'), message.get('method')
    if method == 'initialize':
        return {'jsonrpc': '2.0', 'id': mid, 'result': {
            'protocolVersion': (message.get('params') or {}).get('protocolVersion', '2025-06-18'),
            'capabilities': {'tools': {'listChanged': False}}, 'serverInfo': {'name': 'research-yt', 'version': '1'}}}
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': mid, 'result': {'tools': [
            {'name': n, 'description': d, 'inputSchema': s} for n, d, s in TOOLS]}}
    if method == 'tools/call':
        params = message.get('params') or {}
        name, args = params.get('name'), params.get('arguments') or {}
        try:
            if name not in {n for n, _, _ in TOOLS}:
                raise Refused(f'Нет инструмента {name}')
            value = getattr(tools, name)(**args)
            content = value if isinstance(value, list) else [{'type': 'text', 'text': str(value)}]
            return {'jsonrpc': '2.0', 'id': mid, 'result': {'content': content, 'isError': False}}
        except Exception as error:  # any failure is a tool error, never a dead MCP server
            return {'jsonrpc': '2.0', 'id': mid, 'result': {'content': [{'type': 'text', 'text': f'Отказ: {error}'}],
                                                             'isError': True}}
    if method == 'ping':
        return {'jsonrpc': '2.0', 'id': mid, 'result': {}}
    if mid is None:
        return None
    return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': f'Unknown method {method}'}}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'test':  # yt_tools.py test <tool> '<json args>'
        print(getattr(Tools(), sys.argv[2])(**json.loads(sys.argv[3])))
        return
    tools = Tools()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        reply = handle(tools, message) if isinstance(message, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + '\n')
            sys.stdout.flush()


if __name__ == '__main__':
    main()
