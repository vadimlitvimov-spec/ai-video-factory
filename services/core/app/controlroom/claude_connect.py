"""Владелец 2026-11-12: «как у Сергея — добавление аккаунтов Claude» в панели («Лимиты и расходы» → «Аккаунты Claude»).

Панель сама ничего не меняет (у неё нет прав на engine.json и запуск входа): она кладёт заявку
panel/claude-connect/<id>.request, её выполняет служба vf-claude-connect (tools/claude_connect.py, root) и пишет ответ
<id>.response без токенов. Список аккаунтов читается из engine.json.
"""
import json
import re
import tempfile
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

DIR = Path('/srv/video-factory/projects/own-broll-mode/panel/claude-connect')
ENGINE = Path('/opt/video-factory-own-broll/engine.json')
OPS = ('claude_start', 'claude_code', 'claude_token', 'claude_cancel', 'claude_disable', 'claude_enable',
       'claude_rename')


class Request(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    request_key: UUID
    op: str = Field(pattern='^(' + '|'.join(OPS) + ')$')
    label: str | None = Field(default=None, max_length=40)
    session: str | None = Field(default=None, pattern=r'^[0-9a-f]{32}$')
    code: str | None = Field(default=None, max_length=500)
    token: str | None = Field(default=None, max_length=400)
    # 2026-12-02: и Antigravity (agy-acc-N, tools/agy_run.py) — вход через Google
    name: str | None = Field(default=None, pattern=r'^(claude-[a-z0-9-]{2,30}|agy-acc-(?:[1-9]|10))$')
    # 03.12: новый аккаунт Google (claude_start {label, engine: 'agy'})
    engine: str | None = Field(default=None, pattern=r'^(claude|agy)$')


def load(path, default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def state():
    c = (load(ENGINE, {}) or {}).get('claude') or {}
    pool = {a.get('name') for a in c.get('pool_accounts') or []}
    out = []
    for a in c.get('accounts') or []:
        agy = str(a.get('name') or '').startswith('agy-acc-')   # вход Antigravity отмечает login-ok.json
        try:
            login = (Path(a.get('home') or '/nonexistent') / ('login-ok.json' if agy else 'oauth.env')).is_file()
        except OSError:
            login = False
        out.append({'name': a.get('name'), 'label': a.get('label') or a.get('name'), 'on': a.get('name') in pool,
                    'login': login, 'plan': a.get('plan') or 'pro', 'engine': 'agy' if agy else 'claude'})
    return out


def write_request(body):
    rid = str(body.request_key)
    data = {k: v for k, v in body.model_dump().items() if v is not None and k != 'request_key'}
    fd, tmp = tempfile.mkstemp(dir=DIR, suffix='.tmp')
    with open(fd, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    Path(tmp).replace(DIR / f'{rid}.request')
    return rid


def install(app):
    @app.get('/api/claude-accounts')
    def claude_accounts_view():
        return {'accounts': state(), 'service': DIR.is_dir()}

    @app.post('/api/claude-accounts')
    def claude_accounts_request(body: Request):
        try:
            return {'ok': True, 'id': write_request(body)}
        except OSError:
            return {'ok': False, 'error': 'Не удалось отправить заявку — попробуйте ещё раз.'}

    @app.get('/api/claude-accounts/{rid}')
    def claude_accounts_answer(rid: str):
        if not re.fullmatch(r'[0-9a-f-]{36}', rid):
            raise HTTPException(404)
        answer = load(DIR / f'{rid}.response')
        if answer is None:
            return {'pending': True, 'queued': (DIR / f'{rid}.request').exists()}
        return answer
