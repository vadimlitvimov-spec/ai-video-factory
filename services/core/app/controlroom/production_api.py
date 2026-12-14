"""Private scheduling endpoints. No timer runs until the user enables this queue."""
import asyncio
from contextlib import asynccontextmanager, suppress
import logging
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool

from .local_jobs import enabled


class Switch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: StrictBool


async def _run_schedule():
    from . import production_schedule as queue
    while True:
        try:
            if not (await asyncio.to_thread(queue.status))['enabled']:
                return
            await asyncio.to_thread(queue.tick)
        except Exception as exc:
            logging.error('Schedule tick failed (%s)', type(exc).__name__)
        await asyncio.sleep(15)


def _wake(app):
    task = getattr(app.state, 'production_schedule', None)
    if task is None or task.done():
        app.state.production_schedule = asyncio.create_task(_run_schedule())


@asynccontextmanager
async def schedule_lifespan(app):
    if enabled():
        from . import production_schedule as queue
        try:
            if (await asyncio.to_thread(queue.status))['enabled']:
                _wake(app)
        except Exception as exc:
            logging.error('Cannot open schedule (%s)', type(exc).__name__)
    try:
        yield
    finally:
        task = getattr(app.state, 'production_schedule', None)
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


def install(app):
    def schedule():
        if not enabled():
            raise HTTPException(404)
        from . import production_schedule
        return production_schedule

    @app.get('/api/production/schedule')
    def overview():
        return schedule().status()

    @app.post('/api/production/schedule/switch')
    async def switch(body: Switch):
        result = await asyncio.to_thread(schedule().configure, body.enabled)
        if body.enabled:
            _wake(app)
        return result

    @app.post('/api/production/schedule')
    def add(body: dict):
        return schedule().add(body)

    @app.delete('/api/production/schedule/{entry_id}')
    def remove(entry_id: UUID):
        return schedule().remove(str(entry_id))
