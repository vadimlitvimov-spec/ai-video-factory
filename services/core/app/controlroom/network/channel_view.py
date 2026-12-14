"""«Канал» of the panel (owner 2026-10-28: «в панели публикации отдельный режим для канала… там же контент-план по
публикациям»): the crab's week of posts as network/tg_channel makes them. Read only here; the owner's «Одобрить»,
«Переписать», «Другая тема», «Прислать мне» and a story for the factory journal go to CONTROL/channel.json, which root's
net-channel.path applies at once.
"""
from network import tg_channel


def view():
    return tg_channel.view()


def _body(body, *keys):
    if not isinstance(body, dict):
        raise ValueError('Неверный запрос.')
    return [body.get(k) for k in keys]


def approve(body):
    pid, version, on = _body(body, 'id', 'version', 'on')
    tg_channel.approve(pid, version, on is not False)
    return {'ok': True}


def rewrite(body):
    pid, version, wish = _body(body, 'id', 'version', 'wish')
    tg_channel.rewrite(pid, version, wish)
    return {'ok': True}


def reroll(body):
    pid, version = _body(body, 'id', 'version')
    tg_channel.reroll(pid, version)
    return {'ok': True}


def story(body):
    (text,) = _body(body, 'text')
    tg_channel.add_story(text)
    return {'ok': True}


def link(body):
    # owner 2026-11-18 «кидаю ссылку на пост или переношу из радара — ничего не происходит»: a post by the link, now
    url, wish = _body(body, 'url', 'wish')
    tg_channel.add_link(url, wish)
    return {'ok': True}


def cover(body):
    # owner 2026-11-18: «чтобы можно было выставлять как с обложкой, так и без обложки»
    pid, on = _body(body, 'id', 'on')
    tg_channel.set_cover(pid, on is not False)
    return {'ok': True}


def send_me(body):
    (pid,) = _body(body, 'id')
    tg_channel.send_me(pid)
    return {'ok': True}


def cover_path(pid):
    try:
        return tg_channel.cover_path(pid)
    except ValueError:
        raise LookupError(pid) from None
