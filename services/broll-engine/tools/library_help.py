"""Extract usage contracts from the installed library; full source remains readable."""
import hashlib
import re


def doc_paths(job, source):
    paths = [source.with_suffix('.md')]
    if source.name == 'crab.js':
        paths.append(job / 'script/crab-rig.md')
    if source.parent.name == 'crab-actions':
        paths.append(job / 'review/crab' / (source.stem + '.md'))
    return paths


def describe(path, source, docs=()):
    parts = [f'API установленной библиотеки {path}; sha256={hashlib.sha256(source.encode()).hexdigest()}.',
             'Это справка, а не код для вставки. Библиотека уже подключена: используй её вызовы. '
             'Если нужный параметр здесь не описан, search по его имени и read_file по строкам; '
             'полный исходник доступен обычным read_file.']
    for name, text in docs:
        parts.append(f'\nДокументация {name}:\n{text}')
    # Initial block comments are the authoritative opts/constraints in existing action files.
    header = re.match(r'\s*/\*([\s\S]*?)\*/', source)
    if header:
        parts.append('\nКонтракт из исходника:\n' + header.group(1).strip())
    # Show option defaults and exported signatures without shader/DOM/SVG implementations.
    lines = source.splitlines()
    opts, signatures = {}, []
    for n, line in enumerate(lines, 1):
        for key in re.findall(r'\b(?:o|opts|options|config)\s*\.\s*([A-Za-z_$][\w$]*)', line):
            if key not in opts:
                opts[key] = n
        match = re.search(r'(?:window|global)\.(?:W3|WIN|Crab)\b.*', line)
        if match and len(line) < 300:
            signatures.append(f'{n}: {line.strip()}')
    if opts:
        parts.append('\nПараметры, найденные в исходнике (строка для чтения значения/ограничений):\n' +
                     ', '.join(f'{key}: L{n}' for key, n in opts.items()))
        # Defaults are shown verbatim, one concise line per first occurrence, without cutting code.
        defaults = sorted(set(opts.values()))
        parts.append('\nЗначения по умолчанию и обращения к opts:\n' + '\n'.join(
            f'{n}: {lines[n-1].strip()}' for n in defaults if len(lines[n-1]) <= 280))
    if signatures:
        parts.append('\nЭкспорт:\n' + '\n'.join(signatures))
    if 'world3d' in path:
        public = re.search(r'window\.W3\s*=\s*\{([^}]+)\}', source)
        if public:
            names = [x.strip() for x in public.group(1).split(',')]
            parts.append('\nСигнатуры W3:\n' + '\n'.join(
                f'{n}: {line.strip()}' for n, line in enumerate(lines, 1)
                if any(re.search(r'\bfunction\s+' + re.escape(name) + r'\s*\(', line) for name in names)))
    if '/win-' in path:
        parts.append('\nМетоды возвращаемого API (сигнатуры):\n' + '\n'.join(
            f'{n}: {m.group(1)}({m.group(2)})' for n, line in enumerate(lines, 1)
            if (m := re.search(r'(?:^|[{},])\s*([\w]+)\(([^)]*)\)\s*\{', line))))
    return '\n'.join(parts)
