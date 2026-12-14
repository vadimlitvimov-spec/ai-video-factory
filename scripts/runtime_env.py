"""Shared environment for the native launcher, venv tools and Compose."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / 'services'
NETWORK = SERVICES / 'network-orchestrator'
CORE = SERVICES / 'core'


def setup(path=ROOT / '.env'):
    # Compose's environment wins. No shell evaluation of keys, spaces or passwords.
    load_dotenv(path, override=False, interpolate=False, encoding='utf-8-sig')
    env = os.environ
    env.setdefault('VF_LOCAL_MODE', '1')
    env.setdefault('NET_DRY_RUN', '1')
    env.setdefault('AUTO_DOWNLOAD_RAG_MODEL', 'false')
    if not env.get('FACTORY_DSN'):
        env['FACTORY_DSN'] = make_conninfo(
            dbname=env.get('POSTGRES_DB') or 'video_factory',
            user=env.get('POSTGRES_USER') or 'factory',
            host=env.get('PGHOST') or '127.0.0.1',
            port=env.get('PGPORT') or '5432',
            password=env.get('POSTGRES_PASSWORD') or None,
        )
    for name in ('GEMINI_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY',
                 'RUNPOD_API_KEY', 'ELEVENLABS_API_KEY', 'HEYGEN_API_KEY'):
        if env.get(name, '').startswith('your_'):
            env.pop(name)
    for name, entries in [('PYTHONPATH', [CORE / 'app', NETWORK]),
                          ('PATH', [Path(sys.executable).parent, CORE / 'venv/node/bin'])]:
        existing = [p for p in env.get(name, '').split(os.pathsep) if p]
        env[name] = os.pathsep.join(dict.fromkeys([*map(str, entries), *existing]))
    for folder in (CORE / 'app', NETWORK):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
