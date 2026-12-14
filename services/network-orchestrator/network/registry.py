"""The network's registry (SQLite): donors, releases, publications, stats, events, comment replies.

Owner 2026-10-11: every donor once in the whole network, topics never repeat, the statistics teach the scriptwriter
later — so everything the system decides is written here. One file, a rollback journal, short transactions; the root jobs write,
the panel (factory) reads. JSON columns (JSON_COLUMNS) come back decoded. Stdlib only.
"""
import contextlib
import json
import sqlite3

from network import common

SCHEMA = '''
CREATE TABLE IF NOT EXISTS donors(
  id TEXT PRIMARY KEY, url TEXT NOT NULL, platform TEXT NOT NULL DEFAULT 'youtube',
  channel TEXT, channel_id TEXT, lang TEXT, kind TEXT NOT NULL,
  title TEXT, published_at TEXT, duration REAL, views INTEGER, likes INTEGER, comments INTEGER,
  channel_median_views REAL, channel_median_likes REAL,
  status TEXT NOT NULL DEFAULT 'candidate',
  score REAL, verdict TEXT, topic TEXT, tools TEXT, card TEXT,
  collected_at TEXT NOT NULL, screened_at TEXT, picked_for TEXT, used_by TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS donors_status ON donors(status, kind);
CREATE TABLE IF NOT EXISTS releases(
  id TEXT PRIMARY KEY, date TEXT NOT NULL, account TEXT NOT NULL, kind TEXT NOT NULL,
  slot_at TEXT NOT NULL, start_at TEXT NOT NULL, donor_id TEXT, state TEXT NOT NULL,
  order_mode TEXT, order_slug TEXT, attempts INTEGER NOT NULL DEFAULT 0, fallbacks INTEGER NOT NULL DEFAULT 0,
  topic TEXT, tools TEXT, out TEXT, prepared TEXT, error TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS releases_day ON releases(date, account);
CREATE INDEX IF NOT EXISTS releases_state ON releases(state);
CREATE TABLE IF NOT EXISTS publications(
  id INTEGER PRIMARY KEY AUTOINCREMENT, release_id TEXT NOT NULL, account TEXT NOT NULL,
  platform TEXT NOT NULL, format TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0, next_try_at TEXT, remote_id TEXT, permalink TEXT, published_at TEXT,
  error TEXT, receipt TEXT, word TEXT, cleaned_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(release_id, platform, format));
CREATE TABLE IF NOT EXISTS stats(
  publication_id INTEGER NOT NULL, at TEXT NOT NULL, age_hours REAL, metrics TEXT NOT NULL,
  PRIMARY KEY(publication_id, at));
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, kind TEXT NOT NULL, level TEXT NOT NULL,
  account TEXT, release_id TEXT, message TEXT NOT NULL, data TEXT, dedup TEXT, notified_at TEXT);
CREATE INDEX IF NOT EXISTS events_open ON events(notified_at, level);
CREATE TABLE IF NOT EXISTS replies(
  comment_id TEXT PRIMARY KEY, publication_id INTEGER, platform TEXT NOT NULL, at TEXT NOT NULL,
  status TEXT NOT NULL, note TEXT);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT, updated_at TEXT NOT NULL);
'''
JSON_COLUMNS = {'tools', 'card', 'out', 'prepared', 'receipt', 'data', 'metrics', 'value'}
DONOR_STATES = ('candidate', 'screened', 'picked', 'reserve', 'used', 'rejected', 'failed')
RELEASE_STATES = ('planned', 'skipped', 'starting', 'producing', 'produced', 'failed', 'preparing', 'ready', 'held',
                  'publishing', 'published', 'publish_failed')
PUBLICATION_STATES = ('pending', 'publishing', 'published', 'failed', 'skipped')
LEVELS = ('info', 'warn', 'error')
FORMATS = {'carousel': (('instagram', 'carousel'),),  # owner 12.10: YouTube gets only Shorts for now
           'video': (('instagram', 'reels'), ('youtube', 'shorts'))}


def _row(cursor, values):
    row = {}
    for (name, *_), value in zip(cursor.description, values):
        if name in JSON_COLUMNS and isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        row[name] = value
    return row


def _value(name, value):
    if name in JSON_COLUMNS and value is not None and not isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, default=str)
    return value


def connect(path=None):
    """A connection with the schema in place (rows are dicts, JSON columns decoded)."""
    path = path or common.REGISTRY_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    conn.row_factory = _row
    # a rollback journal, not WAL: the panel (factory) reads with mode=ro and cannot create the -shm file a WAL
    # reader needs (13.10: «attempt to write a readonly database»); the root jobs write little and briefly
    conn.execute('PRAGMA journal_mode=DELETE')
    conn.execute('PRAGMA busy_timeout=30000')
    conn.executescript(SCHEMA)
    return conn


@contextlib.contextmanager
def tx(conn=None):
    """A write transaction (BEGIN IMMEDIATE): the root jobs never interleave half-written changes."""
    own = conn is None
    conn = conn or connect()
    conn.execute('BEGIN IMMEDIATE')
    try:
        yield conn
        conn.execute('COMMIT')
    except BaseException:
        conn.execute('ROLLBACK')
        raise
    finally:
        if own:
            conn.close()


def _conn(conn):
    return (conn, False) if conn is not None else (connect(), True)


def _insert(conn, table, row):
    cols = list(row)
    conn.execute(f'INSERT INTO {table}({",".join(cols)}) VALUES({",".join("?" * len(cols))})',
                 [_value(c, row[c]) for c in cols])


def _update(conn, table, key, key_value, fields):
    if not fields:
        return
    cols = list(fields)
    conn.execute(f'UPDATE {table} SET {",".join(c + "=?" for c in cols)} WHERE {key}=?',
                 [_value(c, fields[c]) for c in cols] + [key_value])


def _select(conn, sql, args=()):
    conn, own = _conn(conn)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        if own:
            conn.close()


def _where(filters):
    """{'state': ('a', 'b'), 'kind': 'video', 'date >=': '2026-10-01'} -> (' WHERE …', args); None skips."""
    parts, args = [], []
    for key, value in filters.items():
        if value is None:
            continue
        col, _, op = key.partition(' ')
        if isinstance(value, (list, tuple, set)):
            value = list(value)
            parts.append(f'{col} IN ({",".join("?" * len(value))})')
            args += value
        else:
            parts.append(f'{col} {op or "="} ?')
            args.append(value)
    return (' WHERE ' + ' AND '.join(parts) if parts else ''), args


# ---------- donors ----------

DONOR_REFRESH = ('url', 'platform', 'channel', 'channel_id', 'lang', 'kind', 'title', 'published_at', 'duration',
                 'views', 'likes', 'comments', 'channel_median_views', 'channel_median_likes')


def upsert_donor(donor, conn=None):
    """A collected donor: new -> candidate; known -> only its numbers refresh (the status stays)."""
    conn, own = _conn(conn)
    try:
        if get_donor(donor['id'], conn):
            _update(conn, 'donors', 'id', donor['id'], {k: donor[k] for k in DONOR_REFRESH if k in donor})
        else:
            row = {k: v for k, v in donor.items() if k in DONOR_REFRESH or k in ('id', 'note')}
            row.update(status='candidate', collected_at=common.iso())
            _insert(conn, 'donors', row)
    finally:
        if own:
            conn.close()


def get_donor(donor_id, conn=None):
    rows = _select(conn, 'SELECT * FROM donors WHERE id=?', (donor_id,))
    return rows[0] if rows else None


def donors(status=None, kind=None, picked_for=None, conn=None):
    where, args = _where({'status': status, 'kind': kind, 'picked_for': picked_for})
    return _select(conn, f'SELECT * FROM donors{where} ORDER BY score DESC, collected_at', args)


def set_donor(donor_id, conn=None, **fields):
    conn, own = _conn(conn)
    try:
        _update(conn, 'donors', 'id', donor_id, fields)
    finally:
        if own:
            conn.close()


def donor_used(donor_id, conn=None):
    """Once in the whole network (owner 11.10): used, or named by any release."""
    d = get_donor(donor_id, conn)
    if d and d['status'] in ('used', 'failed'):
        return True
    return bool(_select(conn, 'SELECT 1 FROM releases WHERE donor_id=? LIMIT 1', (donor_id,)))


def copies(base, conn=None):
    """The live releases of a donor and of its copies (<id>#v2, #v3… — owner 2026-11-06 «на все 5 аватаров»), by date."""
    prefix = base + '#v'
    return _select(conn, "SELECT * FROM releases WHERE (donor_id=? OR substr(donor_id, 1, ?)=?) "
                         "AND state NOT IN ('skipped', 'failed') ORDER BY date, slot_at, id", (base, len(prefix), prefix))


def variant_blocked(donor, account, date, conn=None):
    """A strong donor's variant (owner 2026-10-23, donor_feed) goes to another account than its base donor's release,
    on a later day; a variant without a live base release is not given at all. Owner 2026-11-06 («на все 5
    аватаров»): with several copies (#v2, #v3…) — only to an account that has none of them, one copy a day."""
    base = (donor.get('card') or {}).get('variant_of')
    if not base:
        return False
    rows = [r for r in copies(base, conn) if r['donor_id'] != donor['id']]
    first = [r for r in rows if r['donor_id'] == base]
    return (not first or any(r['date'] >= date for r in first)
            or any(r['account'] == account or r['date'] == date for r in rows))


# ---------- releases ----------

def add_release(release, conn=None):
    conn, own = _conn(conn)
    try:
        row = dict(release)
        row.setdefault('state', 'planned')
        row.setdefault('created_at', common.iso())
        row['updated_at'] = common.iso()
        _insert(conn, 'releases', row)
    finally:
        if own:
            conn.close()


def get_release(release_id, conn=None):
    rows = _select(conn, 'SELECT * FROM releases WHERE id=?', (release_id,))
    return rows[0] if rows else None


def releases(date=None, account=None, states=None, kind=None, conn=None, since=None, donor_id=None):
    where, args = _where({'date': date, 'account': account, 'state': states, 'kind': kind, 'date >=': since,
                          'donor_id': donor_id})
    return _select(conn, f'SELECT * FROM releases{where} ORDER BY slot_at, id', args)


def set_release(release_id, conn=None, **fields):
    if 'state' in fields and fields['state'] not in RELEASE_STATES:
        raise ValueError(f'unknown release state {fields["state"]}')
    conn, own = _conn(conn)
    try:
        _update(conn, 'releases', 'id', release_id, {**fields, 'updated_at': common.iso()})
    finally:
        if own:
            conn.close()


def drop_release(release_id, conn=None):
    """Owner 2026-10-24 (config alternate): a planned release of the format the account does not make that day goes
    away — only one that never started (no order, no publication); 29.10 (config paused) its empty skipped slot too;
    -> 1 removed, 0 kept."""
    conn, own = _conn(conn)
    try:
        return conn.execute("DELETE FROM releases WHERE id=? AND state IN ('planned', 'skipped') AND order_slug IS NULL "
                            'AND id NOT IN (SELECT release_id FROM publications)', (release_id,)).rowcount
    finally:
        if own:
            conn.close()


def drop_publications(release_id, conn=None):
    """Owner 2026-10-24 (the content plan): a post taken back before it went out loses its publication rows — the
    replacement's prepare adds its own (add_publication keeps one row per release, platform and format)."""
    conn, own = _conn(conn)
    try:
        return conn.execute("DELETE FROM publications WHERE release_id=? AND state != 'published'", (release_id,)).rowcount
    finally:
        if own:
            conn.close()


# ---------- publications ----------

def add_publication(release_id, account, platform, fmt, conn=None, **fields):
    """Idempotent: one row per release, platform and format; returns its id."""
    conn, own = _conn(conn)
    try:
        rows = conn.execute('SELECT id FROM publications WHERE release_id=? AND platform=? AND format=?',
                            (release_id, platform, fmt)).fetchall()
        if rows:
            return rows[0]['id']
        stamp = common.iso()
        _insert(conn, 'publications', {'release_id': release_id, 'account': account, 'platform': platform,
                                       'format': fmt, 'created_at': stamp, 'updated_at': stamp, **fields})
        return conn.execute('SELECT last_insert_rowid() AS id').fetchone()['id']
    finally:
        if own:
            conn.close()


def get_publication(publication_id, conn=None):
    rows = _select(conn, 'SELECT * FROM publications WHERE id=?', (publication_id,))
    return rows[0] if rows else None


def publications(release_id=None, states=None, platform=None, account=None, published_since=None, conn=None):
    where, args = _where({'release_id': release_id, 'state': states, 'platform': platform, 'account': account,
                          'published_at >=': published_since})
    return _select(conn, f'SELECT * FROM publications{where} ORDER BY id', args)


def set_publication(publication_id, conn=None, **fields):
    if 'state' in fields and fields['state'] not in PUBLICATION_STATES:
        raise ValueError(f'unknown publication state {fields["state"]}')
    conn, own = _conn(conn)
    try:
        _update(conn, 'publications', 'id', publication_id, {**fields, 'updated_at': common.iso()})
    finally:
        if own:
            conn.close()


# ---------- stats ----------

def add_stats(publication_id, metrics, age_hours=None, conn=None):
    conn, own = _conn(conn)
    try:
        conn.execute('INSERT OR REPLACE INTO stats(publication_id, at, age_hours, metrics) VALUES(?,?,?,?)',
                     (publication_id, common.iso(), age_hours, json.dumps(metrics, ensure_ascii=False)))
    finally:
        if own:
            conn.close()


def stats(publication_id, conn=None):
    return _select(conn, 'SELECT * FROM stats WHERE publication_id=? ORDER BY at', (publication_id,))


# ---------- events ----------

def emit(kind, message, level='info', account=None, release_id=None, dedup=None, conn=None, **data):
    """An event for the bot and the panel; message is for the owner (Russian, short, with numbers)."""
    if level not in LEVELS:
        raise ValueError(f'unknown level {level}')
    conn, own = _conn(conn)
    try:
        _insert(conn, 'events', {'at': common.iso(), 'kind': kind, 'level': level, 'account': account,
                                 'release_id': release_id, 'message': message, 'data': data or None, 'dedup': dedup})
        return conn.execute('SELECT last_insert_rowid() AS id').fetchone()['id']
    finally:
        if own:
            conn.close()


def events(since=None, unnotified=False, levels=None, kind=None, limit=500, conn=None):
    filters = {'at >=': since, 'level': levels, 'kind': kind}
    where, args = _where(filters)
    if unnotified:
        where += (' AND ' if where else ' WHERE ') + 'notified_at IS NULL'
    return _select(conn, f'SELECT * FROM events{where} ORDER BY id LIMIT {int(limit)}', args)


def mark_notified(ids, conn=None):
    conn, own = _conn(conn)
    try:
        stamp = common.iso()
        conn.executemany('UPDATE events SET notified_at=? WHERE id=?', [(stamp, i) for i in ids])
    finally:
        if own:
            conn.close()


# ---------- comment replies ----------

def replied(comment_id, conn=None):
    return bool(_select(conn, 'SELECT 1 FROM replies WHERE comment_id=?', (comment_id,)))


def add_reply(comment_id, platform, status, publication_id=None, note=None, conn=None):
    conn, own = _conn(conn)
    try:
        conn.execute('INSERT OR REPLACE INTO replies(comment_id, publication_id, platform, at, status, note) '
                     'VALUES(?,?,?,?,?,?)', (comment_id, publication_id, platform, common.iso(), status, note))
    finally:
        if own:
            conn.close()


# ---------- small module state ----------

def kv_get(key, default=None, conn=None):
    rows = _select(conn, 'SELECT value FROM kv WHERE key=?', (key,))
    return rows[0]['value'] if rows else default


def kv_set(key, value, conn=None):
    conn, own = _conn(conn)
    try:
        conn.execute('INSERT OR REPLACE INTO kv(key, value, updated_at) VALUES(?,?,?)',
                     (key, json.dumps(value, ensure_ascii=False, default=str), common.iso()))
    finally:
        if own:
            conn.close()
