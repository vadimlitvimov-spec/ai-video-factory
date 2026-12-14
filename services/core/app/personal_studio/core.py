"""Durable session/job state. HTTP handlers never perform cloud operations.

Every non-idempotent remote operation is preceded by a committed intent. A
crash/timeout after that intent can only be recovered through reconciliation;
absence from an eventually consistent remote listing is not permission to POST.
"""
from __future__ import annotations

import contextlib
from datetime import datetime
import hashlib
import io
import json
import math
import os
import re
import secrets
import sqlite3
import time
import warnings
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps

from .providers import (AmbiguousOperation, ProviderError, ProviderOutdated, ProviderRejected,
                        RunPodProvider, UpscalerMissing, review_prompt)
from .models import DEFAULT_MODEL, MAX_REFERENCES, MODELS, available_models, max_references


class StudioConflict(Exception):
    """A request conflicts with a persisted operation or closing session."""


ID = re.compile(r"^[a-f0-9]{32}$")
KEY = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
MAX_REFERENCE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 32 * 1024 * 1024
TERMINAL_JOBS = ("complete", "failed")
PROTECTED_PODS = frozenset({"08rrduozg6ll0o"})


def _now():
    return int(time.time())


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            if os.name != "nt":
                os.chmod(temporary, 0o600)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name != "nt":
            descriptor = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    finally:
        temporary.unlink(missing_ok=True)


class Store:
    def __init__(self, root=None, config=None, provider=None):
        self.root = Path(root or os.environ.get("PERSONAL_STUDIO_ROOT", "/srv/video-factory/personal"))
        self.root.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(self.root, 0o700)
        if config is None:
            config_path = Path(os.environ.get("PERSONAL_STUDIO_CONFIG", "/etc/video-factory/personal.json"))
            try:
                config = json.loads(config_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                config = {}
        if not isinstance(config, dict):
            raise ValueError("Некорректная конфигурация личной студии")
        # Configuration contains credential file paths, never credential values.
        if any(key in config for key in ("runpod_api_key", "api_key", "pod_token", "token")):
            raise ValueError("В конфигурации допустимы только пути к файлам ключей")
        self.config = dict(config)
        self.provider = provider if provider is not None else RunPodProvider(self.config)
        self.db_path = self.root / "state.sqlite3"
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.db_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA secure_delete=ON")
        return connection

    @contextlib.contextmanager
    def _transaction(self):
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self):
        with contextlib.closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL,
                    status TEXT NOT NULL, phase TEXT NOT NULL,
                    close_requested INTEGER NOT NULL DEFAULT 0, legacy INTEGER NOT NULL DEFAULT 0,
                    pod_id TEXT, network_volume_id TEXT NOT NULL,
                    pod_token TEXT NOT NULL, cost_per_hour REAL,
                    created_at INTEGER NOT NULL, started_at INTEGER,
                    updated_at INTEGER NOT NULL, closed_at INTEGER,
                    message TEXT NOT NULL DEFAULT ''
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_session
                    ON sessions ((1)) WHERE status != 'closed';
                CREATE TABLE IF NOT EXISTS refs (
                    id TEXT PRIMARY KEY, filename TEXT NOT NULL,
                    path TEXT NOT NULL, created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
                    status TEXT NOT NULL, phase TEXT NOT NULL,
                    prompt TEXT NOT NULL, reference_id TEXT REFERENCES refs(id),
                    width INTEGER NOT NULL, height INTEGER NOT NULL,
                    identity INTEGER NOT NULL, quality TEXT NOT NULL,
                    seed INTEGER NOT NULL, plan TEXT, workflow TEXT,
                    prompt_id TEXT, outputs TEXT, result_path TEXT,
                    title TEXT, created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL, completed_at INTEGER,
                    message TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS requests (
                    request_key TEXT PRIMARY KEY, action TEXT NOT NULL,
                    digest TEXT NOT NULL, resource_id TEXT, created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS deletion_queue (
                    job_id TEXT PRIMARY KEY REFERENCES jobs(id),
                    original_session_id TEXT NOT NULL REFERENCES sessions(id),
                    phase TEXT NOT NULL,
                    remote_required INTEGER NOT NULL,
                    created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
                    next_attempt_at INTEGER NOT NULL DEFAULT 0,
                    last_attempt_session_id TEXT,
                    message TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS jobs_session ON jobs(session_id, created_at);
            """)
            db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('installation_id', ?)", (uuid4().hex,))
            if "legacy" not in {row[1] for row in db.execute("PRAGMA table_info(sessions)")}:
                db.execute("ALTER TABLE sessions ADD COLUMN legacy INTEGER NOT NULL DEFAULT 0")
            if "image_model" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN image_model TEXT NOT NULL DEFAULT 'qwen_lightning'")
            if "reference_ids" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
                # Ordered JSON list; reference_id keeps the first one for older readers.
                db.execute("ALTER TABLE jobs ADD COLUMN reference_ids TEXT")
            if "upscale" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
                # 1: the result is upscaled to twice width × height after generation.
                db.execute("ALTER TABLE jobs ADD COLUMN upscale INTEGER NOT NULL DEFAULT 0")
            if "last_attempt_session_id" not in {row[1] for row in db.execute("PRAGMA table_info(deletion_queue)")}:
                db.execute("ALTER TABLE deletion_queue ADD COLUMN last_attempt_session_id TEXT")
            adoption = self.config.get("adopt_existing_pod")
            if (isinstance(adoption, dict) and not db.execute("SELECT 1 FROM sessions LIMIT 1").fetchone()
                    and not db.execute("SELECT 1 FROM meta WHERE key='legacy_adopted'").fetchone()):
                required = ("id", "name", "network_volume_id")
                if any(not isinstance(adoption.get(key), str) or not adoption[key] for key in required):
                    raise ValueError("Некорректная конфигурация существующего GPU")
                now = _now()
                started_at = adoption.get("started_at")
                if type(started_at) is not int or not 0 < started_at <= now:
                    started_at = now
                rate = adoption.get("cost_per_hour")
                if not isinstance(rate, (int, float)) or isinstance(rate, bool) or not math.isfinite(rate) or rate < 0:
                    rate = None
                db.execute("""INSERT INTO sessions(id,name,status,phase,legacy,pod_id,network_volume_id,pod_token,
                    cost_per_hour,created_at,started_at,updated_at,message) VALUES(?,?,'legacy','legacy',1,?,?,'',?,?,?,?,?)""",
                    (uuid4().hex, adoption["name"], adoption["id"], adoption["network_volume_id"], rate,
                     now, started_at, now, "Текущая сессия ComfyUI. Чтобы подключить Qwen, завершите её и начните новую."))
                db.execute("INSERT INTO meta(key,value) VALUES('legacy_adopted','1')")
            db.commit()
        if os.name != "nt":
            os.chmod(self.db_path, 0o600)

    def _configured(self):
        value = getattr(self.provider, "configured", False)
        return bool(value() if callable(value) else value)

    @staticmethod
    def _session(row):
        if row is None:
            return None
        result = {key: row[key] for key in ("id", "status", "pod_id", "cost_per_hour", "started_at",
                   "created_at", "updated_at", "closed_at", "message")}
        result["finished_at"] = result["closed_at"]
        return result

    @staticmethod
    def _reference_ids(row):
        value = row["reference_ids"] if "reference_ids" in row.keys() else None
        if value:
            return json.loads(value)
        return [row["reference_id"]] if row["reference_id"] else []

    @staticmethod
    def _job(row):
        if row["status"] == "deleted":
            return {"id": row["id"], "status": "deleted", "deleted_at": row["updated_at"], "message": "Изображение удалено"}
        result = {key: row[key] for key in ("id", "session_id", "status", "prompt", "reference_id", "width",
                  "height", "identity", "quality", "image_model", "title", "created_at", "updated_at", "completed_at", "message")}
        result["image_model_name"] = MODELS.get(result["image_model"], {}).get("name", result["image_model"])
        result["identity"] = bool(result["identity"])
        result["upscale"] = bool(row["upscale"]) if "upscale" in row.keys() else False
        result["reference_ids"] = Store._reference_ids(row)
        plan = json.loads(row["plan"]) if row["plan"] else {}
        result["planned_prompt"] = plan.get("prompt", "")
        result["planner_prompt"] = plan.get("planner_prompt", result["planned_prompt"])
        if row["workflow"] and not plan.get("prompt_is_final"):
            workflow = json.loads(row["workflow"])
            result["planned_prompt"] = workflow.get("151", {}).get("inputs", {}).get("prompt", result["planned_prompt"])
        return result

    def _dataset(self):
        result = {"status": "not_prepared", "candidate_count": 0, "train_count": 0, "validation_count": 0}
        path = self.config.get("dataset_manifest_path")
        if path:
            try:
                manifest = json.loads(Path(path).read_text(encoding="utf-8"))
                for key in ("status", "candidate_count", "train_count", "validation_count"):
                    value = manifest.get(key)
                    if isinstance(value, (str, int)):
                        result[key] = value
                # Do not expose source image paths, captions, or filesystem metadata.
                records = manifest.get("images", manifest.get("items", []))
                if isinstance(records, list):
                    result["candidate_count"] = len(records)
                    result["train_count"] = sum(r.get("split") == "train" for r in records if isinstance(r, dict))
                    result["validation_count"] = sum(r.get("split") in ("validation", "val") for r in records if isinstance(r, dict))
                    result["status"] = manifest.get("status", "prepared")
            except (OSError, ValueError, AttributeError):
                result["status"] = "unavailable"
        return result

    def snapshot(self):
        with contextlib.closing(self._connect()) as db:
            session = db.execute("SELECT * FROM sessions ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()
            jobs = db.execute("SELECT * FROM jobs WHERE status!='deleted' ORDER BY created_at DESC, rowid DESC LIMIT 200").fetchall()
        return {"session": self._session(session), "jobs": [self._job(row) for row in jobs],
                "runtime": {"planner_model": self.config.get("planner_model", "Qwen3.5-27B"),
                            "image_model": self.config.get("image_model", "Qwen-Image-Edit-2511"),
                            "lora_status": self.config.get("lora_status", "not_trained"),
                            "image_models": available_models(self.config), "default_image_model": DEFAULT_MODEL,
                            "configured": self._configured()}, "dataset": self._dataset()}

    def _request(self, db, request_key, action, payload):
        request_key = str(request_key)
        if not KEY.fullmatch(request_key):
            raise ValueError("Некорректный ключ запроса")
        digest = hashlib.sha256(_json(payload).encode()).hexdigest()
        prior = db.execute("SELECT * FROM requests WHERE request_key=?", (request_key,)).fetchone()
        if prior and (prior["action"] != action or prior["digest"] != digest):
            raise StudioConflict("Этот ключ запроса уже использован с другими параметрами")
        return request_key, digest, prior

    @staticmethod
    def _remember(db, request_key, action, digest, resource_id):
        db.execute("INSERT INTO requests VALUES(?,?,?,?,?)", (request_key, action, digest, resource_id, _now()))

    def _new_session(self, db):
        if not self._configured():
            raise StudioConflict("Личная студия ещё не настроена для запуска GPU")
        installation = db.execute("SELECT value FROM meta WHERE key='installation_id'").fetchone()[0]
        session_id = uuid4().hex
        now = _now()
        db.execute("""INSERT INTO sessions(id,name,status,phase,network_volume_id,pod_token,created_at,updated_at,message)
                      VALUES(?,?,'starting','new',?,?,?,?,?)""",
                   (session_id, "personal-" + installation[:8] + "-" + session_id,
                    self.config.get("network_volume_id", ""), secrets.token_urlsafe(48), now, now, "Запуск GPU в очереди"))
        return db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()

    def start_session(self, request_key: str):
        with self._transaction() as db:
            key, digest, prior = self._request(db, request_key, "start", {})
            if prior:
                return self._session(db.execute("SELECT * FROM sessions WHERE id=?", (prior["resource_id"],)).fetchone())
            row = db.execute("SELECT * FROM sessions WHERE status!='closed'").fetchone()
            if row and row["close_requested"]:
                raise StudioConflict("Предыдущая сессия завершается")
            row = row or self._new_session(db)
            self._remember(db, key, "start", digest, row["id"])
            return self._session(row)

    def finish_session(self, request_key: str):
        with self._transaction() as db:
            key, digest, prior = self._request(db, request_key, "finish", {})
            if prior:
                return self._session(db.execute("SELECT * FROM sessions WHERE id=?", (prior["resource_id"],)).fetchone())
            row = db.execute("SELECT * FROM sessions ORDER BY created_at DESC,rowid DESC LIMIT 1").fetchone()
            if row and row["status"] != "closed":
                # Cancel work that has not reached Comfy's non-idempotent POST.
                # A recorded prompt_intent remains in reconciliation until known.
                db.execute("""UPDATE jobs SET status='failed',phase='cancelled',updated_at=?,completed_at=?,message=?
                              WHERE session_id=? AND phase IN ('new','plan_intent','planning','planned','review','approved')""",
                           (_now(), _now(), "Отменено при завершении сессии", row["id"]))
                db.execute("UPDATE sessions SET close_requested=1,status='closing',updated_at=?,message=? WHERE id=?",
                           (_now(), "Сохраняем результаты и завершаем сессию", row["id"]))
                row = db.execute("SELECT * FROM sessions WHERE id=?", (row["id"],)).fetchone()
            self._remember(db, key, "finish", digest, row["id"] if row else None)
            return self._session(row)

    def create_job(self, request_key: str, prompt: str, reference_id: str | None = None,
                   width: int = 1104, height: int = 1472, identity: bool = True, quality: str = "draft",
                   image_model: str = DEFAULT_MODEL, reference_ids: list | None = None, upscale: bool = False):
        if not isinstance(prompt, str) or len(prompt.strip()) > 8000 or "\x00" in prompt:
            raise ValueError("Описание должно содержать не более 8000 символов")
        if any(type(v) is not int or not 512 <= v <= 2048 or v % 16 for v in (width, height)):
            raise ValueError("Размеры должны быть от 512 до 2048 и кратны 16")
        if type(identity) is not bool or quality != "draft":
            raise ValueError("Пока доступен только черновой режим")
        if type(upscale) is not bool:
            raise ValueError("Некорректный режим апскейла")
        if reference_ids is None:
            references = [] if reference_id is None else [reference_id]
        elif reference_id is None and isinstance(reference_ids, (list, tuple)):
            references = list(reference_ids)
        else:
            raise ValueError("Передайте референсы одним списком")
        if (len(references) > MAX_REFERENCES or len(set(references)) != len(references)
                or any(not isinstance(item, str) or not ID.fullmatch(item) for item in references)):
            raise ValueError("Можно добавить не больше трёх разных референсов")
        if len(references) > max_references(identity):
            raise ValueError("С нашей героиней можно добавить не больше двух референсов")
        if not prompt.strip() and not references:
            raise ValueError("Опишите сцену или добавьте референс")
        if not prompt.strip() and len(references) > 1:
            raise ValueError("Для нескольких референсов опишите, что взять из каждого")
        # Zero or one reference produces the exact payload, and request digest, of older clients.
        payload = dict(prompt=prompt.strip(), reference_id=references[0] if references else None,
                       width=width, height=height, identity=identity, quality=quality)
        if len(references) > 1:
            payload["reference_ids"] = references
        if not isinstance(image_model, str) or image_model not in MODELS:
            raise ValueError("Неизвестная модель изображения")
        # Preserve digests of already accepted requests from the old client.
        if image_model != DEFAULT_MODEL:
            payload["image_model"] = image_model
        if upscale:
            payload["upscale"] = True
        with self._transaction() as db:
            key, digest, prior = self._request(db, request_key, "job", payload)
            if prior:
                return self._job(db.execute("SELECT * FROM jobs WHERE id=?", (prior["resource_id"],)).fetchone())
            if image_model not in {item["id"] for item in available_models(self.config)}:
                raise ValueError("Модель пока не подключена")
            for item in references:
                if not db.execute("SELECT 1 FROM refs WHERE id=?", (item,)).fetchone():
                    raise KeyError(item)
            session = db.execute("SELECT * FROM sessions WHERE status!='closed'").fetchone()
            if session and session["legacy"]:
                raise StudioConflict("Чтобы подключить Qwen, завершите текущую сессию ComfyUI и начните новую")
            if session and (session["close_requested"] or session["status"] == "needs_attention"):
                raise StudioConflict("Сессия завершается или требует проверки")
            session = session or self._new_session(db)
            job_id, now = uuid4().hex, _now()
            db.execute("""INSERT INTO jobs(id,session_id,status,phase,prompt,reference_id,reference_ids,width,height,identity,quality,seed,created_at,updated_at,image_model,upscale)
                          VALUES(?,?,'queued','new',?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (job_id, session["id"], payload["prompt"], payload["reference_id"], _json(references) if references else None,
                        width, height, int(identity), quality, secrets.randbelow(2**53), now, now, image_model, int(upscale)))
            self._remember(db, key, "job", digest, job_id)
            return self._job(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def approve_prompt(self, job_id: str, request_key: str, prompt: str):
        """Commit the owner's exact reviewed text before any Comfy submission."""
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 16000 or "\x00" in prompt:
            raise ValueError("Промпт должен содержать от 1 до 16000 символов")
        with self._transaction() as db:
            key, digest, prior = self._request(db, request_key, "approve_prompt", {"job_id": job_id, "prompt": prompt})
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            if prior:
                return self._job(row)
            session = db.execute("SELECT * FROM sessions WHERE id=?", (row["session_id"],)).fetchone()
            if row["phase"] != "review" or row["status"] != "review" or session["close_requested"] or session["status"] != "ready":
                raise StudioConflict("Промпт уже отправлен или сессия недоступна")
            plan = json.loads(row["plan"])
            plan["planner_prompt"] = plan["prompt"]
            plan["prompt"] = prompt
            db.execute("UPDATE jobs SET plan=?,phase='approved',status='queued',updated_at=?,message=? WHERE id=?",
                       (_json(plan), _now(), "Промпт подтверждён. Изображение в очереди", job_id))
            self._remember(db, key, "approve_prompt", digest, job_id)
            return self._job(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def delete_job(self, job_id: str, request_key: str):
        """Revoke access and durably enqueue removal; never call cloud APIs here."""
        if not isinstance(job_id, str) or not ID.fullmatch(job_id):
            raise KeyError("job")
        with self._transaction() as db:
            key, digest, prior = self._request(db, request_key, "delete_job", {"job_id": job_id})
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            if prior:
                return self._job(row)
            if row["status"] not in (*TERMINAL_JOBS, "deleting", "deleted"):
                raise StudioConflict("Сначала дождитесь завершения задачи")
            if row["status"] in TERMINAL_JOBS:
                now = _now()
                session = db.execute("SELECT pod_id FROM sessions WHERE id=?", (row["session_id"],)).fetchone()
                db.execute("""INSERT INTO deletion_queue(job_id,original_session_id,phase,
                           remote_required,created_at,updated_at,message) VALUES(?,?,'local_pending',?,?,?,?)""",
                           (job_id, row["session_id"], int(bool(session["pod_id"])), now, now, "Удаляем копии изображения"))
                # Keep IDs and request digests so retried create/delete mutations cannot resurrect content.
                db.execute("""UPDATE jobs SET status='deleting',phase='deleting',prompt='',reference_id=NULL,reference_ids=NULL,
                           identity=0,quality='',seed=0,plan=NULL,workflow=NULL,prompt_id=NULL,outputs=NULL,
                           result_path=NULL,title=NULL,updated_at=?,message=? WHERE id=?""",
                           (now, "Удаляем копии изображения", job_id))
            self._remember(db, key, "delete_job", digest, job_id)
            return self._job(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def save_reference(self, data: bytes, filename: str):
        if not isinstance(data, bytes) or not data or len(data) > MAX_REFERENCE_BYTES:
            raise ValueError("Референс должен быть изображением размером до 20 МБ")
        normalized = self._validate_image(data, normalize=True)
        reference_id = uuid4().hex
        relative = "references/" + reference_id + ".png"
        _atomic_write(self.root / relative, normalized)
        safe_name = "reference-" + reference_id[:8] + ".png"
        with self._transaction() as db:
            db.execute("INSERT INTO refs(id,filename,path,created_at) VALUES(?,?,?,?)", (reference_id, safe_name, relative, _now()))
        return {"id": reference_id, "filename": safe_name}

    @staticmethod
    def _validate_image(data, normalize=False):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as source:
                    if source.width * source.height > MAX_IMAGE_PIXELS or source.format not in ("PNG", "JPEG", "WEBP"):
                        raise ValueError("Неподдерживаемый размер или формат изображения")
                    source.verify()
                with Image.open(io.BytesIO(data)) as source:
                    source.load()
                    if normalize:
                        pixels = ImageOps.exif_transpose(source).convert("RGB")
                        clean = Image.new("RGB", pixels.size)
                        clean.paste(pixels)
                        output = io.BytesIO()
                        clean.save(output, format="PNG")
                        if output.tell() > MAX_REFERENCE_BYTES:
                            raise ValueError("Нормализованный референс превышает 20 МБ")
                        return output.getvalue()
                    return {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}[source.format]
        except Exception:
            raise ValueError("Нужен корректный PNG, JPEG или WebP не более 32 мегапикселей") from None

    def _safe_asset(self, relative):
        if not isinstance(relative, str):
            raise KeyError("asset")
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root.resolve()) or not target.is_file():
            raise KeyError("asset")
        return target

    def asset(self, job_id: str, kind: str = "original"):
        if not isinstance(job_id, str) or not ID.fullmatch(job_id) or kind != "original":
            raise KeyError("asset")
        with contextlib.closing(self._connect()) as db:
            row = db.execute("SELECT result_path FROM jobs WHERE id=? AND status='complete'", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        return self._safe_asset(row[0])

    def reference_asset(self, reference_id):
        if not isinstance(reference_id, str) or not ID.fullmatch(reference_id):
            raise KeyError("reference")
        with contextlib.closing(self._connect()) as db:
            row = db.execute("SELECT path FROM refs WHERE id=?", (reference_id,)).fetchone()
        if row is None:
            raise KeyError(reference_id)
        return self._safe_asset(row[0])

    def _reference_paths(self, job):
        """Provider contract: None, one path (as before), or an ordered list for several references."""
        ids = json.loads(job["reference_ids"]) if job.get("reference_ids") else [job["reference_id"]] if job.get("reference_id") else []
        paths = [self.reference_asset(item) for item in ids]
        return paths if len(paths) > 1 else paths[0] if paths else None

    @contextlib.contextmanager
    def _worker_lock(self):
        # OS lock survives long API calls and is released by the OS on process death.
        # A lease with a timeout could expire while the first worker still POSTs.
        stream = (self.root / ".worker.lock").open("a+b")
        acquired = False
        try:
            if os.name == "nt":
                import msvcrt
                if not os.fstat(stream.fileno()).st_size:
                    stream.write(b"0")
                    stream.flush()
                stream.seek(0)
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                except OSError:
                    pass
            else:
                import fcntl
                try:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except BlockingIOError:
                    pass
            yield acquired
        finally:
            if acquired:
                if os.name == "nt":
                    import msvcrt
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            stream.close()

    def _update_session(self, session_id, **fields):
        fields["updated_at"] = _now()
        with self._transaction() as db:
            # Finishing during an HTTP request must never be overwritten by its response.
            row = db.execute("SELECT close_requested FROM sessions WHERE id=?", (session_id,)).fetchone()
            if row and row[0] and fields.get("status") in ("starting", "ready"):
                fields["status"] = "closing"
            db.execute("UPDATE sessions SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?", (*fields.values(), session_id))

    def _update_job(self, job_id, **fields):
        fields["updated_at"] = _now()
        with self._transaction() as db:
            cursor = db.execute("UPDATE jobs SET " + ",".join(k + "=?" for k in fields) + " WHERE id=? AND phase NOT IN ('cancelled','deleting','deleted')", (*fields.values(), job_id))
            return bool(cursor.rowcount)

    def _claim_create(self, session_id):
        with self._transaction() as db:
            session = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            pending = db.execute("SELECT 1 FROM jobs WHERE session_id=? AND status NOT IN ('complete','failed','deleting','deleted') LIMIT 1", (session_id,)).fetchone()
            if session["close_requested"] and not pending:
                db.execute("UPDATE sessions SET status='closed',phase='closed',closed_at=?,updated_at=?,message=? WHERE id=?",
                           (_now(), _now(), "Сессия завершена", session_id))
                return False
            db.execute("UPDATE sessions SET phase='create_intent',updated_at=?,message=? WHERE id=?",
                       (_now(), "Создаём GPU для этой сессии", session_id))
            return True

    def _verified_pod(self, session, pod):
        protected = PROTECTED_PODS | set(self.config.get("protected_pod_ids", []))
        adoption = self.config.get("adopt_existing_pod", {})
        manual_legacy_close = (bool(session.get("legacy")) and bool(session["close_requested"])
            and session["pod_id"] == adoption.get("id") and session["name"] == adoption.get("name")
            and session["network_volume_id"] == adoption.get("network_volume_id"))
        return (isinstance(pod, dict) and isinstance(pod.get("id"), str)
                and (pod["id"] not in protected or manual_legacy_close)
                and pod.get("name") == session["name"]
                and pod.get("networkVolumeId") == session["network_volume_id"]
                and bool(session["network_volume_id"])
                and (not session["pod_id"] or pod["id"] == session["pod_id"]))

    def _adopt_created(self, session, pod):
        if not self._verified_pod(session, pod):
            self._update_session(session["id"], status="needs_attention", message="Не удалось подтвердить принадлежность GPU этой сессии")
            return
        rate = pod.get("adjustedCostPerHr")
        if rate is None:
            rate = pod.get("costPerHr")
        if not isinstance(rate, (int, float)) or isinstance(rate, bool) or not math.isfinite(rate) or rate < 0:
            rate = None
        started_at = _now()
        try:
            created = pod.get("createdAt")
            if isinstance(created, str):
                started_at = int(datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp())
            elif isinstance(created, (int, float)):
                started_at = int(created)
        except (ValueError, OverflowError):
            pass
        self._update_session(session["id"], pod_id=pod["id"], phase="booting", status="starting",
                             cost_per_hour=rate, started_at=session["started_at"] or started_at, message="GPU запускается; загружаем студию")

    def _remove_local_result(self, job_id):
        """Remove only files this package writes below its exact result prefix."""
        if not ID.fullmatch(job_id):
            raise ValueError("Некорректный идентификатор результата")
        root = self.root.resolve()
        results = self.root / "results"
        target = results / job_id
        if not target.exists() and not target.is_symlink():
            return
        if target.is_symlink() or not target.is_dir() or results.is_symlink():
            raise ValueError("Не удалось проверить каталог результата")
        resolved = target.resolve(strict=True)
        if not resolved.is_relative_to(root) or resolved.parent != results.resolve() or resolved.name != job_id:
            raise ValueError("Не удалось проверить каталог результата")
        entries = list(target.iterdir())
        allowed = re.compile(r"^original\.(?:png|jpg|webp)(?:\.[a-f0-9]{32}\.tmp)?$")
        # Validate all targets before removing any; never recurse into a link or unrelated subdirectory.
        for entry in entries:
            if entry.is_symlink() or not entry.is_file() or not allowed.fullmatch(entry.name) or entry.resolve().parent != resolved:
                raise ValueError("В каталоге результата найдены неожиданные файлы")
        for entry in entries:
            entry.unlink()
        target.rmdir()
        if os.name != "nt":
            descriptor = os.open(str(results), os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

    def _deletion_state(self, job_id, phase, message, retry_after=0, attempt_session_id=None):
        now = _now()
        with self._transaction() as db:
            db.execute("UPDATE deletion_queue SET phase=?,message=?,updated_at=?,next_attempt_at=? WHERE job_id=?",
                       (phase, message, now, now + retry_after if retry_after else 0, job_id))
            if attempt_session_id:
                db.execute("UPDATE deletion_queue SET last_attempt_session_id=? WHERE job_id=?", (attempt_session_id, job_id))
            if phase == "complete":
                db.execute("UPDATE jobs SET status='deleted',phase='deleted',updated_at=?,message=? WHERE id=? AND status='deleting'",
                           (now, "Изображение удалено", job_id))
            else:
                db.execute("UPDATE jobs SET updated_at=?,message=? WHERE id=? AND status='deleting'", (now, message, job_id))

    def _checkpoint_deleted_content(self):
        # secure_delete clears freed SQLite cells. Checkpoint/truncate old WAL
        # pages when readers permit; this is not an erasure guarantee for backups.
        try:
            with contextlib.closing(self._connect()) as db:
                db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        except sqlite3.Error:
            pass

    def _tick_deletion(self, active_session):
        """Cleanup is independent of GPU lifecycle and never starts a pod."""
        with contextlib.closing(self._connect()) as db:
            closing = bool(active_session and active_session["close_requested"])
            active_id = active_session["id"] if active_session else ""
            rows = db.execute("""SELECT q.*,s.network_volume_id FROM deletion_queue q
                      JOIN sessions s ON s.id=q.original_session_id
                      WHERE q.phase!='complete' AND (q.next_attempt_at<=?
                          OR (? AND COALESCE(q.last_attempt_session_id,'')!=?))
                      ORDER BY CASE q.phase WHEN 'local_pending' THEN 0 ELSE 1 END,q.created_at,q.rowid""", (_now(), closing, active_id)).fetchall()
        for row in rows:
            deletion = dict(row)
            job_id = deletion["job_id"]
            if deletion["phase"] == "local_pending":
                try:
                    self._remove_local_result(job_id)
                    if deletion["remote_required"]:
                        self._deletion_state(job_id, "remote_pending", "Копия в студии удалена; копии на GPU будут удалены при доступном подключении")
                    else:
                        self._deletion_state(job_id, "complete", "Изображение удалено")
                    self._checkpoint_deleted_content()
                except Exception:
                    self._deletion_state(job_id, "local_pending", "Удаление копии в студии требует проверки; доступ к изображению закрыт",
                                         retry_after=30, attempt_session_id=active_session["id"] if active_session else None)
                    return False
                return True
            if (active_session is None or active_session.get("legacy") or active_session["phase"] != "ready"
                    or active_session["network_volume_id"] != deletion["network_volume_id"]):
                continue
            try:
                purge = getattr(self.provider, "purge_job", None)
                if not callable(purge):
                    raise ProviderRejected()
                result = purge(active_session, {"id": job_id, "session_id": deletion["original_session_id"]})
                if not isinstance(result, dict) or result.get("purged") is not True:
                    raise ProviderError()
                self._deletion_state(job_id, "complete", "Изображение удалено")
                self._checkpoint_deleted_content()
            except Exception:
                # Failure does not hold an explicitly closing GPU indefinitely.
                # The same persisted cleanup retries on a later ready session.
                self._deletion_state(job_id, "remote_pending", "Копия в студии удалена; удаление копий на GPU ожидает подключения",
                                     retry_after=30, attempt_session_id=active_session["id"])
                return False
            return True
        return False

    def _claim_pod_delete(self, session):
        """Order newly requested cleanup against the irrevocable cloud intent."""
        with self._transaction() as db:
            if session["phase"] == "ready" and not session.get("legacy"):
                pending = db.execute("""SELECT 1 FROM deletion_queue q JOIN sessions s ON s.id=q.original_session_id
                    WHERE q.phase!='complete' AND q.remote_required=1 AND s.network_volume_id=?
                    AND COALESCE(q.last_attempt_session_id,'')!=? LIMIT 1""",
                    (session["network_volume_id"], session["id"])).fetchone()
                if pending:
                    db.execute("UPDATE sessions SET updated_at=?,message=? WHERE id=?",
                               (_now(), "Завершаем запрошенное удаление изображений перед выключением", session["id"]))
                    return False
            db.execute("UPDATE sessions SET phase='delete_intent',status='closing',updated_at=?,message=? WHERE id=?",
                       (_now(), "Выключаем GPU; сохранённые файлы остаются в студии", session["id"]))
            return True

    def tick(self):
        """Perform one bounded worker action; safe to call from a restarted worker."""
        with self._worker_lock() as acquired:
            if not acquired:
                return False
            with contextlib.closing(self._connect()) as db:
                row = db.execute("SELECT * FROM sessions WHERE status!='closed'").fetchone()
            session = dict(row) if row else None
            if self._tick_deletion(session):
                return True
            if session is None:
                return False
            try:
                self._tick_session(session)
            except ProviderRejected:
                self._update_session(session["id"], status="needs_attention", message="Сервис отклонил операцию; требуется проверка настроек")
            except (ProviderError, OSError):
                self._update_session(session["id"], message="Ожидаем доступности GPU; состояние и очередь сохранены")
            except Exception:
                # Never persist raw exceptions: upstream errors can echo bearer values.
                self._update_session(session["id"], status="needs_attention", message="Требуется проверка студии; очередь сохранена")
            return True

    def _tick_session(self, session):
        with contextlib.closing(self._connect()) as db:
            row = db.execute("""SELECT * FROM jobs WHERE session_id=? AND status NOT IN ('complete','failed','deleting','deleted')
                ORDER BY CASE WHEN phase IN ('prompt_intent','submitted','saving') THEN 0
                              WHEN phase IN ('plan_intent','planning') THEN 1
                              WHEN phase='approved' THEN 2 ELSE 3 END, rowid LIMIT 1""", (session["id"],)).fetchone()
        job = dict(row) if row else None
        phase = session["phase"]
        if phase == "legacy":
            if session["close_requested"]:
                self._delete(session)
            return
        if phase == "new":
            if session["close_requested"] and not job:
                self._update_session(session["id"], status="closed", phase="closed", closed_at=_now(), message="Сессия завершена")
                return
            preflight = getattr(self.provider, "validate_start", None)
            if callable(preflight):
                # Pure local preflight failures must occur before the cloud POST intent.
                preflight()
            if not self._claim_create(session["id"]):
                return
            try:
                pod = self.provider.create_pod(session)
            except Exception:
                self._update_session(session["id"], status="needs_attention", message="Проверяем результат запуска GPU; повторный запуск отключён")
                return
            self._adopt_created(session, pod)
            return
        if phase == "create_intent":
            matches = self.provider.find_pods(session["name"])
            if len(matches) == 1:
                self._adopt_created(session, matches[0])
            else:
                self._update_session(session["id"], status="needs_attention", message="Запуск GPU требует проверки; новый платный GPU автоматически не создаётся")
            return
        if phase in ("delete_intent", "delete_sent"):
            self._delete(session)
            return
        if session["close_requested"] and not job:
            self._delete(session)
            return
        if phase == "booting":
            pod = self.provider.get_pod(session["pod_id"])
            if not self._verified_pod(session, pod):
                self._update_session(session["id"], status="needs_attention", message="GPU недоступен или его принадлежность не подтверждена")
                return
            if self.provider.ready(session):
                self._update_session(session["id"], phase="ready", status="ready", message="Готово к работе")
            elif _now() - (session["started_at"] or session["created_at"]) > self.config.get("startup_timeout_seconds", 3600):
                self._update_session(session["id"], status="needs_attention", message="Подготовка GPU занимает слишком долго; можно завершить сессию")
            else:
                self._update_session(session["id"], status="starting", message="GPU запускается; подготавливаем модели и студию")
            return
        if phase == "ready" and job:
            self._tick_job(session, job)

    def _delete(self, session):
        pod = self.provider.get_pod(session["pod_id"])
        if pod is None:
            self._update_session(session["id"], status="closed", phase="closed", closed_at=_now(), message="GPU выключен; результаты сохранены")
            return
        if not self._verified_pod(session, pod):
            self._update_session(session["id"], status="needs_attention", message="Удаление заблокировано: принадлежность GPU и постоянный том не подтверждены")
            return
        # During bootstrap there can be no submitted jobs; queue endpoint may not yet exist.
        if session.get("legacy") and not self.provider.legacy_queue_idle(session):
            self._update_session(session["id"], message="Ожидаем завершения текущей очереди ComfyUI перед выключением")
            return
        if session["phase"] == "ready":
            quiesce = getattr(self.provider, "quiesce", None)
            # Quiesce is authoritative and idempotent even after a lost response;
            # an advisory 'planner_active' check would deadlock on its held lock.
            idle = quiesce(session) if callable(quiesce) else self.provider.queue_idle(session)
            if not idle:
                self._update_session(session["id"], message="Ожидаем завершения генерации или обучения перед выключением")
                return
        if not self._claim_pod_delete(session):
            return
        if session.get("legacy"):
            self.provider.delete_pod(session["pod_id"], legacy_session=session)
        else:
            self.provider.delete_pod(session["pod_id"])
        self._update_session(session["id"], phase="delete_sent")

    def _tick_job(self, session, job):
        phase = job["phase"]
        try:
            if phase in ("new", "plan_intent"):
                # Manager's persisted job_id makes its plan POST idempotent.
                if phase == "new":
                    if not self._update_job(job["id"], phase="plan_intent", status="planning", message="Подготавливаем описание"):
                        return
                plan = self.provider.get_plan(session, job["id"]) if phase == "plan_intent" else None
                if plan is None:
                    try:
                        self.provider.start_plan(session, job, self._reference_paths(job))
                    except ProviderOutdated:
                        # Fail only this job; a retried rejection would block the queue.
                        self._update_job(job["id"], status="failed", phase="failed", completed_at=_now(),
                                         message="Этот GPU запущен до обновления и не принимает три референса. Завершите сессию и включите GPU заново.")
                        return
                self._update_job(job["id"], phase="planning", status="planning")
                return
            if phase == "planning":
                result = self.provider.get_plan(session, job["id"])
                if result is None:
                    self._update_job(job["id"], phase="plan_intent")
                    return
                if result.get("status") == "failed":
                    self._update_job(job["id"], status="failed", phase="failed", message="Не удалось подготовить описание")
                elif result.get("status") == "complete":
                    plan = result.get("plan")
                    if (not isinstance(plan, dict) or not isinstance(plan.get("prompt"), str)
                            or not 1 <= len(plan["prompt"].strip()) <= 16000):
                        raise ProviderRejected()
                    title = plan.get("title")
                    if not isinstance(title, str) or not title.strip():
                        title = job["prompt"].strip() or "Изображение по референсу"
                    self._update_job(job["id"], plan=_json(review_prompt(job, plan)), title=title.strip()[:160], phase="approved",
                                     status="queued", message="Промпт готов. Изображение в очереди")
                return
            if phase in ("planned", "review"):
                # Resume plans saved by older versions without requiring a browser.
                plan = json.loads(job["plan"])
                if not plan.get("prompt_is_final"):
                    plan = review_prompt(job, plan)
                with self._transaction() as db:
                    db.execute("""UPDATE jobs SET plan=?,phase='approved',status='queued',updated_at=?,message=?
                                  WHERE id=? AND phase=?""",
                               (_json(plan), _now(), "Промпт готов. Изображение в очереди", job["id"], phase))
                return
            if phase == "approved":
                try:
                    workflow = self.provider.prepare_workflow(session, job, json.loads(job["plan"]), self._reference_paths(job))
                except UpscalerMissing:
                    # Fail only this job; a retried rejection would block the queue.
                    self._update_job(job["id"], status="failed", phase="failed", completed_at=_now(),
                                     message="На этом GPU нет модели апскейла. Завершите сессию и включите GPU заново — модель скачается при запуске.")
                    return
                if not self._update_job(job["id"], workflow=_json(workflow), phase="prompt_intent", status="generating", message="Создаём изображение"):
                    return
                try:
                    prompt_id = self.provider.submit_prompt(session, job["id"], workflow)
                except ProviderRejected:
                    self._update_job(job["id"], status="failed", phase="failed", message="Генератор отклонил задачу")
                    return
                except Exception:
                    self._update_job(job["id"], status="needs_attention", message="Проверяем отправленную задачу; повторная генерация отключена")
                    return
                if not isinstance(prompt_id, str) or not prompt_id:
                    self._update_job(job["id"], status="needs_attention", message="Не получен идентификатор генерации; требуется проверка")
                    return
                self._update_job(job["id"], phase="submitted", prompt_id=prompt_id)
                return
            if phase == "prompt_intent":
                prompt_id = self.provider.find_prompt(session, job["id"])
                if prompt_id:
                    self._update_job(job["id"], phase="submitted", prompt_id=prompt_id, status="generating", message="Генерация восстановлена после переподключения")
                else:
                    self._update_job(job["id"], status="needs_attention", message="Отправка задачи требует проверки; повторный запуск отключён")
                return
            if phase == "submitted":
                result = self.provider.poll_prompt(session, job["prompt_id"])
                if result.get("status") == "failed":
                    self._update_job(job["id"], status="failed", phase="failed", message="Генерация завершилась с ошибкой")
                elif result.get("status") == "complete":
                    outputs = result.get("outputs")
                    if not isinstance(outputs, list) or len(outputs) != 1:
                        raise ProviderRejected()
                    self._update_job(job["id"], outputs=_json(outputs), phase="saving", status="saving", message="Сохраняем оригинал в студию")
                elif result.get("status") == "missing":
                    self._update_job(job["id"], status="needs_attention", message="Генератор потерял историю задачи; автоматический повтор отключён")
                return
            if phase == "saving":
                data = self.provider.download_image(session, json.loads(job["outputs"])[0])
                extension = self._validate_image(data)
                relative = "results/" + job["id"] + "/original" + extension
                _atomic_write(self.root / relative, data)
                self._update_job(job["id"], result_path=relative, phase="complete", status="complete", completed_at=_now(), message="Готово")
        except ProviderRejected:
            self._update_job(job["id"], status="needs_attention", message="Требуется проверка настроек генерации")
        except ProviderError:
            self._update_job(job["id"], message="Ожидаем соединения с GPU; задача сохранена")
        except (OSError, ValueError):
            self._update_job(job["id"], status="needs_attention", message="Не удалось сохранить или проверить результат; GPU остаётся включён")
