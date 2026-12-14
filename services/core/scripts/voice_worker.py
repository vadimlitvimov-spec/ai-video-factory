"""Windows speech executor. Pulls jobs over restricted SSH; never exposes a port."""
import argparse
import base64
import ctypes
from ctypes import wintypes
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode,urlparse

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_AUDIO = 12 * 1024 * 1024
VOICE_ID_PATTERN=r'[A-Za-z0-9_-]{1,128}'
VOICE_SETTINGS={'stability':0.5,'similarity_boost':0.75,'style':0.5,'speed':1.0,'use_speaker_boost':True}
# Own B-roll orders since 2026-10-02 (owner's choice): Eleven v4 takes only stability and similarity.
V4_MODEL='eleven_v4'
V4_SETTING_KEYS={'stability','similarity_boost'}
ERROR_CODE_PATTERN=r'[a-z0-9_]{1,80}'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(value, protect=False):
    """Windows CurrentUser encryption, no plaintext credential on disk."""
    buffer = ctypes.create_string_buffer(value)
    source = Blob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    output = Blob()
    crypt = ctypes.windll.crypt32
    function = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise RuntimeError("credential_decryption_failed")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.kernel32.LocalFree(ctypes.cast(output.data, ctypes.c_void_p))


def atomic(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


class Worker:
    def __init__(self, config_path):
        self.config = json.loads(config_path.read_text(encoding="utf-8-sig"))
        self.state = Path(self.config["state_dir"])
        self.state.mkdir(parents=True, exist_ok=True)
        self.opener = urllib.request.build_opener(NoRedirect)

    def rpc(self, action, **values):
        request = {"action": action, "worker_id": self.config["worker_id"], **values}
        args = [self.config["ssh"], "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=2",
                "-o", "StrictHostKeyChecking=yes", "-o", "HostKeyAlias=" + self.config["host_key_alias"],
                "-o", "UserKnownHostsFile=" + self.config["known_hosts"],
                "-i", self.config["ssh_key"], "factory@" + self.config["server"]]
        process = subprocess.run(args, input=json.dumps(request).encode(), capture_output=True,
                                 timeout=90, creationflags=HIDDEN)
        if process.returncode:
            raise RuntimeError("server_connection_failed")
        result = json.loads(process.stdout)
        if not result.get("ok"):
            raise RuntimeError("server_rejected_" + result.get("error", "request"))
        return result

    def headers(self):
        return {"xi-api-key": dpapi(Path(self.config["credential_file"]).read_bytes()).decode(),
                "Content-Type": "application/json"}

    def check(self):
        self.rpc("ping")
        request = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription", headers=self.headers())
        with self.opener.open(request, timeout=30) as response:
            data = json.load(response)
        return {"server": "ok", "elevenlabs": "ok", **{k: data.get(k) for k in
                ("tier", "status", "character_count", "character_limit")}}

    def journal(self, job_id, value=None):
        path = self.state / (job_id + ".json")
        if value is not None:
            atomic(path, json.dumps(value, ensure_ascii=False, indent=2).encode())
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def voice_metadata(self,data,expected_id=None):
        voice_id=data.get('voice_id')
        if (not isinstance(voice_id,str) or not re.fullmatch(VOICE_ID_PATTERN,voice_id) or
                expected_id is not None and voice_id!=expected_id):
            raise ValueError('invalid_voice_metadata')
        preview=data.get('preview_url')
        if not isinstance(preview,str) or len(preview)>2000:
            preview=None
        if preview:
            url=urlparse(preview)
            if url.scheme!='https' or url.username or url.password or not url.hostname:
                preview=None
        return {'voice_id':voice_id,'name':str(data.get('name') or voice_id)[:200],
                'category':str(data.get('category') or '')[:80],'preview_url':preview,'status':'available'}

    def check_voice(self,voice_id):
        if not isinstance(voice_id,str) or not re.fullmatch(VOICE_ID_PATTERN,voice_id):
            return {'voice_id':None,'status':'unavailable','error':'invalid_voice_id'}
        try:
            request=urllib.request.Request('https://api.elevenlabs.io/v1/voices/'+voice_id,headers=self.headers())
            with self.opener.open(request,timeout=20) as response:
                data=json.loads(response.read(1024*1024+1))
                if response.status!=200:raise ValueError('invalid_voice_metadata')
            verification=data.get('voice_verification') or {}
            training=(data.get('fine_tuning') or {}).get('state') or {}
            disabled=(data.get('sharing') or {}).get('disable_at_unix')
            if (verification.get('requires_verification') and not verification.get('is_verified') or
                    training.get('eleven_multilingual_v2') in {'not_started','queued','fine_tuning','failed','delayed'} or
                    isinstance(disabled,(int,float)) and disabled>0 and disabled<=time.time()):
                return {'voice_id':voice_id,'status':'unavailable','error':'voice_unavailable'}
            return self.voice_metadata(data,voice_id)
        except urllib.error.HTTPError as error:
            code='voice_unavailable' if error.code in (400,401,403,404) else 'voice_check_failed'
        except Exception:
            code='voice_check_failed'
        return {'voice_id':voice_id,'status':'unavailable','error':code}

    def sync_voice_catalog(self):
        """Publish bounded, read-only metadata while idle; never create speech."""
        now=time.monotonic()
        if now<getattr(self,'_catalog_after',0):return
        self._catalog_after=now+300
        items=[];cursor=None;seen=set()
        try:
            for _ in range(2):
                params={'page_size':100,'include_total_count':'false'}
                if cursor:params['next_page_token']=cursor
                request=urllib.request.Request('https://api.elevenlabs.io/v2/voices?'+urlencode(params),headers=self.headers())
                with self.opener.open(request,timeout=20) as response:
                    data=json.loads(response.read(4*1024*1024+1))
                    if response.status!=200:raise ValueError('invalid_voice_catalog')
                if not isinstance(data.get('voices'),list):raise ValueError('invalid_voice_catalog')
                for raw in data['voices']:
                    item=self.voice_metadata(raw)
                    item['id']=item.pop('voice_id')
                    if item['id'] not in seen:
                        seen.add(item['id']);items.append(item)
                    if len(items)>200:raise ValueError('voice_catalog_limit')
                cursor=data.get('next_page_token')
                if data.get('has_more') is False:break
                if data.get('has_more') is not True or not isinstance(cursor,str) or not cursor or len(cursor)>2048:
                    raise ValueError('voice_catalog_pagination')
            else:
                raise ValueError('voice_catalog_incomplete')
            self.rpc('publish_catalog',items=items[:200],status='ok')
        except Exception:
            try:self.rpc('publish_catalog',items=[],status='unavailable',message_code='voice_catalog_unavailable')
            except Exception:pass

    def validate_payload(self,payload):
        version=payload.get('contract_version')
        if version not in (1,2,3):raise RuntimeError('unsupported_speech_contract')
        voice_id=payload.get('voice_id')
        if (version in (1,2) and voice_id!=self.config['voice_id'] or
                version==3 and (not isinstance(voice_id,str) or not re.fullmatch(VOICE_ID_PATTERN,voice_id))):
            raise RuntimeError('invalid_voice_id')
        text=payload.get('text')
        model=payload.get('model_id')
        if (model not in ('eleven_multilingual_v2',V4_MODEL) or version==1 and model!='eleven_multilingual_v2' or
                payload.get('output_format')!='mp3_44100_128' or not isinstance(text,str) or not 1<=len(text)<=2000):
            raise RuntimeError('unsupported_speech_payload')
        if version in (2,3) and self.voice_settings(payload) is None:
            raise RuntimeError('unsupported_voice_settings')

    def voice_settings(self,payload):
        """The exact settings sent to the provider, or None: the Factory set for multilingual v2;
        for Eleven v4 only stability and similarity, as the order froze them."""
        settings=payload.get('voice_settings')
        if payload.get('model_id')==V4_MODEL:
            if (isinstance(settings,dict) and set(settings)==V4_SETTING_KEYS and
                    all(isinstance(v,(int,float)) and not isinstance(v,bool) and 0<=v<=1 for v in settings.values())):
                return dict(settings)
            return None
        return VOICE_SETTINGS if settings==VOICE_SETTINGS else None

    def reject(self,job,identity,error_code):
        """Close a job whose payload this worker refuses, without any provider request. A job an older
        worker already began is closed by review: the server accepts reject_preflight only while claimed."""
        self.rpc('reject_preflight' if job['state']=='claimed' else 'review',**identity,error_code=error_code)

    def generate(self, job, journal):
        payload = job["payload"]
        self.validate_payload(payload)
        # A future queue bug cannot turn the worker into an arbitrary HTTP proxy.
        body = {"text": payload["text"], "model_id": payload["model_id"]}
        if payload.get('contract_version') in (2,3):
            body['voice_settings'] = self.voice_settings(payload)
        if payload.get('contract_version')==3 and journal.get('validated_voice_id')!=payload['voice_id']:
            raise RuntimeError('voice_preflight_required')
        body = json.dumps(body).encode()
        request = urllib.request.Request(
            "https://api.elevenlabs.io/v1/text-to-speech/" + payload["voice_id"] + "?output_format=mp3_44100_128",
            data=body, headers=self.headers(), method="POST")
        # Persist BEFORE sending. An ambiguous interrupted request is never resent.
        journal["state"] = "request_started"
        self.journal(job["id"], journal)
        try:
            with self.opener.open(request, timeout=120) as response:
                journal["provider_request_id"] = response.headers.get("request-id", response.headers.get("x-request-id", ""))
                self.journal(job["id"], journal)
                audio = response.read(MAX_AUDIO + 1)
                if response.status != 200 or not 100 < len(audio) <= MAX_AUDIO:
                    raise RuntimeError("invalid_provider_audio")
            atomic(self.state / (job["id"] + ".mp3"), audio)
            journal.update(state="audio_ready", sha256=hashlib.sha256(audio).hexdigest(), bytes=len(audio))
            self.journal(job["id"], journal)
        except Exception as error:
            journal["state"] = "needs_review"
            journal["error_code"] = "provider_http_" + str(error.code) if isinstance(error, urllib.error.HTTPError) else "uncertain_provider_result"
            self.journal(job["id"], journal)

    def step(self):
        job = self.rpc("claim")["job"]
        if job is None:
            self.sync_voice_catalog()
            return "idle"
        identity = {"job_id": job["id"], "claim_token": job["claim_token"]}
        journal = self.journal(job["id"])
        if journal is None:
            # If the server saw a paid intent but this PC lost its journal, do not
            # guess whether a previous provider request was already submitted.
            journal = {"state": "prepared" if job["state"] == "claimed" else "needs_review",
                       "input_hash": job["input_hash"], "error_code": "missing_local_receipt"}
            self.journal(job["id"], journal)
        if journal["input_hash"] != job["input_hash"]:
            raise RuntimeError("input_hash_conflict")
        if journal['state']=='preflight_rejected':
            self.reject(job,identity,journal['error_code'])
            return 'voice_unavailable'
        if journal["state"] == "prepared":
            # Every contract is checked before begin: a payload this worker cannot send is reported to the
            # server (needs_review) instead of failing locally forever while the order waits.
            payload=job.get('payload') or {}
            error_code=None
            try:self.validate_payload(payload)
            except (ValueError,RuntimeError,KeyError):error_code='unsupported_speech_payload'
            if (error_code is None and payload.get('contract_version')==3 and not
                    (job['state']=='submitted' and journal.get('validated_voice_id')==payload['voice_id'])):
                metadata=self.check_voice(payload['voice_id'])
                if metadata['status']!='available':error_code=metadata['error']
                else:
                    journal['validated_voice_id']=payload['voice_id']
                    self.journal(job['id'],journal)
            if error_code:
                journal.update(state='preflight_rejected',error_code=error_code)
                self.journal(job['id'],journal)
                self.reject(job,identity,error_code)
                return 'voice_unavailable'
            self.rpc("begin", **identity)
            self.generate(job, journal)
        if journal["state"] in ("request_started", "needs_review"):
            self.rpc("review", **identity, error_code=journal.get("error_code", "uncertain_provider_result"))
            logging.error("job=%s state=needs_review", job["id"])
            return "needs_review"
        if journal["state"] in ("audio_ready", "succeeded"):
            audio = (self.state / (job["id"] + ".mp3")).read_bytes()
            if hashlib.sha256(audio).hexdigest() != journal["sha256"]:
                raise RuntimeError("local_audio_checksum_failed")
            result = self.rpc("complete", **identity, sha256=journal["sha256"],
                              provider_request_id=journal.get("provider_request_id", ""),
                              audio_base64=base64.b64encode(audio).decode())
            journal["state"] = "succeeded"
            journal["server_result"] = result["job"]["result"]
            self.journal(job["id"], journal)
            logging.info("job=%s state=succeeded", job["id"])
            return "succeeded"
        return journal["state"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    worker = Worker(args.config)
    if args.check:
        print(json.dumps(worker.check()))
        return
    handler = RotatingFileHandler(worker.state / "worker.log", maxBytes=1024 * 1024, backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")
    # One Windows process per state directory, including manual invocations.
    import msvcrt
    lock = (worker.state / "worker.lock").open("a+b")
    if lock.tell() == 0:
        lock.write(b"0")
        lock.flush()
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return
    try:
        while not (worker.state / "stop").exists():
            try:
                state = worker.step()
                atomic(worker.state / "status.json", json.dumps({"state": state, "checked_at_unix": int(time.time())}).encode())
                if args.once:
                    print(json.dumps({"state": state}))
                    return
            except Exception as error:
                # Log categories and this worker's own error codes only; provider error bodies can include input text.
                code = str(error) if isinstance(error, RuntimeError) and re.fullmatch(ERROR_CODE_PATTERN, str(error)) else None
                logging.error("worker_error=%s%s", type(error).__name__, ":" + code if code else "")
                atomic(worker.state / "status.json", json.dumps({"state": "waiting_connection_or_review", "error_type": type(error).__name__, "error_code": code, "checked_at_unix": int(time.time())}).encode())
                if args.once:
                    raise SystemExit(1) from None
            time.sleep(15)
    finally:
        lock.close()


if __name__ == "__main__":
    main()
