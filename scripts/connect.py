"""Interactive setup for the public edition. Standard library only, no service calls."""
import getpass
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlsplit
import warnings

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    'OpenAI': ('API_KEY', 'MODEL'),
    'Gemini': ('API_KEY', 'MODEL'),
    'Anthropic': ('API_KEY', 'MODEL'),
    'ElevenLabs': ('API_KEY', 'DEFAULT_VOICE_ID'),
    'YouTube': ('CLIENT_ID', 'CLIENT_SECRET', 'REDIRECT_URI'),
    'Instagram': ('CLIENT_ID', 'CLIENT_SECRET', 'REDIRECT_URI'),
}
LABELS = {
    'API_KEY': 'Ключ API',
    'MODEL': 'ID модели с ответом в JSON',
    'DEFAULT_VOICE_ID': 'ID голоса по умолчанию (необязательно)',
    'CLIENT_ID': 'ID приложения',
    'CLIENT_SECRET': 'Секрет приложения',
    'REDIRECT_URI': 'Адрес обратного перехода',
}
SECRET = {'API_KEY', 'CLIENT_SECRET'}
KEYS = {service.upper() + '_' + field: field for service, fields in FIELDS.items() for field in fields}


class SetupError(Exception):
    """Only generic messages may be printed. Never attach a value or a raw exception."""


def valid(key, value):
    # The same literal must survive Compose and the native .env reader unchanged.
    field = KEYS[key]
    if field == 'MODEL':
        return bool(re.fullmatch(r'[A-Za-z0-9._:-]{1,100}', value))
    if field == 'DEFAULT_VOICE_ID':
        return bool(re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value))
    if field == 'REDIRECT_URI':
        if not re.fullmatch(r'[A-Za-z0-9._~:/%+\[\]-]{1,2048}', value):
            return False
        try:
            uri = urlsplit(value)
            if not uri.hostname or uri.port == 0:
                return False
        except ValueError:
            return False
        if key == 'YOUTUBE_REDIRECT_URI':
            return uri.scheme == 'http' and uri.hostname in ('localhost', '127.0.0.1', '::1')
        return uri.scheme == 'https' and bool(re.fullmatch(r'[A-Za-z0-9.-]+', uri.hostname))
    return bool(re.fullmatch(r'[A-Za-z0-9._~+/:=-]{1,2048}', value))


def update(root, changes):
    """Preserve unrelated lines, UTF-8 BOM, comments and line endings."""
    changes = {key: value for key, value in changes.items() if value}
    if not changes:
        return False
    if any(key not in KEYS or not valid(key, value) for key, value in changes.items()):
        raise SetupError('Проверьте формат настроек.')
    env = root / '.env'
    if env.is_symlink() or (env.exists() and not env.is_file()):
        raise SetupError('Нужен обычный файл .env в папке проекта.')
    original = env.read_bytes() if env.exists() else None
    data = original if original is not None else (root / '.env.example').read_bytes()
    text = data.decode('utf-8')
    bom = '\ufeff' if text.startswith('\ufeff') else ''
    newline = '\r\n' if '\r\n' in text else '\n'
    lines = text.removeprefix(bom).splitlines(keepends=True)
    found = set()
    quote = None
    for i, line in enumerate(lines):
        body = line.rstrip('\r\n')
        # A line inside somebody else's multiline quoted value is not a setting.
        if quote:
            if quote in re.sub(r'\\.', '', body):
                quote = None
            continue
        match = re.match(r'[ \t]*(?:export[ \t]+)?([A-Za-z_]\w*)[ \t]*=[ \t]*', body)
        if not match:
            continue
        key = match[1]
        value = body[match.end():]
        if key not in changes:
            if value.startswith(("'", '"')) and value[0] not in re.sub(r'\\.', '', value[1:]):
                quote = value[0]
            continue
        if key in found:
            raise SetupError(f'В .env повторяется {key}. Оставьте одну строку.')
        found.add(key)
        # Keep a trailing comment, including one after a quoted value.
        if value.startswith('#'):
            comment = ' ' + value
        else:
            old = re.fullmatch(r"""(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[^\s'"]*?)([ \t]+#.*|[ \t]*)""",
                               value)
            if not old:
                raise SetupError(f'Проверьте строку {key} в .env.')
            comment = old[1]
        lines[i] = match[0] + changes[key] + comment + line[len(body):]
    if quote:
        raise SetupError('Проверьте незакрытые кавычки в .env.')
    for key, value in changes.items():
        if key not in found:
            if lines and not lines[-1].endswith(('\r', '\n')):
                lines.append(newline)
            lines.append(f'{key}={value}{newline}')
    updated = (bom + ''.join(lines)).encode('utf-8')
    if updated == original:
        return False
    # The temporary file is private on POSIX and ignored by both Git and Docker.
    tmp = tempfile.NamedTemporaryFile(dir=root, prefix='.env.', delete=False)
    path = Path(tmp.name)
    try:
        with tmp:
            tmp.write(updated)
            tmp.flush()
            os.fsync(tmp.fileno())
        if env.is_symlink() or (env.read_bytes() if env.exists() else None) != original:
            raise SetupError('Файл .env изменился. Откройте мастер заново.')
        os.replace(path, env)
    finally:
        path.unlink(missing_ok=True)
    return True


def configure(root):
    print('Пустой ответ сохраняет прежнее значение. Ввод ключей и секретов скрыт.')
    menu = {str(i): service for i, service in enumerate(FIELDS, 1)}
    print('   '.join(f'{n}. {service}' for n, service in menu.items()))
    while True:
        choice = input('Сервис по номеру или названию (Enter — выход) > ').strip()
        if not choice:
            return
        service = menu.get(choice) or next((s for s in FIELDS if choice.lower() == s.lower()), None)
        if not service:
            print('Выберите сервис из списка.')
            continue
        changes = {}
        for field in FIELDS[service]:
            key = service.upper() + '_' + field
            prompt = LABELS[field] + ' > '
            while True:
                if field in SECRET:
                    with warnings.catch_warnings():
                        # Refuse the fallback to echoed input when no terminal is available.
                        warnings.simplefilter('error', getpass.GetPassWarning)
                        value = getpass.getpass(prompt)
                else:
                    value = input(prompt)
                if not value.strip():
                    break
                if valid(key, value):
                    changes[key] = value
                    break
                print(f'Неверный формат {key}. Повторите ввод или нажмите Enter.')
        if update(root, changes):
            print(f'{service} — настройки сохранены в .env. Подключение не проверялось.')
        else:
            print('Без изменений.')


def main():
    if len(sys.argv) != 1:
        print('Запустите python scripts/connect.py без аргументов.', file=sys.stderr)
        return 2
    try:
        configure(ROOT)
    except (KeyboardInterrupt, EOFError):
        print('\nВвод прерван.')
        return 1
    except getpass.GetPassWarning:
        print('Для скрытого ввода откройте мастер в обычном терминале.', file=sys.stderr)
        return 1
    except SetupError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, UnicodeError):
        print('Проверьте доступ к .env и .env.example и кодировку UTF-8.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
