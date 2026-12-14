"""«Свой B-roll» in the panel, protected by the existing panel authentication/CSRF."""
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from controlroom.network.store import validate_account
from .store import OwnBrollStore, SLUG


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Start(Strict):
    request_key: UUID
    url: str = Field(default='', max_length=500)
    text: str = Field(default='', max_length=1200)
    title: str = Field(default='', max_length=100)
    writer: Literal['manual', 'openai', 'gemini', 'anthropic'] = 'manual'
    production: bool = False
    transcribe: bool = False
    language: Literal['auto', 'ru', 'en'] = 'auto'
    studio: Literal['local', 'kinetic', 'crab'] = 'local'
    cta: str = Field(default='А полный разбор выложил у себя в Телеграме.', min_length=1, max_length=500)
    notes: str = Field(default='', max_length=3000)
    look_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{1,128}$')
    voice_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{1,128}$')
    account: str | None = Field(default=None, pattern=r'^[a-z0-9][a-z0-9-]{1,31}$')
    # Owner 2026-10-19: «кнопка, где будет выбор через что делать — GPT, Claude посильнее и полегче»
    engine: str = Field(default='gpt', pattern=r'^(gpt|skill-claude|studio-claude|local)$')

    @field_validator('account')
    @classmethod
    def known_account(cls, value):
        return validate_account(value)


class Purge(Strict):
    request_key: UUID
    confirm: str = Field(min_length=3, max_length=90)


class Answer(Strict):
    request_key: UUID
    message: str = Field(min_length=1, max_length=4000)


class Plain(Strict):
    request_key: UUID


class Main(Strict):
    request_key: UUID
    on: bool = True


class Rating(Strict):
    request_key: UUID
    score: int | None = Field(default=None, ge=1, le=10)


class Continue(Strict):
    request_key: UUID
    message: str = Field(default='', max_length=3000)


# «Продолжить» without a message: the owner may have changed the order's files during the pause (2026-10-04:
# the resumed agent took an old prevoice PASS for an edited text), so the agent re-checks obr status first.
CONTINUE_DEFAULT = ('Продолжай заказ с сохранённого состояния. За паузу владелец мог изменить файлы заказа: '
                    'в obr status проверь notes и актуальность проверок (for_current_text, for_current_mp4).')


def install(app, studio, store=None):
    store = store or OwnBrollStore()
    static = Path(__file__).parent / 'web'

    def slug_or_404(slug):
        if not SLUG.fullmatch(slug):
            raise HTTPException(404)
        return slug

    @app.get('/api/own-broll/orders')
    def orders(trash: bool = False):
        return store.listing(trash=trash)

    @app.get('/api/own-broll/presenters')
    def presenters():
        return store.presenters()

    @app.get('/api/own-broll/orders/{slug}')
    def order(slug: str):
        return store.detail(slug_or_404(slug))

    @app.post('/api/own-broll/orders')
    def start(body: Start):
        from factory.contracts import youtube_url
        from controlroom.local_jobs import enabled
        if body.url or not enabled():
            youtube_url(body.url)
        payload = {'url': body.url, 'cta': body.cta, 'notes': body.notes, 'engine': body.engine}
        if enabled():
            payload.update(text=body.text, title=body.title, writer=body.writer,
                           production=body.production, transcribe=body.transcribe, studio=body.studio,
                           language=body.language)
            if "cta" not in body.model_fields_set:
                payload["cta"] = ""
        payload.update({k: v for k, v in (('look_id', body.look_id), ('voice_id', body.voice_id)) if v})
        if body.account is not None:
            payload['account'] = body.account
        return store.submit(body.request_key, 'start', payload)

    @app.post('/api/own-broll/orders/{slug}/answer')
    def answer(slug: str, body: Answer):
        store.folder(slug_or_404(slug))
        return store.submit(body.request_key, 'resume', {'slug': slug, 'message': body.message})

    @app.post('/api/own-broll/orders/{slug}/continue')
    def resume(slug: str, body: Continue):
        store.folder(slug_or_404(slug))
        return store.submit(body.request_key, 'resume', {'slug': slug, 'message': body.message or CONTINUE_DEFAULT})

    @app.post('/api/own-broll/orders/{slug}/stop')
    def stop(slug: str, body: Plain):
        store.folder(slug_or_404(slug))
        return store.submit(body.request_key, 'stop', {'slug': slug})

    @app.post('/api/own-broll/orders/{slug}/trash')
    def trash(slug: str, body: Plain):
        store.folder(slug_or_404(slug))
        return store.submit(body.request_key, 'trash', {'slug': slug})

    @app.post('/api/own-broll/orders/{slug}/restore')
    def restore(slug: str, body: Plain):
        store.folder(slug_or_404(slug))
        return store.submit(body.request_key, 'restore', {'slug': slug})

    # owner 2026-10-17: the owner's 1–10 mark of a video; 9–10 puts a star on its card
    @app.post('/api/own-broll/orders/{slug}/rating')
    def rating(slug: str, body: Rating):
        try:
            return store.set_rating(slug_or_404(slug), body.score)
        except OSError:
            return {'ok': False, 'error': 'Не удалось сохранить оценку — попробуйте ещё раз.'}

    # owner 2026-10-17: the donor's main version — the one the order list shows; the studio writes it itself
    @app.post('/api/own-broll/orders/{slug}/main')
    def main(slug: str, body: Main):
        try:
            return store.set_main(slug_or_404(slug), body.on)
        except OSError:
            return {'ok': False, 'error': 'Не удалось сохранить отметку — попробуйте ещё раз.'}

    @app.post('/api/own-broll/orders/{slug}/purge')
    def purge(slug: str, body: Purge):
        store.folder(slug_or_404(slug))
        if body.confirm != slug:
            raise HTTPException(422, 'Подтверждение не совпадает с заказом')
        return store.submit(body.request_key, 'purge', {'slug': slug, 'confirm': body.confirm})

    @app.get('/api/own-broll/requests/{key}')
    def request(key: UUID):
        return store.response(str(key))

    @app.get('/api/own-broll/orders/{slug}/video')
    def video(slug: str, edition: str | None = Query(None, max_length=41), fast: bool = False, download: bool = False):
        path, sha = store.video(slug_or_404(slug), edition, fast)
        name = f'own-broll-{slug}' + (f'-{edition}' if edition else '') + (path.stem.removeprefix('final') if fast else '') + '.mp4'
        return FileResponse(path, media_type='video/mp4', headers={'ETag': f'"{sha}"'} if sha else None,
                            filename=name if download else None)

    @app.get('/api/own-broll/orders/{slug}/cover')
    def cover(slug: str, download: bool = False):
        path = store.cover(slug_or_404(slug))
        return FileResponse(path, media_type='image/jpeg', headers={'Cache-Control': 'no-cache'},
                            filename=f'own-broll-{slug}-cover.jpg' if download else None)

    @app.get('/api/own-broll/orders/{slug}/thumb')
    def thumb(slug: str):
        path, key = store.thumb(slug_or_404(slug))
        return FileResponse(path, media_type='image/jpeg', headers={'ETag': f'"{key}"'})

    # owner 2026-11-15: раскадровка и кадры сцен заказа студии (own_broll/studio_board.py, только чтение)
    @app.get('/api/own-broll/orders/{slug}/studio')
    def studio_board(slug: str):
        from . import studio_board as board
        return board.board(slug_or_404(slug))

    @app.get('/api/own-broll/orders/{slug}/studio/frame')
    def studio_frame(slug: str, src: str = Query(..., max_length=8), at: str = Query(..., max_length=8),
                     size: str = Query('s', max_length=1)):
        from . import studio_board as board
        path = board.frame(slug_or_404(slug), src, at, size)
        return FileResponse(path, media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=604800'})

    @app.get('/own-broll-assets/own-broll.js')
    def script():
        # Revalidated on every load: the file is imported without a version, and a cached copy kept the old CTA default.
        return FileResponse(static / 'own-broll.js', media_type='text/javascript', headers={'Cache-Control': 'no-cache'})

    @app.get('/own-broll-assets/own-broll.css')
    def style():
        return FileResponse(static / 'own-broll.css', media_type='text/css', headers={'Cache-Control': 'no-cache'})
