"""Live GitHub repository page for own B-roll (owner's request 2026-10-01: show the repo like the
Zhilnikov Short wJZvS5kZbxQ — the real page, a camera over it and a marker on the name and on Star).

    github_page.py <owner/repo> <out_dir> <name>

Runs under the Factory interpreter with Playwright; obr sets PLAYWRIGHT_BROWSERS_PATH. Logged out,
light theme (dark until 2026-11-23; GITHUB_THEME=dark), no clicks. Two widths: `narrow` (500 css px: header, files, README with badges) and
`wide` (800 css px: Fork/Star buttons and About). Each has a `marked` twin with the repo name and the
Star button painted with a marker, pixel-aligned with the plain shot, so B-roll can reveal the marker
by a clip. Boxes are in image pixels of their shot. Prints one JSON object.
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

# 2026-11-23 владелец о тёмных страницах GitHub у Ники «привычки» — светлая тема, как весь кремовый мир студии;
# тёмная по-прежнему: GITHUB_THEME=dark.
import os  # noqa: E402
THEME = os.environ.get('GITHUB_THEME', 'light')
SHOTS = {'narrow': {'width': 500, 'dpr': 3, 'max_h': 3000}, 'wide': {'width': 800, 'dpr': 3, 'max_h': 1000}}
MARK_CSS = """
[data-obr-mark]{background:#f6e5a1!important;border-color:#e2c766!important;border-radius:6px!important;
  box-shadow:0 0 0 5px #f6e5a1!important}
[data-obr-mark=l]{border-radius:6px 0 0 6px!important}
[data-obr-mark=m]{border-radius:0!important}
[data-obr-mark=r]{border-radius:0 6px 6px 0!important}
[data-obr-mark],[data-obr-mark] *{color:#4d3800!important}
[data-obr-mark] svg{fill:#c9971c!important;color:#c9971c!important}
[data-obr-mark] .Counter{background:rgba(77,56,0,.14)!important}
"""
FIND = r"""(repo) => {
  const [owner, name] = repo.toLowerCase().split('/');
  const vis = el => { if (!el) return false; const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 4 && r.height > 4 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const box = el => { if (!vis(el)) return null; const r = el.getBoundingClientRect();
    return {x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height, text: (el.innerText || el.alt || '').replace(/\s+/g, ' ').trim().slice(0, 80)}; };
  const union = (a, b) => (a && b) ? {x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.max(a.x + a.w, b.x + b.w) - Math.min(a.x, b.x),
                                       h: Math.max(a.y + a.h, b.y + b.h) - Math.min(a.y, b.y), text: a.text + ' / ' + b.text} : (a || b);
  const links = [...document.querySelectorAll('a[href]')].filter(vis);
  const href = a => (a.getAttribute('href') || '').toLowerCase().replace(/\/$/, '');
  const title = links.find(a => href(a) === '/' + owner + '/' + name && a.innerText.trim().toLowerCase() === name);
  const ownerA = title && links.find(a => href(a) === '/' + owner && a.innerText.trim().toLowerCase() === owner &&
                                     Math.abs(a.getBoundingClientRect().y - title.getBoundingClientRect().y) < 12);
  // Star and Fork: the old counters by id, and since ~10.2026 (no ids, order KGGpiYJWXHU 8.10: no Star on all five
  // repositories) buttons whose class names carry StarButton / ForkButton or whose text starts with Star / Fork.
  const button = (id, cls, word) => {
    const c = document.querySelector(id);
    if (vis(c)) return [c.closest('a, button'), c.innerText.trim()];
    const b = [...document.querySelectorAll(`a[class*="${cls}"], button[class*="${cls}"]`)].find(vis) ||
              [...document.querySelectorAll('a, button')].filter(vis).find(e => new RegExp('^' + word + '\\s*[\\d.,]+\\s*[km]?\\b', 'i').test((e.innerText || '').trim()));
    if (!b) return [null, null];
    const m = (b.innerText || '').replace(/\s+/g, ' ').match(new RegExp(word + '\\s*([\\d.,]+\\s*[km]?)', 'i'));
    return [b, m ? m[1].replace(/\s+/g, '').toLowerCase() : null];
  };
  const [star, starText] = button('#repo-stars-counter-star', 'StarButton', 'Star');
  const [fork, forkText] = button('#repo-network-counter', 'ForkButton', 'Fork');
  const art = document.querySelector('article.markdown-body');
  const heading = art ? [...art.querySelectorAll('h1, h2')].find(vis) : null;
  // Badges: small images near the top of the README. GitHub proxies them through camo; the original
  // address stays in data-canonical-src.
  const src = i => (i.getAttribute('data-canonical-src') || i.src || '') + ' ' + (i.alt || '');
  const top = heading ? heading.getBoundingClientRect().y + scrollY : 0;
  const badges = art ? [...art.querySelectorAll('img')].slice(0, 30).filter(vis).filter(i => {
      const r = i.getBoundingClientRect();
      return r.height >= 14 && r.height <= 70 && r.width <= 420 && r.y + scrollY < top + 600; }).slice(0, 12) : [];
  const starsBadge = badges.find(i => /github\/stars|stargazers/i.test(src(i))) ||
                     badges.find(i => /\bstars?\b/i.test(src(i)) && !/history|rank/i.test(src(i)));
  const aboutH = [...document.querySelectorAll('h2, h3')].find(h => vis(h) && h.innerText.trim() === 'About');
  const aboutP = aboutH ? [...aboutH.parentElement.querySelectorAll('p')].find(vis) : null;
  // One marker band over «owner / repo»: owner span, the «/» span and the name, joined by their shadows.
  let parts = title ? [[title, '1']] : [];
  if (ownerA && title) {
    const l = ownerA.closest('[itemprop=author]') || ownerA, r = title.closest('[itemprop=name]') || title;
    const m = l.nextElementSibling;
    parts = [[l, 'l'], ...(m && m !== r && m.innerText.trim() === '/' ? [[m, 'm']] : []), [r, 'r']];
  }
  if (star) parts.push([star, '1']);
  for (const [el, role] of parts) el.setAttribute('data-obr-mark', role);
  return {repo_name: union(box(ownerA), box(title)), star: box(star), star_text: starText,
          fork: box(fork), fork_text: forkText, readme_heading: box(heading),
          badges: badges.map(i => Object.assign(box(i), {src: src(i).slice(0, 160)})), stars_badge: box(starsBadge), about: box(aboutP),
          page_h: document.documentElement.scrollHeight, page_w: document.documentElement.scrollWidth,
          canonical: title ? title.getAttribute('href').replace(/^\//, '') : null};
}"""


def scaled(b, dpr, height):
    """CSS box → image pixels; None when the element is not inside the captured part of the page."""
    if not b or b['y'] + b['h'] > height:
        return None
    return {k: (round(v * dpr) if k in ('x', 'y', 'w', 'h') else v) for k, v in b.items()}


def main(repo, out_dir, name):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result = {'url': 'https://github.com/' + repo, 'shots': {}}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for kind, spec in SHOTS.items():
                ctx = browser.new_context(viewport={'width': spec['width'], 'height': 1000}, device_scale_factor=spec['dpr'],
                                          color_scheme=THEME, locale='en-US', timezone_id='UTC')
                page = ctx.new_page()
                # Not «networkidle» on goto: GitHub sometimes never goes quiet (KGGpiYJWXHU 8.10: 60 s timeout and no
                # shot, the same page took 14 s a minute later). Loaded page, then at most 8 s for the network to settle.
                page.goto(result['url'], wait_until='load', timeout=45000)
                try:
                    page.wait_for_load_state('networkidle', timeout=8000)
                except Exception:
                    pass
                page.wait_for_timeout(1200)
                found = page.evaluate(FIND, repo)
                height = min(found['page_h'], spec['max_h'])
                clip = {'x': 0, 'y': 0, 'width': spec['width'], 'height': height}
                plain, marked = out / f'{name}-{kind}.png', out / f'{name}-{kind}-marked.png'
                page.screenshot(path=str(plain), full_page=True, clip=clip, animations='disabled', caret='hide')
                page.add_style_tag(content=MARK_CSS)
                page.wait_for_timeout(200)
                page.screenshot(path=str(marked), full_page=True, clip=clip, animations='disabled', caret='hide')
                dpr = spec['dpr']
                result['shots'][kind] = {
                    'image': plain.name, 'marked': marked.name, 'width': spec['width'] * dpr, 'height': round(height * dpr),
                    'css_width': spec['width'], 'dpr': dpr,
                    'boxes': {k: scaled(found[k], dpr, height) for k in ('repo_name', 'star', 'fork', 'readme_heading', 'stars_badge', 'about')},
                    'badges': [b for b in (scaled(b, dpr, height) for b in found['badges']) if b],
                    'star_text': found['star_text'], 'fork_text': found['fork_text'], 'canonical': found['canonical']}
                ctx.close()
        finally:
            browser.close()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main(*sys.argv[1:4])
