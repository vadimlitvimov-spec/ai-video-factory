"""Scene retrieval for graphics. Re-evaluate the evidence on every request.
No network or generation. Run with stage5/align-venv/bin/python -I -B.
"""
import argparse
import json
import math
import os
import re
import sys
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median, quantiles

if __name__ == '__main__':
    sys.path[:0] = [str(Path(__file__).resolve().parent), '/opt/video-factory-own-broll/tools']
import graphics_archive as arc
from writer_rag import encode

# One snapshot of the actual retention curve, never a proxy based on overall views.
QUERY = """
 SELECT r.order_slug AS slug,r.account,r.donor_id,r.id,m.duration,y.points,
        json_extract(m.metrics,'$.engaged_views') AS engaged,
        json_extract(m.metrics,'$._privacy_status') AS visibility,
        (julianday(y.ok_at)-julianday(m.published_at))*24 AS age
 FROM releases r JOIN publications p ON p.release_id=r.id
 JOIN channel_media m ON m.publication_id=p.id AND m.account=r.account
 JOIN youtube_video_retention y ON y.account=m.account AND y.media_id=m.media_id
 WHERE r.state='published' AND r.kind='video' AND r.order_slug LIKE 'net-%'
   AND p.state='published' AND m.platform='youtube' AND y.status='ready'
   AND json_extract(m.metrics,'$._analytics_status')='ready'
   AND json_extract(m.metrics,'$.engaged_views')>=300
   AND (julianday(y.ok_at)-julianday(m.published_at))*24 >= 48
 ORDER BY m.published_at DESC
"""
# Descriptions are stored for analysis, never spliced into an agent instruction.
TAGS = {
    'demo': r'видеоклип|демо[- ]?видео|realvideoclip|\.mp4|реальн\w* видео',
    'contrast': r'сравнен|до и после|вместо|против|контраст|слева.{1,55}справа|раздел[её]н',
    'amount': r'шкала|шкал[уы]|сч[её]тчик|спидометр|индикатор|диаграмм|одометр|график[аиу]? |цифр',
    'physical': r'макро[ -]?фото|крупны[йм] план|фотореалист|фотографи',
    'transform': r'перестраив|превращ|трансформ|собира[ею]|раскладыва|раскрыва|схлопыва',
    'flow': r'стрелк|кабел|провод|конвейер|соединя|цепочк',
    'interface': r'скрин|окно|сайт|интерфейс|страниц[аыеу]|realpagepan',
    'brand': r'логотип|лого\b',
    'character': r'краб',
}


def curve(row):
    points = json.loads(row['points'])
    if len(points) != 100:
        return None
    values = []
    for i,point in enumerate(points,1):
        v = float(point['watch_ratio'])
        if not math.isfinite(v) or v < 0 or not math.isclose(float(point['elapsed_ratio']),i/100,abs_tol=.001):
            return None
        values.append(v)
    return dict(slug=row['slug'], account=row['account'], donor=arc.donor(row['donor_id']),
                rid=row['id'], public=row['visibility']=='public', age=row['age'], engaged=row['engaged'],
                duration=row['duration'], values=values)


def curves():
    with closing(arc.registry()) as db:
        raw = db.execute(QUERY).fetchall()
    result = {}
    counts = Counter(r['slug'] for r in raw)
    for r in raw:
        if counts[r['slug']]!=1 or not 12 <= (r['duration'] or 0) <= 101:
            continue
        try:
            item = curve(r)
        except (ValueError,TypeError,KeyError):
            continue
        if item and item['donor']:
            result[r['slug']] = item
    return result


def confirmed(video,item):
    """Match the published take, not a discarded version of the same order."""
    slug = video['slug']
    if (not item['public'] or video['account'] != item['account'] or video['donor'] != item['donor']
            or abs(video['duration'] - item['duration']) > 1.25 or not arc.SLUG.fullmatch(slug)
            or not re.fullmatch(r'[A-Za-z0-9_-]+',item['rid'])):
        return False
    try:
        cap = arc.read(arc.NET / 'releases' / item['rid'] / 'caption-agent.json')
        if arc.speech_hash(cap['material']['speech']) != video['speech']:
            return False
        for parent in ['jobs','purged']:
            review = arc.ROOT / parent / slug / 'delivery/review.json'
            if review.is_file():
                return arc.read(review)['speed']['sha256'] == video['sha']
    except (OSError,ValueError,TypeError,KeyError):
        return False
    return False


def ratio(item, start, end):
    """Smooth over adjacent points. Replays above 100% get no extra credit."""
    if end > item['duration'] - 2:
        return None
    def level(sec):
        mid = round(sec*100 / item['duration']) - 1
        return median(item['values'][max(0,mid-1):mid+2])
    before,after = level(start),level(end)
    if before <= 0 or min(1.,before)*item['engaged'] < 100:
        return None
    return min(1.,after/before)


def reel_ratio(item, a, b):
    """Use only the native integer-second samples inside the scene.
    Reach is a conservative proxy for sample size, not a count of retained people.
    """
    if b >= len(item['values']) or b > item['duration'] - 2 or b <= a:
        return None
    before, after = item['values'][a], item['values'][b]
    if before <= .005 or (before-.005)*item['sample'] < 100:
        return None
    # Native labels are usually whole percents. Never reward a replay or a rounding tie.
    return (min(1., after/before), max(0.,min(1.,(after-.005)/(before+.005))),
            min(1.,(after+.005)/(before-.005)))


def reel_grade(item, a, b, peers):
    a,b = math.ceil(a),math.floor(b)
    value = reel_ratio(item,a,b)
    if value is None:
        return None
    refs = {}
    for p in peers:
        if (p.get('platform')!='instagram' or p['account']!=item['account'] or p['age']<72
                or p['donor']==item['donor'] or p['donor'] in refs or p['sample']<300
                or abs(p['duration']-item['duration'])>5):
            continue
        r = reel_ratio(p,a,b)
        if r is not None:
            refs[p['donor']] = r
        if len(refs)==40:
            break
    if len(refs)<15:
        return None
    center, lower, upper = zip(*refs.values())
    baseline = median(center)
    q1,_,q3 = quantiles(center,n=4,method='inclusive')
    delta = 100*(value[0]-baseline)
    high = delta>=3 and value[0]>=q3 and value[1]>median(upper)
    low = delta<=-3 and value[0]<=q1 and value[2]<median(lower)
    return dict(a=a,b=b,hold=value[0],baseline=baseline,peers=len(refs),delta=delta,
                outcome='high' if high else 'low' if low else 'typical')


def grade(scene, item, peers):
    # The first three seconds of Shorts omit early swipes. Skip CTA and ambiguous intervals.
    a,b = max(3.,scene['start']),min(scene['stop'],item['duration']-3)
    if b-a < 1.45 or re.search(r'\bcta\b|пиши в коммент|пришлю в директ',scene['idea']+' '+scene['words'],re.I):
        return None
    if item.get('platform')=='instagram':
        return reel_grade(item,a,b,peers)
    value = ratio(item,a,b)
    if value is None:
        return None
    values = []
    for p in peers:
        if p['account']!=item['account'] or p['donor']==item['donor'] or p['age']<72:
            continue
        if abs(p['duration']-item['duration'])>5:
            continue
        r = ratio(p,a,b)
        if r is not None:
            values.append(r)
        if len(values)==40:
            break
    if len(values)<15:
        return None
    baseline = median(values)
    q1,_,q3 = quantiles(values,n=4,method='inclusive')
    diff = 100*(value-baseline)
    outcome = 'high' if diff>=3 and value>=q3 else 'low' if diff<=-3 and value<=q1 else 'typical'
    return dict(a=a,b=b,hold=value,baseline=baseline,peers=len(values),delta=diff,outcome=outcome)


def evaluate(db,pool=None):
    if pool is None:
        pool = curves()
    active = {}
    for video in db.execute('SELECT * FROM videos'):
        item = pool.get(video['slug'])
        if item and confirmed(video,item):
            item['duration'] = video['duration']
            active[video['slug']] = dict(item, style=video['style'])
    results = []
    for slug,item in active.items():
        rows = db.execute("""SELECT *,min(end,coalesce(lead(start) over (order by start),end)) AS stop
                             FROM scenes WHERE slug=? ORDER BY start""",(slug,)).fetchall()
        for row in rows:
            score = grade(row,item,pool.values())
            if score is None:
                continue
            tags = [key for key,pattern in TAGS.items() if re.search(pattern,row['idea'],re.I)]
            results.append(dict(row, **score, tags=tags, donor=item['donor'],style=item['style'],
                                account=item['account'], platform=item.get('platform','youtube'), phase='early' if score['a'] < 10 else 'body'))
    return results, len(pool), len(active)


def supported_tags(scored, excluded=''):
    """Require evidence across independent source topics. No single hit becomes a rule."""
    groups = defaultdict(lambda: defaultdict(list))
    for r in scored:
        if r['donor']==excluded:
            continue
        for tag in r['tags']:
            groups[r['style'],r['phase'],tag][r['donor']].append(r['delta'])
    supported = set()
    for key,by_source in groups.items():
        effects = [median(x) for x in by_source.values()]
        if len(effects)>=3 and median(effects)>0 and sum(x>=3 for x in effects)>=2:
            supported.add(key)
    return supported


def repeated(scored, excluded=''):
    supported = supported_tags(scored,excluded)
    return [r for r in scored if r['donor']!=excluded and r['outcome']=='high'
            and any((r['style'],r['phase'],tag) in supported for tag in r['tags'])]


def instagram_evidence(db):
    import instagram_curves as ig
    pool = ig.measured()
    valid = {s:item for s,item in pool.items() if ig.eligible(item)}
    rows,_,active = evaluate(db,valid)
    return rows,dict(measured=len(pool),eligible=len(valid),matched=active,graded=len(rows))


def instagram_scenes(db):
    """Read-only diagnostic. Raw endpoints are observations, never recommendations."""
    import instagram_curves as ig
    pool = ig.measured()
    result = []
    for video in db.execute('SELECT * FROM videos'):
        item = pool.get(video['slug'])
        if not item or not confirmed(video,item):
            continue
        for scene in db.execute("""SELECT *,min(end,coalesce(lead(start) over (order by start),end)) AS stop
                                   FROM scenes WHERE slug=? ORDER BY start""",(video['slug'],)):
            a,b = math.ceil(scene['start']),math.floor(scene['stop'])
            if not (0 <= a < b < len(item['values'])):
                continue
            result.append(dict(slug=video['slug'],num=scene['num'],start=a,stop=b,
                 from_pct=round(100*item['values'][a],2),to_pct=round(100*item['values'][b],2)))
    return result


def preferred(instagram, youtube, excluded=''):
    """Instagram first. YouTube is a fallback, never additional Instagram evidence."""
    reels = repeated(instagram,excluded)
    known = {(r['slug'],r['num']) for r in instagram}
    # Repeated weak Reels for the same technique also block cross-platform substitutions.
    negative = [dict(r,delta=-r['delta'],outcome='high' if r['outcome']=='low' else 'other')
                for r in instagram]
    blocked = supported_tags(negative,excluded)
    backup = [r for r in repeated(youtube,excluded)
              if (r['slug'],r['num']) not in known and
              not any((r['style'],r['phase'],k) in blocked for k in r['tags'])]
    return reels,backup


def vectors(db,rows,queries):
    # Compute outside the lock and only for scored scenes. Use actual narration for similarity.
    missing = [r for r in rows if not r['vec']][:48 if queries else None]
    texts = list(queries) + [r['words'] for r in missing]
    if not texts:
        return []
    embedded = list(encode(texts))
    if missing:
        payload = []
        for scene,vec in zip(missing,embedded[len(queries):]):
            scene['vec'] = vec.astype('<f4').tobytes()
            payload.append((scene['vec'],scene['slug'],scene['num'],scene['frame']))
        try:
            with db:
                db.executemany('UPDATE scenes SET vec=? WHERE slug=? AND num=? AND frame=?',payload)
        except sqlite3.Error:
            if not queries:
                raise
    return embedded[:len(queries)]


def anchors(s):
    ignore = {'claud','chatg','плаги','прогр','серви','созда','через','тепер','можно',
              'одног','котор','после','нейро','тебе','автом'}
    return {w[:5] for w in re.findall('[a-zа-я]{4,}',s.casefold().replace('ё','е'))} - ignore


def choose(candidates,needles,style,queries):
    import numpy as np
    ranked = []
    for r in candidates:
        if r['style']!=style or not r['vec'] or len(r['vec'])!=384*4:
            continue
        v = np.frombuffer(r['vec'],dtype='<f4')
        for i,q in enumerate(needles):
            sim = float(v @ q)
            if not .68 <= sim <= 1.001:
                continue
            # A matching product name alone is too weak. Require a second detail for borderline results.
            if sim < .82 and not anchors(queries[i]) & anchors(r['words']):
                continue
            if (i == 0 and r['phase'] == 'body') or (i >= 3 and r['phase'] == 'early'):
                continue
            score = sim + min(12,r['delta'])*.004
            ranked.append((score,sim,i,r))
    selected,used,beats = [],set(),set()
    for _,sim,i,row in sorted(ranked,key=lambda x:-x[0]):
        if i in beats or row['donor'] in used or not arc.DIGEST.fullmatch(row['frame']):
            continue
        path = arc.FRAMES/(row['frame']+'.jpg')
        if path.is_symlink() or not path.is_file() or arc.digest(path)!=row['frame']:
            continue
        used.add(row['donor'])
        beats.add(i)
        selected.append(dict(frame=row['frame'],beat=i+1,cue=' '.join(queries[i].split())[:110],
                             similarity=round(sim,3),slug=row['slug'],
                             num=row['num'],lift=round(row['delta'],1),platform=row.get('platform','youtube')))
        if len(selected)==2:
            break
    return selected


def sections(slug):
    data = arc.read(arc.ROOT/'jobs'/slug/'script/script.json')
    return [str(x['spoken_text'])[:320] for x in data.get('beats',[])
            if not str(x.get('id','')).lower().startswith('cta') and x.get('spoken_text')][:20]


def target(slug,style):
    if style not in ('kinetic','crab') or not arc.SLUG.fullmatch(slug):
        return None
    rows = arc.orders(slug)
    if len(rows)!=1 or rows[0]['state'] not in ('starting','producing'):
        return None
    row = rows[0]
    d = arc.ROOT/'jobs'/slug
    if d.is_symlink():
        return None
    job = arc.read(d/'job.json')
    if (job.get('slug')!=slug or job.get('account')!=row['account'] or not row['donor_id']
            or job.get('pipeline')!='lite' or job.get('mode')!='own-broll-v1'
            or job.get('studio_graphics') or job.get('skill_heroine') or not job.get('broll_skill')
            or bool(job.get('kinetic_graphics'))!=(style=='kinetic')):
        return None
    return arc.donor(row['donor_id'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--stats',action='store_true')
    mode.add_argument('--instagram-scenes',action='store_true')
    mode.add_argument('--suggest')
    parser.add_argument('--style',choices=('crab','kinetic'))
    args = parser.parse_args()
    excluded,queries = '',[]
    if args.suggest:
        excluded = target(args.suggest,args.style)
        if not excluded or not (queries:=sections(args.suggest)):
            print('[]')
            return
    if args.instagram_scenes:
        import instagram_curves as ig
        with closing(ig.readonly(arc.STORE/'archive.sqlite')) as db:
            print(json.dumps(instagram_scenes(db)))
        return
    with closing(arc.archive()) as db:
        try:
            igrows,info = instagram_evidence(db)
        except (sqlite3.Error,OSError,ValueError,TypeError,ImportError,KeyError) as err:
            igrows,info = [],dict(unavailable=type(err).__name__)
        try:
            rows,total,active = evaluate(db)
        except (sqlite3.Error,OSError,ValueError,TypeError,KeyError):
            if not igrows:
                raise
            rows,total,active = [],0,0
        primary,backup = preferred(igrows,rows,excluded)
        if args.stats:
            vectors(db,rows,[])
            vectors(db,igrows,[])
            info['examples'] = dict(Counter(r['style'] for r in primary))
            print(json.dumps(dict(archive=db.execute('SELECT count(*) FROM videos').fetchone()[0],
                                  scenes=db.execute('SELECT count(*) FROM scenes').fetchone()[0],
                                  curves=total,matched=active,graded=len(rows),
                                  outcomes=dict(Counter(r['outcome'] for r in rows)),
                                  examples=dict(Counter(r['style'] for r in backup)),instagram=info)))
        else:
            if not any(r['style']==args.style for r in primary+backup):
                vectors(db,[r for r in igrows+rows if not r['vec']][:48],[])
            print(json.dumps(suggest(db,primary,backup,args.style,queries)))


def suggest(db,primary,backup,style,queries):
    # A well matched Instagram example takes the whole turn. Do not mix the signals.
    for candidates in (primary,backup):
        related = [r for r in candidates if r['style']==style]
        if not related:
            continue
        needles = vectors(db,related,queries)
        selected = choose(related,needles,style,queries)
        if selected:
            return selected
    return []


if __name__ == '__main__':
    os.umask(0o077)
    os.nice(7)
    main()
