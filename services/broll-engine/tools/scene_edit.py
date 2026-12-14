"""Atomic replacement of owned scene regions; shared composition and timing stay intact."""
import json
import re
from html.parser import HTMLParser


class TimedNodes(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.nodes = {}
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('id') and any(k in attrs for k in ('data-start', 'data-duration', 'data-track-index')):
            key = attrs['id']
            if key in self.nodes:
                raise ValueError(f'Повторный id сцены {key}; файл не изменён')
            self.nodes[key] = (tag, {k: v for k, v in attrs.items() if k.startswith('data-')})


def replace(source, region, *, css=None, html=None, code=None, context=None):
    if not isinstance(region, str) or not re.fullmatch(r'[\w-]+', region):
        raise ValueError('region — имя между BEGIN/END, например E04 или crab')
    if context is not None and context.is_file():
        try:
            ids = json.loads(context.read_text(encoding='utf-8'))['ids']
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError('Повреждён scene-context.json: проверь контекст перед правкой') from error
        if not isinstance(ids, list) or region not in ids:
            raise ValueError('Можно менять только свои области из scene-context.json')
    values = {'CSS': css, 'SCENES': html, 'CODE': code}
    if all(v is None for v in values.values()):
        raise ValueError('Передай хотя бы одно поле css, html или code')
    patches, changed = [], []
    for kind, content in values.items():
        if content is None:
            continue
        if not isinstance(content, str):
            raise ValueError(f'{kind}: содержимое должно быть строкой; файл не изменён')
        if re.search(r'(?:/\*|<!--)\s*(?:BEGIN|END)\s+(?:CSS|CODE|SCENES)\b', content):
            raise ValueError('Передай содержимое без BEGIN/END; маркеры сохраняет инструмент')
        left, right = (f'<!-- BEGIN {kind} {region} -->', f'<!-- END {kind} {region} -->') if kind == 'SCENES' else (
            f'/* BEGIN {kind} {region} */', f'/* END {kind} {region} */')
        if source.count(left) != 1 or source.count(right) != 1:
            raise ValueError(f'{kind} {region}: нужна ровно одна пара маркеров; файл не изменён')
        start = source.index(left) + len(left)
        end = source.index(right)
        if end < start:
            raise ValueError('Неверный порядок BEGIN/END; файл не изменён')
        old = source[start:end]
        if kind == 'SCENES':
            before, after = TimedNodes(old).nodes, TimedNodes(content).nodes
            if any(after.get(k) != v for k, v in before.items()):
                raise ValueError('html должен сохранить контейнеры сцен, их id и data-* тайминга; файл не изменён')
        if kind == 'CODE' and old.strip().startswith('{') and not (
                content.strip().startswith('{') and content.strip().endswith('}')):
            raise ValueError('code — полный блок { ... } между маркерами; файл не изменён')
        # Keep a byte-identical region when an agent sends its current content again.
        if old.strip('\n') == content.strip('\n'):
            continue
        patches.append((start, end, '\n' + content.strip('\n') + '\n'))
        changed.append(kind.lower())
    result = source
    for start, end, content in sorted(patches, reverse=True):
        result = result[:start] + content + result[end:]
    return result, changed
