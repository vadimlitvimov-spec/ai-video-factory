"""Local Android Reels measurements. The network registry always stays read-only.
python3 -I -B tools/instagram_curves.py --queue --limit-per-account 1
--all-reels lists all unmeasured active Reels in account order, including trial posts.
--ingest accepts one JSON document via stdin. --import-csv accepts the initial export.
"""
import argparse
import csv
from collections import defaultdict, Counter
from contextlib import closing
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import graphics_archive as arc

MSK = timezone(timedelta(hours=3))
ACCOUNTS = {'demo_creator_1', 'demo_creator_2', 'demo_creator_3', 'demo_creator_4', 'demo_creator_5'}
REEL = re.compile(r'https://www\.instagram\.com/reel/([A-Za-z0-9_-]{9,14})/?')
QUERY = """
SELECT r.order_slug AS slug,r.account,r.donor_id,r.id AS rid,p.word,m.media_id,
       m.permalink,m.published_at,m.duration,json_extract(m.metrics,'$.reach') AS reach,
       json_extract(m.metrics,'$.views') AS views,json_extract(c.profile,'$.username') AS handle
  FROM releases r JOIN publications p ON p.release_id=r.id AND r.account=p.account
  JOIN channel_media m ON m.publication_id=p.id AND p.remote_id=m.media_id
   AND m.account=p.account AND m.platform=p.platform
  JOIN channel_state c ON c.account=m.account AND c.platform=m.platform
 WHERE r.state='published' AND r.kind='video' AND r.order_mode='own-broll'
   AND r.order_slug LIKE 'net-%' AND p.state='published' AND p.format='reels'
   AND p.platform='instagram' AND m.product='REELS' AND m.media_type='VIDEO'
   AND m.deleted_at IS NULL AND m.permalink=p.permalink
   AND m.duration>=12 AND m.duration<60
 ORDER BY m.published_at DESC
"""


def path():
    return arc.STORE / 'instagram.sqlite'


def now():
    return datetime.now(timezone.utc)


def timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError('timezone required')
    return dt.astimezone(timezone.utc)


def catalog():
    with closing(arc.registry()) as db:
        raw = db.execute(QUERY).fetchall()
    counts = {key: Counter(r[key] for r in raw) for key in ('slug','media_id','permalink')}
    result = {}
    for r in raw:
        url = REEL.fullmatch(r['permalink'] or '')
        if (not url or r['handle'] not in ACCOUNTS or not arc.SLUG.fullmatch(r['slug'])
                or any(counts[k][r[k]] != 1 for k in counts) or not arc.donor(r['donor_id'])):
            continue
        result[url[1]] = dict(r, published=timestamp(r['published_at']), last=int(r['duration']))
    return result


def full_catalog(registry=None):
    """Include older posts and trial reels for collection only.

    The ordinary catalog stays the sole source of graphics recommendations.
    A trial can reuse the same order as the main release, so its independent
    storage key uses the stable media ID, never the main release slug.
    """
    base = catalog() if registry is None else registry
    with closing(arc.registry()) as db:
        raw = db.execute("""
            SELECT m.account,m.media_id,m.permalink,m.published_at,m.duration,
                   m.caption,coalesce(p.word,t.word) AS word,t.remote_id AS trial_id,
                   json_extract(m.metrics,'$.reach') AS reach,
                   json_extract(m.metrics,'$.views') AS views,
                   json_extract(c.profile,'$.username') AS handle
              FROM channel_media m
              JOIN channel_state c ON c.account=m.account AND c.platform=m.platform
              LEFT JOIN publications p ON p.id=m.publication_id AND p.remote_id=m.media_id
                   AND p.account=m.account AND p.platform=m.platform AND p.state='published'
              LEFT JOIN trial_reels t ON t.account=m.account AND t.remote_id=m.media_id
                   AND t.state='published'
             WHERE m.platform='instagram' AND m.product='REELS' AND m.media_type='VIDEO'
                   AND m.deleted_at IS NULL AND m.duration>=12 AND m.duration<60
             ORDER BY m.published_at DESC,m.media_id
        """).fetchall()
    counts = Counter(r['media_id'] for r in raw)
    urls = Counter((r['permalink'] or '').rstrip('/') for r in raw)
    result = {}
    for r in raw:
        url = REEL.fullmatch(r['permalink'] or '')
        if (not url or r['handle'] not in ACCOUNTS or not r['media_id']
                or counts[r['media_id']] != 1 or urls[url[0].rstrip('/')] != 1):
            continue
        code = url[1]
        trial = r['trial_id'] is not None
        match = base.get(code)
        if match and any(match[k] != r[k] for k in ('media_id','account','handle','duration')):
            continue
        if match and not trial:
            row = dict(match)
        else:
            prefix = 'trial:' if trial else 'media:'
            row = dict(r,slug=prefix+str(r['media_id']),rid=None,donor_id=None,
                       published=timestamp(r['published_at']),last=int(r['duration']),
                       collection_only=True)
        caption = (r['caption'] or '').strip().partition('\n')[0]
        result[code] = dict(row,trial=trial,caption_start=' '.join(caption.split())[:100])
    return result


def all_reels():
    """One block per account, newest first. Resume only from complete verified curves."""
    listings = full_catalog()
    done = measured(listings)
    pending = [task(code,r) for code,r in listings.items() if r['slug'] not in done]
    return sorted(pending,key=lambda job: job['account'])


def checked(values, last):
    if (not isinstance(values, list) or len(values) != last+1 or not 12 <= last <= 59
            or any(type(v) not in (int,float) or not 0 <= v <= 100 for v in values)
            or values[0] != 100):
        raise ValueError('invalid retention curve')
    return values


def verified_axis(record, listing):
    """The final encoder frame may round across a second boundary.

    Only the on-device end label can override the normal registry floor.
    Keep the raw duration and save the proof with that shorter series.
    """
    last = record.get('last')
    shortened = (record.get('axis_verified') is True and type(last) is int
                 and last == listing['last']-1 and listing['duration'] <= last+1.35)
    if type(last) is not int or (last != listing['last'] and not shortened):
        raise ValueError('mismatched reel end time')
    return checked(record.get('values'),last)


def unpack_points(payload, listing):
    value = json.loads(payload)
    if isinstance(value, dict):
        if (set(value) != {'last','values','axis_verified'} or value.get('axis_verified') is not True
                or value.get('last') != listing['last']-1):
            raise ValueError('invalid axis metadata')
        return verified_axis(value, listing)
    return checked(value,listing['last'])


def validate(record, listings):
    r = listings.get(record['shortcode'])
    if not r or r['handle'] != record['account']:
        raise ValueError('unknown or mismatched reel or owner')
    measured = timestamp(record['measured_at'])
    if not r['published'] <= measured <= now()+timedelta(minutes=5):
        raise ValueError('invalid measurement date')
    values = verified_axis(record, r)
    if record['last'] != r['last']:
        values = dict(axis_verified=True,last=record['last'],values=values)
    views, viewers = record.get('views'), record.get('viewers')
    for count in (views, viewers):
        if count is not None and (type(count) is not int or not 0 <= count < 10**12):
            raise ValueError('invalid audience count')
    if viewers is not None and views is not None and viewers > views:
        raise ValueError('inconsistent audience counts')
    # Never substitute play count for people. Freeze conservative sample proxy on import.
    proxy = min([n for n in (r['reach'],viewers) if type(n) is int and n >= 0],default=0)
    return (r['media_id'],r['account'],r['slug'],record['shortcode'],measured.isoformat(),
            r['duration'],views,viewers,proxy,json.dumps(values,allow_nan=False))


def ingest(records):
    listings = catalog()
    if any(r['shortcode'] not in listings for r in records):
        listings = full_catalog(listings)
    verified = [validate(r,listings) for r in records]
    if not verified or len({v[0] for v in verified}) != len(verified):
        raise ValueError('no data or duplicate media')
    if path().is_symlink():
        raise ValueError('unexpected storage')
    with closing(sqlite3.connect(path(),timeout=1)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS curves(
            media_id TEXT PRIMARY KEY,account TEXT NOT NULL,slug TEXT NOT NULL,
            shortcode TEXT UNIQUE NOT NULL,measured_at TEXT NOT NULL,duration REAL NOT NULL,
            views INTEGER,viewers INTEGER,sample INTEGER NOT NULL,points TEXT NOT NULL)""")
        db.executemany("""INSERT INTO curves VALUES(?,?,?,?,?,?,?,?,?,?)
             ON CONFLICT(media_id) DO UPDATE SET measured_at=excluded.measured_at,
             duration=excluded.duration,views=excluded.views,viewers=excluded.viewers,
             sample=excluded.sample,points=excluded.points
             WHERE curves.account=excluded.account AND curves.slug=excluded.slug
               AND curves.shortcode=excluded.shortcode AND curves.measured_at < excluded.measured_at""",verified)
        return dict(received=len(verified),updated=db.total_changes,points=sum(len(r['values']) for r in records))


def read_csv(filename):
    groups = defaultdict(list)
    with Path(filename).open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f,delimiter=';'):
            url = REEL.fullmatch(r['Ролик'])
            if not url:
                raise ValueError('expected Instagram Reel URL')
            key = (url[1],r['Аккаунт'],r['Дата замера (МСК)'],r['Просмотры ролика'],r['Зрители ролика'])
            groups[key].append((int(r['Секунда']),float(r['Удержание, %'].replace(',','.'))))
    records = []
    for (code,handle,day,views,viewers),rows in groups.items():
        rows.sort()
        if [t for t,v in rows] != list(range(len(rows))):
            raise ValueError('gaps or duplicate seconds')
        # Day-only data: use the earliest possible time, never inflate observation age.
        date = datetime.strptime(day,'%d.%m.%Y').replace(tzinfo=MSK)
        records.append(dict(account=handle,shortcode=code,last=len(rows)-1,
                            values=[v for t,v in rows],measured_at=date.isoformat(),
                            views=int(views),viewers=int(viewers)))
    return records


def readonly(file):
    db = sqlite3.connect(file.as_uri()+'?mode=ro',uri=True,timeout=.25)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    return db


def measured(listings=None):
    if not path().is_file() or path().is_symlink():
        return {}
    listings = catalog() if listings is None else listings
    result = {}
    with closing(readonly(path())) as db:
        for x in db.execute('SELECT * FROM curves ORDER BY measured_at DESC'):
            r = listings.get(x['shortcode'])
            if not r or any(x[k] != r[k] for k in ('media_id','account','slug','duration')):
                continue
            try:
                t = timestamp(x['measured_at'])
                age = (t-r['published']).total_seconds()/3600
                vals = unpack_points(x['points'],r)
                if age < 0 or t > now()+timedelta(minutes=5) or type(x['sample']) is not int:
                    continue
            except (ValueError,TypeError):
                continue
            result[x['slug']] = dict(platform='instagram',slug=x['slug'],account=x['account'],
                public=not r.get('collection_only',False),rid=r['rid'],donor=arc.donor(r['donor_id']),age=age,
                sample=x['sample'],duration=r['duration'],values=[v/100 for v in vals])
    return result


def eligible(item):
    return item.get('public',True) and item['age'] >= 48 and item['sample'] >= 300


def task(code, r):
    info = dict(account=r['handle'],shortcode=code,last=r['last'],views=r['views'],
                viewers=None,word=r['word'] or '')
    if 'caption_start' in r:
        info.update(caption_start=r['caption_start'],published_at=r['published_at'],trial=r['trial'])
    return info


def queue(limit):
    if not 1 <= limit <= 50:
        raise ValueError('limit must be 1..50 per account')
    listings = catalog()
    done = measured(listings)
    frames = set()
    file = arc.STORE/'archive.sqlite'
    if file.is_file():
        with closing(readonly(file)) as db:
            frames = {row[0] for row in db.execute('SELECT slug FROM videos')}
    choices = defaultdict(list)
    for code,r in listings.items():
        old = done.get(r['slug'])
        if (old and old['age'] >= 72 and eligible(old)) or (r['reach'] or 0) < 300:
            continue
        if now()-r['published'] < timedelta(hours=72):
            continue
        # Maximise coverage of strong examples, but include other releases as baselines.
        rank = (r['slug'] in frames,r['reach'],r['published'])
        choices[r['handle']].append((rank,arc.donor(r['donor_id']),task(code,r)))
    result = []
    for acc in sorted(choices):
        seen = set()
        for _,donor,job in sorted(choices[acc],key=lambda t:t[0],reverse=True):
            if donor not in seen:
                result.append(job)
                seen.add(donor)
            if len(seen) == limit:
                break
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--queue',action='store_true')
    action.add_argument('--all-reels',action='store_true')
    action.add_argument('--lookup')
    action.add_argument('--ingest',action='store_true')
    action.add_argument('--import-csv')
    action.add_argument('--stats',action='store_true')
    parser.add_argument('--limit-per-account',type=int,default=1)
    args = parser.parse_args()
    if args.stats:
        pool = measured(full_catalog())
        result = dict(reels=len(pool),points=sum(len(x['values']) for x in pool.values()),
                      eligible=sum(map(eligible,pool.values())),queue=len(queue(50)))
    elif args.queue:
        result = queue(args.limit_per_account)
    elif args.all_reels:
        result = all_reels()
    elif args.lookup:
        result = [task(args.lookup,full_catalog()[args.lookup])]
    elif args.import_csv:
        result = ingest(read_csv(args.import_csv))
    else:
        result = ingest([json.load(sys.stdin)])
    print(json.dumps(result,ensure_ascii=False))


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except (ValueError,TypeError,KeyError,AttributeError,OSError,sqlite3.Error) as err:
        sys.exit(f'Instagram import: {type(err).__name__} - {str(err)[:110]}')
