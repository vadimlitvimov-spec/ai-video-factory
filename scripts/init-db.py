#!/usr/bin/env python3
"""Initialize PostgreSQL schemas and tables for AI Video Factory («Цех»).

Idempotent: safe to run repeatedly on every boot.
Reads FACTORY_DSN and FACTORY_SCHEMA from the environment (or root .env).
"""
import argparse
import os
import sys
import time
from pathlib import Path
from runtime_env import setup

REPO_ROOT = Path(__file__).resolve().parents[1]
CORE_APP = REPO_ROOT / 'services' / 'core' / 'app'
INFRA_DIR = REPO_ROOT / 'services' / 'core' / 'infra'

if str(CORE_APP) not in sys.path:
    sys.path.insert(0, str(CORE_APP))


def main() -> int:
    ap = argparse.ArgumentParser(description='Initialize PostgreSQL schemas for AI Video Factory.')
    ap.add_argument('--wait', type=int, default=30, help='Seconds to wait for PostgreSQL to accept connections.')
    ap.add_argument('--env-file', type=Path, default=REPO_ROOT / '.env', help='Optional .env file path.')
    args = ap.parse_args()

    setup(args.env_file)

    import psycopg
    from factory.config import Settings
    from factory.store import Store

    settings = Settings(
        dsn=os.environ.get('FACTORY_DSN', 'dbname=video_factory user=factory'),
        schema=os.environ.get('FACTORY_SCHEMA', 'production'),
        root=Path(os.environ.get('FACTORY_JOBS_ROOT', '/srv/video-factory/projects/factory-jobs')),
        profile=Path(os.environ.get('FACTORY_PROFILE', '/opt/video-factory/profiles/donor-adaptation/3.0.0/profile.json')),
        token_file=Path(os.environ.get('FACTORY_TOKEN_FILE', '/var/lib/video-factory/control-plane.token')),
    )

    deadline = time.time() + max(args.wait, 1)
    last_err = None
    while time.time() < deadline:
        try:
            with psycopg.connect(settings.dsn, connect_timeout=3) as conn:
                conn.execute('SELECT 1')
            break
        except Exception as e:
            last_err = e
            time.sleep(1)
    else:
        print(f'[init-db] PostgreSQL unavailable after {args.wait}s ({type(last_err).__name__}). Check .env and database logs.', file=sys.stderr)
        return 1

    store = Store(settings)
    sql_files = [
        'production.sql',
        'controlroom.sql',
        'learning.sql',
        'voice-bridge.sql',
        'probe.sql',
    ]
    for name in sql_files:
        path = INFRA_DIR / name
        store.migrate(path)
        print(f'[init-db] applied {name} (schema={settings.schema})')
    print('[init-db] PostgreSQL schema ready.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
