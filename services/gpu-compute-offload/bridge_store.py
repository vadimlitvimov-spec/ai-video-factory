"""Durable, fenced compute leases. No provider calls and no project mutations."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time
import uuid

KINDS = {'face', 'smooth', 'hyperframes', 'ffmpeg', 'matte'}   # matte: owner 2026-10-25


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / 'queue.sqlite', timeout=20, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA busy_timeout=20000')
        self.db.execute('''CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
            state TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
            deadline REAL NOT NULL, worker TEXT, token TEXT, lease_until REAL,
            progress TEXT, result TEXT, error TEXT)''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS workers (
            id TEXT PRIMARY KEY, last_seen REAL NOT NULL, capabilities TEXT NOT NULL)''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS events (
            seq INTEGER PRIMARY KEY, job TEXT, at REAL, event TEXT, detail TEXT)''')

    def event(self, job, event, detail=None):
        self.db.execute('INSERT INTO events(job,at,event,detail) VALUES(?,?,?,?)',
                        (job, time.time(), event, json.dumps(detail, ensure_ascii=False)))

    def enqueue(self, kind, payload, timeout):
        if kind not in KINDS:
            raise ValueError('unsupported_kind')
        self.cleanup()
        ident = uuid.uuid4().hex
        now = time.time()
        self.db.execute('INSERT INTO jobs(id,kind,payload,state,created,updated,deadline) VALUES(?,?,?,?,?,?,?)',
                        (ident, kind, json.dumps(payload), 'queued', now, now, now + timeout))
        self.event(ident, 'queued', {'kind': kind})
        return ident

    def cleanup(self):
        now = time.time()
        # No project files are removed. Expired queue-owned blobs have a bounded retention.
        for row in self.db.execute("SELECT * FROM jobs WHERE deadline<? AND state!='claimed'", (now-86400,)):
            if row['result']:
                try:
                    p = Path(json.loads(row['result'])['path']).resolve()
                    if p.is_relative_to((self.root / 'results').resolve()):
                        p.unlink(missing_ok=True)
                except (ValueError, KeyError, OSError):
                    pass
        self.db.execute("UPDATE jobs SET state='fallback',token=NULL,error='expired_unconsumed' "
                        "WHERE deadline<? AND state IN ('queued','claimed','uploaded')", (now-86400,))
        self.db.execute("DELETE FROM jobs WHERE updated<? AND state IN ('complete','fallback')", (now-30*86400,))
        self.db.execute('DELETE FROM events WHERE at<?', (now-30*86400,))

    def get(self, ident):
        row = self.db.execute('SELECT * FROM jobs WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise ValueError('unknown_job')
        return dict(row)

    def ping(self, worker, capabilities):
        kinds = sorted(set(capabilities.get('kinds', [])) & KINDS)
        caps = {'kinds': kinds, 'gpu': str(capabilities.get('gpu', ''))[:160],
                'free_ram_mb': int(capabilities.get('free_ram_mb', 0)), 'version': 1}
        self.db.execute('INSERT INTO workers VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET '
                        'last_seen=excluded.last_seen,capabilities=excluded.capabilities',
                        (worker, time.time(), json.dumps(caps)))

    def available(self, kind, max_age=45):
        for row in self.db.execute('SELECT * FROM workers WHERE last_seen>?', (time.time() - max_age,)):
            if kind in json.loads(row['capabilities']).get('kinds', []):
                return True
        return False

    def claim(self, worker, capabilities, lease=180):
        self.ping(worker, capabilities)
        kinds = sorted(set(capabilities.get('kinds', [])) & KINDS)
        if not kinds:
            return None
        now = time.time()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            # A timed-out lease is fenced permanently; the producer runs the original server path.
            self.db.execute("UPDATE jobs SET state='fallback',token=NULL,updated=?,error='lease_expired' "
                            "WHERE state='claimed' AND lease_until<?", (now, now))
            row = self.db.execute("SELECT * FROM jobs WHERE state='queued' AND deadline>? AND kind IN (" +
                                  ','.join('?' for _ in kinds) + ') ORDER BY created LIMIT 1', (now, *kinds)).fetchone()
            if row is None:
                self.db.execute('COMMIT')
                return None
            token = secrets.token_hex(24)
            self.db.execute("UPDATE jobs SET state='claimed',worker=?,token=?,lease_until=?,updated=? WHERE id=?",
                            (worker, token, min(now + lease, row['deadline']), now, row['id']))
            self.db.execute('COMMIT')
            self.event(row['id'], 'claimed', {'worker': worker})
            return {'id': row['id'], 'kind': row['kind'], 'payload': json.loads(row['payload']),
                    'token': token, 'deadline': row['deadline']}
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def valid(self, ident, worker, token):
        row = self.get(ident)
        if (row['state'] != 'claimed' or row['worker'] != worker or not token or
                not secrets.compare_digest(row['token'] or '', token) or
                row['lease_until'] < time.time() or row['deadline'] < time.time()):
            raise ValueError('stale_lease')
        return row

    def heartbeat(self, ident, worker, token, progress=''):
        row = self.valid(ident, worker, token)
        now = time.time()
        count = self.db.execute("UPDATE jobs SET lease_until=?,updated=?,progress=? "
                                "WHERE id=? AND state='claimed' AND token=?",
                                (min(now + 180, row['deadline']), now, str(progress)[:200], ident, token)).rowcount
        if count != 1:
            raise ValueError('stale_lease')

    def finish(self, ident, worker, token, result):
        self.valid(ident, worker, token)
        count = self.db.execute("UPDATE jobs SET state='uploaded',result=?,updated=?,token=NULL "
                                "WHERE id=? AND state='claimed' AND token=?",
                                (json.dumps(result), time.time(), ident, token)).rowcount
        if count != 1:
            raise ValueError('stale_lease')
        self.event(ident, 'uploaded', {'worker': worker, 'bytes': result['size']})

    def fallback(self, ident, reason):
        self.db.execute("UPDATE jobs SET state='fallback',token=NULL,updated=?,error=? "
                        "WHERE id=? AND state NOT IN ('complete','fallback')", (time.time(), str(reason)[:300], ident))
        self.event(ident, 'fallback', {'reason': str(reason)[:300]})

    def complete(self, ident):
        count = self.db.execute("UPDATE jobs SET state='complete',updated=? WHERE id=? AND state='uploaded'",
                                (time.time(), ident)).rowcount
        if count != 1:
            raise ValueError('not_uploaded')
        self.event(ident, 'accepted')
