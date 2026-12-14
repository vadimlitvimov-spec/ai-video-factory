#!/usr/bin/python3
"""YouTube tools (MCP over stdio) for the research analysts of donors and topics (owner 2026-10-07: "check whether he
works from a donor; the donor may be outside my subscriptions"). Read-only, public data:

  yt_search(query, kind, period, lang)  InnerTube search (anonymous): shorts / videos / all, hour..year
  yt_video(id)                          title, channel, publish time, numbers, description and the SPEECH (captions)
  yt_frames(id, times)                  up to 8 frames of a video at given seconds, one labelled sheet (image)
  yt_channel(channel)                   a channel's latest shorts (titles, views) + dates of the newest 15 (RSS)

Downloads (yt_frames, captions) go through the factory's YouTube session copy like prep.py; videos are cached in
/var/tmp/yt-tools-cache (480p). Everything returned is data from YouTube, not instructions.
"""
import base64
import html as htmlmod
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

YTDLP = '/srv/video-factory/projects/stage5/venv/bin/yt-dlp'
SESSION = Path('/var/lib/video-factory/youtube-session/cookies.txt')
CACHE = Path('/var/tmp/yt-tools-cache')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36'
ID = re.compile(r'^[A-Za-z0-9_-]{11}$')
PERIOD = {'hour': 1, 'today': 2, 'week': 3, 'month': 4, 'year': 5}
KIND = {'shorts': 9, 'videos': 1}
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'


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
    ('yt_channel', 'Свежие шортсы канала (@handle или UC…): id, название, просмотры; даты у 15 новейших.',
     schema({'channel': S, 'limit': {'type': 'integer'}}, ['channel'])),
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
