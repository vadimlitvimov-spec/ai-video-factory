"""Local contact sheets from the delivered edit, keyed by its SHA-256, never raw B-roll.
No writes to releases, orders or the registry. Run with stage5/align-venv/bin/python -I -B.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

CODE = Path('/opt/video-factory-own-broll')
BASE = Path('/srv/video-factory')
ROOT = BASE / 'projects/own-broll-mode'
NET = BASE / 'network'
STORE = ROOT / 'graphics-rag'
FRAMES = STORE / 'frames'
SLUG = re.compile(r'net-[a-zA-Z0-9_-]{3,110}')
DIGEST = re.compile(r'[0-9a-f]{64}')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def speech_hash(text):
    return hashlib.sha256(' '.join(text.split()).encode()).hexdigest()


def registry():
    db = sqlite3.connect((NET / 'registry.sqlite').as_uri() + '?mode=ro', uri=True, timeout=.35)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    return db


def archive():
    db = sqlite3.connect(STORE / 'archive.sqlite', timeout=1)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript("""
      CREATE TABLE IF NOT EXISTS videos(
        slug TEXT PRIMARY KEY, sha TEXT NOT NULL, speech TEXT NOT NULL, account TEXT NOT NULL,
        donor TEXT NOT NULL, style TEXT NOT NULL, duration REAL NOT NULL, saved_at TEXT DEFAULT CURRENT_TIMESTAMP);
      CREATE TABLE IF NOT EXISTS scenes(
        slug TEXT REFERENCES videos(slug) ON DELETE CASCADE, num INTEGER, start REAL, end REAL,
        words TEXT, idea TEXT, frame TEXT, vec BLOB, PRIMARY KEY(slug,num));
    """)
    return db


def donor(key):
    return re.sub(r'#v\d+$', '', key or '')


def orders(slug=None):
    sql = """SELECT order_slug AS slug,id,account,donor_id,state FROM releases
             WHERE kind='video' AND order_mode='own-broll' AND order_slug LIKE 'net-%' """
    if slug is None:
        sql += "AND state IN ('published','ready') ORDER BY state,id DESC"
        params = ()
    else:
        sql += "AND state IN ('starting','producing','ready','published') AND order_slug=?"
        params = (slug,)
    with closing(registry()) as db:
        return db.execute(sql, params).fetchall()


def normal(s):
    return re.sub('[^a-zа-я0-9]', '', s.casefold().replace('ё', 'е'))


def kinetic(work):
    # 'frame' is a representative still, NOT a cut. Match words on exact token boundaries.
    tokens, joined = [], ''
    for line in (work / 'public/audio/words_frames.txt').read_text(encoding='utf-8').splitlines():
        m = re.fullmatch(r'\s*(\d+)\.\.\s*(\d+)\s*\(\s*[\d.]+s\)\s+(.+?)\s*', line)
        if m and (word := normal(m[3])):
            tokens.append((len(joined), len(joined)+len(word), int(m[1]), int(m[2]), m[3]))
            joined += word
    starts = {t[0]: i for i,t in enumerate(tokens)}
    ends = {t[1]: i for i,t in enumerate(tokens)}
    board = read(work / 'storyboard.json')
    for s in board if isinstance(board, list) else board.get('scenes', []):
        key = normal(str(s.get('phrase') or ''))
        frame = s.get('frame')
        if not key or not isinstance(frame, int):
            continue
        hits = [(starts[m.start()], ends[m.end()]) for m in re.finditer(key, joined)
                if m.start() in starts and m.end() in ends]
        if len(hits) != 1:
            continue
        i,j = hits[0]
        a,b = tokens[i][2],tokens[j][3]
        if a-6 <= frame <= b+6:
            yield a/30, b/30, ' '.join(x[4] for x in tokens[i:j+1]), str(s.get('idea') or '')[:320]


def crab(work, speed):
    # Ranges in the storyboard and words.txt are in pre-speed seconds.
    words = []
    for line in (work / 'words.txt').read_text(encoding='utf-8').splitlines():
        parts = line.split('\t', 3)
        if len(parts) == 4 and parts[0].isdigit():
            words.append(((float(parts[1])+float(parts[2]))/2, parts[3]))
    text = (work / 'раскадровка.md').read_text(encoding='utf-8')
    headings = re.split(r'(?m)^#{2,4}\s+', text)
    for part in headings[1:]:
        title, _, body = part.partition('\n')
        if not re.match(r'(?i)^(?:сцена\s*|s)\d+', title):
            continue
        interval = re.search(r'(\d{1,2}[.,]\d+)\s*[сs]?\s*(?:[-–—]|\.\.)\s*(\d{1,2}[.,]\d+)', title)
        if not interval:
            continue
        a,b = (float(t.replace(',', '.')) for t in interval.groups())
        phrase = ' '.join(word for t,word in words if a <= t < b)
        subject = re.search(r'(?i)главный предмет[^\n]{0,255}', body)
        idea = title[:interval.start()].strip(' (:\x60') + ' ' + (subject[0] if subject else '')
        yield a/speed, b/speed, phrase, idea[:320]


def extract(video, spans, frames):
    """Sample three actual frames per span in one bounded, low-priority decode."""
    import av
    with av.open(str(video)) as container:
        stream = container.streams.video[0]
        if abs(float(stream.average_rate) - 30) > .05 or abs(stream.frames-frames) > 5:
            raise ValueError('frame count')
        frames = stream.frames
    indices = [min(frames-1, round(30*(a + (b-a)*pos))) for a,b,_,_ in spans for pos in (.16,.5,.84)]
    if not indices or indices != sorted(set(indices)):
        raise ValueError('unordered or overlapping samples')
    chosen = '+'.join(f'eq(n\\,{n})' for n in indices)
    vf = f'select={chosen},scale=216:384:flags=fast_bilinear,tile=3x1:padding=2:color=black'
    with tempfile.TemporaryDirectory(dir=STORE) as tmp:
        subprocess.run(['/usr/bin/ffmpeg','-nostdin','-v','error','-threads','2','-filter_threads','1',
                        '-i',str(video),'-an','-sn','-vf',vf,'-fps_mode','passthrough',
                        '-threads','1','-q:v','4',tmp+'/%03d.jpg'],
                       check=True, timeout=18, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        files = sorted(Path(tmp).glob('*.jpg'))
        if len(files) != len(spans) or not all(1000 <= p.stat().st_size <= 240000 for p in files):
            raise ValueError('invalid sheets')
        ids = []
        for f in files:
            key = digest(f)
            os.replace(f, FRAMES / (key + '.jpg'))
            ids.append(key)
        return ids


def capture(db, row):
    slug = row['slug']
    if not SLUG.fullmatch(slug) or not row['donor_id']:
        return 'irrelevant'
    d = ROOT / 'jobs' / slug
    if not d.exists() and row['state']=='published':
        d = ROOT / 'purged' / slug
    if d.is_symlink() or not (d / 'delivery/review.json').is_file():
        return 'unavailable'
    review = read(d / 'delivery/review.json')
    info = review.get('speed') or {}
    sha = info.get('sha256') or ''
    if not DIGEST.fullmatch(sha) or info.get('file') != 'final-x1.15.mp4':
        return 'unavailable'
    if db.execute('SELECT 1 FROM videos WHERE slug=? AND sha=?',(slug,sha)).fetchone():
        return 'unchanged'
    video = d / 'delivery/final-x1.15.mp4'
    is_kinetic = review.get('source') == 'kinetic-cutout-reels-v6'
    if is_kinetic:
        work = BASE / 'kinetic-studio/.work' / slug
        if not video.is_file():
            video = work / 'out/final_kinetic.mp4'
        speech = work / 'brief/narration.txt'
        style = 'kinetic'
    else:
        work = BASE / 'skill-studio/videos' / slug
        speech = work / 'order/narration.txt'
        style = 'crab'
    if not video.is_file() or not speech.is_file():
        return 'unavailable'
    job = read(d / 'job.json')
    if (job.get('slug') != slug or job.get('account') != row['account'] or job.get('studio_graphics')
            or job.get('skill_heroine') or job.get('pipeline') != 'lite' or not job.get('broll_skill')
            or bool(job.get('kinetic_graphics')) != is_kinetic):
        return 'other-mode'
    if video.is_symlink() or digest(video) != sha:
        return 'wrong-edit'
    signature = speech_hash(speech.read_text(encoding='utf-8'))
    duration = float(info['duration'])
    if not 12 <= duration <= 100:
        return 'duration'
    raw = kinetic(work) if is_kinetic else crab(work,float(info['factor']))
    spans = []
    for a,b,phrase,idea in sorted(raw):
        b = min(duration,b)
        if not (0 <= a < b and .55 <= b-a <= 14 and phrase.strip()):
            continue
        # Ignore duplicate rows. Normal small cross-fades are allowed.
        if spans and a+.16*(b-a) <= spans[-1][1]-.16*(spans[-1][1]-spans[-1][0])+.04:
            continue
        spans.append((a,b,phrase[:400],idea))
    if not 3 <= len(spans) <= 64:
        return 'no-alignment'
    keys = extract(video, spans, round(duration*30))
    if read(d / 'delivery/review.json').get('speed',{}).get('sha256') != sha:
        return 'changed'
    with db:
        db.execute('DELETE FROM videos WHERE slug=?', (slug,))
        db.execute("""INSERT INTO videos(slug,sha,speech,account,donor,style,duration)
                      VALUES(?,?,?,?,?,?,?)""",(slug,sha,signature,row['account'],donor(row['donor_id']),style,duration))
        db.executemany('INSERT INTO scenes(slug,num,start,end,words,idea,frame) VALUES(?,?,?,?,?,?,?)',
                       [(slug,i,*span,key) for i,(span,key) in enumerate(zip(spans,keys),1)])
    return style


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--capture')
    mode.add_argument('--backfill',action='store_true')
    args = parser.parse_args()
    rows = orders(args.capture)
    if args.capture is not None and len(rows) != 1:
        return
    results = Counter()
    with closing(archive()) as db:
        for row in rows:
            try:
                status = capture(db,row)
            except Exception as exc:
                if not args.backfill:
                    raise
                status = type(exc).__name__
                if results[status]<2:
                    print(row['slug'],status,str(exc)[:96],file=sys.stderr,flush=True)
            results[status] += 1
            if args.backfill and (results['crab']+results['kinetic'])%10==0 and status in ('kinetic','crab'):
                print(dict(results),flush=True)
    print(json.dumps(results),flush=True)


if __name__ == '__main__':
    os.umask(0o077)
    os.nice(7)
    main()
