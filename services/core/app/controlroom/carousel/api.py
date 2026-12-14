"""«Карусели» in the panel (test format, 2026-10-05), protected by the existing panel authentication/CSRF."""
import re
from typing import Literal
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from controlroom.network.store import validate_account
from .store import CarouselStore, SLUG

INSTAGRAM = re.compile(r'^https://(www\.)?instagram\.com/(?:[\w.]+/)?(?:p|reel)/[A-Za-z0-9_-]{5,20}/?(\?.*)?$')
YOUTUBE = re.compile(r'^https://(?:(?:www\.|m\.)?youtube\.com/(?:shorts/|live/|watch\?(?:[^#]*&)?v=)|youtu\.be/)'
                     r'[A-Za-z0-9_-]{11}(?:[/?&#].*)?$')  # a video donor (owner 2026-10-08)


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
    account: str | None = Field(default=None, pattern=r'^[a-z0-9][a-z0-9-]{1,31}$')

    @field_validator('account')
    @classmethod
    def known_account(cls, value):
        return validate_account(value)


class Plain(Strict):
    request_key: UUID


class Purge(Strict):
    request_key: UUID
    confirm: str = Field(min_length=3, max_length=90)


def install(app, studio, store=None):
    store = store or CarouselStore()
    static = Path(__file__).parent / 'web'

    def folder(slug):
        try:
            if not SLUG.fullmatch(slug):
                raise KeyError(slug)
            return store.folder(slug)
        except KeyError:
            raise HTTPException(404)

    @app.get('/api/carousel/orders')
    def orders(trash: bool = False):
        return store.listing(trash=trash)

    @app.get('/api/carousel/orders/{slug}')
    def order(slug: str):
        folder(slug)
        return store.detail(slug)

    @app.post('/api/carousel/orders')
    def start(body: Start):
        url = body.url.split('#')[0]
        from controlroom.local_jobs import enabled
        if (url or not enabled()) and not INSTAGRAM.match(url) and not YOUTUBE.match(url):
            raise HTTPException(422, 'Нужна ссылка на пост Instagram (https://www.instagram.com/p/…) или на ролик YouTube')
        payload = {'url': url}
        if enabled():
            payload.update(text=body.text, title=body.title, writer=body.writer,
                           production=body.production, transcribe=body.transcribe, language=body.language)
        if body.account is not None:
            payload['account'] = body.account
        return store.submit(body.request_key, 'start', payload)

    @app.post('/api/carousel/orders/{slug}/continue')
    def resume(slug: str, body: Plain):
        folder(slug)
        return store.submit(body.request_key, 'resume', {'slug': slug})

    @app.post('/api/carousel/orders/{slug}/stop')
    def stop(slug: str, body: Plain):
        folder(slug)
        return store.submit(body.request_key, 'stop', {'slug': slug})

    # owner 2026-10-19: the trash, as own B-roll's (markers in carousel-mode/trash, records of purged orders in purged/)
    @app.post('/api/carousel/orders/{slug}/trash')
    def trash(slug: str, body: Plain):
        folder(slug)
        return store.submit(body.request_key, 'trash', {'slug': slug})

    @app.post('/api/carousel/orders/{slug}/restore')
    def restore(slug: str, body: Plain):
        folder(slug)
        return store.submit(body.request_key, 'restore', {'slug': slug})

    @app.post('/api/carousel/orders/{slug}/purge')
    def purge(slug: str, body: Purge):
        folder(slug)
        if body.confirm != slug:
            raise HTTPException(422, 'Подтверждение не совпадает с заказом')
        return store.submit(body.request_key, 'purge', {'slug': slug, 'confirm': body.confirm})

    @app.get('/api/carousel/requests/{key}')
    def request(key: UUID):
        return store.response(str(key))

    @app.get('/api/carousel/orders/{slug}/file')
    def file(slug: str, path: str = Query(max_length=80), download: bool = False):
        folder(slug)
        try:
            target, media = store.file(slug, path)
        except KeyError:
            raise HTTPException(404)
        return FileResponse(target, media_type=media, filename=f'{slug}-{target.name}' if download else None)

    @app.get('/api/carousel/orders/{slug}/zip')
    def archive(slug: str):
        folder(slug)
        return StreamingResponse(store.zip_stream(slug), media_type='application/zip',
                                 headers={'Content-Disposition': f'attachment; filename="carousel-{slug}.zip"'})

    @app.get('/carousel-assets/carousel.js')
    def script():
        return FileResponse(static / 'carousel.js', media_type='text/javascript', headers={'Cache-Control': 'no-cache'})

    @app.get('/carousel-assets/carousel.css')
    def style():
        return FileResponse(static / 'carousel.css', media_type='text/css', headers={'Cache-Control': 'no-cache'})
