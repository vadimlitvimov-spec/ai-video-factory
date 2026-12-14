"""The cover of a channel post, rendered by Playwright in FACTORY_PY (tg_channel.render_cover).

Owner 2026-11-18: «поменяем формат обложки — наши нарисованные девушки (рисовка, что в роликах), канал всё же девушки
ведут, и оригинальные скриншоты материалов: репозиторий, страница — типа новый Fable 5.2». So the cover is: a real
screenshot of the post's material in a browser window on the left, one of the studio's anime heroines (the cut-outs of
/srv/video-factory/studio-graphics/public/heroines) on the right pointing at it, the rubric tag and the title above.
No screenshot — the title large on the left and the heroine. A battle — two heroines facing each other. The crab layout
of 28.10 («обложки кайф») stays for a spec with "crabs".

Usage: channel_cover.py <spec.json> <out.jpg>      — render the cover
       channel_cover.py shot <url> <out.png>         — the material's page, 1280×800, top of the page
"""
import html
import ipaddress
import json
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

TEMPLATES = Path('/opt/video-factory-carousel/templates')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'

FONTS_CSS = """@font-face{{font-family:Inter;src:url('{fonts}/inter-opsz-cyrillic.woff2') format('woff2');font-weight:100 900}}
@font-face{{font-family:Inter;src:url('{fonts}/inter-opsz-latin.woff2') format('woff2');font-weight:100 900;unicode-range:U+0000-024F}}"""

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
""" + FONTS_CSS + """
html,body{{margin:0;width:1280px;height:720px;background:#f6f1e8;overflow:hidden;font-family:Inter,sans-serif}}
#stage{{position:absolute;left:0;top:0;width:560px;height:720px}}
.col{{position:absolute;left:600px;top:0;width:620px;height:720px;display:flex;flex-direction:column;justify-content:center}}
.tag{{align-self:flex-start;font-weight:800;font-size:22px;letter-spacing:.08em;color:#fff;background:#f2561d;padding:10px 18px;border-radius:999px}}
h1{{margin:28px 0 0;font-weight:850;font-size:{size}px;line-height:1.06;letter-spacing:-.02em;color:#111}}
.mark{{background:linear-gradient(transparent 58%,rgba(242,86,29,.55) 58%,rgba(242,86,29,.55) 92%,transparent 92%);padding:0 4px}}
.foot{{position:absolute;left:600px;bottom:44px;font-size:22px;font-weight:600;color:#726b63}}
</style><script src="{tpl}/common/gsap.min.js"></script><script src="{tpl}/lite/crab.js"></script></head><body>
<div id="stage">{hosts}</div><div class="col">{tag}<h1>{title}</h1></div><div class="foot">AI Factory Channel</div>
<script>const tl=gsap.timeline({{paused:true}});{script}tl.progress(1);</script></body></html>"""

# the heroine is 1480×2432 full height: at 1150 px tall her head is near the top and the frame cuts her at the thighs
GIRLS = """<!doctype html><html><head><meta charset="utf-8"><style>
""" + FONTS_CSS + """
html,body{{margin:0;width:1280px;height:720px;overflow:hidden;font-family:Inter,sans-serif;
  background:radial-gradient(circle at 82% 30%,#ffe3d3 0,#f6f1e8 46%) #f6f1e8}}
.dots{{position:absolute;inset:0;background-image:radial-gradient(#e2d8c9 1.6px,transparent 1.6px);background-size:26px 26px;opacity:.7}}
.head{{position:absolute;left:56px;top:44px;width:{head_w}px}}
.tag{{display:inline-block;align-self:flex-start;font-weight:800;font-size:20px;letter-spacing:.08em;color:#fff;background:#f2561d;padding:9px 16px;border-radius:999px}}
.battle .tag{{align-self:center}}
h1{{margin:18px 0 0;font-weight:850;font-size:{size}px;line-height:1.05;letter-spacing:-.02em;color:#111}}
.mark{{background:linear-gradient(transparent 58%,rgba(242,86,29,.55) 58%,rgba(242,86,29,.55) 92%,transparent 92%);padding:0 4px}}
.win{{position:absolute;left:56px;top:{win_top}px;width:760px;height:560px;border-radius:18px;overflow:hidden;background:#fff;
  box-shadow:0 24px 60px rgba(60,40,20,.22),0 0 0 1px rgba(0,0,0,.06)}}
.bar{{height:40px;background:#efeae3;display:flex;align-items:center;gap:8px;padding:0 16px;border-bottom:1px solid #e0d8cc}}
.bar i{{width:12px;height:12px;border-radius:50%;display:block}}
.url{{margin-left:14px;flex:1;height:24px;border-radius:7px;background:#fff;color:#6b645c;font-size:14px;font-weight:600;
  line-height:24px;padding:0 12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.win img{{display:block;width:760px;height:auto}}
.girl{{position:absolute;height:1150px;top:{girl_top}px}}
.r{{right:{girl_right}px}} .l{{left:-150px}}
.foot{{position:absolute;right:28px;bottom:22px;font-size:18px;font-weight:700;color:#8a8178;
  background:rgba(246,241,232,.85);padding:6px 12px;border-radius:10px}}
.solo .head{{top:0;height:720px;display:flex;flex-direction:column;justify-content:center}}
.battle .head{{left:300px;width:680px;top:0;height:720px;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center}}
.vs{{font-weight:900;font-size:44px;color:#f2561d;margin-top:18px}}
</style></head><body class="{layout}"><div class="dots"></div>
{window}{girls}<div class="head">{tag}<h1>{title}</h1>{vs}</div><div class="foot">AI Factory Channel</div></body></html>"""


# 01.12 «Форсится»: the source as proof («скриншот новости, как это в рофлах — типа пруф; или скрин гитхаба — качественно,
# красиво»): the page's top in a clean browser window on a soft ground, no title and no heroine — the text is the post
PROOF = """<!doctype html><html><head><meta charset="utf-8"><style>
""" + FONTS_CSS + """
html,body{{margin:0;width:1280px;height:800px;overflow:hidden;font-family:Inter,sans-serif;
  background:radial-gradient(circle at 12% 0%,#ffffff 0,#eef2f8 38%,#e2e8f1 100%)}}
.win{{position:absolute;left:56px;top:46px;width:1168px;border-radius:18px;overflow:hidden;background:#fff;
  box-shadow:0 30px 70px rgba(30,45,70,.22),0 0 0 1px rgba(20,30,50,.07)}}
.bar{{height:44px;background:#f3f5f9;display:flex;align-items:center;gap:9px;padding:0 18px;border-bottom:1px solid #e3e7ee}}
.bar i{{width:13px;height:13px;border-radius:50%;display:block}}
.url{{margin-left:16px;flex:1;max-width:760px;height:28px;border-radius:8px;background:#fff;color:#4a5568;font-size:15px;
  font-weight:600;line-height:28px;padding:0 14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  box-shadow:inset 0 0 0 1px #e3e7ee}}
.win img{{display:block;width:1168px;height:auto}}
.foot{{position:absolute;right:30px;bottom:20px;font-size:17px;font-weight:700;color:#3d4757;
  background:rgba(255,255,255,.92);padding:7px 13px;border-radius:10px;box-shadow:0 4px 14px rgba(30,45,70,.15)}}
</style></head><body><div class="win"><div class="bar"><i style="background:#ff5f57"></i><i style="background:#febc2e"></i>
<i style="background:#28c840"></i><div class="url">{host}</div></div><img src="{shot}"></div>
<div class="foot">AI Factory Channel</div></body></html>"""


# 01.12 the news card (owner on a headline over a blurred page: «это заглушка, а их вообще не должно быть — сравни с тем
# же двачом»): as a news public does it — the headline and the date on white with an accent bar, a real photo below
# the full width, the channel's badge in its corner. Only with a real photo: no photo, no card.
NEWS = """<!doctype html><html><head><meta charset="utf-8"><style>
""" + FONTS_CSS + """
html,body{{margin:0;width:1280px;height:960px;overflow:hidden;font-family:Inter,sans-serif;background:#fff}}
body{{display:flex;flex-direction:column}}
.head{{padding:46px 64px 30px 44px;background:#fff}}
h1{{margin:0;padding:2px 0 4px 30px;border-left:14px solid #ff6a2b;font-weight:800;font-size:{size}px;line-height:1.14;
  letter-spacing:-.012em;color:#111}}
.date{{margin:16px 0 0 44px;font-size:26px;font-weight:500;color:#7a7f87}}
.photo{{flex:1;position:relative;overflow:hidden;background:#1d1f24}}
.photo .bg{{position:absolute;inset:-60px;background:url('{photo}') center/cover no-repeat;filter:blur(34px) brightness(.62)}}
.photo .fg{{position:absolute;inset:0;background:url('{photo}') {fit} no-repeat}}
.badge{{position:absolute;right:30px;bottom:28px;font-size:22px;font-weight:800;color:#fff;background:#ff6a2b;
  padding:11px 18px;border-radius:14px;box-shadow:0 8px 24px rgba(0,0,0,.25)}}
</style></head><body><div class="head"><h1>{title}</h1><div class="date">{date}</div></div>
<div class="photo"><div class="bg"></div><div class="fg"></div></div><div class="badge">AI Factory Channel</div></body></html>"""


def _news_page(spec):
    text = spec.get('title') or ''
    n = len(text)
    size = 54 if n <= 60 else 48 if n <= 90 else 44
    try:  # 01.12 «лицо обрезано»: only a photo close to the slot's shape fills it; the rest is shown whole
        from PIL import Image
        with Image.open(spec['photo']) as im:
            ratio = im.width / im.height
    except Exception:  # noqa: BLE001
        ratio = 1.6
    fit = '50% 15%/cover' if 1.45 <= ratio <= 2.3 else 'center/contain'
    return NEWS.format(fonts=fonts(), title=html.escape(text), size=size, date=html.escape(spec.get('date') or ''),
                       photo=Path(spec['photo']).as_uri(), fit=fit)


def _proof_page(spec):
    return PROOF.format(fonts=fonts(), host=html.escape(spec.get('host') or ''), shot=Path(spec['shot']).as_uri())

# 10.12 owner: GitHub screenshot + project art/screenshot in a white Apple-style rounded card with soft shadow in the
# bottom-right corner, cleaning peeking bottom sidebar lines while keeping About & Star counter intact.
GITHUB_CARD = """<!doctype html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{width:1280px;height:800px;overflow:hidden;background:#ffffff}}
.canvas{{position:relative;width:1280px;height:800px}}
.bg{{width:1280px;height:800px;display:block;object-fit:cover}}
.clean-sidebar-bottom{{position:absolute;left:950px;top:410px;right:0;bottom:0;background:#ffffff}}
.apple-card{{position:absolute;right:24px;bottom:18px;width:{card_w}px;height:{card_h}px;padding:14px;
  background:#ffffff;border-radius:32px;border:1px solid rgba(0,0,0,0.065);
  box-shadow:0 2px 6px rgba(0,0,0,0.04),0 14px 32px rgba(0,0,0,0.12),0 28px 56px rgba(0,0,0,0.14);
  display:flex;align-items:center;justify-content:center}}
.apple-card img{{width:100%;height:100%;display:block;object-fit:cover;border-radius:19px}}
</style></head><body><div class="canvas"><img class="bg" src="{shot}"><div class="clean-sidebar-bottom"></div>
<div class="apple-card"><img src="{card}"></div></div></body></html>"""


def _github_card_size(spec):
    card_w, card_h = 394, 394
    try:
        from PIL import Image
        with Image.open(spec['card']) as im:
            ratio = im.width / max(im.height, 1)
        if ratio > 1.18:
            r = min(ratio, 1.78)
            inner_w = min(492, int(round(320 * r)))
            inner_h = max(240, min(366, int(round(inner_w / r))))
            card_w, card_h = inner_w + 28, inner_h + 28
        elif ratio < 0.85:
            r = max(ratio, 0.65)
            card_h = 394
            card_w = max(260, int(round(366 * r))) + 28
    except Exception:  # noqa: BLE001
        pass
    return card_w, card_h


def _static_github_card(spec, out):
    # A GitHub card only uses two local images. Preserve the layout on installs without Chromium.
    from PIL import Image, ImageDraw, ImageFilter, ImageOps

    with Image.open(spec['shot']) as shot:
        canvas = ImageOps.fit(shot.convert('RGB'), (2560, 1600), method=Image.Resampling.LANCZOS)
    width, height = (2 * n for n in _github_card_size(spec))
    x, y = canvas.width - 48 - width, canvas.height - 36 - height
    ImageDraw.Draw(canvas).rectangle((1900, 820, 2560, 1600), fill='white')
    shadow = Image.new('L', canvas.size, 0)
    ImageDraw.Draw(shadow).rounded_rectangle((x, y + 24, x + width, y + height + 24), 64, fill=62)
    canvas.paste('black', (0, 0, *canvas.size), shadow.filter(ImageFilter.GaussianBlur(36)))
    ImageDraw.Draw(canvas).rounded_rectangle((x, y, x + width, y + height), 64, fill='white', outline='#ebebeb', width=2)
    inner = (width - 56, height - 56)
    with Image.open(spec['card']) as source:
        card = ImageOps.fit(source.convert('RGBA'), inner, method=Image.Resampling.LANCZOS)
    mask = Image.new('L', inner, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *inner), 38, fill=255)
    white = Image.new('RGB', inner, 'white')
    white.paste(card, mask=card.getchannel('A'))
    canvas.paste(white, (x + 28, y + 28), mask)
    canvas.save(out, 'JPEG', quality=90)
    return 0


def _github_card_page(spec):
    card_w, card_h = _github_card_size(spec)
    return GITHUB_CARD.format(shot=Path(spec['shot']).as_uri(), card=Path(spec['card']).as_uri(),
                              card_w=card_w, card_h=card_h)



def fonts():
    """Inter of the carousels' style B1, kept next to the rules (the carousel jobs that carry it get cleaned)."""
    return Path(__file__).with_name('channel_role') / 'fonts'


def _crab_page(spec):
    hosts, js = [], []
    for i, c in enumerate(spec['crabs']):
        hosts.append(f'<div id="c{i}"></div>')
        opts = {k: c[k] for k in ('x', 'y', 'px', 'color', 'view')}
        js.append(f"const k{i}=Crab(tl,'#c{i}',{json.dumps(opts)});")
        if c.get('face'):
            js.append(f"k{i}.face(0,{json.dumps(c['face'])});")
        if c.get('hold'):
            js.append(f"k{i}.hold(0,{json.dumps(c['hold'][0])},{json.dumps(c['hold'][1])});")
    tag = f'<div class="tag">{html.escape(spec["tag"])}</div>' if spec.get('tag') else ''
    return PAGE.format(fonts=fonts(), tpl=TEMPLATES, hosts=''.join(hosts), script=''.join(js), tag=tag,
                       title=spec['title'], size=int(spec.get('size') or 62))


def _girls_page(spec):
    """spec: tag, title (escaped, may carry <span class="mark">), girls [png paths], shot (png or ""), host, battle."""
    tag = f'<div class="tag">{html.escape(spec["tag"])}</div>' if spec.get('tag') else ''
    title, n = spec['title'], len(html.unescape(spec.get('title_plain') or spec['title']))
    girls = [Path(g).as_uri() for g in spec['girls']]
    if spec.get('battle') and len(girls) >= 2:
        return GIRLS.format(fonts=fonts(), layout='battle', head_w=680, size=64 if n < 40 else 54, win_top=0, girl_top=10,
                            girl_right=-150, window='', tag=tag, title=title, vs='',
                            girls=f'<img class="girl l" src="{girls[0]}"><img class="girl r" src="{girls[1]}">')
    if spec.get('shot'):
        # the title takes 1–3 lines above the window; the window then bleeds off the bottom edge
        size = 46 if n <= 34 else 40 if n <= 52 else 36
        lines = 1 if n * size * 0.55 <= 760 else 2 if n * size * 0.55 <= 1520 else 3
        win_top = 44 + 44 + 18 + int(lines * size * 1.05) + 26
        window = (f'<div class="win"><div class="bar"><i style="background:#ff5f57"></i><i style="background:#febc2e"></i>'
                  f'<i style="background:#28c840"></i><div class="url">{html.escape(spec.get("host") or "")}</div></div>'
                  f'<img src="{Path(spec["shot"]).as_uri()}"></div>')
        return GIRLS.format(fonts=fonts(), layout='shot', head_w=760, size=size, win_top=win_top, girl_top=24,
                            girl_right=-60, window=window, tag=tag, title=title, vs='',
                            girls=f'<img class="girl r" src="{girls[0]}">')
    return GIRLS.format(fonts=fonts(), layout='solo', head_w=700, size=66 if n <= 30 else 56 if n <= 48 else 48, win_top=0,
                        girl_top=24, girl_right=-40, window='', tag=tag, title=title, vs='',
                        girls=f'<img class="girl r" src="{girls[0]}">')


def main(spec_file, out):
    spec = json.loads(Path(spec_file).read_text(encoding='utf-8'))
    page = (_github_card_page(spec) if spec.get('github_card') else
            _news_page(spec) if spec.get('news') else _proof_page(spec) if spec.get('proof') else
            _girls_page(spec) if spec.get('girls') else _crab_page(spec))
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / 'cover.html'
        file.write_text(page, encoding='utf-8')
        with sync_playwright() as p:
            if spec.get('github_card') and not Path(p.chromium.executable_path).is_file():
                return _static_github_card(spec, out)
            browser = p.chromium.launch()
            pg = browser.new_page(viewport={'width': 1280, 'height': 960 if spec.get('news') else
                                           800 if (spec.get('proof') or spec.get('github_card')) else 720},
                                  device_scale_factor=2 if spec.get('github_card') else 1)
            errors = []
            pg.on('pageerror', lambda e: errors.append(str(e)))
            pg.goto(file.as_uri())
            pg.wait_for_load_state('load')
            pg.wait_for_timeout(500)
            broken = pg.evaluate('[...document.images].filter(i => !i.complete || !i.naturalWidth).map(i => i.src)')
            if errors or broken:
                print('; '.join(errors + ['нет картинки ' + b for b in broken])[:300])
                browser.close()
                return 1
            pg.screenshot(path=out, type='jpeg', quality=90)
            browser.close()
    return 0


# ---------- the material's screenshot ----------

HIDE = """[id*="cookie" i],[class*="cookie" i],[id*="consent" i],[class*="consent" i],[aria-label*="cookie" i],
#onetrust-banner-sdk,#onetrust-consent-sdk,#CybotCookiebotDialog,.cc-window,.qc-cmp2-container,#credential_picker_container,
[class*="CookieBanner" i],[class*="gdpr" i]{display:none!important}
[id^="sp_message_container"],.sp_veil,iframe[id^="sp_message_iframe"],#didomi-host,.fc-consent-root,.fc-dialog-overlay,
#usercentrics-root,#cmpbox,#cmpbox2,#cmpwrapper,.osano-cm-window,#truste-consent-track,#sd-cmp,[class*="privacy-banner" i],
[id*="privacy-banner" i]{display:none!important}
html,body{overflow:auto!important}"""
BLOCKED = ('just a moment', 'attention required', 'access denied', 'are you a robot', 'captcha', 'verify you are human',
           'доступ ограничен', 'вы не робот', '403 forbidden', '404', 'page not found', 'страница не найдена')


def _private(host):
    host = (host or '').strip('[]').lower()
    if host in ('localhost', '') or host.endswith(('.localhost', '.local', '.internal')):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return not ip.is_global


def shot(url, out):
    """The top of the page as a visitor sees it: cookie banners hidden; a bot wall, an error page or a blank — refused."""
    if urlsplit(url).scheme not in ('http', 'https') or _private(urlsplit(url).hostname):
        print('не страница в интернете')
        return 2
    with sync_playwright() as p:
        browser = p.chromium.launch()
        scale = 2 if (urlsplit(url).hostname or '').lower() in ('github.com', 'www.github.com') else 1
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800}, device_scale_factor=scale, locale='ru-RU',
                                  user_agent=UA, color_scheme='light')
        page = ctx.new_page()
        page.route('**/*', lambda route: route.abort() if _private(urlsplit(route.request.url).hostname)
                   else route.continue_())
        try:
            response = page.goto(url, wait_until='domcontentloaded', timeout=30000)
            try:
                page.wait_for_load_state('networkidle', timeout=8000)
            except Exception:  # noqa: BLE001 — pages that keep polling: what has loaded is enough
                pass
            page.add_style_tag(content=HIDE)
            page.wait_for_timeout(1200)
            title = (page.title() or '').lower()
            text = page.evaluate('(document.body && document.body.innerText || "").slice(0, 3000)').lower()
            status = response.status if response else 0
            if status >= 400 or any(b in title for b in BLOCKED) or len(text.strip()) < 80 or (
                    len(text) < 600 and any(b in text for b in BLOCKED)):
                print(f'страница не отдалась (код {status}, «{title[:60]}»)')
                return 3
            page.screenshot(path=out, type='png')  # a GitHub repo as is: its top (owner 18.11: «вот это норм»)
        except Exception as exc:  # noqa: BLE001
            print(f'{type(exc).__name__}: {str(exc)[:200]}')
            return 4
        finally:
            browser.close()
    from PIL import Image, ImageStat
    with Image.open(out) as im:
        if max(ImageStat.Stat(im.convert('L').resize((64, 40))).stddev) < 6:
            print('пустой снимок')
            return 5
    return 0


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'shot':
        sys.exit(shot(sys.argv[2], sys.argv[3]))
    sys.exit(main(sys.argv[1], sys.argv[2]))
