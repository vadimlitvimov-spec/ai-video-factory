"""Network routes and local web assets in the private panel.

Owner 2026-10-12: show releases and resources without starting orders or reading
secrets. Only the four bundled JS/CSS assets may be served (second-round fix).
"""
from datetime import date
from pathlib import Path

from .store import NetworkStore


ASSETS = {
    'network.js': 'text/javascript',
    'network.css': 'text/css',
    'limits.js': 'text/javascript',
    'accounts.js': 'text/javascript',
}


def asset_file(name):
    """Resolve a bundled asset without importing FastAPI or accepting paths."""
    if name not in ASSETS:
        raise KeyError(name)
    path = Path(__file__).parent / 'web' / name
    if not path.is_file():
        raise KeyError(name)
    return path, ASSETS[name]


def install(app, studio, store=None):
    store = store or NetworkStore()

    @app.get('/api/network/overview')
    def overview():
        from controlroom.local_jobs import enabled
        data = store.overview()
        if enabled():
            data['local'] = True
        return data

    @app.get('/api/network/limits')
    def limits():
        return store.limits()

    @app.get('/api/network/accounts')
    def accounts():
        return store.accounts()

    @app.post('/api/network/accounts')
    def create_account(body: dict):
        from fastapi import HTTPException
        from controlroom.local_jobs import enabled
        from network import accounts as cards, channel_setup, common
        if not enabled():
            raise HTTPException(403, 'Только для локальной установки.')
        if set(body) != {'nick', 'title', 'id'} or not all(isinstance(v, str) and v.strip() for v in body.values()):
            raise HTTPException(422, 'Укажите ID, название и ник.')
        if not common.ID.fullmatch(body['id']):
            raise HTTPException(422, 'В ID допустимы 2–32 строчных латинских буквы, цифры и дефис.')
        if cards.get(body['id']) is not None:
            raise HTTPException(409, 'Такой ID уже используется.')
        return channel_setup.edit(['upsert', body['id'], '--nick', body['nick'], '--title', body['title']])

    # owner 2026-10-14: «кнопку система запущена/остановлена» (same-origin + CSRF like every panel POST)
    @app.get('/api/network/system')
    def system():
        return store.system()

    @app.post('/api/network/system')
    def switch(body: dict):
        if set(body) != {'running'} or not isinstance(body['running'], bool):
            from fastapi import HTTPException
            raise HTTPException(422, 'Нужно ровно {"running": true | false}')
        return store.set_system(body['running'])

    # owner 2026-11-01: режим видео контент-плана — GPT или GPT + Claude
    @app.post('/api/network/video-engine')
    def video_engine(body: dict):
        from fastapi import HTTPException
        if set(body) != {'engine'} or body['engine'] not in ('gpt', 'skill-claude', 'studio-claude'):
            raise HTTPException(422, 'Нужно ровно {"engine": "gpt" | "skill-claude" | "studio-claude"}')
        return store.set_video_engine(body['engine'])

    # owner 2026-10-19: «отдельное окно статистика» — read-only, rows of network/channel_stats.py
    @app.get('/api/network/stats')
    def stats_overview():
        from . import stats_view
        return stats_view.overview()

    # owner 2026-11-18: «добавить сюда кнопку чтобы я нажимал и статистика обновлялась» — CONTROL/stats-refresh.json,
    # root's net-stats-refresh.path runs `net channels` at once (stats_refresh.py)
    @app.get('/api/network/stats/refresh')
    def stats_refresh_state():
        from . import stats_refresh
        return stats_refresh.state()

    @app.post('/api/network/stats/refresh')
    def stats_refresh():
        from . import stats_refresh
        return stats_refresh.request()

    # owner 2026-11-20 «а где эта заветная кнопка?» → «Да, добавь»: the video autopilot on/off —
    # CONTROL/autopilot-request.json, root's autolaunch-switch.path runs autolaunch/on.sh or off.sh (autopilot_switch.py)
    @app.get('/api/network/autopilot')
    def autopilot_state():
        from . import autopilot_switch
        return autopilot_switch.state()

    @app.post('/api/network/autopilot')
    def autopilot_switch_route(body: dict):
        from fastapi import HTTPException
        if set(body) != {'enabled'} or not isinstance(body['enabled'], bool):
            raise HTTPException(422, 'Нужно ровно {"enabled": true | false}')
        from . import autopilot_switch
        return autopilot_switch.request(body['enabled'])

    from fastapi import Depends, HTTPException

    def stats_dates(start: date | None = None, end: date | None = None):
        from network import common
        if start is None and end is None:
            return None
        if start is None or end is None or not date(1970, 1, 1) <= start <= end <= date.fromisoformat(common.msk_date()):
            raise HTTPException(422, 'Укажите начало и конец периода по порядку, до сегодняшней даты включительно.')
        return start, end

    # owner 28.10: «плашка общая статистика» — all heroines and both platforms, summed on the page
    @app.get('/api/network/stats/totals')
    def stats_totals(dates=Depends(stats_dates)):
        from . import stats_view
        return stats_view.totals(dates)

    @app.get('/api/network/stats/accounts/{account_id}')
    def stats_account(account_id: str, platform: str = 'instagram', dates=Depends(stats_dates)):
        from fastapi import HTTPException
        from . import stats_view
        try:
            return stats_view.account(account_id, platform=platform, dates=dates)
        except LookupError:
            raise HTTPException(404, 'Аккаунт не найден.')

    @app.get('/api/network/stats/media/{media_id}')
    def stats_media(media_id: str):
        from fastapi import HTTPException
        from . import stats_view
        try:
            return stats_view.media_history(media_id)
        except LookupError:
            raise HTTPException(404, 'Публикация не найдена.')

    @app.get('/api/network/stats/thumb/{name}')
    def stats_thumb(name: str):
        from fastapi import HTTPException
        from fastapi.responses import FileResponse
        from . import stats_view
        try:
            path = stats_view.thumb_path(name)
        except LookupError:
            raise HTTPException(404)
        return FileResponse(path, media_type='image/jpeg')

    # owner 2026-10-23: «база доноров» — the feed's cards, the owner's own links, who took what (donors_view.py)
    @app.get('/api/network/donors')
    def donors():
        from . import donors_view
        return donors_view.listing()

    # owner 2026-10-23: «база на неделю» — the week laid out ahead, by day and account (donors_view.week)
    @app.get('/api/network/donors/week')
    def donors_week():
        from . import donors_view
        return donors_view.week()

    @app.post('/api/network/donors')
    def donor_add(body: dict):
        from fastapi import HTTPException
        from . import donors_view
        try:
            return {'ok': True, 'donor': donors_view.add(body)}
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.post('/api/network/donors/remove')
    def donor_remove(body: dict):
        from fastapi import HTTPException
        from . import donors_view
        try:   # {"id": "..."} or {"ids": [...]} (several picked in the list)
            return donors_view.remove((body.get('ids') or body.get('id')) if isinstance(body, dict) else None)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.post('/api/network/donors/restore')
    def donor_restore(body: dict):
        from fastapi import HTTPException
        from . import donors_view
        try:
            return donors_view.restore((body.get('ids') or body.get('id')) if isinstance(body, dict) else None)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    # owner 2026-10-28: «прошёл он мою проверку или нет… донор только после моего одобрения» (donors_view.approve)
    @app.post('/api/network/donors/approve')
    def donor_approve(body: dict):
        from fastapi import HTTPException
        from . import donors_view
        try:   # {"ids": [...], "on": true} — «Прошёл»; on false — the pass taken back
            ids = (body.get('ids') or body.get('id')) if isinstance(body, dict) else None
            return donors_view.approve(ids, on=not isinstance(body, dict) or body.get('on', True) is not False)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    # owner 2026-11-06: «чтобы один донор с его темой мог пойти на все 5 аватаров… в кнопку» (donors_view.everywhere)
    @app.post('/api/network/donors/everywhere')
    def donor_everywhere(body: dict):
        from fastapi import HTTPException
        from . import donors_view
        try:   # {"ids": [...], "on": true} — «На все аватары»; on false — the mark taken back
            ids = (body.get('ids') or body.get('id')) if isinstance(body, dict) else None
            return donors_view.everywhere(ids, on=not isinstance(body, dict) or body.get('on', True) is not False)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.get('/api/network/donors/thumb/{donor_id}')
    def donor_thumb(donor_id: str):
        from fastapi import HTTPException
        from fastapi.responses import FileResponse
        from . import donors_view
        try:
            return FileResponse(donors_view.thumb_path(donor_id), media_type='image/jpeg')
        except LookupError:
            raise HTTPException(404)

    # owner 2026-10-24: «база что выкладывать» — the week's ready posts (plan_view.py); «Убрать» → a replacement
    @app.get('/api/network/plan')
    def plan():
        from . import plan_view
        return plan_view.view()

    @app.post('/api/network/plan/remove')
    def plan_remove(body: dict):
        from fastapi import HTTPException
        from . import plan_view
        try:
            return plan_view.remove(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    # owner 26.10: «на выкладку только при условии, что я там одобрил»
    @app.post('/api/network/plan/approve')
    def plan_approve(body: dict):
        from fastapi import HTTPException
        from . import plan_view
        try:
            return plan_view.approve(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    # owner 25.11: «в карточке оставлять оценку ролику 1-10» (plan_view.rate)
    @app.post('/api/network/plan/rate')
    def plan_rate(body: dict):
        from fastapi import HTTPException
        from . import plan_view
        try:
            return plan_view.rate(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    # owner 25.11: «в контент плане сделай кнопку чтобы можно было отправить ролик полностью на переделку»
    @app.post('/api/network/plan/remake')
    def plan_remake(body: dict):
        from fastapi import HTTPException
        from . import plan_view
        try:
            return plan_view.remake(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    # owner 27.10: «удерживаю карточку… чтобы из него сделалась карусель на другом аккаунте… менять местами»
    @app.post('/api/network/plan/swap')
    def plan_swap(body: dict):
        from fastapi import HTTPException
        from . import plan_view
        try:
            return plan_view.swap(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.get('/api/network/plan/media/{release_id}/{name}')
    def plan_media(release_id: str, name: str):
        from fastapi import HTTPException
        from fastapi.responses import FileResponse
        from . import plan_view
        try:
            file, media = plan_view.media_path(release_id, name)
        except LookupError:
            raise HTTPException(404)
        return FileResponse(file, media_type=media)

    # owner 2026-10-28 «панель лагает»: the week's cards load small frames, the full files open on click (plan_view.thumb)
    @app.get('/api/network/plan/thumb/{release_id}/{name}')
    def plan_thumb(release_id: str, name: str, end: bool = False):
        from fastapi import HTTPException
        from fastapi.responses import FileResponse
        from . import plan_view
        try:
            file = plan_view.thumb(release_id, name, end)
        except LookupError:
            raise HTTPException(404)
        return FileResponse(file, media_type='image/jpeg')

    # owner 2026-10-28: «отдельный режим для канала… связка агентов… контент-план по публикациям» (channel_view.py)
    @app.get('/api/network/channel')
    def channel():
        from . import channel_view
        return channel_view.view()

    @app.post('/api/network/channel/{action}')
    def channel_action(action: str, body: dict):
        from fastapi import HTTPException
        from . import channel_view
        handler = {'approve': channel_view.approve, 'rewrite': channel_view.rewrite, 'reroll': channel_view.reroll,
                   'story': channel_view.story, 'send': channel_view.send_me, 'link': channel_view.link,
                   'cover': channel_view.cover}.get(action)
        if handler is None:
            raise HTTPException(404)
        try:
            return handler(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.get('/api/network/channel/cover/{pid}')
    def channel_cover(pid: str):
        from fastapi import HTTPException
        from fastapi.responses import FileResponse
        from . import channel_view
        try:
            return FileResponse(channel_view.cover_path(pid), media_type='image/jpeg')
        except LookupError:
            raise HTTPException(404)

    @app.get('/network-assets/{name}')
    def asset(name: str):
        # Keep store and route-wiring checks available without panel dependencies.
        from fastapi import HTTPException
        from fastapi.responses import FileResponse
        try:
            path, media = asset_file(name)
        except KeyError:
            raise HTTPException(404)
        return FileResponse(path, media_type=media, headers={'Cache-Control': 'no-cache'})
