#!/usr/bin/python3
"""Channel bot (@your_channel_bot): voting (👍 / 👎) and forward-to-rewrite reposts.

Only serves the owner's chat_id. Runs as root (for `net channel ...`) in group factory; IPv4-first for api.telegram.org.
"""
import concurrent.futures as cf
import faulthandler
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TOKEN_FILE = Path('/var/lib/video-factory/network-secrets/channel-bot.token')
CHAT_FILE = Path('/var/lib/video-factory/network-secrets/telegram.json')
STATE = Path('/srv/video-factory/network/channel/bot-state.json')
LOGF = Path('/srv/video-factory/network/channel/bot.log')
RADAR_FILE = Path('/srv/video-factory/network/channel/hot_radar.json')
NET = '/usr/local/sbin/net'

VOTE_POOL = cf.ThreadPoolExecutor(2)
REPOST_POOL = cf.ThreadPoolExecutor(1)
YT_POOL = cf.ThreadPoolExecutor(1)
SEARCH_POOL = cf.ThreadPoolExecutor(1)
SEARCH_LOCK = threading.Lock()
ALBUM_LOCK = threading.Lock()
ALBUMS = {}
ALBUM_WAIT = 1.8

HOT_VOTE = re.compile(r'h:([yni]):(\d{8}-\d{4})')
SEARCH_CMD = re.compile(r'^/?(поиск|poisk|search)(?:@[a-z0-9_]+)?(?:\s+(\d{1,2}))?\s*$', re.I)
URL_RE = re.compile(r'https?://[^\s<>"\'«»)\]]+', re.I)

_getaddrinfo = socket.getaddrinfo


def _ipv4_first(host, *args, **kwargs):
    res = _getaddrinfo(host, *args, **kwargs)
    return [r for r in res if r[0] == socket.AF_INET] or res


socket.getaddrinfo = _ipv4_first


def utc():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def log(msg):
    line = f'{utc()} {msg}'
    print(line, flush=True)
    LOGF.parent.mkdir(parents=True, exist_ok=True)
    with LOGF.open('a', encoding='utf-8') as f:
        f.write(line + '\n')


def heartbeat():
    addr = os.environ.get('NOTIFY_SOCKET')
    if not addr:
        return
    if addr.startswith('@'):
        addr = '\0' + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(b'WATCHDOG=1', addr)
    except OSError as e:
        log(f'watchdog: {type(e).__name__}')


def token():
    return TOKEN_FILE.read_text(encoding='utf-8').strip()


def chat_id():
    return int(json.loads(CHAT_FILE.read_text(encoding='utf-8'))['chat_id'])


def load_state():
    try:
        return json.loads(STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'offset': 0}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding='utf-8')
    os.chmod(tmp, 0o640)
    tmp.replace(STATE)


def api(method, payload=None, timeout=60):
    """Never log URLs or exceptions that could contain the bot token."""
    url = f'https://api.telegram.org/bot{token()}/{method}'
    req = urllib.request.Request(
        url,
        data=json.dumps(payload or {}, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get('description') or f'HTTP {e.code}'
        except (ValueError, UnicodeError):
            err = f'HTTP {e.code}'
        raise RuntimeError(f'{method}: {err}') from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError(f'{method}: {type(e).__name__}') from None
    if not data.get('ok'):
        raise RuntimeError(f"{method}: {data.get('description') or 'ok=false'}")
    return data.get('result')


def download_file(file_id, dst, max_bytes=20 * 1024 * 1024):
    meta = api('getFile', {'file_id': file_id}, timeout=30)
    size = int(meta.get('file_size') or 0)
    if size and size > max_bytes:
        raise RuntimeError('файл больше 20 МБ')
    fpath = meta.get('file_path') or ''
    if not fpath:
        raise RuntimeError('пустой file_path')
    url = f'https://api.telegram.org/file/bot{token()}/{fpath}'
    try:
        with urllib.request.urlopen(url, timeout=90) as r:
            data = r.read(max_bytes + 1)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'download HTTP {e.code}') from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError(f'download {type(e).__name__}') from None
    if len(data) > max_bytes:
        raise RuntimeError('файл больше 20 МБ')
    dst.write_bytes(data)
    return dst


def hot_keyboard(pid, vote=None, when=None):
    if vote == 'yes':
        label = f'✅ В пуле — выйдет {when}' if str(when or '').startswith('~') else '✅ В пуле (12 / 16 / 20)'
        return {'inline_keyboard': [[{'text': label, 'callback_data': f'h:i:{pid}'}],
                                    [{'text': '👎 Передумал', 'callback_data': f'h:n:{pid}'}]]}
    if vote == 'no':
        return {'inline_keyboard': [[{'text': '❌ Не прошёл', 'callback_data': f'h:i:{pid}'}],
                                    [{'text': '👍 Всё-таки прошёл', 'callback_data': f'h:y:{pid}'}]]}
    return {'inline_keyboard': [[{'text': '👍 Прошёл', 'callback_data': f'h:y:{pid}'},
                                 {'text': '👎 Не прошёл', 'callback_data': f'h:n:{pid}'}]]}


def on_hot_vote(cb, action, pid):
    msg = cb.get('message') or {}
    if action == 'i':
        try:
            api('answerCallbackQuery', {'callback_query_id': cb['id']})
        except RuntimeError:
            pass
        return
    try:
        api('answerCallbackQuery', {'callback_query_id': cb['id'], 'text': 'Записываю…'})
    except RuntimeError as e:
        log(f'канал {pid}: ответ на нажатие не ушёл: {e}')
    r = subprocess.run([NET, 'channel', 'hot-vote', pid, 'yes' if action == 'y' else 'no'],
                       capture_output=True, text=True, timeout=180)
    try:
        d = json.loads(r.stdout or '{}')
    except ValueError:
        d = {'ok': False, 'error': (r.stderr or r.stdout or '')[-200:]}
    log(f"канал {pid}: {'👍' if action == 'y' else '👎'} → {d.get('when') or d.get('error') or d.get('vote')}")
    if not d.get('ok'):
        api('sendMessage', {'chat_id': chat_id(), 'text': f"Не записал: {d.get('error') or 'ошибка'}",
                            'reply_parameters': {'message_id': msg.get('message_id')}})
        return
    if d.get('vote') == 'no':
        ids = list(dict.fromkeys([i for i in [*(d.get('delete_ids') or []), msg.get('message_id')] if isinstance(i, int)]))
        deleted = 0
        if ids:
            try:
                api('deleteMessages', {'chat_id': chat_id(), 'message_ids': ids})
                deleted = len(ids)
            except RuntimeError:
                for mid in ids:
                    try:
                        api('deleteMessage', {'chat_id': chat_id(), 'message_id': mid})
                        deleted += 1
                    except RuntimeError:
                        pass
        if deleted:
            return
    api('editMessageReplyMarkup', {'chat_id': chat_id(), 'message_id': msg.get('message_id'),
                                   'reply_markup': hot_keyboard(pid, d.get('vote'), d.get('when'))})


def _extract_links(raw_str, entities):
    out = []
    if not raw_str:
        return out
    utf16 = raw_str.encode('utf-16-le')
    for ent in entities or []:
        etype = ent.get('type')
        if etype == 'text_link' and ent.get('url'):
            out.append(ent['url'].strip())
        elif etype == 'url':
            off = int(ent.get('offset') or 0) * 2
            length = int(ent.get('length') or 0) * 2
            frag = utf16[off:off + length].decode('utf-16-le', 'ignore').strip()
            if frag:
                out.append(frag if frag.startswith(('http://', 'https://')) else 'https://' + frag)
    for m in URL_RE.finditer(raw_str):
        out.append(m.group(0).strip())
    return out


def _forward_title(msg):
    orig = msg.get('forward_origin') or {}
    if isinstance(orig, dict):
        chat = orig.get('chat') or orig.get('sender_chat') or {}
        if chat.get('title'):
            return str(chat['title']).strip()
        user = orig.get('sender_user') or {}
        if user.get('first_name'):
            return str(user['first_name']).strip()
        if orig.get('sender_user_name'):
            return str(orig['sender_user_name']).strip()
    old = msg.get('forward_from_chat') or {}
    return str(old.get('title') or '').strip()


def _forward_url(msg):
    orig = msg.get('forward_origin') or {}
    if isinstance(orig, dict) and orig.get('type') == 'channel':
        chat = orig.get('chat') or {}
        if chat.get('username') and orig.get('message_id'):
            return f"https://t.me/{chat['username']}/{orig['message_id']}"
    chat = msg.get('forward_from_chat') or {}
    if chat.get('username') and msg.get('forward_from_message_id'):
        return f"https://t.me/{chat['username']}/{msg['forward_from_message_id']}"
    return ''


def _try_video_download(media_obj, label, idx, tmpdir, videos, thumb_photos, notes):
    try:
        p = download_file(media_obj['file_id'], tmpdir / f'{label}-{idx}.mp4')
        videos.append(str(p))
    except Exception as e:  # noqa: BLE001
        notes.append(str(e))
        thumb = media_obj.get('thumbnail') or media_obj.get('thumb')
        if isinstance(thumb, dict) and thumb.get('file_id') and len(thumb_photos) < 1:
            try:
                tp = download_file(thumb['file_id'], tmpdir / f'vthumb-{idx}.jpg', max_bytes=2 * 1024 * 1024)
                thumb_photos.append(str(tp))
            except Exception:  # noqa: BLE001
                pass


def process_group(msgs):
    """Turn a forwarded single message or media-group album into a rewritten channel post with 👍/👎 preview."""
    owner = chat_id()
    msgs = sorted(msgs, key=lambda m: int(m.get('message_id') or 0))
    first_id = msgs[0].get('message_id')
    try:
        wait_msg = api('sendMessage', {
            'chat_id': owner,
            'text': '⏳ Принял пост — переделываю в стиле «AI Factory Channel»…',
            'reply_parameters': {'message_id': first_id},
        })
        wait_id = wait_msg.get('message_id')
    except RuntimeError as e:
        log(f'repost status send err: {e}')
        wait_id = None

    tmpdir = Path(tempfile.mkdtemp(prefix='ch-repost-'))
    try:
        texts, links, from_title, source_tg_url = [], [], '', ''
        photos, videos, thumb_photos, notes = [], [], [], []
        for idx, m in enumerate(msgs):
            raw = m.get('text') or m.get('caption') or ''
            ents = (m.get('entities') if m.get('text') else m.get('caption_entities')) or []
            if raw.strip():
                texts.append(raw.strip())
            links.extend(_extract_links(raw, ents))
            lpo_url = ((m.get('link_preview_options') or {}).get('url') or '').strip()
            if lpo_url:
                links.append(lpo_url)
            if not from_title:
                from_title = _forward_title(m)
            if not source_tg_url:
                source_tg_url = _forward_url(m)

            if m.get('video') and len(videos) < 1:
                _try_video_download(m['video'], 'vid', idx, tmpdir, videos, thumb_photos, notes)
            elif m.get('animation') and len(videos) < 1:
                _try_video_download(m['animation'], 'anim', idx, tmpdir, videos, thumb_photos, notes)
            elif m.get('photo') and len(photos) < 3:
                try:
                    p = download_file(m['photo'][-1]['file_id'], tmpdir / f'pic-{idx}.jpg')
                    photos.append(str(p))
                except Exception as e:  # noqa: BLE001
                    notes.append(f'фото из поста: {e}')
            elif m.get('document'):
                doc = m['document']
                mime = (doc.get('mime_type') or '').lower()
                if mime.startswith('video/') and len(videos) < 1:
                    _try_video_download(doc, 'docvid', idx, tmpdir, videos, thumb_photos, notes)
                elif mime.startswith('image/') and len(photos) < 3:
                    ext = '.png' if 'png' in mime else '.webp' if 'webp' in mime else '.jpg'
                    try:
                        p = download_file(doc['file_id'], tmpdir / f'docpic-{idx}{ext}')
                        photos.append(str(p))
                    except Exception as e:  # noqa: BLE001
                        notes.append(f'картинка из документа: {e}')

        dedup_links = []
        for u in links:
            u = u.rstrip('.,;:)')
            if u and u not in dedup_links:
                dedup_links.append(u)
            if not source_tg_url and re.match(r'^https?://(?:t\.me|telegram\.me)/[A-Za-z0-9_]+/\d+$', u, re.I):
                source_tg_url = u

        payload_file = tmpdir / 'payload.json'
        payload_file.write_text(json.dumps({
            'text': '\n\n'.join(texts),
            'links': dedup_links,
            'from_title': from_title,
            'source_tg_url': source_tg_url,
            'photos': photos,
            'videos': videos,
            'thumb_photos': thumb_photos,
        }, ensure_ascii=False), encoding='utf-8')

        r = subprocess.run([NET, 'channel', 'hot-repost', str(payload_file)],
                           capture_output=True, text=True, timeout=600)
        try:
            res = json.loads(r.stdout or '{}')
        except ValueError:
            res = {'ok': False, 'error': (r.stderr or r.stdout or 'неизвестный ответ')[-250:]}

        log(f"repost msg={first_id} ok={res.get('ok')} id={res.get('id')} media={res.get('media')} notes={notes} err={res.get('error')}")
        if res.get('ok'):
            if wait_id:
                try:
                    api('deleteMessage', {'chat_id': owner, 'message_id': wait_id})
                except RuntimeError:
                    pass
            if notes and res.get('media') != 'video':
                try:
                    api('sendMessage', {
                        'chat_id': owner,
                        'text': f"⚠️ Видео из поста не скачалось ({'; '.join(notes)[:120]}) — взял стоп-кадр/картинку. "
                                'Если нужно именно видео, сожми его ниже 20 МБ и кинь сюда с текстом.',
                        'reply_parameters': {'message_id': first_id},
                    })
                except RuntimeError:
                    pass
            return

        err = str(res.get('error') or 'не удалось собрать пост')[:300]
        if notes:
            err += f" ({'; '.join(notes)[:140]})"
        if wait_id:
            api('editMessageText', {'chat_id': owner, 'message_id': wait_id, 'text': f'❌ Не получилось переделать: {err}'})
        else:
            api('sendMessage', {'chat_id': owner, 'text': f'❌ Не получилось переделать: {err}',
                                'reply_parameters': {'message_id': first_id}})
    except Exception:  # noqa: BLE001
        log('repost crash: ' + traceback.format_exc()[-800:])
        msg_err = '❌ Внутренняя ошибка при переделке поста.'
        if wait_id:
            try:
                api('editMessageText', {'chat_id': owner, 'message_id': wait_id, 'text': msg_err})
                return
            except RuntimeError:
                pass
        try:
            api('sendMessage', {'chat_id': owner, 'text': msg_err, 'reply_parameters': {'message_id': first_id}})
        except RuntimeError:
            pass
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)



def _detect_youtube_request(msg):
    """Detect a direct YouTube video link sent by the owner (not a rich forwarded TG post with media)."""
    if msg.get('photo') or msg.get('video') or msg.get('animation') or msg.get('document') or msg.get('media_group_id'):
        return None
    raw = (msg.get('text') or msg.get('caption') or '').strip()
    if not raw:
        return None
    ents = (msg.get('entities') if msg.get('text') else msg.get('caption_entities')) or []
    links = _extract_links(raw, ents)
    lpo_url = ((msg.get('link_preview_options') or {}).get('url') or '').strip()
    if lpo_url:
        links.append(lpo_url)
    if '/opt/video-factory-network' not in sys.path:
        sys.path.insert(0, '/opt/video-factory-network')
    from network import tg_youtube as yt_mod
    yt_hit = yt_mod.extract_youtube_url(raw, links)
    if not yt_hit:
        return None
    note = yt_mod.strip_owner_note(raw)
    is_fwd = bool(msg.get('forward_origin') or msg.get('forward_from_chat'))
    # A forwarded full TG post that merely mentions a YouTube link stays a normal TG repost;
    # a direct link (or a forwarded bare YouTube link) triggers YouTube long-video listening.
    if is_fwd and len(note) >= 40:
        return None
    return {'url': yt_hit['url'], 'video_id': yt_hit['video_id'], 'note': note, 'raw_text': raw}


def process_youtube(msg, yt_req):
    """Listen to a YouTube video, draft an expanded practical post with visual, and send DM preview."""
    owner = chat_id()
    msg_id = msg.get('message_id')
    wait_id = None
    try:
        try:
            wait_msg = api('sendMessage', {
                'chat_id': owner,
                'text': '⏳ Принял YouTube — слушаю видео, готовлю развёрнутый пост и ищу демо-видео/фото в сети '
                        '(обычно 2–5 мин)…',
                'reply_parameters': {'message_id': msg_id},
            })
            wait_id = wait_msg.get('message_id')
        except RuntimeError as e:
            log(f'yt status send err: {e}')

        tmpdir = Path(tempfile.mkdtemp(prefix='ch-yt-bot-'))
        try:
            payload_file = tmpdir / 'yt-payload.json'
            payload_file.write_text(json.dumps(yt_req, ensure_ascii=False), encoding='utf-8')
            r = subprocess.run([NET, 'channel', 'hot-youtube', str(payload_file)],
                               capture_output=True, text=True, timeout=1800)
            try:
                res = json.loads(r.stdout or '{}')
            except ValueError:
                res = {'ok': False, 'error': (r.stderr or r.stdout or 'неизвестный ответ')[-250:]}

            log(f"youtube msg={msg_id} vid={yt_req.get('video_id')} ok={res.get('ok')} id={res.get('id')} "
                f"media={res.get('media')} len={res.get('len')} err={res.get('error')}")
            if res.get('ok'):
                if wait_id:
                    try:
                        api('deleteMessage', {'chat_id': owner, 'message_id': wait_id})
                    except RuntimeError:
                        pass
                return

            err = str(res.get('error') or 'не удалось разобрать видео')[:300]
            if wait_id:
                api('editMessageText', {'chat_id': owner, 'message_id': wait_id, 'text': f'❌ Не получилось разобрать YouTube: {err}'})
            else:
                api('sendMessage', {'chat_id': owner, 'text': f'❌ Не получилось разобрать YouTube: {err}',
                                    'reply_parameters': {'message_id': msg_id}})
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
    except Exception:  # noqa: BLE001
        log('youtube crash: ' + traceback.format_exc()[-800:])
        msg_err = '❌ Внутренняя ошибка при разборе видео YouTube.'
        if wait_id:
            try:
                api('editMessageText', {'chat_id': owner, 'message_id': wait_id, 'text': msg_err})
                return
            except RuntimeError:
                pass
        try:
            api('sendMessage', {'chat_id': owner, 'text': msg_err, 'reply_parameters': {'message_id': msg_id}})
        except RuntimeError:
            pass


def parse_search_command(msg):
    if msg.get('forward_origin') or msg.get('forward_from_chat'):
        return None
    txt = (msg.get('text') or '').strip()
    m = SEARCH_CMD.fullmatch(txt)
    if not m:
        return None
    return max(1, min(15, int(m.group(2) or 10)))


def run_search(n, reply_to_id):
    owner = chat_id()
    wait_id = None
    try:
        try:
            wait_msg = api('sendMessage', {
                'chat_id': owner,
                'text': f'🔎 Ищу до {n} залетевших постов и видео в X — будут приходить сюда по мере готовности (обычно 5–15 минут).',
                'reply_parameters': {'message_id': reply_to_id},
            })
            wait_id = wait_msg.get('message_id')
        except RuntimeError as e:
            log(f'search status send err: {e}')
        try:
            if RADAR_FILE.is_file() and (time.time() - RADAR_FILE.stat().st_mtime > 900):
                RADAR_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        r = subprocess.run([NET, 'channel', 'hot', str(n)], capture_output=True, text=True, timeout=2400)
        try:
            res = json.loads(r.stdout or '{}')
        except ValueError:
            res = {'ok': False, 'error': (r.stderr or r.stdout or 'неизвестный ответ')[-250:]}
        ready = int(res.get('ready') or 0)
        cands = int(res.get('candidates') or 0)
        log(f"search n={n} ok={res.get('ok')} ready={ready} cands={cands} err={res.get('error')}")
        if res.get('ok'):
            done_text = (f'✅ Подборка готова: пришло {ready} постов (найдено свежих тем: {cands}).'
                         if ready > 0 else '🔎 Проверил X — свежих новых тем сверх уже присланных сейчас нет.')
        else:
            err = str(res.get('error') or 'ошибка запуска')[:240]
            done_text = f'❌ Не удалось собрать подборку: {err}'
        if wait_id:
            try:
                api('editMessageText', {'chat_id': owner, 'message_id': wait_id, 'text': done_text})
                return
            except RuntimeError:
                pass
        api('sendMessage', {'chat_id': owner, 'text': done_text, 'reply_parameters': {'message_id': reply_to_id}})
    except Exception:  # noqa: BLE001
        log('search crash: ' + traceback.format_exc()[-800:])
        err_text = '❌ Ошибка при сборе подборки.'
        if wait_id:
            try:
                api('editMessageText', {'chat_id': owner, 'message_id': wait_id, 'text': err_text})
                return
            except RuntimeError:
                pass
        try:
            api('sendMessage', {'chat_id': owner, 'text': err_text, 'reply_parameters': {'message_id': reply_to_id}})
        except RuntimeError:
            pass
    finally:
        SEARCH_LOCK.release()


def flush_albums(force=False):
    ready = []
    now = time.monotonic()
    with ALBUM_LOCK:
        for mgid in list(ALBUMS):
            entry = ALBUMS[mgid]
            if force or (now - entry['at'] >= ALBUM_WAIT):
                ready.append(ALBUMS.pop(mgid)['msgs'])
    for msgs in ready:
        REPOST_POOL.submit(process_group, msgs)


def has_pending_albums():
    with ALBUM_LOCK:
        return bool(ALBUMS)


def on_message(msg):
    if (msg.get('chat') or {}).get('id') != chat_id() or (msg.get('from') or {}).get('id') != chat_id():
        return
    txt = (msg.get('text') or '').strip()
    if txt.startswith(('/start', '/help')):
        api('sendMessage', {
            'chat_id': chat_id(),
            'text': 'Это пульт канала «AI Factory Channel» (👍 Прошёл / 👎 Не прошёл).\n\n'
                    '• Перешли сюда пост из Телеги или скинь ссылку на пост в X / GitHub — перепишу под наш стиль '
                    '(подтяну видео/фото из X или сниму страницу GitHub).\n'
                    '• Скинь ссылку на длинное видео с YouTube (можно с пометкой и своими мыслями рядом) — прослушаю, '
                    'соберу развёрнутый прикладной пост и найду подходящее демо-видео или фото в сети (X / GitHub / сайты).\n'
                    '• Напиши /поиск (или /poisk, /search) — соберу до 10 залетевших постов и видео из X и пришлю сюда.',
        })
        return
    search_n = parse_search_command(msg)
    if search_n is not None:
        if not SEARCH_LOCK.acquire(blocking=False):
            api('sendMessage', {
                'chat_id': chat_id(),
                'text': '⏳ Поиск по X уже идёт — посты придут сюда по мере готовности.',
                'reply_parameters': {'message_id': msg['message_id']},
            })
            return
        SEARCH_POOL.submit(run_search, search_n, msg['message_id'])
        return
    has_content = any(msg.get(k) for k in ('text', 'caption', 'photo', 'video', 'animation', 'document'))
    if not has_content:
        return
    mgid = msg.get('media_group_id')
    if mgid:
        with ALBUM_LOCK:
            entry = ALBUMS.setdefault(str(mgid), {'msgs': [], 'at': time.monotonic()})
            entry['msgs'].append(msg)
            entry['at'] = time.monotonic()
        return
    yt_req = _detect_youtube_request(msg)
    if yt_req:
        YT_POOL.submit(process_youtube, msg, yt_req)
        return
    REPOST_POOL.submit(process_group, [msg])


def on_button(cb):
    hv = HOT_VOTE.fullmatch(cb.get('data') or '')
    msg = cb.get('message') or {}
    if not hv or (msg.get('chat') or {}).get('id') != chat_id() or (cb.get('from') or {}).get('id') != chat_id():
        try:
            api('answerCallbackQuery', {'callback_query_id': cb['id']})
        except RuntimeError:
            pass
        return
    try:
        on_hot_vote(cb, hv.group(1), hv.group(2))
    except Exception:  # noqa: BLE001
        log('кнопка канала: ' + traceback.format_exc()[-800:])


def run():
    if hasattr(signal, 'SIGUSR1'):
        faulthandler.register(signal.SIGUSR1, all_threads=True)
    st = load_state()
    try:
        api('setMyCommands', {'commands': [
            {'command': 'poisk', 'description': 'Собрать до 10 залетевших постов из X (также /поиск)'},
            {'command': 'search', 'description': 'Собрать подборку новостей'},
            {'command': 'start', 'description': 'Как пользоваться ботом'},
        ]})
    except RuntimeError as e:
        log(f'setMyCommands: {e}')
    log('бот канала запущен')
    while True:
        heartbeat()
        flush_albums()
        timeout_sec = 2 if has_pending_albums() else 25
        try:
            updates = api('getUpdates', {
                'offset': st.get('offset', 0),
                'timeout': timeout_sec,
                'allowed_updates': ['callback_query', 'message'],
            }, timeout=timeout_sec + 15)
        except RuntimeError as e:
            log(f'getUpdates: {e}')
            time.sleep(10)
            updates = []
        for u in updates:
            heartbeat()
            st['offset'] = u['update_id'] + 1
            if u.get('callback_query'):
                VOTE_POOL.submit(on_button, u['callback_query'])
            elif u.get('message'):
                try:
                    on_message(u['message'])
                except Exception:  # noqa: BLE001
                    log('on_message: ' + traceback.format_exc()[-600:])
            save_state(st)
        flush_albums()


if __name__ == '__main__':
    run()
