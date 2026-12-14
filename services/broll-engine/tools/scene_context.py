"""Small, lossless views of one builder's regions; the full source remains available."""
import json
import re
from pathlib import Path

REGIONS = re.compile(r'/\* BEGIN (CSS|CODE) ([\w-]+) \*/.*?/\* END \1 \2 \*/|'
                     r'<!-- BEGIN (SCENES) ([\w-]+) -->.*?<!-- END \3 \4 -->', re.S)


def view(html, ids):
    """Keep full owned regions, shared CSS/helpers and dependency paths; never truncate owned code."""
    selected, foreign = set(), set()
    def span(a, b):
        return set(range(html.count('\n', 0, a), html.count('\n', 0, b) + 1))
    for m in REGIONS.finditer(html):
        (selected if (m.group(2) or m.group(4)) in ids else foreign).update(span(m.start(), m.end()))
    if not selected:
        return '\n'.join(f'{n}\t{line}' for n, line in enumerate(html.splitlines(), 1))
    dependencies = []
    for m in re.finditer(r'<script\b([^>]*)>(.*?)</script>|<style\b[^>]*>.*?</style>', html, re.S | re.I):
        attrs = m.group(1) or ''
        src = re.search(r'\bsrc=[\'"]([^\'"]+)', attrs)
        if src:
            dependencies.append(src.group(1))
        elif not re.search(r'\bid=[\'"]obr-timing[\'"]', attrs):
            selected.update(span(m.start(), m.end()) - foreign)
    dependencies += re.findall(r'<link\b[^>]*href=[\'"]([^\'"]+)', html, re.I)
    parts = ['Подключено (исходники доступны отдельно): ' + ', '.join(dependencies)]
    lines = html.splitlines()
    for n, line in enumerate(lines):
        if n in selected or re.search(r'<div id="(?:root|base)"', line):
            parts.append(f'{n+1}\t{line}')
    timing = re.search(r'<script id="obr-timing">window.T=(.*?);</script>', html, re.S)
    if timing:
        try:
            data = json.loads(timing.group(1))
            data['scenes'] = {k: v for k, v in data.get('scenes', {}).items() if k in ids}
            parts.append('Тайминги своих сцен и метки (справка, файл не заменять): ' + json.dumps(data, ensure_ascii=False))
        except ValueError:
            parts.append('Тайминги доступны в broll/timing-resolved.json.')
    return '\n'.join(parts)


def prepare(job, rows, regions):
    job = Path(job)
    review = job / 'review'
    review.mkdir(exist_ok=True)
    cfg = {'ids': list(regions), 'scenes': rows}
    (review / 'scene-context.json').write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding='utf-8')
    text = ('Только твои сцены; полный план и остальные файлы доступны по необходимости.\n'
            'Сначала прочитай карточку и TEMPLATE своего образца, затем используй эти области.\n'
            'Обычный read_file broll/index.html возвращает актуальные общие определения и твои области.\n'
            'Весь файл: read_file(path="broll/index.html", limit=5000); диапазон: offset и limit.\n\n' +
            json.dumps(rows, ensure_ascii=False, indent=1) + '\n\n' +
            view((job / 'broll/index.html').read_text(encoding='utf-8'), regions))
    (review / 'scene-context.md').write_text(text, encoding='utf-8')
    return {'full_chars': len((job / 'broll/index.html').read_text(encoding='utf-8')), 'context_chars': len(text)}


def read(job):
    job = Path(job)
    cfg = json.loads((job / 'review/scene-context.json').read_text(encoding='utf-8'))
    if not isinstance(cfg.get('ids'), list) or not cfg['ids']:
        raise ValueError('missing builder regions')
    return ('Актуальный broll/index.html: общие определения и твои области; номера исходных строк.\n'
            'Для всего файла передай limit=5000, для диапазона — offset и limit.\n' +
            view((job / 'broll/index.html').read_text(encoding='utf-8'), cfg['ids']))


def effort(rows, job):
    """Preserve high reasoning for custom character scenes and 3D; presets start at medium."""
    for row in rows:
        if row.get('sample') in ('donor', 'crabs'):
            return 'high'
        sample = str(row.get('sample', ''))
        path = Path(job) / 'review/samples' / (sample + '.html')
        if path.is_file() and re.search(r'\b(?:THREE|W3)\s*\.', path.read_text(encoding='utf-8')):
            return 'high'
    return 'medium'
