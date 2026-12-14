"""A live public web page for own B-roll (owner's request 2026-10-05: «подтянуть реальные вставки и реальные
интерфейсы»). The general form of github_page.py: an article, docs, a product site, a catalog or a report the
speech names is shown as the real page in a rounded card with a camera over it and a marker on the exact
phrase (like the donor of q3DoYC8oUwk showed the Cloudflare blog post with «7,245» highlighted).

    page_shot.py '<spec json>'
    spec: {"url", "out", "name", "width", "theme": "light"|"dark", "find": ["phrase", ...]}

Runs under the Factory interpreter with Playwright; obr sets PLAYWRIGHT_BROWSERS_PATH. Logged out, no clicks:
cookie and consent banners are hidden by CSS, never accepted. Requests to private, loopback and link-local
addresses are aborted. Shots: `top` (header, title, hero) and one `at-N` region around found phrases that lie
below it. Each has a `-marked` twin with the phrases painted with a marker, pixel-aligned with the plain shot.
Boxes are in image pixels of their shot. Prints one JSON object.
"""
import ipaddress
import json
import socket
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

TOP_H = 1800          # css px of the first shot
AROUND = (520, 760)   # css px above / below the found phrases in an `at-N` shot
REGION_MAX = 2600     # css px, one shot
SCROLL_MAX = 24000    # css px scrolled to wake lazy images
# One phrase may be several spans (<strong>7,245</strong> actionable…). A later span is painted over the end of
# the earlier one, so only the first piece reaches left; the pieces join into one band (as on GitHub).
MARK_CSS = """
[data-obr-mark]{background:#f6e5a1!important;color:#4d3800!important;-webkit-box-decoration-break:clone;box-decoration-break:clone}
[data-obr-mark] *{color:#4d3800!important}
[data-obr-pos="1"]{border-radius:6px;box-shadow:0 0 0 4px #f6e5a1!important}
[data-obr-pos=l]{border-radius:6px 0 0 6px;box-shadow:0 0 0 4px #f6e5a1!important}
[data-obr-pos=m]{border-radius:0;box-shadow:0 -4px 0 #f6e5a1,0 4px 0 #f6e5a1!important}
[data-obr-pos=r]{border-radius:0 6px 6px 0;box-shadow:0 -4px 0 #f6e5a1,0 4px 0 #f6e5a1,4px 0 0 #f6e5a1,4px -2px 0 #f6e5a1,4px 2px 0 #f6e5a1!important}
"""
HIDE = r"""() => {
  // Cookie / consent / newsletter overlays: hidden, never accepted. Fixed bars at the bottom go too.
  const re = /cookie|consent|gdpr|privacy choices|we use cookies|newsletter|subscribe to our|принима|файлы cookie/i;
  let hidden = 0;
  for (const el of document.querySelectorAll('body *')) {
    const s = getComputedStyle(el);
    if (s.position !== 'fixed' && s.position !== 'sticky') continue;
    const r = el.getBoundingClientRect();
    const text = (el.innerText || '').slice(0, 2000);
    const id = (el.id + ' ' + el.className).toString();
    const overlay = r.width * r.height > innerWidth * innerHeight * 0.3 && s.position === 'fixed';
    const bottom = s.position === 'fixed' && r.top > innerHeight * 0.45;
    if (re.test(text) || re.test(id) || overlay || bottom) { el.style.setProperty('display', 'none', 'important'); hidden++; }
  }
  for (const el of document.querySelectorAll('#onetrust-consent-sdk, #CybotCookiebotDialog, .osano-cm-window, [aria-modal=true]')) {
    el.style.setProperty('display', 'none', 'important'); hidden++;
  }
  document.documentElement.style.setProperty('overflow', 'visible', 'important');
  document.body.style.setProperty('overflow', 'visible', 'important');
  return hidden;
}"""
FIND = r"""(phrases) => {
  const norm = s => s.replace(/[    ]/g, ' ').replace(/[‘’]/g, "'").replace(/[“”]/g, '"')
                     .replace(/[–—−]/g, '-').toLowerCase();
  const vis = el => { const s = getComputedStyle(el); return s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity !== 0; };
  const box = r => ({x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height});
  const union = rs => { const x = Math.min(...rs.map(r => r.x)), y = Math.min(...rs.map(r => r.y));
    return {x, y, w: Math.max(...rs.map(r => r.x + r.w)) - x, h: Math.max(...rs.map(r => r.y + r.h)) - y}; };
  // One flat string of visible text; each character remembers its node and offset; whitespace runs collapse.
  // Text nodes of one block join directly («Build your <a>own</a> harness»), blocks are separated by a space.
  const blockOf = el => { while (el && el !== document.body && /^inline/.test(getComputedStyle(el).display)) el = el.parentElement; return el; };
  const map = [];
  let flat = '', lastBlock = null;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {acceptNode: n => {
    const p = n.parentElement;
    if (!p || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|svg)$/i.test(p.tagName) || !vis(p)) return NodeFilter.FILTER_REJECT;
    return NodeFilter.FILTER_ACCEPT; }});
  for (let n; (n = walker.nextNode());) {
    const block = blockOf(n.parentElement);
    if (block !== lastBlock && flat && !flat.endsWith(' ')) { flat += ' '; map.push(null); }
    lastBlock = block;
    const t = norm(n.data);
    for (let i = 0; i < t.length; i++) {
      const c = /\s/.test(t[i]) ? ' ' : t[i];
      if (c === ' ' && (flat.endsWith(' ') || flat === '')) continue;
      flat += c; map.push([n, i]);
    }
  }
  // A phrase that is not on the page: what is there instead (KGGpiYJWXHU 8.10: «3,000,000+» was asked, the page says
  // «3,403,091» — a second shot just to learn that). Numbers with the same first digit, or sentences with its words.
  const near = want => {
    const out = new Set();
    if (/\d/.test(want)) {
      const d0 = want.match(/\d/)[0], digits = want.replace(/\D/g, '').length;
      for (const m of flat.matchAll(/\d[\d.,]*\d(?:\s?[km]\b|\+)?|\d(?:\s?[km]\b|\+)?/g)) {
        const s = m[0].trim(), n = s.replace(/\D/g, '').length;
        if (s[0] === d0 && Math.abs(n - digits) <= 2) out.add(s);
        if (out.size >= 6) break;
      }
    } else {
      const words = want.split(' ').filter(w => w.length > 3);
      for (const s of flat.split(/(?<=[.!?])\s/)) {
        if (words.length && words.filter(w => s.includes(w)).length >= Math.ceil(words.length * 0.6)) out.add(s.trim().slice(0, 140));
        if (out.size >= 4) break;
      }
    }
    return [...out];
  };
  const main = document.querySelector('article, main, [role=main]');
  // First every range, then the marker: live ranges follow splitText, so earlier marks do not move later ones.
  const found = phrases.map(phrase => {
    const want = norm(phrase).replace(/\s+/g, ' ').trim();
    const hits = [];
    for (let at = flat.indexOf(want); at >= 0 && hits.length < 12; at = flat.indexOf(want, at + 1)) {
      const [sn, so] = map[at], [en, eo] = map[at + want.length - 1];
      const range = document.createRange();
      range.setStart(sn, so); range.setEnd(en, eo + 1);
      const lines = [...range.getClientRects()].filter(r => r.width > 1 && r.height > 1).map(box);
      if (!lines.length) continue;
      hits.push({range, lines, main: !!(main && main.contains(sn.parentElement))});
    }
    if (!hits.length) return {phrase, box: null, count: 0, near: near(want)};
    const hit = hits.find(h => h.main) || hits[0];
    return {phrase, range: hit.range, box: union(hit.lines), lines: hit.lines, count: hits.length,
            text: hit.range.toString().replace(/\s+/g, ' ').trim().slice(0, 160)};
  });
  found.forEach((f, pi) => {
    if (!f.range) return;
    // Spans around the text pieces of the range only, unstyled until MARK_CSS: the layout does not move.
    const r = f.range, root = r.commonAncestorContainer.nodeType === 3 ? r.commonAncestorContainer.parentNode : r.commonAncestorContainer;
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), pieces = [];
    for (let n; (n = tw.nextNode());) if (r.intersectsNode(n)) pieces.push([n, n === r.startContainer ? r.startOffset : 0,
                                                                           n === r.endContainer ? r.endOffset : n.data.length]);
    const keep = pieces.filter(([n, a, b]) => b > a && n.data.slice(a, b).trim());
    keep.forEach(([n, a, b], i) => {
      const part = a ? n.splitText(a) : n;
      if (b - a < part.data.length) part.splitText(b - a);
      const span = document.createElement('span');
      span.setAttribute('data-obr-mark', String(pi));
      span.setAttribute('data-obr-pos', keep.length === 1 ? '1' : i === 0 ? 'l' : i === keep.length - 1 ? 'r' : 'm');
      part.parentNode.insertBefore(span, part); span.appendChild(part);
    });
    delete f.range;
  });
  const pick = (sel, n) => [...document.querySelectorAll(sel)].filter(vis).map(el => {
    const r = el.getBoundingClientRect();
    return r.width > 4 && r.height > 4 ? Object.assign(box(r), {text: (el.innerText || el.alt || '').replace(/\s+/g, ' ').trim().slice(0, 100)}) : null;
  }).filter(Boolean).slice(0, n);
  const h1 = pick('h1', 1)[0] || null;
  const meta = p => { const m = document.querySelector(`meta[property="${p}"], meta[name="${p}"]`); return m ? m.content.slice(0, 200) : null; };
  return {found, title: h1, headings: pick('h1, h2, h3', 24),
          images: pick('img, picture, video, canvas, figure svg', 40).filter(b => b.w >= 160 && b.h >= 100).slice(0, 16),
          doc_title: document.title.slice(0, 200), site_name: meta('og:site_name'), published: meta('article:published_time'),
          page_h: document.documentElement.scrollHeight, page_w: document.documentElement.scrollWidth};
}"""
WALL = ('just a moment', 'verify you are human', 'attention required', 'access denied', 'are you a robot',
        'checking your browser', 'enable javascript and cookies')


def public(host, cache={}):
    """True when every address of the host is public (no SSRF to the server itself or its neighbours)."""
    if host not in cache:
        try:
            addrs = {i[4][0] for i in socket.getaddrinfo(host, None)}
            cache[host] = bool(addrs) and all(ipaddress.ip_address(a.split('%')[0]).is_global for a in addrs)
        except (OSError, ValueError):
            cache[host] = False
    return cache[host]


def guard(route):
    u = urlsplit(route.request.url)
    if u.scheme in ('data', 'blob') or (u.scheme in ('http', 'https') and u.hostname and public(u.hostname)):
        route.continue_()
    else:
        route.abort()


def regions(found, page_h):
    """`top` plus the regions around phrases below it, merged when they touch."""
    top = min(page_h, TOP_H)
    out = [('top', 0, top)]
    spans = sorted((f['box']['y'] - AROUND[0], f['box']['y'] + f['box']['h'] + AROUND[1])
                   for f in found if f['box'] and f['box']['y'] + f['box']['h'] > top - 80)
    merged = []
    for a, b in spans:
        a, b = max(0, a), min(page_h, b)
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for i, (a, b) in enumerate(merged, 1):
        out.append((f'at-{i}', round(a), round(min(b, a + REGION_MAX))))
    return out


def local(b, y0, y1, dpr):
    """Page css box → image pixels of the shot [y0, y1); None when it is not inside."""
    if not b or b['y'] < y0 or b['y'] + b['h'] > y1:
        return None
    return {k: (round((v - (y0 if k == 'y' else 0)) * dpr) if k in ('x', 'y', 'w', 'h') else v) for k, v in b.items()}


def main(spec):
    spec = json.loads(spec)
    out = Path(spec['out'])
    out.mkdir(parents=True, exist_ok=True)
    width, name = int(spec['width']), spec['name']
    dpr = 3 if width <= 600 else 2
    result = {'url': spec['url'], 'width': width, 'dpr': dpr, 'theme': spec['theme'], 'shots': {}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            ctx = browser.new_context(viewport={'width': width, 'height': 1000}, device_scale_factor=dpr,
                                      color_scheme=spec['theme'], locale='en-US', timezone_id='UTC',
                                      accept_downloads=False, service_workers='block')
            ctx.route('**/*', guard)
            page = ctx.new_page()
            response = page.goto(spec['url'], wait_until='load', timeout=45000)
            try:
                page.wait_for_load_state('networkidle', timeout=8000)
            except Exception:
                pass
            result['final_url'] = page.url
            result['status'] = response.status if response else None
            head = (page.title() + ' ' + page.evaluate("() => (document.body.innerText || '').slice(0, 600)")).lower()
            if (response and response.status >= 400) or any(w in head for w in WALL):
                # A bot wall or an error page is not the real page: no shot, and no attempt to get past it.
                result['blocked'] = page.title()[:160] or f'HTTP {response.status if response else "?"}'
                print(json.dumps(result, ensure_ascii=False))
                return
            # Wake lazy images down the page, then back to the top.
            page_h = page.evaluate('document.documentElement.scrollHeight')
            for y in range(0, min(page_h, SCROLL_MAX), 800):
                page.evaluate(f'window.scrollTo(0, {y})')
                page.wait_for_timeout(120)
            page.evaluate('window.scrollTo(0, 0)')
            try:
                page.wait_for_load_state('networkidle', timeout=6000)
            except Exception:
                pass
            page.wait_for_timeout(600)
            result['hidden_overlays'] = page.evaluate(HIDE)
            page.wait_for_timeout(200)
            plain_parts = []
            found = page.evaluate(FIND, spec['find'])  # inserts the marker spans, still unstyled: nothing visible changes
            page_h = found['page_h']
            for kind, y0, y1 in regions(found['found'], page_h):
                plain_parts.append((kind, y0, y1))
                page.screenshot(path=str(out / f'{name}-{kind}.png'), full_page=True, animations='disabled', caret='hide',
                                clip={'x': 0, 'y': y0, 'width': width, 'height': y1 - y0})
            page.add_style_tag(content=MARK_CSS)
            page.wait_for_timeout(200)
            for kind, y0, y1 in plain_parts:
                page.screenshot(path=str(out / f'{name}-{kind}-marked.png'), full_page=True, animations='disabled', caret='hide',
                                clip={'x': 0, 'y': y0, 'width': width, 'height': y1 - y0})
                result['shots'][kind] = {
                    'image': f'{name}-{kind}.png', 'marked': f'{name}-{kind}-marked.png', 'width': width * dpr,
                    'height': round((y1 - y0) * dpr), 'css_width': width, 'dpr': dpr, 'page_y': [y0, y1],
                    'boxes': {'title': local(found['title'], y0, y1, dpr),
                              'phrases': [dict(phrase=f['phrase'], box=local(f['box'], y0, y1, dpr), text=f.get('text'),
                                               lines=[local(b, y0, y1, dpr) for b in f.get('lines', [])])
                                          for f in found['found'] if local(f['box'], y0, y1, dpr)],
                              'headings': [b for b in (local(h, y0, y1, dpr) for h in found['headings']) if b],
                              'images': [b for b in (local(h, y0, y1, dpr) for h in found['images']) if b]}}
            result['found'] = [{'phrase': f['phrase'], 'count': f['count'], 'text': f.get('text'), 'near': f.get('near') or [],
                                'page_y': round(f['box']['y']) if f['box'] else None} for f in found['found']]
            result.update({k: found[k] for k in ('doc_title', 'site_name', 'published', 'page_h')})
            result['title'] = found['title']['text'] if found['title'] else None
            ctx.close()
        finally:
            browser.close()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1])
