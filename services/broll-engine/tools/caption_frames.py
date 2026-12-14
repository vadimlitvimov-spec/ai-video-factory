"""Fast still preview using the unmodified caption CSS/HTML emitted by Factory compose.

Run with the Factory Playwright interpreter. Video frames are decoded once by
FFmpeg; no seeking/reloading multiple chapter videos for each still.
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def capture(manifest_path):
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    page_file = Path(manifest['page'])
    os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', '/var/lib/video-factory/browsers')
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={'width': 1080, 'height': 1920}, device_scale_factor=1)
            page.route('http://**/*', lambda route: route.abort())
            page.route('https://**/*', lambda route: route.abort())
            page.goto(page_file.as_uri())
            geometry = []
            for row in manifest['frames']:
                measured = page.evaluate('''async ({source, captions}) => {
                  document.querySelector('#captions').innerHTML = captions;
                  const image = document.querySelector('#backdrop');
                  image.src = source;
                  await image.decode();
                  await document.fonts.ready;
                  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                  return [...document.querySelectorAll('.caption')].map(el => {
                    const box = el.getBoundingClientRect(), css = getComputedStyle(el);
                    return {text:el.textContent, top:box.top, height:box.height, font:css.fontFamily,
                            weight:css.fontWeight, size:css.fontSize,
                            font_loaded:document.fonts.check('800 '+css.fontSize+' Manrope')};
                  });
                }''', {'source': Path(row['source']).as_uri(), 'captions': row['html']})
                if any(not c['font_loaded'] or c['weight'] != '800' for c in measured):
                    raise RuntimeError('Production caption font is not loaded')
                page.screenshot(path=row['target'], type='jpeg', quality=88)
                geometry.append({'time': row['time'], 'captions': measured})
            Path(manifest['geometry']).write_text(json.dumps(geometry, ensure_ascii=False), encoding='utf-8')
        finally:
            browser.close()


if __name__ == '__main__':
    capture(sys.argv[1])
