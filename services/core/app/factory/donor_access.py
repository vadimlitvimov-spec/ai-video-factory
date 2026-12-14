"""Bounded, public download diagnostics; raw downloader output stays private."""
import http.cookiejar
import os
from pathlib import Path
import shutil
import stat
import tempfile
from contextlib import contextmanager
from .files import atomic_json, file_hash
from .process import run

MESSAGES = {
    'youtube_access': 'YouTube ограничил скачивание с сервера (HTTP 429 / проверка «вы не бот»). Загрузите исходный MP4 в этот заказ либо повторите после восстановления доступа. Автоматические повторы остановлены.',
    'youtube_login': 'YouTube требует авторизацию или подтверждение доступа к видео. Загрузите доступный вам исходный MP4 в этот заказ.',
    'youtube_unavailable': 'YouTube сообщает, что видео недоступно, удалено или закрыто. Проверьте ссылку или загрузите исходный MP4.',
    'youtube_session': 'Сохранённая сессия YouTube недоступна. Требуется восстановить вход в серверном браузере цеха.',
    'downloader_setup': 'Загрузчику не хватает JavaScript runtime или компонента EJS. Требуется исправление серверного загрузчика; повтор без исправления не поможет.',
    'download_unknown': 'Загрузчик завершился с нераспознанной ошибкой. Технический журнал сохранён; требуется разбор причины перед повтором.',
}

SESSION_FILE = Path('/var/lib/video-factory/youtube-session/cookies.txt')
SESSION_CACHE = Path('/home/factory/.cache/video-factory-youtube')


@contextmanager
def session_args():
    """Use only the owner's dedicated YouTube login, outside job artifacts.

    Each download gets a private temporary copy: concurrent workers cannot alter
    the saved login or each other's cookie jar. Never read personal browser stores.
    """
    try:
        info = SESSION_FILE.lstat()
    except FileNotFoundError:
        yield []
        return
    except OSError:
        raise DownloadFailure('youtube_session') from None
    if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or
            info.st_uid != os.getuid() or not 0 < info.st_size <= 1024 * 1024):
        raise DownloadFailure('youtube_session')
    try:
        SESSION_CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
        cache_info = SESSION_CACHE.lstat()
    except OSError:
        raise DownloadFailure('youtube_session') from None
    if (not stat.S_ISDIR(cache_info.st_mode) or cache_info.st_mode & 0o077 or
            cache_info.st_uid != os.getuid()):
        raise DownloadFailure('youtube_session')
    with tempfile.TemporaryDirectory(prefix='download-', dir=SESSION_CACHE) as folder:
        target = Path(folder) / 'cookies.txt'
        try:
            with target.open('xb') as stream:
                os.chmod(target, 0o600)
                stream.write(SESSION_FILE.read_bytes())
            jar = http.cookiejar.MozillaCookieJar(str(target))
            jar.load(ignore_discard=True, ignore_expires=True)
            if not jar or any(c.domain.lstrip('.') != 'youtube.com' and
                              not c.domain.endswith('.youtube.com') for c in jar):
                raise ValueError('Invalid YouTube session scope')
        except (OSError, ValueError, http.cookiejar.LoadError):
            raise DownloadFailure('youtube_session') from None
        yield ['--cookies', str(target)]


def classify(stderr):
    text = stderr.lower().replace('’', "'")
    if any(s in text for s in ('http error 429', 'too many requests', "confirm you're not a bot")):
        return 'youtube_access'
    if any(s in text for s in ('sign in', 'login required', 'members-only', 'age-restricted')):
        return 'youtube_login'
    if any(s in text for s in ('video unavailable', 'private video', 'has been removed')):
        return 'youtube_unavailable'
    if any(s in text for s in ('no supported javascript runtime', 'challenge solving failed', 'ejs was skipped')):
        return 'downloader_setup'
    return 'download_unknown'


def public_failure(code):
    return f'Donor acquisition [{code}]: {MESSAGES[code]}'


def public_diagnostic(message):
    for code in MESSAGES:
        if message.startswith(f'Donor acquisition [{code}]:'):
            return {'message': 'Не удалось загрузить исходник.', 'hint': MESSAGES[code], 'kind': 'source'}
    return None


class DownloadFailure(RuntimeError):
    def __init__(self, code):
        self.category = 'source_access' if code != 'download_unknown' else 'task'
        super().__init__(public_failure(code))


def runtime_args():
    # The server pins Node >=22 and the yt-dlp-matched EJS package at deployment.
    node = shutil.which('node')
    if not node:
        raise DownloadFailure('downloader_setup')
    return ['--js-runtimes', 'node:'+node] + home_proxy()


# owner 2026-11-02: YouTube blocks the server's datacenter IP (HTTP 429, "not a bot"). The owner's PC keeps a reverse
# SOCKS tunnel (task VideoFactory-YoutubeProxy, ssh -R 127.0.0.1:1088); while it is up, downloads go out from the PC.
HOME_PROXY = ('127.0.0.1', 1088)


def home_proxy():
    import socket
    try:
        with socket.create_connection(HOME_PROXY, timeout=1):
            return ['--proxy', 'socks5h://%s:%d' % HOME_PROXY]
    except OSError:
        return []


def download_checked(cmd, directory, timeout, cancel):
    code, stdout, stderr = run(cmd, directory, timeout, cancel)
    if code:
        reason = classify(stderr)
        proof = {'code': reason, 'exit_code': code}
        for name in ('process.stdout', 'process.stderr'):
            path = directory/name
            if path.is_file(): proof[name+'_sha256'] = file_hash(path)
        atomic_json(directory/'download-diagnostic.json', proof)
        raise DownloadFailure(reason)
    return stdout
