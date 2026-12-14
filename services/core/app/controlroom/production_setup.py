"""Validate the public distribution, including both empty and existing data volumes."""
from functools import lru_cache
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile

from . import local_script

ENGINE = Path(__file__).resolve().parents[3] / 'broll-engine'
STUDIOS = {'kinetic': 'kinetic-studio', 'crab': 'skill-studio'}
SKILLS = ('audio-to-broll', 'general-video', 'kinetic-cutout-reels', 'hyperframes',
          'hyperframes-animation', 'hyperframes-audio', 'hyperframes-cli', 'hyperframes-core',
          'hyperframes-creative', 'hyperframes-keyframes', 'hyperframes-registry', 'hyperframes-studio')
CONTRACTS = ('agent-script/AGENTS.md', 'agent/critic-script.md', 'agent-lite/director.md')


def root():
    return Path(os.getenv('VF_STUDIO_ROOT', '/srv/video-factory'))


def install_workspaces():
    """Seed each empty volume once. Keep custom source and dependencies on upgrades."""
    bundled = os.getenv('VF_BUNDLED_STUDIOS')
    if not bundled or os.getenv('VF_STUDIOS') == '0':
        return
    root().mkdir(exist_ok=True, parents=True)
    for name in STUDIOS.values():
        target = root() / name
        template = Path(bundled) / name
        if target.is_symlink() or (target.exists() and (not target.is_dir() or any(target.iterdir()))):
            continue
        if not (template / 'node_modules/remotion/package.json').is_file():
            raise RuntimeError(f'Missing {name} in the image. Rebuild with INSTALL_CHROMIUM=1.')
        with tempfile.TemporaryDirectory(dir=root(), prefix='.vf-init-') as work:
            dest = Path(work) / name
            shutil.copytree(template, dest, symlinks=True, ignore=shutil.ignore_patterns('node_modules'))
            # Dependencies are image-specific and get updated with the next build.
            (dest / 'node_modules').symlink_to(template / 'node_modules', target_is_directory=True)
            dest.rename(target)


@lru_cache(maxsize=1)
def _browser_path():
    explicit = os.getenv('VF_CHROMIUM_EXECUTABLE')
    if explicit:
        return Path(explicit)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            return Path(pw.chromium.executable_path)
    except Exception:
        return Path('/nonexistent')


def studio_ready(name):
    if name not in STUDIOS or os.getenv('VF_STUDIOS') == '0':
        return False
    directory = root() / STUDIOS[name]
    return all((directory / f).is_file() for f in (
        'src/index.ts', 'node_modules/remotion/package.json', 'node_modules/@remotion/cli/remotion-cli.js'
    )) and os.access(_browser_path(), os.X_OK)


def options():
    return {'studios': [s for s in STUDIOS if studio_ready(s)],
            'transcription': importlib.util.find_spec('faster_whisper') is not None}


def diagnostics():
    for skill in SKILLS:
        yield 'skill ' + skill, (ENGINE / 'skills' / skill / 'SKILL.md').is_file()
    for doc in CONTRACTS:
        yield doc, (ENGINE / doc).is_file()
    for module in ('faster_whisper', 'cv2', 'onnxruntime', 'tokenizers'):
        yield module, importlib.util.find_spec(module) is not None
    if os.getenv('VF_STUDIOS') != '0' and (os.getenv('VF_STUDIOS') == '1'
            or any((root() / name / 'package.json').exists() for name in STUDIOS.values())):
        for name in STUDIOS:
            yield 'Remotion and Chromium · ' + name, studio_ready(name)


def validate_request(payload, kind):
    studio = payload.get('studio', 'local')
    if not payload.get('production'):
        if studio != 'local' or payload.get('transcribe'):
            raise ValueError('Для студии или распознавания речи включите режим производства.')
        return
    if studio != 'local' and (kind != 'video' or not studio_ready(studio)):
        raise ValueError('Студия недоступна. Проверьте vf-doctor и установку Chromium.')
    if payload.get('transcribe'):
        from factory.contracts import youtube_url
        from .production_source import model_name
        youtube_url(payload.get('url', ''))
        model_name()
        if not options()['transcription']:
            raise ValueError('Для распознавания речи обновите зависимости цеха.')
    if payload.get('writer', 'manual') != 'manual':
        if not all((ENGINE / p).is_file() for p in CONTRACTS):
            raise ValueError('В поставке отсутствуют инструкции агентов. Проверьте vf-doctor.')
        local_script.validate(payload)
