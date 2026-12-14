"""Opt-in, one-shot starts for the portable panel. Never schedules publication."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import sqlite3
from uuid import UUID, uuid4

from network import accounts, common
from pydantic import ValidationError

from . import local_jobs, local_script
from .carousel.api import INSTAGRAM, Start as CarouselStart
from .carousel.store import CarouselStore
from .own_broll.api import Start as VideoStart
from .own_broll.store import OwnBrollStore


def _clock():
    return datetime.now(timezone.utc)


def _utc(dt):
    # Uniform precision makes UTC timestamps sortable as SQLite TEXT.
    return dt.astimezone(timezone.utc).isoformat(timespec='microseconds')


def _at(value):
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError
        return _utc(dt)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('Укажите дату и время ISO 8601 с часовым поясом, например +03:00.') from None


def _path():
    return common.DATA / 'production-schedule.sqlite'


@contextmanager
def _transaction():
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        # The switch, cancellation and a short local submit share the same lock,
        # even if two panel processes wake up at the same time.
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER)')
        db.execute('''CREATE TABLE IF NOT EXISTS entries (
            id TEXT PRIMARY KEY, client_id TEXT UNIQUE, digest TEXT NOT NULL, at TEXT NOT NULL,
            kind TEXT NOT NULL, request TEXT NOT NULL, account TEXT, title TEXT NOT NULL,
            paid INTEGER NOT NULL, state TEXT NOT NULL, slug TEXT, error TEXT)''')
        db.execute('CREATE INDEX IF NOT EXISTS due ON entries(state, at)')
        yield db


def _enabled(db):
    return db.execute('SELECT 1 FROM settings WHERE id=1 AND enabled=1').fetchone() is not None


def _status(db):
    rows = db.execute("""SELECT id, at, kind, account, title, paid, state, slug, error
                         FROM entries WHERE state!='removed' ORDER BY at, id""")
    return {'enabled': _enabled(db), 'entries': [dict(row, paid=bool(row['paid'])) for row in rows]}


def status() -> dict:
    path = _path()
    if not path.is_file():
        return {'enabled': False, 'entries': []}
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entries'").fetchone():
            return {'enabled': False, 'entries': []}
        return _status(db)


def configure(enabled: bool) -> dict:
    if type(enabled) is not bool:
        raise ValueError('Нужно явно включить или выключить расписание.')
    if enabled and not local_jobs.enabled():
        raise ValueError('Расписание доступно только с VF_LOCAL_MODE=1.')
    with _transaction() as db:
        db.execute('INSERT OR REPLACE INTO settings VALUES (1, ?)', (enabled,))
        return _status(db)


def _validate(request, kind):
    from .production_setup import validate_request

    if request.get('account'):
        card = accounts.get(request['account'])
        if (not card or card.get('status') not in ('pilot', 'live') or accounts.validate(card)
                or card.get('nick') == accounts.PILOT['nick']):
            raise ValueError('Выберите действующий аккаунт в сети или оставьте поле пустым.')
    local_script.validate(request)
    if request['writer'] != 'manual':
        model = os.getenv(request['writer'].upper() + '_MODEL', '')
        if not re.fullmatch(r'[A-Za-z0-9._:-]{1,100}', model):
            raise ValueError('Проверьте название модели сценариста в .env.')
    validate_request(request, kind)


def _prepare(raw, kind, key):
    if not isinstance(raw, dict) or 'request_key' in raw:
        raise ValueError('Передайте параметры одного заказа без request_key.')
    model = VideoStart if kind == 'video' else CarouselStart
    try:
        body = model.model_validate(dict(raw, request_key=key), strict=True)
    except ValidationError as exc:
        # Never echo Pydantic's input_value (raw text, URL or pasted credentials).
        if exc.errors(include_input=False)[0]['loc'] == ('account',):
            raise ValueError('Проверьте идентификатор аккаунта в сети.') from None
        raise ValueError('Проверьте поля заказа и их типы.') from None
    data = body.model_dump(mode='json', exclude={'request_key'}, exclude_none=True)
    if kind == 'video' and 'cta' not in raw:
        data['cta'] = ''
    if body.url:
        from factory.contracts import youtube_url

        url = body.url.split('#')[0]
        try:
            if kind == 'carousel' and INSTAGRAM.fullmatch(url):
                data['url'] = url.partition('?')[0]
            else:
                data['url'] = youtube_url(url)[0]
        except ValueError:
            raise ValueError('Проверьте ссылку на источник заказа.') from None
    _validate(data, kind)
    return data


def add(payload: dict) -> dict:
    if not local_jobs.enabled():
        raise ValueError('Расписание доступно только с VF_LOCAL_MODE=1.')
    fields = {'at', 'kind', 'request', 'confirm_paid', 'client_id'}
    if not isinstance(payload, dict) or set(payload) - fields or payload.get('kind') not in ('video', 'carousel'):
        raise ValueError('Укажите тип заказа video или carousel и проверьте параметры расписания.')
    at, kind = _at(payload.get('at')), payload['kind']
    confirm = payload.get('confirm_paid', False)
    if type(confirm) is not bool:
        raise ValueError('Подтверждение платных вызовов должно быть логическим значением.')
    client = None
    if 'client_id' in payload:
        try:
            client = str(UUID(payload['client_id']))
        except (ValueError, TypeError, AttributeError):
            raise ValueError('client_id должен быть строкой UUID.') from None
    raw = payload.get('request')
    digest = hashlib.sha256(json.dumps([at, kind, raw, confirm], sort_keys=True).encode()).hexdigest()
    with _transaction() as db:
        # Retry after a lost HTTP response, even after the time has passed.
        old = db.execute('SELECT * FROM entries WHERE client_id=?', (client,)).fetchone()
        if old:
            if old['digest'] != digest or old['state'] == 'removed':
                raise ValueError('Этот client_id уже использован. Создайте новый для другого задания.')
            return dict(_status(db), id=old['id'])
        if at <= _utc(_clock()):
            raise ValueError('Время запуска должно быть в будущем.')
        key = uuid4()
        request = _prepare(raw, kind, key)
        paid = bool(request['writer'] != 'manual' or request.get('voice_id') or request.get('look_id'))
        if paid and not confirm:
            raise ValueError('Отдельно подтвердите платные вызовы для этого задания.')
        title = request.get('title') or ('Ролик' if kind == 'video' else 'Карусель')
        db.execute("""INSERT INTO entries(id,client_id,digest,at,kind,request,account,title,paid,state)
                      VALUES(?,?,?,?,?,?,?,?,?,'pending')""",
                   (str(key), client, digest, at, kind, json.dumps(request), request.get('account'), title, paid))
        return dict(_status(db), id=str(key))


def remove(entry_id: str) -> dict:
    with _transaction() as db:
        # Keep the idempotency key but erase cancelled material.
        changed = db.execute("""UPDATE entries SET state='removed',request='{}',account=NULL,title=''
                                WHERE id=? AND state='pending'""", (entry_id,))
        if not changed.rowcount:
            raise ValueError('Можно удалить только ожидающее задание.')
        return _status(db)


def _submit(row):
    key, kind = row['id'], row['kind']
    store = OwnBrollStore() if kind == 'video' else CarouselStore()
    request = json.loads(row['request'])
    # A crash after submit but before COMMIT rolls the row back to pending.
    # Honour an existing receipt even if the account has since been paused.
    # local_jobs.submit fingerprints [op, payload] and uses the UUID as its key.
    reply = store.response(key)
    if reply.get('pending'):
        _validate(request, kind)
        reply = store.submit(key, 'start', request)
    elif reply.get('request_hash') != hashlib.sha256(json.dumps(['start', request], sort_keys=True).encode()).hexdigest():
        raise ValueError('У этого заказа другие параметры. Проверьте список заказов.')
    if not reply.get('ok') or reply.get('slug') != 'local-' + key:
        raise ValueError('Заказ не подтверждён. Проверьте список заказов перед повтором.')
    return reply['slug']


def tick() -> int:
    """Panel timer callback. Bound the work and let a pause interleave between starts."""
    if not local_jobs.enabled() or not _path().exists():
        return 0
    count, busy = 0, set()
    for _ in range(16):
        with _transaction() as db:
            if not _enabled(db):
                break
            kinds = [None if kind in busy else kind for kind in ('video', 'carousel')]
            row = db.execute("""SELECT * FROM entries WHERE state='pending' AND at<=?
                                AND kind IN (?, ?) ORDER BY at,id LIMIT 1""",
                             (_utc(_clock()), *kinds)).fetchone()
            if row is None:
                break
            slug = error = None
            try:
                slug = _submit(row)
            except local_jobs.BusyError:
                busy.add(row['kind'])
                continue
            except ValueError as exc:
                error = str(exc)
            except Exception:
                error = 'Не удалось подтвердить запуск. Проверьте заказы перед повтором.'
            state = 'submitted' if slug else 'failed'
            db.execute("UPDATE entries SET state=?, slug=?, error=?, request='{}' WHERE id=?",
                       (state, slug, error, row['id']))
            count += 1
    return count
