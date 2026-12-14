#!/opt/video-factory/venv/bin/python
"""Instagram part of the donor scout: whom the trial account follows and the last 12 posts of each, read like a
person through the running server browser (devtools 127.0.0.1:9230, brought up by `donor-scout start`).
A profile page loads its own timeline (graphql user_timeline): likes, comments, slides with image links, pinned,
paid partnership, caption — one page per account, no profile API (it answers 429). Cookies are never exported:
only the own user id (ds_user_id) is read to list the followings.

  scout_ig.py <run> following                  -> ig/following.json
  scout_ig.py <run> profiles [--shard k/n]     -> ig/profiles/<user>.json (resumable; 8-12 s per account)

Owner 2026-10-07: two streams (shard 0/2 in the first tab, 1/2 in its own tab) — not more: the trial account is
throttled by Instagram after bursts.
"""
import json
import random
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

APP_ID = '936619743392459'
FETCH = '''async (path) => { const r = await fetch(path, {credentials:'include', headers:{'X-IG-App-ID':'%s',
 'X-Requested-With':'XMLHttpRequest'}}); return {status:r.status, body: await r.text()}; }''' % APP_ID


def main_page(p, own_tab=False):
    ctx = p.chromium.connect_over_cdp('http://127.0.0.1:9230').contexts[0]
    if own_tab:
        page = ctx.new_page()
    else:
        page = next((pg for pg in ctx.pages if 'instagram.com' in pg.url), None) or (ctx.pages[0] if ctx.pages else ctx.new_page())
    if 'instagram.com' not in page.url:
        page.goto('https://www.instagram.com/', wait_until='domcontentloaded')
        time.sleep(5)
    return page


def blocked(page):
    return any(k in page.url for k in ('accounts/login', 'challenge', 'suspended'))


def following(run, page):
    uid = next((c['value'] for c in page.context.cookies('https://www.instagram.com') if c['name'] == 'ds_user_id'), None)
    if not uid:
        raise SystemExit('Instagram: пробный аккаунт не вошёл (нет ds_user_id)')
    users, max_id = [], ''
    while True:
        r = page.evaluate(FETCH, f'/api/v1/friendships/{uid}/following/?count=50' + (f'&max_id={max_id}' if max_id else ''))
        if r['status'] != 200:
            raise SystemExit(f'Instagram following: HTTP {r["status"]}')
        j = json.loads(r['body'])
        have = {u['username'] for u in users}  # pages repeat accounts
        users += [{'username': u['username'], 'full_name': u.get('full_name', ''), 'pk': str(u.get('pk')),
                   'is_private': u.get('is_private')} for u in j.get('users', []) if u['username'] not in have]
        max_id = j.get('next_max_id')
        if not max_id:
            break
        time.sleep(random.uniform(2.5, 4))
    out = run / 'ig' / 'following.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'uid': uid, 'users': users}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({'following': len(users), 'private': sum(1 for u in users if u['is_private'])}), flush=True)


def nodes(obj, acc):
    if isinstance(obj, dict):
        if obj.get('code') and 'taken_at' in obj and 'like_count' in obj:
            acc.append(obj)
            return acc
        for v in obj.values():
            nodes(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            nodes(v, acc)
    return acc


def best_url(media):
    cands = ((media or {}).get('image_versions2') or {}).get('candidates') or []
    return max(cands, key=lambda c: c.get('width', 0) * c.get('height', 0))['url'] if cands else None


def kind_of(n):
    if n.get('media_type') == 8 or n.get('carousel_media_count'):
        return 'carousel'
    if n.get('product_type') == 'clips' or n.get('media_type') == 2:
        return 'reel'
    return 'photo'


def post_of(n):
    cap = n.get('caption') or {}
    slides = n.get('carousel_media') or []
    return {'code': n['code'], 'kind': kind_of(n), 'taken_at': n.get('taken_at'), 'likes': n.get('like_count'),
            'comments': n.get('comment_count'), 'slides': n.get('carousel_media_count') or len(slides) or 1,
            'pinned': bool(n.get('timeline_pinned_user_ids')), 'paid': bool(n.get('is_paid_partnership')),
            'caption': ((cap.get('text') if isinstance(cap, dict) else '') or '')[:3000],
            'cover_url': best_url(slides[0] if slides else n),
            'slide_urls': [{'url': best_url(s), 'video': bool(s.get('video_versions'))} for s in slides][:20]}


def profile(page, user):
    texts = []

    def grab(resp):
        if '/graphql' not in resp.url:
            return
        try:
            t = resp.text()
        except Exception:
            return
        if 'user_timeline' in t:
            texts.append(t)
    page.on('response', grab)
    try:
        page.goto(f'https://www.instagram.com/{user}/', wait_until='domcontentloaded')
        for _ in range(15):  # the sync API delivers responses only inside its own calls, not in time.sleep
            page.wait_for_timeout(1000)
            if texts:
                break
        page.wait_for_timeout(1000)
    finally:
        page.remove_listener('response', grab)
    if blocked(page):
        raise SystemExit(f'Instagram просит вход/проверку на {user}: {page.url}')
    posts, seen = [], set()
    for t in texts:
        t = t[t.index('{'):] if '{' in t else t
        try:
            objs = [json.loads(t)]
        except ValueError:
            objs = []
            for line in t.splitlines():
                try:
                    objs.append(json.loads(line))
                except ValueError:
                    pass
        for o in objs:
            for n in nodes(o, []):
                if n['code'] not in seen:
                    seen.add(n['code'])
                    posts.append(post_of(n))
    return sorted(posts, key=lambda p: -(p['taken_at'] or 0))


def profiles(run, page, shard=(0, 1)):
    fol = json.loads((run / 'ig' / 'following.json').read_text(encoding='utf-8'))
    out = run / 'ig' / 'profiles'
    out.mkdir(parents=True, exist_ok=True)
    k, n = shard
    public = list({u['username']: u for u in fol['users'] if not u['is_private']}.values())  # the API repeats accounts
    todo = [u for i, u in enumerate(public) if i % n == k and not (out / f"{u['username']}.json").is_file()]
    empty = 0
    for i, u in enumerate(todo, 1):
        try:
            posts = profile(page, u['username'])
        except SystemExit:
            raise
        except Exception as e:  # noqa: BLE001 — one bad profile must not stop the collection
            print(i, u['username'], 'ERROR', str(e)[:200], flush=True)
            time.sleep(10)
            continue
        empty = empty + 1 if not posts else 0
        if empty >= 6:
            raise SystemExit('Instagram 6 профилей подряд не отдал посты — притормаживает, остановился')
        (out / f"{u['username']}.json").write_text(json.dumps({'username': u['username'], 'full_name': u['full_name'],
                                                              'posts': posts}, ensure_ascii=False, indent=1),
                                                  encoding='utf-8')
        print(i, len(todo), u['username'], len(posts), 'posts', flush=True)
        time.sleep(random.uniform(3, 5.5))


def main():
    run, cmd, rest = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    shard = tuple(int(x) for x in rest[rest.index('--shard') + 1].split('/')) if '--shard' in rest else (0, 1)
    with sync_playwright() as p:
        page = main_page(p, own_tab=shard[0] > 0)
        try:
            if blocked(page):
                raise SystemExit(f'Instagram просит вход/проверку: {page.url}')
            if cmd == 'following':
                following(run, page)
            elif cmd == 'profiles':
                profiles(run, page, shard)
            else:
                raise SystemExit(__doc__)
        finally:
            if shard[0] > 0:
                page.close()


if __name__ == '__main__':
    main()
