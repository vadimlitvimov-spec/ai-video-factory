"""Product vocabulary and extension registry; no copied production DAG."""
from dataclasses import dataclass
from pathlib import Path
import json
from factory.config import SETTINGS
from .presenter_selection import projection

@dataclass(frozen=True)
class Format:
    id: str
    title: str
    description: str
    profile_path: Path

FORMATS = {'donor': Format('donor', 'Донорская адаптация',
    'Исходный B-roll, русская речь и ваш ведущий.', SETTINGS.profile)}

def profile_for(format_id):
    if format_id not in FORMATS:
        raise ValueError('Неизвестный формат производства.')
    return json.loads(FORMATS[format_id].profile_path.read_text())

GROUPS = [
    ('source', 'Донор', ['acquire', 'inspect', 'audit']),
    # Legacy writer/director keys remain visible in immutable historical jobs.
    ('script', 'Сценарий', ['writer_1', 'writer_2', 'writer_3', 'writer_4', 'script']),
    ('edit', 'Монтажный план', ['director_1', 'director_2', 'director_3', 'director_4', 'direction', 'editorial', 'handoff', 'seed', 'revision_plan']),
    ('visuals', 'Материалы', ['crops', 'visuals', 'visual_review', 'prevoice']),
    ('presenter', 'Голос и ведущий', ['voice', 'alignment', 'avatar']),
    ('video', 'Сборка', ['compose', 'render']),
    ('review', 'Контроль качества', ['qa', 'critic_content', 'critic_visual', 'critic_1', 'critic_2', 'critic_3', 'critic_4', 'delivery']),
    ('repair', 'Адресное исправление', []),
]
LABELS = dict(acquire='Загрузка донора', inspect='Разбор кадров и речи', audit='Анализ исходника',
    script='Адаптация сценария', direction='Режиссёрский план', editorial='Редакторская проверка',
    handoff='Подготовка производства', seed='Сохранённые материалы', revision_plan='План правки сцены', crops='План кадрирования',
    visuals='Подготовка B-roll', visual_review='Проверка визуала', prevoice='Допуск к озвучке',
    voice='Озвучка', alignment='Разметка речи', avatar='Генерация ведущего', compose='Композиция',
    render='Рендер MP4', qa='Проверка готового файла', delivery='Подготовка результата')
LABELS.update(critic_content='Проверка смысла и речи', critic_visual='Проверка картинки и монтажа')
for i in range(1, 5):
    LABELS.update({f'writer_{i}': f'Сценарист {i}', f'director_{i}': f'Режиссёр {i}', f'critic_{i}': f'Проверка {i}'})

def stage_label(key, producer_protocol=None):
    if key == 'script' and producer_protocol == 'chat-producer-v1':
        return 'Создание ролика'
    if key and key.startswith('repair_'):
        return 'Агент исправлений · '+key.removeprefix('repair_')
    return LABELS.get(key, key.replace('_', ' ').capitalize())

def group_for(key):
    if key and key.startswith('repair_'):
        return 'repair'
    return next((ident for ident, _, keys in GROUPS if key in keys), 'other')

def catalog():
    formats = []
    for f in FORMATS.values():
        p = profile_for(f.id)
        formats.append({'id': f.id, 'profile_id':p['id'], 'title': f.title, 'description': f.description,
            'version': p['version'], 'avatar': p['avatar']['name'], 'voice_speed': p['voice']['speed'],
            'captions_words': p['editing']['captions_words_max'], 'presenter': projection(p),
            'modes': [{'A':'Аватар','V':'B-roll','S':'50/50'}.get(k,v) for k,v in p['editing']['modes'].items()]})
    return {'formats': formats, 'groups': [{'id': k, 'title': t} for k,t,_ in GROUPS]}
