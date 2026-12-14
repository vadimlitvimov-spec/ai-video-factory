import hmac
import json
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import VERSION
from .config import SETTINGS
from .contracts import Intake
from .store import Conflict, Store

app = FastAPI(title='Video Factory donor control plane', version=VERSION, docs_url=None, redoc_url=None)
store = Store()


def authorized(authorization: str = Header(default='')):
    expected = 'Bearer ' + SETTINGS.token_file.read_text().strip()
    if not hmac.compare_digest(authorization, expected):
        raise HTTPException(401, 'Operator token required')


class Batch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_key: str = Field(min_length=1, max_length=160)
    donors: list[Intake] = Field(min_length=1, max_length=30)


@app.get('/health')
def health():
    with store.tx() as c:
        c.execute('SELECT 1')
    return {'ok': True, 'version': VERSION, 'input': 'youtube_donor', 'final_video_pipeline': True}


@app.post('/jobs', dependencies=[Depends(authorized)])
def enqueue(body: Batch):
    try:
        return store.enqueue([x.model_dump() for x in body.donors], body.request_key, json.loads(SETTINGS.profile.read_text()))
    except Conflict as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get('/jobs', dependencies=[Depends(authorized)])
def listing():
    return store.listing()


@app.get('/jobs/{job}', dependencies=[Depends(authorized)])
def status(job: UUID):
    try:
        return store.get(job)
    except KeyError:
        raise HTTPException(404, 'Unknown job')


@app.get('/jobs/{job}/events', dependencies=[Depends(authorized)])
def events(job: UUID, after: int = 0):
    return store.events(job, max(0, after))


@app.post('/jobs/{job}/{action}', dependencies=[Depends(authorized)])
def control(job: UUID, action: str):
    try:
        return store.control(job, action)
    except KeyError:
        raise HTTPException(404, 'Unknown job')
    except Conflict as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
