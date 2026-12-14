"""Optional subsection, protected by the existing panel authentication/CSRF."""
import os
from datetime import date
from pathlib import Path
from uuid import UUID

from fastapi.responses import FileResponse, JSONResponse, Response
from .models import SettingsWrite, DayCreate, DraftWrite, Review, Revision
from .store import MediaStore, encode


def install(app, studio, store=None):
    store = store or MediaStore(os.environ.get('MEDIA_SYSTEM_DB', '/srv/video-factory/projects/media-system/pilot.sqlite3'))
    static = Path(__file__).parent / 'web'

    @app.get('/api/media/overview')
    def overview():
        return store.overview()

    @app.put('/api/media/settings')
    def settings(body: SettingsWrite):
        return store.save_settings(body)

    @app.post('/api/media/days')
    def create_day(body: DayCreate):
        return store.create_day(body.day)

    @app.get('/api/media/days/{day}')
    def get_day(day: date):
        return store.day(day.isoformat())

    @app.put('/api/media/drafts/{draft_id}')
    def save(draft_id: UUID, body: DraftWrite):
        return store.save(draft_id, body)

    @app.post('/api/media/drafts/{draft_id}/review')
    def review(draft_id: UUID, body: Review):
        return store.review(draft_id, body.revision)

    @app.post('/api/media/drafts/{draft_id}/factory')
    def handoff(draft_id: UUID, body: Revision):
        from controlroom.api import Intake
        return store.handoff(draft_id, body.revision, lambda data: studio.enqueue(Intake.model_validate(data)))

    @app.get('/api/media/drafts/{draft_id}/package')
    def package(draft_id: UUID):
        return Response(encode(store.package(draft_id)), media_type='application/json',
                        headers={'Content-Disposition': f'attachment; filename="media-{draft_id}.json"'})

    @app.get('/media-assets/media.js')
    def script():
        return FileResponse(static / 'media.js', media_type='text/javascript')

    @app.get('/media-assets/media.css')
    def style():
        return FileResponse(static / 'media.css', media_type='text/css')
