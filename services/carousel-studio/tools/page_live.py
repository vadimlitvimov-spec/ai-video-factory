"""A few seconds of a live page for a carousel card (owner 8.10: «подтянем что слабо и добавим что усилит визуал
вставок»): the Thinking Orbs spheres spin, a demo plays — a still screenshot loses exactly what the post is about.

    page_live.py '<spec json>'
    spec: {"url", "out" (shots dir), "name", "crop": [x, y, w, h] | null, "seconds", "fps"}

The first screen (1440 x 900 css px, DPR 2) is recorded through the DevTools screencast once the page has settled
with its floating bars hidden; frames are taken at even times, cut to the crop and tiled into one sprite JPEG
(<name>-live.jpg) that the slide steps through, plus <name>-live.json and <name>-card.jpg (the first frame, so the
card keeps the same size). A page that does not move there gives {"still": true}. Same guards as page_shot.py:
public addresses only, cookie banners hidden and never accepted, a frozen page gives up. Prints one JSON object.
"""
import asyncio
import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import page_shot as ps  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

COLS = 6
FRAME_W = 760     # px of a sprite frame: the card is 320–440 px on the slide
STILL_PSNR = 48   # dB between frames of the crop above which nothing moves


async def guard(route):
    """page_shot.guard for the async API: only public http(s) addresses (no SSRF to the server or its neighbours)."""
    u = urlsplit(route.request.url)
    if u.scheme in ('data', 'blob') or (u.scheme in ('http', 'https') and u.hostname and ps.public(u.hostname)):
        await route.continue_()
    else:
        await route.abort()


def ffmpeg(*args):
    p = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *args], capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError('ffmpeg: ' + p.stderr.strip()[-400:])
    return p


def psnr(a, b, crop):
    p = subprocess.run(['ffmpeg', '-nostdin', '-i', str(a), '-i', str(b), '-lavfi',
                        f'[0]{crop}[x];[1]{crop}[y];[x][y]psnr', '-f', 'null', '-'], capture_output=True, text=True)
    m = re.findall(r'average:(inf|[\d.]+)', p.stderr)
    return float('inf') if not m or m[-1] == 'inf' else float(m[-1])


async def record(spec, result):
    frames = []
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            ctx = await browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=2,
                                            color_scheme='light', locale='en-US', timezone_id='UTC',
                                            accept_downloads=False, service_workers='block')
            await ctx.route('**/*', guard)
            page = await ctx.new_page()
            response = await page.goto(spec['url'], wait_until='load', timeout=45000)
            try:
                await page.wait_for_load_state('networkidle', timeout=8000)
            except Exception:
                pass
            result['final_url'] = page.url
            frozen = ps.watchdog(ps.FROZEN_S, 'страница зависла: не отвечает после загрузки (тяжёлое веб-приложение)', result)
            head = ((await page.title()) + ' ' + await page.evaluate("() => (document.body.innerText || '').slice(0, 600)")).lower()
            frozen.cancel()
            if (response and response.status >= 400) or any(w in head for w in ps.WALL):
                result['blocked'] = (await page.title())[:160] or f'HTTP {response.status if response else "?"}'
                return frames
            await page.evaluate(ps.HIDE)
            await page.evaluate(ps.HIDE_FIXED)
            await page.wait_for_timeout(1500)
            cdp = await ctx.new_cdp_session(page)

            def on_frame(ev):
                frames.append((ev['metadata'].get('timestamp') or 0.0, ev['data']))
                asyncio.ensure_future(cdp.send('Page.screencastFrameAck', {'sessionId': ev['sessionId']}))

            cdp.on('Page.screencastFrame', on_frame)
            await cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': 92, 'maxWidth': 2880,
                                                    'maxHeight': 1800, 'everyNthFrame': 1})
            await page.wait_for_timeout(int(spec['seconds'] * 1000) + 400)
            await cdp.send('Page.stopScreencast')
        finally:
            await browser.close()
    return frames


def main(spec):
    spec = json.loads(spec)
    out, name = Path(spec['out']), spec['name']
    fps, seconds = int(spec.get('fps') or 12), float(spec.get('seconds') or 4)
    result = {'url': spec['url']}
    whole = ps.watchdog(ps.DEADLINE_S, f'страница не записалась за {ps.DEADLINE_S} с (тяжёлая или зависает)', result)
    frames = asyncio.run(record(spec, result))
    if result.get('blocked'):
        whole.cancel()
        print(json.dumps(result, ensure_ascii=False))
        return
    if len(frames) < 2:
        whole.cancel()
        print(json.dumps({**result, 'still': True, 'frames_seen': len(frames)}, ensure_ascii=False))
        return
    frames.sort(key=lambda f: f[0])
    t0 = frames[0][0]
    x, y, w, h = spec.get('crop') or (0, 0, 1, 1)
    crop = f'crop=iw*{w}:ih*{h}:iw*{x}:ih*{y}'
    n = int(round(seconds * fps))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        j = 0
        for k in range(n):  # the last frame shown at each even moment (the screencast sends a frame per repaint)
            while j + 1 < len(frames) and frames[j + 1][0] - t0 <= k / fps:
                j += 1
            (tmp / f'f{k:03d}.jpg').write_bytes(base64.b64decode(frames[j][1]))
        moves = min(psnr(tmp / 'f000.jpg', tmp / f'f{k:03d}.jpg', crop) for k in (n // 3, 2 * n // 3, n - 1))
        if moves > STILL_PSNR:
            whole.cancel()
            print(json.dumps({**result, 'still': True, 'psnr': moves}, ensure_ascii=False))
            return
        rows = -(-n // COLS)
        ffmpeg('-framerate', str(fps), '-i', str(tmp / 'f%03d.jpg'), '-vf',
               f'{crop},scale={FRAME_W}:-2,tile={COLS}x{rows}', '-frames:v', '1', '-q:v', '4', str(out / f'{name}-live.jpg'))
        ffmpeg('-i', str(tmp / 'f000.jpg'), '-vf', f'{crop},scale=1000:-2', '-q:v', '2', str(out / f'{name}-card.jpg'))
    meta = {'frames': n, 'cols': COLS, 'rows': rows, 'fps': fps, 'seconds': seconds, 'crop': spec.get('crop'),
            'url': spec['url'], 'motion_psnr': round(moves, 1)}
    (out / f'{name}-live.json').write_text(json.dumps(meta), encoding='utf-8')
    whole.cancel()
    print(json.dumps({**result, 'ok': True, **meta}, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1])
