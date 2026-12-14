"""Single durable queue; the process lock fences all GPU mutations on this host."""
import asyncio
import base64
import contextlib
import hashlib
import io
import json
import logging
import os
import time
from decimal import Decimal
from pathlib import Path

import httpx
from PIL import Image, ImageOps

from .settings import ASPECTS, TERMINAL
from .runpod import RunPodClient, PodConfig, RunPodError
from .workflow import build_workflow

log = logging.getLogger('imagegen')
ROOT = Path(__file__).resolve().parents[1]


class Cancelled(Exception):
    pass


class SubmissionUncertain(Exception):
    pass


class Engine:
    def __init__(self, settings, store):
        self.cfg, self.store = settings, store
        self.rp = RunPodClient(settings.api_key)
        self.http = httpx.AsyncClient(timeout=30, follow_redirects=False)
        self.task = None
        self.lockfile = None
        self.stopping = False
        self.recovery_checked = False
        self.next_allocation_check = 0

    async def start(self):
        import fcntl
        self.lockfile = open(self.cfg.data / 'runtime' / 'worker.lock', 'w')
        fcntl.flock(self.lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.task = asyncio.create_task(self.loop(), name='imagegen-queue')

    async def close(self):
        self.stopping = True
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.task
        await self.http.aclose()
        await self.rp.aclose()
        if self.lockfile:
            self.lockfile.close()

    def gpu(self, **update):
        state = self.store.get('gpu', {'state':'off','message':'GPU выключена','pod_id':None})
        if update:
            state.update(update)
            self.store.put('gpu', state)
        return state

    def check_cancel(self, job_id=None):
        if job_id and self.store.job(job_id)['cancel']:
            raise Cancelled()
        if self.store.get('stop_mode') == 'cancel':
            raise Cancelled()
        if self.store.get('stop_mode') == 'drain' and job_id is None and not self.store.jobs(active=True):
            raise Cancelled()

    async def request(self, method, path, **kwargs):
        pod_id = self.gpu().get('pod_id')
        if not pod_id:
            raise RuntimeError('GPU выключена.')
        response = await self.http.request(method, f'https://{pod_id}-8188.proxy.runpod.net{path}',
                         headers={'Authorization':'Bearer ' + self.cfg.gateway_token}, **kwargs)
        response.raise_for_status()
        return response

    async def loop(self):
        # A restart never loses a prompt_id or a GPU allocation. Reconcile before dispatch.
        while not self.stopping:
            try:
                # Recover even a manual start with an empty queue. A process may
                # have died between provider acceptance and local pod_id commit.
                if (self.store.get('allocation_ambiguous') and not self.gpu().get('pod_id')
                        and time.monotonic()>=self.next_allocation_check):
                    self.next_allocation_check = time.monotonic()+15
                    await self.recover_allocation()
                jobs = self.store.jobs(active=True)
                for job in jobs:
                    if job['cancel'] and job['status'] == 'queued':
                        self.store.update(job['id'],status='cancelled',stage='Отменено')
                jobs = self.store.jobs(active=True)
                gpu = self.gpu()
                expired = gpu.get('started_at') and time.time() - gpu['started_at'] >= gpu.get('max_runtime',self.cfg.max_runtime)
                if expired:
                    self.store.put('stop_mode','drain')
                    # Do not start another job after the ceiling; retain its history with a clear error.
                    for job in jobs:
                        if job['status']=='queued':
                            self.store.update(job['id'],status='failed',stage='Лимит времени GPU',
                                              error='Достигнут предел непрерывной работы GPU. Запустите новую сессию.')
                    jobs = self.store.jobs(active=True)
                if self.store.get('stop_mode') and not jobs:
                    await self.release()
                    self.store.put('stop_mode',None)
                    self.store.put('start_requested',False)
                elif jobs:
                    await self.process(jobs[0])
                elif (self.store.get('start_requested') or
                      (gpu.get('pod_id') and gpu.get('state')=='starting')):
                    # A manual cold start survives service restarts. Installation
                    # is governed by its original startup/hard deadlines.
                    # Manual mode has no idle shutdown.
                    self.store.put('start_requested',False)
                    try:
                        await self.ensure_ready()
                    except Cancelled:
                        await self.release()
                    except Exception as e:
                        self.gpu(state='error',message=self.public_error(e))
                elif gpu.get('pod_id') and gpu.get('state') == 'stopping':
                    # Retry an explicitly requested release, never release for idle/error.
                    await self.release()
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.error('Queue supervisor: %s', type(e).__name__)
                self.gpu(state='error',message=self.public_error(e))
                await asyncio.sleep(5)

    @staticmethod
    def public_error(error):
        if isinstance(error, RunPodError):
            return error.public_message
        if isinstance(error, (TimeoutError, asyncio.TimeoutError, httpx.TimeoutException)):
            return 'Превышено время ожидания. Проверьте состояние GPU и повторите задачу.'
        if isinstance(error, httpx.HTTPError):
            return 'Не удалось связаться с сервисом генерации. Подробности сохранены в журнале.'
        if isinstance(error, ValueError):
            return str(error)
        if isinstance(error, SubmissionUncertain):
            return 'Ответ генерации потерян; повторная отправка заблокирована. Готовые файлы сохранены на постоянном диске и будут восстановлены при следующем запуске.'
        return 'Не удалось завершить задачу. Результаты сохранены. Проверьте GPU; отключение выполняется отдельной кнопкой.'

    def budget_runtime(self):
        remaining = self.cfg.compute_budget - self.store.spending()
        rate = self.cfg.hourly_limit + 20 * .10 / 720
        seconds = int(remaining / rate * 3600) - 60
        # Reserve the complete startup + one generation + cleanup, never exceed the cap knowingly.
        if seconds < self.cfg.startup_timeout + self.cfg.job_timeout + 120:
            raise ValueError('Недостаточно согласованного бюджета для новой GPU-сессии. Требуется увеличить лимит настройки на сервере.')
        return min(self.cfg.max_runtime, seconds)

    def allocation_config(self, started, runtime, *, bootstrap=False):
        env, command = {}, ()
        if bootstrap:
            bundle = {name:(ROOT/'deploy'/name).read_text() for name in ('gpu_gateway.py','pins.json','watchdog.py')}
            script_text = (ROOT/'deploy'/'bootstrap_gpu.sh').read_text()
            script = "import base64,os,pathlib,subprocess; p=pathlib.Path('/tmp/imagegen-bootstrap.sh'); p.write_bytes(base64.b64decode(os.environ['IMAGEGEN_BOOTSTRAP_B64'])); subprocess.run(['bash',str(p)],check=True)"
            env = {'COMFY_GATEWAY_TOKEN':self.cfg.gateway_token,
                   'IMAGEGEN_BUNDLE_B64':base64.b64encode(json.dumps(bundle).encode()).decode(),
                   'IMAGEGEN_BOOTSTRAP_B64':base64.b64encode(script_text.encode()).decode(),
                   'RUNPOD_API_KEY':self.cfg.api_key,
                   'IMAGEGEN_HARD_DEADLINE':str(started+runtime)}
            command = ('python','-c',script)
        return PodConfig(name='video-factory-images-v1',volume_id=self.cfg.volume_id,
                         region=self.cfg.region,gpu_id=self.cfg.gpu_id,image=self.cfg.image,
                         env=env,start_cmd=command,max_hourly_usd=Decimal(str(self.cfg.hourly_limit)))

    def register_pod(self, pod_id, started, runtime):
        self.recovery_checked = False
        rate = self.cfg.hourly_limit + 20 * .1/720
        with self.store.connect() as db:
            db.execute('INSERT OR IGNORE INTO sessions VALUES (?,?,NULL,?)',(pod_id,started,rate))
        self.gpu(pod_id=pod_id,state='starting',message='GPU выделена. Подготавливаем окружение и проверяем модели.',started_at=started,last_used=time.time(),
                 max_runtime=runtime,hard_deadline=started+runtime,rate=rate)
        self.store.put('allocation_ambiguous',False)

    async def recover_allocation(self):
        started = self.store.get('allocation_started',time.time())
        runtime = self.store.get('allocation_runtime',self.cfg.max_runtime)
        try:
            pod = await self.rp.reconcile_pod(self.allocation_config(started,runtime))
        except RunPodError as error:
            if error.pod_id:
                self.register_pod(error.pod_id,started,runtime)
                self.gpu(state='error',message=error.public_message)
            raise
        if pod:
            self.register_pod(pod['id'],started,runtime)
        else:
            self.gpu(state='error',message='Проверяем предыдущий запуск RunPod. Новый ресурс не создаётся до подтверждения.')
        return pod

    async def ensure_ready(self, job_id=None):
        if not self.cfg.configured:
            raise ValueError('Генерация ещё не настроена администратором. Платная GPU не запускается.')
        self.check_cancel(job_id)
        gpu = self.gpu()
        if job_id and not gpu.get('pod_id'):
            raise ValueError('GPU выключена. Нажмите «Запустить GPU», затем повторите генерацию.')
        if gpu.get('pod_id'):
            actual = await self.rp.get_pod(gpu['pod_id'])
            if actual is None:
                self.end_session(gpu['pod_id'])
                self.gpu(pod_id=None,state='off')
                self.recovery_checked = False
                if job_id:
                    raise ValueError('Предыдущая GPU-сессия завершилась. Результаты на сетевом диске сохранены; требуется восстановление незагруженной задачи.')
            else:
                await self.rp.verify_pod(self.allocation_config(gpu.get('started_at') or time.time(),
                                          gpu.get('max_runtime',self.cfg.max_runtime)),actual)
                if actual.get('status') in ('EXITED','ERROR','TERMINATED'):
                    raise ValueError('GPU остановлена провайдером. Сохранённые результаты остаются на постоянном диске; запустите новую сессию.')
        gpu = self.gpu()
        if not gpu.get('pod_id'):
            # Reconciliation also checks image, GPU, volume and assigned price.
            started = self.store.get('allocation_started',time.time())
            runtime = self.store.get('allocation_runtime',self.cfg.max_runtime)
            pod = await self.rp.reconcile_pod(self.allocation_config(started,runtime))
            if not pod:
                if self.store.get('allocation_ambiguous'):
                    raise ValueError('RunPod не подтвердил предыдущий запуск. Новый Pod заблокирован до проверки, чтобы не создать дубль.')
                runtime = self.budget_runtime()
                started = time.time()
                self.store.put('allocation_started',started)
                self.store.put('allocation_runtime',runtime)
                self.store.put('allocation_ambiguous',True)
                self.gpu(state='starting',message='Ищем свободную GPU. Холодный запуск может занять несколько минут.')
                try:
                    pod = await self.rp.create_pod(self.allocation_config(started,runtime,bootstrap=True))
                except RunPodError as e:
                    if e.pod_id:
                        self.register_pod(e.pod_id,started,runtime)
                    if not e.ambiguous:
                        self.store.put('allocation_ambiguous',False)
                    raise
            self.register_pod(pod['id'],started,runtime)
        gpu = self.gpu()
        # Startup time is measured from allocation and cannot reset on a restart.
        deadline = gpu.get('started_at',time.time()) + self.cfg.startup_timeout
        first_check = True
        while first_check or time.time()<deadline:
            first_check = False
            self.check_cancel(job_id)
            if job_id:
                self.store.update(job_id,stage='Запускаем GPU и подготавливаем модель',status='starting',progress=5)
            try:
                result = (await self.request('GET','/health')).json()
                if result.get('ready'):
                    self.gpu(state='ready',message='GPU готова',last_used=time.time())
                    if not self.recovery_checked:
                        with contextlib.suppress(asyncio.TimeoutError):
                            await asyncio.wait_for(self.recover_saved_results(),timeout=45)
                        self.recovery_checked = True
                    return
            except (httpx.HTTPError, ValueError):
                pass
            await asyncio.sleep(3)
        raise TimeoutError('GPU startup')

    def end_session(self,pod_id):
        with self.store.connect() as db:
            db.execute('UPDATE sessions SET ended=COALESCE(ended,?) WHERE pod_id=?',(time.time(),pod_id))

    def image_deadline(self):
        gpu = self.gpu()
        now = time.time()
        hard = gpu.get('hard_deadline') or gpu.get('started_at',now)+gpu.get('max_runtime',self.cfg.max_runtime)
        rate = gpu.get('rate',self.cfg.hourly_limit+20*.1/720)
        reserve = (self.cfg.job_timeout+120)*rate/3600
        if now+self.cfg.job_timeout+120 > hard:
            raise ValueError('Достигнут лимит времени GPU. Готовые изображения сохранены; следующая генерация не запущена.')
        if self.cfg.compute_budget-self.store.spending() < reserve:
            raise ValueError('Оставшегося бюджета недостаточно для следующего изображения и безопасного отключения GPU.')
        return now+self.cfg.job_timeout

    @staticmethod
    def prompt_metadata(value):
        # ComfyUI queue/history prompt tuple: [number, id, graph, extra_data, ...].
        if isinstance(value,(list,tuple)) and len(value)>=4 and isinstance(value[3],dict):
            return value[3]
        return {}

    async def reconcile_prompt(self,job_id,index):
        found = {}
        history = (await self.request('GET','/history')).json()
        for prompt_id, record in history.items():
            if not isinstance(record,dict):
                continue
            metadata = self.prompt_metadata(record.get('prompt'))
            if metadata.get('imagegen_job')==job_id and metadata.get('index')==index:
                found[prompt_id] = record
        queue = (await self.request('GET','/queue')).json()
        for row in queue.get('queue_running',[])+queue.get('queue_pending',[]):
            metadata = self.prompt_metadata(row)
            if metadata.get('imagegen_job')==job_id and metadata.get('index')==index and len(row)>1:
                found.setdefault(row[1],None)
        if len(found)>1:
            raise SubmissionUncertain('duplicate upstream prompts')
        return next(iter(found),None)

    async def collect_result(self,job_id,index,descriptors):
        job = self.store.job(job_id)
        outputs = job['outputs']
        self.store.update(job_id,status='saving',stage='Сохраняем результат в проект',progress=88)
        for number,desc in enumerate(descriptors):
            query = {key:desc.get(key,'') for key in ('filename','subfolder','type')}
            raw = (await self.request('GET','/view',params=query)).content
            output = await asyncio.to_thread(self.save_image,job_id,index,number,job['params'],raw)
            outputs = [o for o in outputs if o['name'] != output['name']] + [output]
            self.store.update(job_id,outputs=outputs)
        return len(descriptors)

    async def recover_saved_results(self,only_job=None):
        jobs = [self.store.job(only_job)] if only_job else self.store.jobs()
        jobs = [j for j in jobs if j and (j['metrics'].get('recovery_pending') or
                (j['status'] not in TERMINAL and (j.get('prompt_id') or j['metrics'].get('submission'))))]
        if not jobs or not self.gpu().get('pod_id'):
            return
        try:
            manifest = (await self.request('GET','/outputs')).json().get('outputs',[])
        except Exception:
            for job in jobs:
                metrics = self.store.job(job['id'])['metrics']
                metrics['recovery_pending'] = True
                self.store.update(job['id'],metrics=metrics)
            return
        for job in jobs:
            prior_status, prior_stage = job['status'], job['stage']
            metrics = self.store.job(job['id'])['metrics']
            try:
                recovered = False
                for index in range(job['params']['count']):
                    prefix = job['id']+'_'+str(index)+'_'
                    descriptors = sorted([item for item in manifest if item.get('filename','').startswith(prefix)],key=lambda x:x['filename'])
                    if descriptors:
                        await self.collect_result(job['id'],index,descriptors)
                        recovered = True
                if recovered:
                    metrics['recovery_pending'] = False
            except Exception:
                metrics['recovery_pending'] = True
                log.warning('Result retained on network volume: %s',job['id'])
            finally:
                self.store.update(job['id'],status=prior_status,stage=prior_stage,metrics=metrics)

    async def release(self,keep_error=False):
        gpu = self.gpu()
        pod_id = gpu.get('pod_id')
        if pod_id:
            self.gpu(state='stopping',message='Освобождаем GPU. Постоянный диск сохраняется.')
            # Completed output files survive even a lost ComfyUI history. If the
            # gateway/storage is unavailable, mark recovery pending and retain
            # the files on the network disk instead of retaining billed compute.
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.recover_saved_results(),timeout=45)
            await self.rp.delete_pod(pod_id)
            self.end_session(pod_id)
            self.recovery_checked = False
        self.gpu(state='error' if keep_error else 'off',pod_id=None,started_at=None,
                 message=gpu.get('message') if keep_error else 'GPU выключена. Сетевой диск продолжает оплачиваться.')

    async def wait_prompt(self, job_id, prompt_id, deadline):
        peak = 0
        while time.time()<deadline:
            history = (await self.request('GET','/history/'+prompt_id)).json()
            record = history.get(prompt_id)
            if record:
                if record.get('status',{}).get('status_str')=='error':
                    raise ValueError('Модель не завершила генерацию. Попробуйте уменьшить влияние референсов или повторить задачу.')
                if record.get('status',{}).get('completed'):
                    return record
            self.check_cancel(job_id)
            try:
                stats = (await self.request('GET','/system_stats')).json()
                for d in stats.get('devices',[]):
                    peak = max(peak, d.get('vram_total',0)-d.get('vram_free',0))
                metrics = self.store.job(job_id)['metrics']
                metrics['peak_vram_observed_bytes'] = max(metrics.get('peak_vram_observed_bytes',0),peak)
                try:
                    gpu_metrics = (await self.request('GET','/metrics')).json()
                    metrics['peak_vram_nvidia_mib'] = gpu_metrics.get('peak_vram_mb')
                    metrics['gpu_total_vram_mib'] = gpu_metrics.get('total_vram_mb')
                except (httpx.HTTPError,ValueError):
                    pass
                self.store.update(job_id,metrics=metrics)
            except (httpx.HTTPError,ValueError):
                pass
            await asyncio.sleep(2)
        raise TimeoutError('Generation deadline')

    async def process(self, job):
        id,params = job['id'],job['params']
        try:
            self.check_cancel(id)
            await self.ensure_ready(id)
            self.gpu(state='generating',message='Генерируем изображения')
            uploaded = []
            for ref in params['references']:
                path = self.cfg.data/'references'/(ref['id']+'.png')
                with Image.open(path) as image:
                    # Qwen and Hunyuan see the reference as is: keep its aspect ratio, cap the size.
                    scaled = image.convert('RGB'); scaled.thumbnail((1536,1536),Image.Resampling.LANCZOS)
                    blob = io.BytesIO(); scaled.save(blob,format='PNG')
                response = await self.request('POST','/upload/image',files={'image':(ref['id']+'.png',blob.getvalue(),'image/png')},data={'overwrite':'true'})
                uploaded.append({'name':response.json()['name'],'weight':ref.get('weight',1)})
            current = self.store.job(id)
            for index in range(current['current_index'],params['count']):
                self.check_cancel(id)
                current = self.store.job(id)
                prompt_id = current.get('prompt_id')
                metrics = current['metrics']
                submission = metrics.get('submission',{})
                self.store.update(id,status='generating',stage=f'Генерация {index+1} из {params["count"]}: загрузка модели и обработка',progress=10+75*index/params['count'])
                if not prompt_id and submission.get('index')==index:
                    # A durable sending marker fences the crash window between
                    # ComfyUI accepting a workflow and SQLite saving its id.
                    for attempt in range(3):
                        prompt_id = await self.reconcile_prompt(id,index)
                        if prompt_id:
                            self.store.update(id,prompt_id=prompt_id)
                            break
                        if attempt<2:
                            await asyncio.sleep(1)
                    if not prompt_id:
                        raise SubmissionUncertain('prompt acceptance could not be determined')
                if not prompt_id:
                    deadline = self.image_deadline()
                    width,height = ASPECTS[params['aspect']]
                    workflow_params = {**params,'width':width,'height':height,'seed':(params['seed']+index)%(2**63),
                                       'upscale':2 if params['resolution']=='2x' else 1,'output_prefix':id+'_'+str(index)}
                    graph = build_workflow(workflow_params,uploaded)
                    metrics = self.store.job(id)['metrics']
                    metrics['submission'] = {'index':index,'state':'sending','started_at':time.time(),
                                             'deadline':deadline,'pod_id':self.gpu().get('pod_id')}
                    metrics['recovery_pending'] = True
                    self.store.update(id,stage='Отправляем задачу на GPU',metrics=metrics)
                    # One submit only. HTTP failures never auto-resubmit and cannot duplicate billed work.
                    try:
                        result = await self.request('POST','/prompt',json={'prompt':graph,'client_id':id,'extra_data':{'imagegen_job':id,'index':index}})
                        prompt_id = result.json()['prompt_id']
                    except (httpx.HTTPError,ValueError,KeyError):
                        prompt_id = await self.reconcile_prompt(id,index)
                        if not prompt_id:
                            raise SubmissionUncertain('lost prompt response') from None
                    self.store.update(id,prompt_id=prompt_id,
                                      stage=f'Генерация {index+1} из {params["count"]}: загрузка модели и обработка')
                metrics = self.store.job(id)['metrics']
                submission = metrics.get('submission',{})
                if 'deadline' not in submission:
                    # Compatibility for older saved tasks; preserve the first
                    # reconstructed deadline instead of extending it on restart.
                    submission = {'index':index,'deadline':min(current['updated_at']+self.cfg.job_timeout,
                                    self.gpu().get('hard_deadline',time.time()+self.cfg.job_timeout)-60)}
                    metrics['submission'] = submission
                    self.store.update(id,metrics=metrics)
                record = await self.wait_prompt(id,prompt_id,submission['deadline'])
                descriptors = [im for output in record.get('outputs',{}).values() for im in output.get('images',[]) if im.get('type')=='output']
                if not descriptors:
                    raise ValueError('Генерация не вернула изображение.')
                await self.collect_result(id,index,descriptors)
                metrics = self.store.job(id)['metrics']
                metrics.pop('submission',None)
                metrics['recovery_pending'] = False
                self.store.update(id,current_index=index+1,prompt_id=None,metrics=metrics)
            self.store.update(id,status='completed',stage='Готово',progress=100)
            self.gpu(state='ready',message='GPU готова',last_used=time.time())
        except asyncio.CancelledError:
            raise # Persist prompt id; supervisor resumes after service restart.
        except Exception as error:
            metrics = self.store.job(id)['metrics']
            if self.store.job(id).get('prompt_id') or metrics.get('submission'):
                metrics['recovery_pending'] = True
                self.store.update(id,metrics=metrics)
            # Collect any completed file before interruption; repeat afterwards
            # to catch completion racing the cancellation request.
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.recover_saved_results(only_job=id),timeout=30)
            with contextlib.suppress(Exception):
                await self.request('POST','/interrupt',json={})
                await self.request('POST','/queue',json={'clear':True})
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.recover_saved_results(only_job=id),timeout=30)
            if isinstance(error,Cancelled):
                self.store.update(id,status='cancelled',stage='Отменено',error=None)
            else:
                log.error('Job %s failed: %s',id,type(error).__name__)
                self.store.update(id,status='failed',stage='Ошибка',error=self.public_error(error))
                # Fail the waiting batch instead of causing a costly create-fail-create loop.
                for queued in self.store.jobs(active=True):
                    self.store.update(queued['id'],status='failed',stage='Очередь остановлена',error='Очередь остановлена после ошибки GPU. Повторите после проверки.')
                self.gpu(state='error',message=self.public_error(error))
            remaining_gpu=self.gpu()
            if remaining_gpu.get('pod_id'):
                if self.store.get('stop_mode'):
                    self.gpu(state='stopping',message='Освобождаем GPU. Постоянный диск сохраняется.')
                elif remaining_gpu.get('state')=='generating':
                    self.gpu(state='ready',message='GPU готова',last_used=time.time())

    def save_image(self,job_id,index,number,params,raw):
        if len(raw)>60*1024**2:
            raise ValueError('Результат превышает допустимый размер.')
        ext = {'png':'png','jpeg':'jpg','webp':'webp'}[params['format']]
        name = f'{job_id}_{index}_{number}.{ext}'
        path = self.cfg.data/'outputs'/name
        temp = path.with_suffix(path.suffix+'.part')
        try:
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
                width,height=image.size
                rgb=image.convert('RGB')
                with open(temp,'wb') as file:
                    rgb.save(file,format={'png':'PNG','jpeg':'JPEG','webp':'WEBP'}[params['format']],**({'quality':95} if ext!='png' else {}))
                    file.flush(); os.fsync(file.fileno())
            with self.store.storage_lock:
                # The actual encoded size is authoritative. Replace an existing
                # recovered result without counting either it or this temp twice.
                self.store.ensure_storage(self.cfg.storage_limit,temp.stat().st_size,
                                          exclude=(temp,path),already_written=True)
                os.replace(temp,path)
        finally:
            temp.unlink(missing_ok=True)
        fd=os.open(path.parent,os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
        return {'name':name,'url':'/api/images/files/'+name,'width':width,'height':height,
                'bytes':path.stat().st_size,'seed':(params['seed']+index)%(2**63),'created':time.time(),
                'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'job_id':job_id}
