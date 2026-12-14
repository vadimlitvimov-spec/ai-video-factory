"""Check scripts and resources before spending a model turn inspecting broken frames."""
import hashlib
import json
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


class Sources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts, self.links, self.current = [], [], None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script':
            self.current = dict(attrs, source='', line=self.getpos()[0])
        if tag == 'link' and attrs.get('href'):
            self.links.append(attrs['href'])

    def handle_data(self, data):
        if self.current is not None:
            self.current['source'] += data

    def handle_endtag(self, tag):
        if tag == 'script' and self.current is not None:
            self.scripts.append(self.current)
            self.current = None


def local(root, url):
    parsed = urlsplit(url)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    path = (root / unquote(parsed.path)).resolve()
    if not path.is_relative_to(root.resolve()):
        return None
    return path


def check(root, cache=None):
    root = Path(root)
    index = root / 'index.html'
    if not index.is_file():
        return {'ok': False, 'problems': ['Нет index.html'], 'scripts': 0}
    html = index.read_text(encoding='utf-8')
    parsed = Sources()
    parsed.feed(html)
    problems, warnings, scripts, sources = [], [], [], []
    for url in parsed.links:
        path = local(root, url)
        sources.append(url + ':exists=' + str(path.is_file() if path else None))
        if path is not None and not path.is_file():
            problems.append(f'Не найден ресурс: {url}')
    for script in parsed.scripts:
        kind = script.get('type', '').lower()
        if kind not in ('', 'text/javascript', 'application/javascript', 'module'):
            continue
        src = script.get('src')
        path = local(root, src) if src else None
        if src and path is None:
            continue
        if path is not None and not path.is_file():
            problems.append(f'Не найден скрипт: {src}')
            continue
        text = path.read_text(encoding='utf-8') if path else script['source']
        label = src or f'index.html:строка {script["line"]}'
        scripts.append((label, text, kind))
        sources.append(label + '\0' + text)
        # HyperFrames inlines local scripts. currentScript still exists, but its src is empty.
        if re.search(r'new URL\([\'"]\.[\'"]\s*,\s*document\.currentScript\.src\)', text):
            warnings.append(f'{label}: document.currentScript.src может быть пустым при встраивании скрипта. '
                            'Нужна проверка непустого src и путь от document.baseURI; не обходи ошибку внутри сцены.')
    fingerprint = hashlib.sha256(('preview-check-v1\0' + html + '\0'.join(sources)).encode()).hexdigest()
    previous = {}
    if cache:
        try:
            previous = json.loads(Path(cache).read_text())
        except (OSError, ValueError):
            pass
    if previous.get('fingerprint') == fingerprint:
        return dict(previous, reused=True)
    for label, text, kind in scripts:
        args = ['node'] + (['--input-type=module'] if kind == 'module' else []) + ['--check']
        try:
            proc = subprocess.run(args, input=text, text=True, capture_output=True, timeout=15)
            if proc.returncode:
                problems.append(label + ': ' + proc.stderr.strip()[:1300])
        except (OSError, subprocess.TimeoutExpired) as e:
            problems.append(f'{label}: проверка JavaScript недоступна: {e}')
            break
    result = {'ok': not problems, 'problems': list(dict.fromkeys(problems)), 'warnings': warnings, 'scripts': len(scripts),
              'fingerprint': fingerprint}
    if cache:
        path = Path(cache)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    return result


def runtime(root):
    """Run only on the server's media Python. Report page errors with their original locations."""
    from playwright.sync_api import sync_playwright
    errors, missing = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={'width': 1080, 'height': 1920})
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('requestfailed', lambda request: missing.append(request.url))
            page.add_init_script('window.__timelines = window.__timelines || {};')
            page.goto((Path(root) / 'index.html').resolve().as_uri(), wait_until='load', timeout=30000)
            page.wait_for_timeout(600)
            main = page.evaluate('() => !!window.__timelines?.main')
        finally:
            browser.close()
    return {'ok': not errors and main, 'page_errors': list(dict.fromkeys(errors))[:12],
            'failed_requests': list(dict.fromkeys(missing))[:12], 'timeline_main': main}


def diagnose(root):
    result = check(root)
    if result['ok']:
        try:
            result['runtime'] = runtime(root)
            result['ok'] = result['runtime']['ok']
        except Exception as error:
            result.update(ok=False, diagnostic_error=str(error)[:1200])
    return result


if __name__ == '__main__':
    import sys
    print(json.dumps(diagnose(sys.argv[1]), ensure_ascii=False))
