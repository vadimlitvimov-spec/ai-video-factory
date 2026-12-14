"""«Генерация изображений» (owner 2026-10-19): a separate section that must not be tied to the others.

The studio only serves the section's static page (/images/* from /opt/video-factory-images/web) and forwards
/api/images/* (already authenticated by the guard in api.py) to the section's own service on 127.0.0.1:8895.
Studio cookies and CSRF never reach that service; if it is down, only this section answers 503.
Rules for whoever builds the section: /opt/video-factory-images/AGENTS.md.
"""
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

WEB = Path('/opt/video-factory-images/web')
SERVICE = 'http://127.0.0.1:8895/api/images/'
MAX_BODY = 50 * 1024 * 1024
MAX_ANSWER = 100 * 1024 * 1024
TIMEOUT = 180
FILE = re.compile(r'(?:[A-Za-z0-9_-][A-Za-z0-9._-]{0,100}/){0,4}[A-Za-z0-9_-][A-Za-z0-9._-]{0,150}')
TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
         '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
         '.gif': 'image/gif', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.woff': 'font/woff', '.map': 'application/json'}
DOWN = 'Раздел «Генерация изображений» сейчас не отвечает. Остальной цех работает как обычно.'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def _page(name):
    root = WEB.resolve()
    path = (WEB / name).resolve()
    if not FILE.fullmatch(name) or not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, 'Файл раздела не найден.')
    return FileResponse(path, media_type=TYPES.get(path.suffix.lower(), 'application/octet-stream'))


def _call(method, url, body, headers):
    request = urllib.request.Request(url, data=body if method not in {'GET', 'HEAD'} else None, method=method, headers=headers)
    try:
        answer = _opener.open(request, timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        answer = e
    with answer:
        data = answer.read(MAX_ANSWER + 1)
        return answer.status, data, answer.headers


def install(app):
    @app.get('/images/')
    def images_index():
        return _page('index.html')

    @app.get('/images/{name:path}')
    def images_file(name: str):
        return _page(name)

    @app.api_route('/api/images/{path:path}', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'])
    async def images_api(path: str, request: Request):
        body = await request.body()
        if len(body) > MAX_BODY:
            return JSONResponse({'detail': 'Слишком большой запрос (больше 50 МБ).'}, 413)
        url = SERVICE + urllib.parse.quote(path, safe='/') + (f'?{request.url.query}' if request.url.query else '')
        headers = {k: v for k in ('content-type', 'accept') if (v := request.headers.get(k))}
        try:
            status, data, answer = await run_in_threadpool(_call, request.method, url, body, headers)
        except (urllib.error.URLError, OSError, ValueError):
            return JSONResponse({'detail': DOWN}, 503)
        if len(data) > MAX_ANSWER:
            return JSONResponse({'detail': 'Ответ раздела больше 100 МБ.'}, 502)
        keep = {k: answer[k] for k in ('content-type', 'content-disposition') if answer.get(k)}
        return Response(data, status_code=status, headers=keep)
