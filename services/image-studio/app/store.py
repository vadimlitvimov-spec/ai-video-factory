import json
import sqlite3
import shutil
import threading
import time
from contextlib import contextmanager


class StorageFullError(ValueError):
    def __init__(self):
        super().__init__('Недостаточно места. Удалите ненужные результаты из истории.')


class Store:
    def __init__(self, data):
        self.data = data
        # One service process owns the queue; serialize admission and final file commits.
        self.storage_lock = threading.RLock()
        data.mkdir(parents=True, exist_ok=True)
        for folder in ('outputs', 'references', 'runtime'):
            (data / folder).mkdir(exist_ok=True)
        self.path = data / 'images.sqlite3'
        with self.connect() as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, idem TEXT NOT NULL UNIQUE,
                    request_hash TEXT NOT NULL, params TEXT NOT NULL, status TEXT NOT NULL,
                    stage TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0, error TEXT,
                    outputs TEXT NOT NULL DEFAULT '[]', prompt_id TEXT, current_index INTEGER DEFAULT 0,
                    created_at REAL NOT NULL, updated_at REAL NOT NULL, cancel INTEGER DEFAULT 0,
                    metrics TEXT NOT NULL DEFAULT '{}');
                CREATE TABLE IF NOT EXISTS refs (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                    pod_id TEXT PRIMARY KEY, started REAL NOT NULL, ended REAL, rate REAL NOT NULL);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, key, default=None):
        with self.connect() as db:
            row = db.execute('SELECT value FROM state WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def put(self, key, value):
        with self.connect() as db:
            db.execute('INSERT INTO state VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                       (key, json.dumps(value)))

    def job(self, id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM jobs WHERE id=?', (id,)).fetchone()
        return self.decode(row) if row else None

    def jobs(self, active=False):
        with self.connect() as db:
            query = "SELECT * FROM jobs" + (" WHERE status NOT IN ('completed','failed','cancelled')" if active else '')
            rows = db.execute(query + ' ORDER BY created_at ' + ('ASC' if active else 'DESC LIMIT 200')).fetchall()
        return [self.decode(r) for r in rows]

    def history(self, owner, limit=50, before=None, before_id=None):
        query='SELECT * FROM jobs WHERE owner=?'
        args=[owner]
        if before is not None:
            if before_id:
                query+=' AND (created_at<? OR (created_at=? AND id<?))'
                args.extend([before,before,before_id])
            else:
                query+=' AND created_at<?'
                args.append(before)
        with self.connect() as db:
            rows=db.execute(query+' ORDER BY created_at DESC,id DESC LIMIT ?',(*args,limit+1)).fetchall()
        return [self.decode(row) for row in rows[:limit]],len(rows)>limit

    def storage_used(self, exclude=()):
        excluded = set(exclude)
        total = 0
        for folder in ('outputs', 'references'):
            for path in (self.data / folder).glob('*'):
                if path in excluded:
                    continue
                try:
                    if path.is_file():
                        total += path.stat().st_size
                except FileNotFoundError:
                    pass  # A concurrent explicit deletion is harmless to accounting.
        return total

    def pending_image_bytes(self, db=None):
        if db is None:
            with self.connect() as connection:
                return self.pending_image_bytes(connection)
        rows = db.execute("SELECT params,current_index FROM jobs WHERE status NOT IN ('completed','failed','cancelled')").fetchall()
        return sum(max(0, int(json.loads(row['params'])['count']) - int(row['current_index'] or 0))
                   for row in rows) * 64 * 1024**2

    def ensure_storage(self, limit, additional_bytes=0, *, reserve_pending=False,
                       exclude=(), db=None, already_written=False):
        reserved = self.pending_image_bytes(db) if reserve_pending else 0
        needed = self.storage_used(exclude) + reserved + additional_bytes
        disk_needed = 2 * 1024**3 + reserved + (0 if already_written else additional_bytes)
        if needed > limit or shutil.disk_usage(self.data).free < disk_needed:
            raise StorageFullError()

    @staticmethod
    def decode(row):
        result = dict(row)
        for field in ('params', 'outputs', 'metrics'):
            result[field] = json.loads(result[field])
        return result

    def update(self, id, **fields):
        permitted = {'status','stage','progress','error','outputs','prompt_id','current_index','cancel','metrics'}
        assert set(fields) <= permitted
        fields['updated_at'] = time.time()
        fields = {k: json.dumps(v) if k in ('outputs','metrics') else v for k,v in fields.items()}
        with self.connect() as db:
            db.execute('UPDATE jobs SET ' + ','.join(k+'=?' for k in fields) + ' WHERE id=?', (*fields.values(),id))

    def spending(self):
        with self.connect() as db:
            return db.execute('SELECT COALESCE(SUM((COALESCE(ended, ?)-started)*rate/3600),0) FROM sessions',
                              (time.time(),)).fetchone()[0]
