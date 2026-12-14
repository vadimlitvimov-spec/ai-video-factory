"""Own SQLite journal; production is touched only by an explicit existing intake."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager, closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from factory.store import Conflict
from .models import Settings, Content, content_issues, normalized_topic


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


class MediaStore:
    def __init__(self, path):
        # No IO on panel import/startup: a failure here must not affect normal jobs.
        self.path = Path(path)

    @contextmanager
    def tx(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as c, c:
            c.row_factory = sqlite3.Row
            c.execute('PRAGMA busy_timeout=10000')
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, data TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS days(day TEXT PRIMARY KEY, profile TEXT NOT NULL)')
            c.execute('''CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL,
                revision INTEGER NOT NULL, content TEXT NOT NULL, reviewed_sha TEXT, reviewed_at TEXT,
                intent TEXT, result TEXT, UNIQUE(day,kind))''')
            c.execute('CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, at TEXT NOT NULL, draft_id TEXT, action TEXT NOT NULL, data TEXT NOT NULL)')
            c.execute('INSERT OR IGNORE INTO settings VALUES(1,0,?)', (encode(Settings().model_dump(mode='json')),))
            yield c

    @staticmethod
    def event(c, action, draft_id=None, data=None):
        c.execute('INSERT INTO events(at,draft_id,action,data) VALUES(?,?,?,?)',
                  (datetime.now(timezone.utc).isoformat(), draft_id, action, encode(data or {})))

    def settings(self):
        with self.tx() as c:
            row = c.execute('SELECT * FROM settings WHERE id=1').fetchone()
            return {'revision': row['revision'], 'settings': json.loads(row['data'])}

    def save_settings(self, body):
        with self.tx() as c:
            row = c.execute('SELECT * FROM settings WHERE id=1').fetchone()
            payload = encode(body.settings.model_dump(mode='json'))
            if row['data'] == payload:
                return {'revision': row['revision'], 'settings': json.loads(payload)}
            if row['revision'] != body.revision:
                raise Conflict('Настройки уже изменены в другой вкладке. Обновите страницу.')
            c.execute('UPDATE settings SET revision=revision+1,data=? WHERE id=1', (payload,))
            self.event(c, 'settings_saved')
            return {'revision': row['revision'] + 1, 'settings': json.loads(payload)}

    def create_day(self, day):
        value = day.isoformat()
        with self.tx() as c:
            if not c.execute('SELECT 1 FROM days WHERE day=?', (value,)).fetchone():
                profile = c.execute('SELECT data FROM settings WHERE id=1').fetchone()['data']
                c.execute('INSERT INTO days VALUES(?,?)', (value, profile))
                for kind in ('carousel', 'video'):
                    c.execute('INSERT INTO drafts(id,day,kind,revision,content) VALUES(?,?,?,0,?)',
                              (str(uuid4()), value, kind, encode(Content().model_dump(mode='json'))))
                self.event(c, 'day_created', data={'day': value})
        return self.day(value)

    @staticmethod
    def row(c, draft_id):
        row = c.execute('SELECT d.*,days.profile FROM drafts d JOIN days ON days.day=d.day WHERE d.id=?', (str(draft_id),)).fetchone()
        if row is None:
            raise KeyError(draft_id)
        return dict(row)

    @staticmethod
    def project(row):
        data = json.loads(row['content'])
        profile = json.loads(row['profile'])
        planned = datetime.fromisoformat(row['day'] + 'T' + profile[row['kind'] + '_time']).replace(tzinfo=ZoneInfo(profile['timezone']))
        result = json.loads(row['result']) if row['result'] else None
        return {'id': row['id'], 'day': row['day'], 'kind': row['kind'], 'revision': row['revision'],
                'content': data, 'reviewed': row['reviewed_sha'] == digest(data),
                'reviewed_at': row['reviewed_at'], 'factory_result': result,
                'handoff_pending': bool(row['intent'] and not result),
                'locked': bool(row['intent']), 'issues': content_issues(row['kind'], data),
                'scheduled_at': planned.isoformat(), 'telegram_planned_at': (planned - timedelta(minutes=15)).isoformat(),
                'profile': profile, 'publication_state': 'not_connected'}

    def day(self, day):
        with self.tx() as c:
            rows = c.execute('SELECT d.*,days.profile FROM drafts d JOIN days ON days.day=d.day WHERE d.day=? ORDER BY d.kind', (day,)).fetchall()
            if not rows:
                raise KeyError(day)
            return {'day': day, 'items': [self.project(dict(r)) for r in rows]}

    def overview(self):
        settings = self.settings()
        with self.tx() as c:
            days = [r['day'] for r in c.execute('SELECT day FROM days ORDER BY day DESC LIMIT 60')]
        return {**settings, 'days': days, 'mode': 'drafts', 'publication_enabled': False,
                'connections': {k: {'state': 'not_connected', 'url': settings['settings'][k]} for k in ('instagram', 'youtube', 'telegram')}}

    def get(self, draft_id):
        with self.tx() as c:
            return self.project(self.row(c, draft_id))

    @staticmethod
    def check_revision(row, revision):
        if row['revision'] != revision:
            raise Conflict('Черновик уже изменён. Обновите страницу.')

    def save(self, draft_id, body):
        with self.tx() as c:
            row = self.row(c, draft_id)
            data = body.content.model_dump(mode='json')
            if row['content'] == encode(data):
                return self.project(row)
            self.check_revision(row, body.revision)
            if row['intent']:
                raise Conflict('Задание уже передано в цех или ожидает сверки. Его параметры закреплены.')
            sibling = c.execute('SELECT content FROM drafts WHERE day=? AND id!=?', (row['day'], str(draft_id))).fetchone()
            other = json.loads(sibling['content'])
            if data['topic'] and normalized_topic(data['topic']) == normalized_topic(other['topic']):
                raise Conflict('У карусели и видео должны быть разные темы.')
            if data['source_url'] and data['source_url'] == other['source_url']:
                raise Conflict('Для карусели и видео выберите разные исходные материалы.')
            c.execute('UPDATE drafts SET content=?,revision=revision+1,reviewed_sha=NULL,reviewed_at=NULL WHERE id=?', (encode(data), str(draft_id)))
            self.event(c, 'draft_saved', str(draft_id))
            return self.project(self.row(c, draft_id))

    def review(self, draft_id, revision):
        with self.tx() as c:
            row = self.row(c, draft_id)
            self.check_revision(row, revision)
            data = json.loads(row['content'])
            issues = content_issues(row['kind'], data)
            if issues:
                raise Conflict(' '.join(issues))
            if row['reviewed_sha'] != digest(data):
                c.execute('UPDATE drafts SET reviewed_sha=?,reviewed_at=? WHERE id=?',
                          (digest(data), datetime.now(timezone.utc).isoformat(), str(draft_id)))
                self.event(c, 'operator_reviewed', str(draft_id), {'content_sha256': digest(data)})
            return self.project(self.row(c, draft_id))

    def handoff(self, draft_id, revision, enqueue):
        with self.tx() as c:
            row = self.row(c, draft_id)
            self.check_revision(row, revision)
            if row['kind'] != 'video':
                raise Conflict('Видеоцех принимает только карточку видео.')
            if row['result']:
                return json.loads(row['result'])
            if row['intent']:
                intent = json.loads(row['intent'])
            else:
                data, profile = json.loads(row['content']), json.loads(row['profile'])
                if content_issues('video', data) or row['reviewed_sha'] != digest(data):
                    raise Conflict('Сначала заполните и проверьте содержание и материалы Telegram.')
                intent = {'request_key': str(uuid4()), 'format_id': 'donor', 'presenter': profile['presenter'],
                          'donors': [{'donor_url': data['source_url'], 'own_cta': data['cta'],
                                      'notes': 'Медиасистема. Тема: ' + data['topic'] + '\n' + data['angle']}]}
                c.execute('UPDATE drafts SET intent=? WHERE id=?', (encode(intent), str(draft_id)))
                self.event(c, 'factory_intent', str(draft_id), {'request_key': intent['request_key']})
        # The durable frozen intent is committed BEFORE the external transaction.
        # Concurrent calls / lost responses reuse the factory's existing request key.
        result = enqueue(intent)
        with self.tx() as c:
            c.execute('UPDATE drafts SET result=? WHERE id=?', (encode(result), str(draft_id)))
            self.event(c, 'factory_linked', str(draft_id), result)
        return result

    def package(self, draft_id):
        draft = self.get(draft_id)
        data = draft['content']
        return {'schema_version': 1, 'state': 'editorial_draft', 'draft': draft,
                'telegram_post': data['telegram_text'] + '\n\n' + '\n\n'.join(
                    r['title'] + '\n' + r['url'] + ('\n' + r['description'] if r['description'] else '') for r in data['resources']),
                'limitations': ['Не опубликовано.', 'Проверка оператора не заменяет QA готового видео.',
                                'Слайды — редакционный текст, не готовые изображения.']}
