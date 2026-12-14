"""Private studio routes. Authentication and CSRF belong to controlroom.guard.

Every data route lives below /api/ so it inherits that existing boundary. Static
assets contain no user data. This module never starts a worker or contacts a pod.
"""
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import unquote
from uuid import UUID

from fastapi import HTTPException, Path as PathParameter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints
from starlette.concurrency import run_in_threadpool

from .core import Store, StudioConflict

MAX_REFERENCE_BYTES = 20 * 1024 * 1024
ASSET_ID = r"^[A-Za-z0-9_-]{1,96}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SessionAction(Strict):
    request_key: UUID


class Job(Strict):
    request_key: UUID
    prompt: str = Field(default="", max_length=8000)
    reference_id: str | None = Field(default=None, pattern=ASSET_ID)
    # Newer clients send an ordered list (three without the heroine, two with her); reference_id remains for pending older requests.
    reference_ids: list[Annotated[str, StringConstraints(pattern=ASSET_ID)]] | None = Field(default=None, max_length=3)
    width: int = Field(default=1104, ge=512, le=2048, multiple_of=16, strict=True)
    height: int = Field(default=1472, ge=512, le=2048, multiple_of=16, strict=True)
    identity: StrictBool = True
    quality: Literal["draft"] = "draft"
    image_model: Literal["qwen_lightning", "qwen_full", "flux2", "z_image"] = "qwen_lightning"
    # Upscale the generated width × height twice after generation.
    upscale: StrictBool = False


class PromptApproval(Strict):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    request_key: UUID
    prompt: str = Field(min_length=1, max_length=16000)

def _invoke(fn, *args, **kwargs):
    """Do not expose private paths or upstream error payloads via the host handler."""
    try:
        return fn(*args, **kwargs)
    except StudioConflict:
        raise HTTPException(409, "Состояние студии изменилось или предыдущее действие ещё выполняется. Обновите состояние и повторите действие.") from None
    except KeyError:
        raise HTTPException(404, "Изображение или задание не найдены.") from None
    except ValueError:
        raise HTTPException(422, "Проверьте описание, размер и референс. Нужна обычная картинка PNG, JPEG или WebP до 20 МБ.") from None


def install(app, studio, store=None):
    """Install below the existing same-origin authenticated controlroom API."""
    store = Store() if store is None else store
    static = Path(__file__).parent / "web"
    app.state.personal_studio = store

    @app.get("/api/personal/state")
    def state():
        return _invoke(store.snapshot)

    @app.post("/api/personal/session/start", status_code=202)
    def start(body: SessionAction):
        return _invoke(store.start_session, str(body.request_key))

    @app.post("/api/personal/session/finish", status_code=202)
    def finish(body: SessionAction):
        return _invoke(store.finish_session, str(body.request_key))

    @app.post("/api/personal/jobs", status_code=202)
    def create(body: Job):
        values = body.model_dump()
        values["request_key"] = str(body.request_key)
        if values["reference_ids"] is None:
            del values["reference_ids"]
        return _invoke(store.create_job, **values)

    @app.post("/api/personal/jobs/{job_id}/delete", status_code=202)
    def delete(body: SessionAction, job_id: str = PathParameter(pattern=ASSET_ID)):
        return _invoke(store.delete_job, job_id, str(body.request_key))

    @app.post("/api/personal/jobs/{job_id}/approve", status_code=202)
    def approve(body: PromptApproval, job_id: str = PathParameter(pattern=ASSET_ID)):
        return _invoke(store.approve_prompt, job_id, str(body.request_key), body.prompt)

    @app.put("/api/personal/references", status_code=201)
    async def reference(request: Request):
        length = request.headers.get("content-length")
        if length is not None:
            try:
                length = int(length)
            except ValueError:
                raise HTTPException(400, "Некорректный размер файла.") from None
            if length < 0:
                raise HTTPException(400, "Некорректный размер файла.")
            if length > MAX_REFERENCE_BYTES:
                raise HTTPException(413, "Референс должен быть не больше 20 МБ.")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_REFERENCE_BYTES:
                raise HTTPException(413, "Референс должен быть не больше 20 МБ.")
            data.extend(chunk)
        if not data:
            raise HTTPException(422, "Выберите непустой файл изображения.")
        filename = unquote(request.headers.get("x-filename", "reference.png"))
        # A filename is display metadata only, never an on-disk path.
        filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
        filename = "".join(c for c in filename if c.isprintable())[:180] or "reference.png"
        return await run_in_threadpool(_invoke, store.save_reference, bytes(data), filename)

    @app.get("/api/personal/jobs/{job_id}/image")
    def image(job_id: str = PathParameter(pattern=ASSET_ID), download: bool = False):
        path = _invoke(store.asset, job_id, "original")
        media = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(path.suffix.lower(), "application/octet-stream")
        filename = f"personal-{job_id}{path.suffix.lower()}" if download else None
        return FileResponse(path, media_type=media, filename=filename,
                            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/personal/references/{reference_id}")
    def reference_image(reference_id: str = PathParameter(pattern=ASSET_ID)):
        path = _invoke(store.reference_asset, reference_id)
        return FileResponse(path, media_type="image/png",
                            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/personal-assets/personal.js")
    def script():
        return FileResponse(static / "personal.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/personal-assets/personal.css")
    def style():
        return FileResponse(static / "personal.css", media_type="text/css", headers={"Cache-Control": "no-cache"})

    return store
