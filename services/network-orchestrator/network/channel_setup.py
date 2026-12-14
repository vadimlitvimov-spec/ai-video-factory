"""Offline management of local channel cards. Never echo OAuth credentials."""
import copy
import re

from network import accounts, auth, common


class SetupError(ValueError):
    """Only public, actionable diagnostics go to the terminal."""


FIELDS = {
    '--nick': 'nick', '--title': 'title', '--bio': 'bio', '--telegram': 'telegram',
    '--voice-id': 'voice_id', '--look-id': 'heygen_look_id',
}
TIMES = {'--video-time': 'video', '--carousel-time': 'carousel'}


def _upsert(card, args):
    seen = set()
    if not args or len(args) % 2:
        raise SetupError('Укажите --nick имя и при желании --title название, --bio описание, '
                         '--telegram ссылку, --voice-id ID, --look-id ID, --video-time или --carousel-time ЧЧ:ММ.')
    for option, value in zip(args[::2], args[1::2]):
        value = value.strip()
        if option in seen or not value or value.startswith('--') or len(value) > 500:
            raise SetupError('Параметры должны быть уникальными, со значениями от 1 до 500 символов.')
        seen.add(option)
        if option in TIMES:
            if not accounts.HHMM.fullmatch(value):
                raise SetupError('Укажите время по Москве в формате ЧЧ:ММ.')
            card.setdefault('schedule', {})[TIMES[option]] = value
        elif option in FIELDS:
            if option == '--nick':
                value = value.removeprefix('@')
            if option in ('--voice-id', '--look-id') and not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value):
                raise SetupError('ID голоса или аватара должен состоять из букв, цифр, дефисов и подчёркиваний.')
            card[FIELDS[option]] = value
        else:
            raise SetupError('Неизвестный параметр карточки. См. docs/CHANNELS.md.')


def _link(card, args):
    if len(args) != 1 or args[0] not in auth.PLATFORMS:
        raise SetupError('Площадка должна быть youtube или instagram.')
    platform = args[0]
    try:
        private = auth.token(platform, card['id']) or {}
    except (auth.AuthError, OSError):
        raise SetupError('Не удалось прочитать доступ, проверьте настройки OAuth.') from None
    target, handle = ('channel_id', 'handle') if platform == 'youtube' else ('user_id', 'username')
    if not private.get('access_token') or not private.get(target):
        raise SetupError('Сначала завершите подключение через vf-net auth для этой карточки.')
    public = card.setdefault('platforms', {}).setdefault(platform, {})
    if public.get(target) and str(public[target]) != str(private[target]):
        raise SetupError('В карточке уже указан другой канал. Для нового канала создайте отдельную карточку.')
    public.setdefault('formats', list(accounts.PLATFORM_FORMATS[platform]))
    public.update({target: str(private[target]), handle: private.get(handle), 'enabled': True})


def edit(argv):
    """Serialize with init-pilot and preserve all existing cards and unknown config fields."""
    if len(argv) < 2 or not common.ID.fullmatch(argv[1]):
        raise SetupError('ID карточки должен содержать 2–32 символа a-z, 0-9 и дефис.')
    action, account_id, *args = argv
    with common.lock('accounts-init') as acquired:
        if not acquired:
            raise SetupError('Карточки уже редактируют. Повторите команду позже.')
        path = common.ACCOUNTS_FILE
        data = common.read_json(path) if path.exists() else {'accounts': []}
        if path.is_symlink() or not isinstance(data, dict) or not isinstance(data.get('accounts'), list):
            raise SetupError('Проверьте accounts.json. Существующий файл оставлен без изменений.')
        cards = data['accounts']
        try:
            if any(accounts.validate(c) for c in cards) or len({c['id'] for c in cards}) != len(cards):
                raise SetupError('В accounts.json есть ошибки. Выполните vf-net accounts validate.')
        except (TypeError, AttributeError):
            raise SetupError('В accounts.json есть неверные поля. Проверьте карточки.') from None
        card = next((item for item in cards if item['id'] == account_id), None)
        created = card is None
        if created:
            if action != 'upsert' or '--nick' not in args[::2]:
                raise SetupError('Создайте карточку через vf-net accounts upsert <id> --nick имя.')
            card = copy.deepcopy(accounts.PILOT)
            card.update(id=account_id, title=account_id, bio=account_id, schedule={})
            cards.append(card)
        if action == 'upsert':
            _upsert(card, args)
        elif action == 'link':
            _link(card, args)
        else:
            raise SetupError('Допустимые команды upsert и link.')
        errors = accounts.validate(card)
        if errors:
            raise SetupError(' '.join(errors))
        common.write_json(path, data)
        return {'ok': True, 'account': account_id, 'created': created,
                'enabled': [k for k, cfg in card.get('platforms', {}).items() if cfg.get('enabled')]}
