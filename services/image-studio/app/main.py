"""Owner-only image section: studio proxy enforces authentication and CSRF.

Bind only to loopback. This proxy forwards no trusted user identity, so the
existing single-owner scope is preserved; multi-user deployment needs a trusted identity first.
"""
import asyncio
import hashlib
import io
import json
import re
import secrets
import shutil
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, UploadFile, File, Request, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .settings import Settings, ASPECTS, TERMINAL
from .workflow import resolve, MAX_REFS
from .store import Store, StorageFullError
from .engine import Engine

settings=Settings()
store=Store(settings.data)
engine=None
limits=defaultdict(deque)
NAME=re.compile(r'[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,150}')
Image.MAX_IMAGE_PIXELS=24_000_000


@asynccontextmanager
async def lifespan(app):
    global engine
    if settings.api_key:
        engine=Engine(settings,store)
        await engine.start()
    yield
    if engine: await engine.close()


app=FastAPI(title='Генерация изображений',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(request,error):
    return JSONResponse(status_code=422,content={'detail':'Проверьте параметры: промт, размер, seed, количество и влияние референсов.'})


@app.middleware('http')
async def local_only(request:Request,call_next):
    if request.client and request.client.host not in ('127.0.0.1','::1','testclient'):
        return JSONResponse(status_code=403,content={'detail':'Доступ только через панель.'})
    length=request.headers.get('content-length','0')
    if length.isdigit() and int(length)>10*1024**2:
        return JSONResponse(status_code=413,content={'detail':'Файл или запрос слишком большой.'})
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    return response


def rate_limit(action,maximum,window=60):
    events=limits[action]; now=time.monotonic()
    while events and events[0]<now-window: events.popleft()
    if len(events)>=maximum: raise HTTPException(429,'Слишком много запросов. Подождите минуту.')
    events.append(now)


def require_gpu():
    if not engine or not settings.configured: raise HTTPException(503,'Генерация ещё не настроена администратором.')


def storage_used():
    return store.storage_used()


def storage_check(reserve=64*1024**2, *, db=None, exclude=(), already_written=False):
    try:
        store.ensure_storage(settings.storage_limit,reserve,reserve_pending=True,
                             db=db,exclude=exclude,already_written=already_written)
    except StorageFullError as error:
        raise HTTPException(507,str(error)) from None


class Ref(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:str=Field(pattern=r'^[a-f0-9]{32}$')
    weight:float=Field(default=1,ge=.05,le=2)


class JobRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    idempotency_key:str=Field(min_length=16,max_length=100,pattern=r'^[A-Za-z0-9_-]+$')
    # В режиме swap промт не нужен: сервер подставляет промт LoRA переноса.
    prompt:str=Field(default='',max_length=2500)
    negative_prompt:str=Field(default='blurry, low quality, distorted anatomy, extra fingers, watermark, text',max_length=2000)
    aspect:Literal['1:1','4:3','3:4','16:9','9:16']='1:1'
    resolution:Literal['base','2x']='base'
    format:Literal['png','jpeg','webp']='png'
    count:int=Field(default=1,ge=1,le=4)
    seed:int|None=Field(default=None,ge=0,le=2**53-1)
    model:Literal['qwen','chroma','hunyuan','krea']='qwen'
    # swap: героиня (фото 1) переносится в кадр (фото 2) — поза, одежда, фон и свет из кадра, голова и волосы героини.
    mode:Literal['generate','swap']='generate'
    quality:Literal['fast','full']='fast'
    nsfw_strength:float=Field(default=0,ge=0,le=1.5)
    realism_strength:float=Field(default=0,ge=0,le=1.5)
    # None — значения модели по умолчанию (MODELS ниже).
    steps:int|None=Field(default=None,ge=4,le=60)
    cfg:float|None=Field(default=None,ge=1,le=10)
    references:list[Ref]=Field(default_factory=list,max_length=3)
    # Остался для совместимости со старой формой; новые модели его не используют.
    reference_strength:float=Field(default=.65,ge=.05,le=1.2)

    @field_validator('prompt')
    @classmethod
    def clean_prompt(cls,value):
        return value.strip()

    @model_validator(mode='after')
    def model_settings(self):
        try:
            resolve(self.model_dump())
        except ValueError:
            raise ValueError('Недопустимые шаги, CFG или LoRA для этой модели') from None
        if len(self.references)>MAX_REFS[self.model]:
            raise ValueError('Слишком много референсов для этой модели')
        if self.mode=='generate' and len(self.prompt)<3:
            raise ValueError('Пустой промт')
        if self.mode=='swap' and len(self.references)!=2:
            raise ValueError('Для переноса нужны два фото: героиня и кадр')
        return self


MODELS={
    'qwen':{'title':'Qwen-Image-Edit 2511','max_refs':3,'nsfw_lora':True,'realism_lora':False,
            'quality':{'fast':{'steps':8,'cfg':1.0,'seconds':20},'full':{'steps':40,'cfg':4.0,'seconds':45}},
            'steps':[4,60],'note':'Понимает сложный промт и держит внешность по 1–3 фото. «Быстро» — Lightning LoRA.',
            'swap':True},
    'chroma':{'title':'Chroma1-HD','max_refs':0,'nsfw_lora':False,'realism_lora':False,
              'quality':{'fast':{'steps':26,'cfg':3.5,'seconds':20},'full':{'steps':40,'cfg':3.5,'seconds':30}},
              'steps':[10,60],'note':'Без цензуры из коробки, только текст. Использует негативный промт.'},
    'hunyuan':{'title':'HunyuanImage 3.0 Instruct-Distil','max_refs':3,'nsfw_lora':False,'realism_lora':False,
               'quality':{'fast':{'steps':8,'cfg':1.0,'seconds':50}},
               'steps':[4,16],'note':'Самая крупная модель (80B), 1–3 фото-референса. Первый кадр ~3 мин (загрузка в память).'},
    'krea':{'title':'Krea 2 Turbo','max_refs':0,'nsfw_lora':True,'realism_lora':True,
            'quality':{'fast':{'steps':8,'cfg':1.0,'seconds':6},'full':{'steps':12,'cfg':1.0,'seconds':9}},
            'steps':[4,20],'note':'Самая живая «телефонная» фотография и самая быстрая. Только текст. LoRA: Realism (0,8) и 18+ (1,0).'},
}


@app.get('/api/images/health')
def health():
    return {'ok':True,'section':'images','count':len(list((settings.data/'outputs').glob('*'))),
            'used_bytes':storage_used(),'free_bytes':shutil.disk_usage(settings.data).free}


@app.get('/api/images/config')
def config():
    return {'configured':settings.configured,'model':'Qwen-Image-Edit 2511 · Chroma1-HD · HunyuanImage 3.0 · Krea 2',
            'models':MODELS,'default_model':'qwen','aspects':ASPECTS,
            'modes':{'generate':'Генерация по промту (и до 3 референсов)',
                     'swap':'Перенос: героиня (фото 1) в позе, одежде и сцене кадра (фото 2). Только Qwen, ровно 2 фото, промт не нужен, размер — как у кадра'},
            'limits':{'max_refs':3,'max_ref_bytes':8*1024**2,'max_count':4,'max_queue':12},
            'gpu_hourly_limit':settings.hourly_limit,'gpu_name':settings.gpu_id,'region':settings.region,
            'disk_monthly_usd':10.5,'compute_budget':settings.compute_budget,
            'gpu_control':'manual','auto_start':False,'auto_stop_idle':False,
            'enhancer_configured':False,'enhancer':None,'enhancer_status':'removed','auth_scope':'owner'}


def public_job(job):
    result={k:v for k,v in job.items() if k not in ('owner','idem','request_hash','prompt_id','cancel')}
    result['metrics']={k:v for k,v in job.get('metrics',{}).items() if k!='submission'}
    return result


@app.get('/api/images/status')
def status():
    gpu=engine.gpu() if engine else {'state':'off','message':'Генерация ещё не настроена'}
    gpu={**{k:v for k,v in gpu.items() if k!='pod_id'},'allocated':bool(gpu.get('pod_id'))}
    gpu.update(idle_timeout=None,manual_control=True,max_runtime=gpu.get('max_runtime',settings.max_runtime),
               active_since=gpu.get('started_at'),estimated_spend=round(store.spending(),4),compute_budget=settings.compute_budget)
    jobs,has_more=store.history(settings.owner,200)
    return {'gpu':gpu,'jobs':[public_job(j) for j in jobs],
            'history_has_more':has_more,'history_next_before':jobs[-1]['created_at'] if jobs else None,
            'history_next_before_id':jobs[-1]['id'] if jobs else None,
            'settings':{'idle_timeout':None,'manual_control':True}}


@app.get('/api/images/jobs')
def job_history(before:float|None=Query(default=None,ge=0,allow_inf_nan=False),
                before_id:str|None=Query(default=None,pattern=r'^[a-f0-9]{32}$'),
                limit:int=Query(default=50,ge=1,le=200)):
    jobs,has_more=store.history(settings.owner,limit,before,before_id)
    return {'jobs':[public_job(job) for job in jobs],'has_more':has_more,
            'next_before':jobs[-1]['created_at'] if jobs else None,
            'next_before_id':jobs[-1]['id'] if jobs else None}


@app.get('/api/images/items')
def items():
    return {'items':[o for j in store.jobs() for o in j['outputs']]}


@app.post('/api/images/jobs',status_code=202)
def create_job(body:JobRequest):
    require_gpu()
    payload=body.model_dump(exclude={'idempotency_key'})
    request_hash=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    with store.storage_lock, store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        existing=db.execute('SELECT * FROM jobs WHERE idem=?',(body.idempotency_key,)).fetchone()
        if existing:
            if existing['request_hash']!=request_hash: raise HTTPException(409,'Ключ повторного запроса использован с другими параметрами.')
            return public_job(store.decode(existing))
        gpu=store.get('gpu',{})
        if not gpu.get('pod_id') or gpu.get('state') not in ('starting','ready','generating'):
            raise HTTPException(409,'Сначала нажмите «Запустить GPU» и дождитесь её запуска. Генерация не включает GPU автоматически.')
        if store.get('stop_mode'): raise HTTPException(409,'GPU отключается. Дождитесь завершения отключения.')
        if db.execute("SELECT COUNT(*) FROM jobs WHERE status NOT IN ('completed','failed','cancelled')").fetchone()[0]>=12:
            raise HTTPException(429,'Очередь заполнена. Дождитесь выполнения текущих задач.')
        rate_limit('jobs',12); storage_check(reserve=body.count*64*1024**2,db=db)
        ids=[r.id for r in body.references]
        if len(ids)!=len(set(ids)): raise HTTPException(422,'Выберите разные референсы.')
        for ref in ids:
            if not db.execute('SELECT id FROM refs WHERE id=? AND owner=?',(ref,settings.owner)).fetchone():
                raise HTTPException(404,'Один из референсов больше недоступен. Загрузите его заново.')
        payload['seed']=body.seed if body.seed is not None else secrets.randbelow(2**32)
        id=uuid.uuid4().hex; now=time.time()
        db.execute('INSERT INTO jobs (id,owner,idem,request_hash,params,status,stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)',
                   (id,settings.owner,body.idempotency_key,request_hash,json.dumps(payload),'queued','В очереди',now,now))
    return public_job(store.job(id))


@app.post('/api/images/jobs/{id}/cancel')
def cancel_job(id:str):
    job=store.job(id)
    if not job: raise HTTPException(404,'Задача не найдена.')
    if job['status'] not in TERMINAL: store.update(id,cancel=1,stage='Отмена после сохранения завершённых изображений')
    return {'ok':True}


@app.delete('/api/images/jobs/{id}')
def delete_job(id:str):
    job=store.job(id)
    if not job: raise HTTPException(404,'Задача не найдена.')
    if job['status'] not in TERMINAL: raise HTTPException(409,'Сначала отмените задачу.')
    for output in job['outputs']: (settings.data/'outputs'/output['name']).unlink(missing_ok=True)
    with store.connect() as db: db.execute('DELETE FROM jobs WHERE id=?',(id,))
    return {'ok':True}


@app.post('/api/images/gpu/start',status_code=202)
def start_gpu():
    require_gpu(); rate_limit('gpu',10)
    if store.get('stop_mode'): raise HTTPException(409,'Дождитесь отключения GPU.')
    if store.get('gpu',{}).get('pod_id'):
        if store.get('gpu',{}).get('state')=='error':
            store.put('start_requested',True)
        return {'ok':True,'already_allocated':True}
    store.put('start_requested',True)
    return {'ok':True}


class StopRequest(BaseModel):
    mode:Literal['drain','cancel']='drain'


@app.post('/api/images/gpu/stop',status_code=202)
def stop_gpu(body:StopRequest):
    rate_limit('gpu',10)
    store.put('stop_mode',body.mode); store.put('start_requested',False)
    if body.mode=='cancel':
        for job in store.jobs(active=True): store.update(job['id'],cancel=1)
    return {'ok':True,'pending':bool(store.jobs(active=True))}


class IdleSettings(BaseModel):
    idle_timeout:int|None=Field(default=None)


@app.patch('/api/images/settings')
def update_settings(body:IdleSettings):
    if body.idle_timeout is not None:
        raise HTTPException(409,'Автоотключение по простою отключено. GPU управляется вручную.')
    return {'idle_timeout':None,'manual_control':True}


@app.post('/api/images/references')
async def upload_reference(file:UploadFile=File(...)):
    rate_limit('upload',24); storage_check()
    data=await file.read(8*1024**2+1)
    if len(data)>8*1024**2: raise HTTPException(413,'Референс должен быть не больше 8 МБ.')
    id=uuid.uuid4().hex
    partial=settings.data/'references'/(id+'.png.part')
    destination=settings.data/'references'/(id+'.png')
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ('PNG','JPEG','WEBP') or getattr(probe,'n_frames',1)!=1: raise ValueError()
            if probe.width*probe.height>24_000_000 or min(probe.size)<64: raise ValueError()
            probe.verify()
        with Image.open(io.BytesIO(data)) as source:
            image=ImageOps.exif_transpose(source).convert('RGB')
            image.thumbnail((2048,2048),Image.Resampling.LANCZOS)
            await asyncio.to_thread(image.save,partial,format='PNG')
    except (ValueError,UnidentifiedImageError,OSError,Image.DecompressionBombError):
        partial.unlink(missing_ok=True)
        raise HTTPException(422,'Нужна неподвижная картинка PNG, JPEG или WebP: от 64 px, не более 24 Мп.') from None
    name=Path(file.filename or 'Референс').name[:100]
    try:
        with store.storage_lock, store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            storage_check(reserve=partial.stat().st_size,db=db,exclude=(partial,),already_written=True)
            partial.replace(destination)
            db.execute('INSERT INTO refs VALUES (?,?,?,?)',(id,settings.owner,name,time.time()))
    except BaseException:
        partial.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        raise
    return {'id':id,'name':name,'url':'/api/images/references/'+id}


@app.get('/api/images/references/{id}')
def get_reference(id:str):
    if not re.fullmatch(r'[a-f0-9]{32}',id): raise HTTPException(404,'Референс не найден.')
    path=settings.data/'references'/(id+'.png')
    if not path.is_file(): raise HTTPException(404,'Референс не найден.')
    return FileResponse(path,media_type='image/png')


@app.delete('/api/images/references/{id}')
def delete_reference(id:str):
    if not re.fullmatch(r'[a-f0-9]{32}',id): raise HTTPException(404,'Референс не найден.')
    with store.storage_lock, store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        # Do not use the 200-row gallery window to enforce reference integrity.
        used=db.execute("SELECT 1 FROM jobs, json_each(jobs.params, '$.references') AS ref "
                        "WHERE json_extract(ref.value, '$.id')=? LIMIT 1",(id,)).fetchone()
        if used:
            raise HTTPException(409,'Референс сохранён с задачей в истории. Сначала удалите эту задачу.')
        (settings.data/'references'/(id+'.png')).unlink(missing_ok=True)
        db.execute('DELETE FROM refs WHERE id=?',(id,))
    return {'ok':True}


@app.get('/api/images/files/{name}')
def get_file(name:str,download:bool=False):
    path=settings.data/'outputs'/name
    types={'.png':'image/png','.jpg':'image/jpeg','.webp':'image/webp'}
    if not NAME.fullmatch(name) or path.suffix not in types or not path.is_file(): raise HTTPException(404,'Файл не найден.')
    return FileResponse(path,media_type=types[path.suffix],filename=name if download else None)


class EnhanceRequest(BaseModel):
    prompt:str=Field(min_length=3,max_length=1600)


@app.post('/api/images/enhance')
async def improve_prompt(body:EnhanceRequest):
    return JSONResponse(status_code=410,content={
        'code':'enhance_disabled',
        'detail':'Улучшатель промта удалён с сервера. Используйте собственный промт.'})
