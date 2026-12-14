"""Public, credential-free pilot contracts."""
from datetime import date
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator
from controlroom.presenter_selection import Presenter, DEFAULT_AVATAR, DEFAULT_VOICE


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


def public_url(value, hosts=None):
    if not value:
        return value
    u = urlsplit(value)
    host = (u.hostname or '').lower()
    if (u.scheme != 'https' or not host or u.username or u.password or u.port
            or host in {'localhost', '127.0.0.1', '::1'} or '.' not in host):
        raise ValueError('Нужна публичная HTTPS-ссылка без паролей и портов.')
    if hosts and not any(host == h or host.endswith('.' + h) for h in hosts):
        raise ValueError('Ссылка относится к другой площадке.')
    if any(x in u.query.lower() for x in ('token=', 'key=', 'secret=', 'password=')):
        raise ValueError('Не сохраняйте секреты в ссылках.')
    return value


class Settings(Strict):
    name: str = Field(default='Первый ведущий', min_length=1, max_length=80)
    instagram: str = Field(default='', max_length=500)
    youtube: str = Field(default='', max_length=500)
    telegram: str = Field(default='', max_length=500)
    timezone: str = 'Europe/Moscow'
    carousel_time: str = Field(default='12:30', pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    video_time: str = Field(default='17:30', pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    presenter: Presenter = Field(default_factory=lambda: Presenter(avatar_id=DEFAULT_AVATAR, voice_id=DEFAULT_VOICE))
    donors: list[str] = Field(default_factory=list, max_length=30)
    audience: str = Field(default='Русскоязычная аудитория: ИИ, генерация, Claude и Codex.', max_length=1500)

    @field_validator('instagram', 'youtube', 'telegram')
    @classmethod
    def social(cls, value, info):
        return public_url(value, {'instagram': ['instagram.com'], 'youtube': ['youtube.com', 'youtu.be'], 'telegram': ['t.me']}[info.field_name])

    @field_validator('timezone')
    @classmethod
    def zone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError('Неизвестный часовой пояс.') from None
        return value

    @field_validator('donors')
    @classmethod
    def sources(cls, values):
        return list(dict.fromkeys(public_url(v, ['youtube.com', 'youtu.be', 'instagram.com']) for v in values if v.strip()))


class SettingsWrite(Strict):
    revision: int = Field(ge=0)
    settings: Settings


class DayCreate(Strict):
    day: date


class Slide(Strict):
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=450)


class Resource(Strict):
    title: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=10, max_length=800)
    description: str = Field(default='', max_length=500)

    @field_validator('url')
    @classmethod
    def link(cls, value):
        return public_url(value)


class Content(Strict):
    topic: str = Field(default='', max_length=150)
    source_url: str = Field(default='', max_length=500)
    angle: str = Field(default='', max_length=1500)
    cta: str = Field(default='', max_length=500)
    telegram_text: str = Field(default='', max_length=3000)
    resources: list[Resource] = Field(default_factory=list, max_length=12)
    slides: list[Slide] = Field(default_factory=list, max_length=10)

    @field_validator('source_url')
    @classmethod
    def source(cls, value):
        return public_url(value)


class DraftWrite(Strict):
    revision: int = Field(ge=0)
    content: Content


class Revision(Strict):
    revision: int = Field(ge=0)


class Review(Revision):
    resources_checked: Literal[True]


def normalized_topic(value):
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in value.casefold()).split())


def content_issues(kind, content):
    issues = []
    for field, label in [('topic', 'Тема'), ('source_url', 'Источник'), ('angle', 'Содержание'),
                         ('cta', 'Призыв'), ('telegram_text', 'Пост Telegram')]:
        if not content[field]:
            issues.append('Заполните: ' + label)
    if not content['resources']:
        issues.append('Добавьте материалы, обещанные в Telegram.')
    if kind == 'carousel' and len(content['slides']) < 3:
        issues.append('Для карусели нужны минимум три слайда.')
    if kind == 'video' and content['source_url']:
        from factory.contracts import youtube_url
        try:
            youtube_url(content['source_url'])
        except ValueError:
            issues.append('Для текущего цеха нужна ссылка на конкретное видео YouTube.')
    return issues
