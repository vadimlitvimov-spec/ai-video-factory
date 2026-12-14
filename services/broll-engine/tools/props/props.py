#!/usr/bin/env python3
"""Предметы GPT для заказа audio-to-broll (владелец 07.11: «да на одном заказе», флаг job.json → gpt_props).

Агент скила пишет список предметов, этот скрипт рисует их картинками GPT (Codex цеха с генерацией картинок)
в стиле нашего краба и кладёт готовые PNG в videos/<slug>/public/kit/. Владелец 07.11: GPT рисует только
отдельные предметы на прозрачном фоне; мир (белый лист с сеткой) и краб CrabRig — наши.

usage: props.sh <slug> <список> [--redo]
  список — файл в папке ролика (или абсолютный путь), строка «имя.png — что нарисовать».
  --redo — перерисовать и те, что уже есть.
Выход: public/kit/<имя>.png, public/kit/_обзор.png, props.json (что заказано, что вышло), журнал в /var/tmp/cc-props/<slug>/.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, '/opt/video-factory-own-broll/tools')
import codex_run  # noqa: E402

STUDIO = Path('/srv/video-factory/skill-studio')
HERE = Path(__file__).resolve().parent
REF = HERE / 'our_crab.png'
WORK = Path('/var/tmp/cc-props')
GROUP = 3            # предметов на один запуск Codex; запуски идут параллельно
MAX_ITEMS = 16
MAX_CALLS = 3        # запусков скрипта на заказ
TIMEOUT = 1200
# 07.11 18:33: all five runs failed together on «workspace routing discovery failed» (network blip on the laptop's exit);
# a failed group is retried once, a call that made nothing does not use up the order's calls; extra Codex features are off.
RETRY_WAIT = 30
DISABLE = ('apps', 'plugins', 'remote_plugin', 'browser_use', 'browser_use_external', 'computer_use', 'hooks', 'multi_agent',
           'tool_suggest', 'goals')

HEADER = """Ты делаешь отдельные предметы для анимационного ролика. Используй генерацию изображений (image generation).
Приложен образец — наш персонаж, оранжевый пиксельный краб: крупные плоские квадратные блоки, чистые цвета, без чёрной обводки, без градиентов.
Предметы должны выглядеть как из того же мира: пиксель-арт с КРУПНЫМИ чёткими пикселями, плоские цвета, максимум 2–3 тона на цвет (тень и блик ступенькой), без чёрной обводки, без размытия, тёплая насыщенная палитра, узнаваемый силуэт и немного деталей.
Каждый предмет — ОТДЕЛЬНО, по центру, на ПРОЗРАЧНОМ фоне: без фона, без пола, без стены, без тени под предметом, без других предметов вокруг. Никакого текста, букв и цифр. Персонажей, людей и крабов НЕ рисуй. Настоящих логотипов не рисуй.

Делай каждую картинку отдельно и после каждой копируй файл в папку ./out/ под указанным именем (папку создай). Квадрат 1024x1024. В конце выведи список файлов в ./out.

"""


def say(*a):
    print(*a, flush=True)


def parse(text):
    items = []
    for line in text.splitlines():
        line = line.strip().lstrip('-*•').strip()
        m = re.match(r'^`?([A-Za-z0-9][A-Za-z0-9_-]{0,40}\.png)`?\s*[—:\-–]+\s*(.+)$', line)
        if m:
            items.append((m.group(1).lower(), m.group(2).strip()))
    return items


def prep(src, dst):
    """обрезать поля, прозрачность — чёткая; если фон не прозрачный — снять заливкой от углов."""
    from PIL import Image, ImageDraw
    import numpy as np
    im = Image.open(src).convert('RGBA')
    a = np.asarray(im).copy()
    if (a[..., 3] < 250).mean() < 0.02:
        rgb = im.convert('RGB')
        magic = (255, 0, 254)
        for xy in ((0, 0), (rgb.width - 1, 0), (0, rgb.height - 1), (rgb.width - 1, rgb.height - 1)):
            ImageDraw.floodfill(rgb, xy, magic, thresh=28)
        b = np.asarray(rgb)
        a[..., 3] = np.where((b[..., 0] == 255) & (b[..., 1] == 0) & (b[..., 2] == 254), 0, 255)
    yy, xx = np.where(a[..., 3] > 40)
    if not len(yy):
        raise ValueError('пустая картинка')
    a = a[yy.min():yy.max() + 1, xx.min():xx.max() + 1].copy()
    a[..., 3] = np.where(a[..., 3] > 120, 255, 0)
    Image.fromarray(a).save(dst, optimize=True)
    return a.shape[1], a.shape[0]


def overview(kit, names, out):
    from PIL import Image, ImageDraw, ImageFont
    T, cols = 300, 4
    rows = max(1, (len(names) + cols - 1) // cols)
    sheet = Image.new('RGB', (cols * (T + 10) + 10, rows * (T + 40) + 10), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    try:
        f = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 18)
    except OSError:
        f = ImageFont.load_default()
    for i, n in enumerate(names):
        x, y = 10 + (i % cols) * (T + 10), 10 + (i // cols) * (T + 40)
        d.text((x, y), n, fill=(30, 30, 30), font=f)
        im = Image.open(kit / n).convert('RGBA')
        im.thumbnail((T, T))
        sheet.paste(im, (x + (T - im.width) // 2, y + 30 + (T - im.height) // 2), im)
    sheet.save(out)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    redo = '--redo' in sys.argv
    if len(args) != 2:
        raise SystemExit('usage: props.sh <slug> <список> [--redo]')
    slug, lst = args
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{2,90}', slug):
        raise SystemExit('некорректный slug')
    video = STUDIO / 'videos' / slug
    job = json.loads((Path('/srv/video-factory/projects/own-broll-mode/jobs') / slug / 'job.json').read_text(encoding='utf-8'))
    if not job.get('gpt_props'):
        raise SystemExit('для этого заказа предметы GPT не включены')
    path = Path(lst) if lst.startswith('/') else video / lst
    if not path.resolve().is_relative_to(video.resolve()):
        raise SystemExit('список должен лежать в папке ролика')
    items = parse(path.read_text(encoding='utf-8'))
    if not items:
        raise SystemExit('в списке нет строк вида «имя.png — что нарисовать»')
    if len(items) > MAX_ITEMS:
        raise SystemExit(f'больше {MAX_ITEMS} предметов — сократи список')
    kit = video / 'public' / 'kit'
    kit.mkdir(parents=True, exist_ok=True)
    work = WORK / slug
    work.mkdir(parents=True, exist_ok=True)
    state_path = video / 'props.json'
    state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.is_file() else {'calls': [], 'items': {}}
    if len([c for c in state['calls'] if c.get('made')]) >= MAX_CALLS:
        raise SystemExit(f'уже было {MAX_CALLS} запуска — дальше обходись готовыми предметами')
    todo = [(n, d) for n, d in items if redo or not (kit / n).is_file()]
    if not todo:
        say('всё уже есть:', ', '.join(n for n, _ in items))
        return
    call = len(state['calls']) + 1
    t0 = time.time()
    engine = codex_run.engine()
    def launch(d, part):
        cmd = [str(codex_run.codex_bin()), 'exec', '--skip-git-repo-check', '--ignore-user-config', '--ignore-rules',
               '--model', engine['producer']['model'], '-c', 'model_reasoning_effort="medium"', '-c', 'sandbox_mode="workspace-write"',
               '-c', 'approval_policy="never"', '-c', 'check_for_update_on_startup=false', '--json', '-i', 'our_crab.png']
        for f in DISABLE:
            cmd += ['--disable', f]
        cmd.append('-')
        env = {'HOME': '/home/factory', 'USER': 'factory', 'LANG': 'C.UTF-8', 'PATH': '/usr/local/bin:/usr/bin:/bin',
               'CODEX_HOME': str(codex_run.codex_home())}
        return subprocess.Popen(cmd, cwd=d, env=env, stdin=open(d / 'prompt.md', 'rb'), stdout=open(d / 'run.jsonl', 'ab'),
                                stderr=open(d / 'run.err', 'ab'))

    def wait(procs):
        for p, d, part in procs:
            try:
                p.wait(timeout=max(60, TIMEOUT - (time.time() - t0)))
            except subprocess.TimeoutExpired:
                p.kill()

    procs = []
    for g in range(0, len(todo), GROUP):
        part = todo[g:g + GROUP]
        d = work / f'c{call}-g{g // GROUP + 1}'
        (d / 'out').mkdir(parents=True, exist_ok=True)
        (d / 'our_crab.png').write_bytes(REF.read_bytes())
        prompt = HEADER + '\n'.join(f'{i + 1}. {n} — {desc}' for i, (n, desc) in enumerate(part)) + '\n'
        (d / 'prompt.md').write_text(prompt, encoding='utf-8')
        procs.append((launch(d, part), d, part))
    say(f'рисую {len(todo)} предм. в {len(procs)} потоках…')
    wait(procs)
    failed = [(d, part) for p, d, part in procs if not any((d / 'out' / n).is_file() for n, _ in part)]
    if failed and time.time() - t0 < TIMEOUT - 300:
        say(f'{len(failed)} потоков ничего не нарисовали (сеть?) — повторяю через {RETRY_WAIT} с…')
        time.sleep(RETRY_WAIT)
        retry = [(launch(d, part), d, part) for d, part in failed]
        wait(retry)
    made, missing = [], []
    for p, d, part in procs:
        for n, desc in part:
            src = d / 'out' / n
            if src.is_file():
                try:
                    w, h = prep(src, kit / n)
                    made.append(n)
                    state['items'][n] = {'desc': desc, 'w': w, 'h': h, 'call': call}
                    continue
                except Exception as e:  # noqa: BLE001
                    say(f'{n}: не разобрал картинку: {e}')
            missing.append(n)
    state['calls'].append({'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'asked': [n for n, _ in todo],
                           'made': made, 'missing': missing, 'sec': round(time.time() - t0)})
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
    have = [n for n, _ in items if (kit / n).is_file()]
    if have:
        overview(kit, have, kit / '_обзор.png')
    say(f'готово за {round(time.time() - t0)} с: {len(made)} из {len(todo)}')
    for n in have:
        it = state['items'].get(n, {})
        say(f'  public/kit/{n}  {it.get("w")}×{it.get("h")}')
    if missing:
        say('не вышли: ' + ', '.join(missing) + ' — можно повторить с --redo или обойтись без них')
    say('обзор: public/kit/_обзор.png (открой через Read)')


if __name__ == '__main__':
    main()
