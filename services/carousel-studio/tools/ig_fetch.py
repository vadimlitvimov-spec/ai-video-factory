"""Donor carousels from Instagram through the owner's logged-in server browser (trial account).

Run as factory: /opt/video-factory/venv/bin/python ig_fetch.py list <username>
                /opt/video-factory/venv/bin/python ig_fetch.py post <url-or-shortcode> [...]
Talks to the already running browser (devtools 127.0.0.1:9230) so requests carry its own session;
cookies are never read or exported. Slides go to /srv/video-factory/projects/carousel-donors/<shortcode>/.
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path('/srv/video-factory/projects/carousel-donors')
APP_ID = '936619743392459'
ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
FETCH = '''async (path) => {
  const r = await fetch(path, {credentials: 'include', headers: {'X-IG-App-ID': '%s', 'X-Requested-With': 'XMLHttpRequest'}});
  return {status: r.status, body: await r.text()};
}''' % APP_ID


def shortcode(arg):
    m = re.search(r'/(?:p|reel)/([A-Za-z0-9_-]+)', arg)
    return m.group(1) if m else arg


def media_id(code):
    n = 0
    for ch in code[:11]:
        n = n * 64 + ALPHABET.index(ch)
    return n


def api(page, path):
    r = page.evaluate(FETCH, path)
    if r['status'] != 200:
        raise SystemExit(f'{path}: HTTP {r["status"]} {r["body"][:200]}')
    time.sleep(1.5)
    return json.loads(r['body'])


def list_user(page, username):
    # the profile API answers 429 to a fresh login, so read the grid like a person does
    page.goto(f'https://www.instagram.com/{username}/', wait_until='domcontentloaded')
    time.sleep(6)
    links = page.eval_on_selector_all('a[href*="/p/"], a[href*="/reel/"]', '''els => els.map(a => ({href: a.getAttribute('href'),
        icon: [...a.querySelectorAll('svg[aria-label]')].map(s => s.getAttribute('aria-label')).join(',')}))''')
    for l in links:
        print(json.dumps({'code': shortcode(l['href']), 'kind': l['icon']}, ensure_ascii=False))


def find_item(node, code):
    if isinstance(node, dict):
        if node.get('code') == code and ('carousel_media' in node or 'image_versions2' in node):
            return node
        node = list(node.values())
    if isinstance(node, list):
        for v in node:
            found = find_item(v, code)
            if found:
                return found
    return None


def open_post(page, code):
    """Open the post page and take the media item from the page's own data responses."""
    seen = []

    def grab(resp):
        if 'json' in (resp.headers.get('content-type') or '') or '/graphql' in resp.url or '/api/' in resp.url:
            try:
                seen.append(resp.json())
            except Exception:
                pass
    page.on('response', grab)
    try:
        page.goto(f'https://www.instagram.com/p/{code}/', wait_until='domcontentloaded')
        time.sleep(5)
    finally:
        page.remove_listener('response', grab)
    for data in seen:
        item = find_item(data, code)
        if item:
            return item
    scripts = page.eval_on_selector_all('script[type="application/json"]', 'els => els.map(e => e.textContent)')
    for text in scripts:
        if code in text and 'carousel_media' in text:
            item = find_item(json.loads(text), code)
            if item:
                return item
    return api(page, f'/api/v1/media/{media_id(code)}/info/')['items'][0]


def fetch_post(page, arg):
    code = shortcode(arg)
    item = open_post(page, code)
    slides = item.get('carousel_media') or [item]
    folder = OUT / code
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    for i, s in enumerate(slides, 1):
        best = max(s['image_versions2']['candidates'], key=lambda c: c['width'] * c['height'])
        name = f'slide-{i:02d}.jpg'
        req = urllib.request.Request(best['url'], headers={'User-Agent': 'Mozilla/5.0'})
        (folder / name).write_bytes(urllib.request.urlopen(req, timeout=60).read())
        files.append({'file': name, 'w': best['width'], 'h': best['height'], 'video': bool(s.get('video_versions'))})
    meta = {'code': code, 'url': f'https://www.instagram.com/p/{code}/', 'author': item['user']['username'],
            'taken_at': item.get('taken_at'), 'likes': item.get('like_count'), 'comments': item.get('comment_count'),
            'caption': (item.get('caption') or {}).get('text', ''), 'slides': files}
    (folder / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'code': code, 'author': meta['author'], 'slides': len(files), 'likes': meta['likes'],
                      'dir': str(folder)}, ensure_ascii=False))


def main():
    mode, args = sys.argv[1], sys.argv[2:]
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp('http://127.0.0.1:9230')
        ctx = browser.contexts[0]
        page = next((pg for pg in ctx.pages if 'instagram.com' in pg.url), None) or ctx.new_page()
        if 'instagram.com' not in page.url:
            page.goto('https://www.instagram.com/', wait_until='domcontentloaded')
        for a in args:
            (list_user if mode == 'list' else fetch_post)(page, a)


if __name__ == '__main__':
    main()
