"""Private same-origin UI API. Only loopback listeners are supported."""
import logging
import os
import re
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import UUID
from fastapi import FastAPI, Request, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.gzip import GZipMiddleware, DEFAULT_EXCLUDED_CONTENT_TYPES
from pydantic import BaseModel, ConfigDict, Field
from factory.store import Conflict
from . import VERSION
from .auth import authenticate, exchange, hashed
from .catalog import catalog
from .service import Studio
from .presenter_selection import Presenter

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)

class Donor(Strict):
    donor_url:str=Field(min_length=12,max_length=500)
    own_cta:str=Field(default='Сохрани, чтобы не потерять.',min_length=1,max_length=500)
    notes:str=Field(default='',max_length=3000)

class Intake(Strict):
    request_key:UUID
    format_id:str='donor'
    donors:list[Donor]=Field(min_length=1,max_length=30)
    preset_id:UUID|None=None
    preset_version:int|None=Field(default=None,ge=1)
    presenter:Presenter|None=None

class Action(Strict):
    request_key:UUID
    revision:int=Field(ge=0)
    action:Literal['pause','resume','retry','cancel','rerun','delete','restore','purge']
    confirm_job_id:UUID|None=None
    stage:str=Field(default='',max_length=80)
    reason:str=Field(default='',max_length=3000)

class Expense(Strict):
    request_key:UUID
    job_id:UUID
    provider:Literal['elevenlabs_bridge','heygen_avatar_iii','codex','other']
    amount:Decimal=Field(gt=0,le=99999999,decimal_places=4)
    currency:Literal['USD','EUR','RUB']
    note:str=Field(min_length=1,max_length=500)

class Login(Strict):
    ticket:str=Field(min_length=20,max_length=150)

class ApprovalAnswer(Strict):
    prompt_digest:str=Field(min_length=64,max_length=64)
    answers:dict[str,list[str]]

def create_app(studio=None):
    studio=studio or Studio()
    from .production_api import schedule_lifespan
    app=FastAPI(title='Цех',version=VERSION,docs_url=None,redoc_url=None,openapi_url=None,
                lifespan=schedule_lifespan)
    extra_hosts=[h.strip() for h in os.environ.get('FACTORY_ALLOWED_HOSTS','').split(',') if h.strip()]
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','testserver',*extra_hosts])
    # owner 2026-10-28: the panel lags over the slow VPN tunnel — compress JSON/JS/CSS (≈8× smaller); media, downloads and ranges stay as is.
    app.add_middleware(GZipMiddleware,minimum_size=1024,compresslevel=6,
        exclude_content_types=DEFAULT_EXCLUDED_CONTENT_TYPES+('video/*','image/*','audio/*','application/octet-stream','application/zip'))
    static=Path(__file__).parent/'web'

    @app.middleware('http')
    async def guard(request,call_next):
        if request.url.path.startswith('/api/') and request.url.path!='/api/login':
            try:authenticate(studio.store,request,write=request.method not in {'GET','HEAD','OPTIONS'})
            except HTTPException as e:return JSONResponse({'detail':e.detail},status_code=e.status_code)
        elif request.url.path=='/api/login':
            if request.headers.get('origin')!=str(request.base_url).rstrip('/'):
                return JSONResponse({'detail':'Недопустимый источник запроса.'},status_code=403)
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        # Hashed bundle files of the new panel never change; everything else stays uncached.
        response.headers['Cache-Control']='public, max-age=31536000, immutable' if request.url.path.startswith('/panel/assets/') and response.status_code==200 else 'no-store'
        # owner 2026-10-28 «панель лагает»: plan media carry their file version (?v=) — the browser keeps them for a week.
        if request.url.path.startswith(('/api/network/plan/media/','/api/network/plan/thumb/')) and request.query_params.get('v') and response.status_code in (200,206):
            response.headers['Cache-Control']='private, max-age=604800'
        # owner 2026-10-19: the separate «Генерация изображений» page opens inside the panel frame (#/images).
        if request.url.path.startswith('/images/'):
            response.headers['X-Frame-Options']='SAMEORIGIN'
            response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'"
        return response

    @app.exception_handler(Conflict)
    async def conflict(_,e):return JSONResponse({'detail':str(e)},409)

    @app.exception_handler(KeyError)
    async def missing(_,e):return JSONResponse({'detail':'Заказ или версия не найдены.'},404)

    @app.exception_handler(ValueError)
    async def invalid(_,e):return JSONResponse({'detail':'Проверьте ссылку YouTube и параметры. '+str(e)[:200]},422)

    @app.exception_handler(RequestValidationError)
    async def validation(_,e):
        detail='Проверьте заполнение полей.'
        for error in e.errors():
            if error['loc'] == ('body', 'account'):
                from .network.store import ACCOUNT_ERROR
                detail=(error['msg'].removeprefix('Value error, ') if error['type']=='value_error' else ACCOUNT_ERROR)
                break
        return JSONResponse({'detail':detail, 'fields':['.'.join(map(str,x['loc'][1:])) for x in e.errors()]},422)

    @app.exception_handler(Exception)
    async def failed(_,e):
        logging.exception('Control room request failed')
        return JSONResponse({'detail':'Сервер временно недоступен. Состояние заказа сохранено; попробуйте снова.'},503)

    @app.get('/health')
    def health():
        with studio.store.tx() as c:c.execute('SELECT 1')
        return {'ok':True,'scope':'factory-controlroom','version':VERSION}

    @app.post('/api/login')
    def login(body:Login):
        session,csrf=exchange(studio.store,body.ticket)
        response=JSONResponse({'ok':True})
        # HTTP is exclusively loopback through SSH, never an external listener.
        response.set_cookie('factory_session',session,httponly=True,samesite='strict',max_age=30*86400,path='/')
        response.set_cookie('factory_csrf',csrf,httponly=False,samesite='strict',max_age=30*86400,path='/')
        return response

    @app.get('/api/session')
    def session():return {'ok':True,'version':VERSION}

    @app.post('/api/logout')
    def logout(request:Request):
        with studio.store.tx() as c:c.execute('DELETE FROM studio_sessions WHERE token_hash=%s',(hashed(request.cookies.get('factory_session','')),))
        response=JSONResponse({'ok':True})
        response.delete_cookie('factory_session');response.delete_cookie('factory_csrf')
        return response

    @app.get('/api/catalog')
    def formats():return catalog()

    @app.get('/api/presenters/avatars')
    def presenter_avatars(refresh:bool=False):
        from .presenters import avatars
        return avatars(studio.store,refresh=refresh)

    @app.get('/api/presenters/voices')
    def presenter_voices():
        from .presenters import voices
        return voices(studio.store)

    @app.get('/api/jobs')
    def jobs(q:str=Query('',max_length=200),state:Literal['all','active','attention','completed','paused','cancelled','ready_for_production','library','trash']='all',offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
        return studio.listing(q,state,offset,limit)

    @app.post('/api/jobs',status_code=201)
    def enqueue(body:Intake):return studio.enqueue(body)

    @app.get('/api/jobs/{job}')
    def detail(job:UUID):return studio.detail(job)

    @app.post('/api/jobs/{job}/actions')
    def action(job:UUID,body:Action):return studio.action(job,body)

    @app.put('/api/jobs/{job}/source')
    async def source(job:UUID,request:Request):
        from .source_upload import upload
        return await upload(studio,job,request)

    @app.get('/api/jobs/{job}/versions/{version}/video')
    def video(job:UUID,version:int,download:bool=False):
        path,sha=studio.video(job,version)
        return FileResponse(path,media_type='video/mp4',headers={'ETag':'"'+sha+'"'},
            filename=f'ceh-{str(job)[:8]}-v{version}.mp4' if download else None)

    @app.get('/api/costs')
    def costs():
        with studio.store.tx() as c:return studio.costs(c)

    @app.post('/api/costs',status_code=201)
    def expense(body:Expense):return studio.add_expense(body)

    @app.get('/api/system')
    def system():return studio.health()

    @app.get('/api/approvals/{approval_id}')
    def approval_read(approval_id:UUID):
        from .approval import public
        return public(studio.store,approval_id)

    @app.post('/api/approvals/{approval_id}/start')
    def approval_start(approval_id:UUID,request:Request):
        from .approval import start
        return start(studio.store,approval_id,hashed(request.cookies.get('factory_session','')))

    @app.post('/api/approvals/{approval_id}/answer')
    def approval_answer(approval_id:UUID,body:ApprovalAnswer,request:Request):
        from .approval import answer
        return answer(studio.store,approval_id,body.prompt_digest,body.answers,hashed(request.cookies.get('factory_session','')))

    @app.get('/confirm/{approval_id}')
    def approval_page(approval_id:UUID):return FileResponse(static/'approval.html',media_type='text/html')

    @app.get('/assets/{name}')
    def asset(name:str):
        if name not in {'app.js','api.js','ui.js','styles.css','favicon.svg','approval.js','approval.css','workspace.js','presenters.js'}:raise HTTPException(404)
        media='text/javascript' if name.endswith('.js') else 'text/css' if name.endswith('.css') else 'image/svg+xml'
        return FileResponse(static/name,media_type=media,headers={'Cache-Control':'no-cache'})

    # Studio 11 (owner 2026-10-17): the React panel is the main one, the classic panel stays at /classic.
    panel=Path(__file__).parent/'web-next'
    panel_types={'.js':'text/javascript','.css':'text/css','.woff2':'font/woff2','.woff':'font/woff','.svg':'image/svg+xml','.png':'image/png'}

    @app.get('/panel/assets/{name}')
    def panel_asset(name:str):
        path=panel/'assets'/name
        if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9._-]{0,150}',name) or not path.is_file():raise HTTPException(404)
        return FileResponse(path,media_type=panel_types.get(path.suffix,'application/octet-stream'))

    @app.get('/classic')
    def classic():return FileResponse(static/'index.html',media_type='text/html')

    @app.get('/')
    def home():
        page=panel/'index.html'
        return FileResponse(page if page.is_file() else static/'index.html',media_type='text/html')
    from .workspace import install
    install(app,studio)
    from .media_system.api import install as install_media
    install_media(app,studio)
    from .own_broll.api import install as install_own_broll
    install_own_broll(app,studio)
    from .carousel.api import install as install_carousel
    install_carousel(app,studio)
    from .network.api import install as install_network
    install_network(app,studio)
    from .production_api import install as install_production
    install_production(app)
    # owner 2026-10-19: «Генерация изображений» — its own service; a broken section must not stop the studio.
    try:
        from .images_gate import install as install_images
        install_images(app)
    except Exception:
        logging.exception('Images section gate is not installed')
    return app

app=create_app()
