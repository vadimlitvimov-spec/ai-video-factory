"""Generate native .env only when needed and print SQL for missing local objects.

Always run as the installing user. Pipe stdout directly to psql as postgres.
An explicit FACTORY_DSN selects a pre-provisioned database.
"""
import os
import re
import secrets
from pathlib import Path

from dotenv import dotenv_values, set_key
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]


def main():
    os.umask(0o077)
    config = ROOT / '.env'
    if not config.exists():
        with config.open('x') as out:
            out.write((ROOT / '.env.example').read_text(encoding='utf-8'))
    config.chmod(0o600)
    env = dotenv_values(config, interpolate=False, encoding='utf-8-sig')
    if env.get('FACTORY_DSN'):
        return
    user = env.get('POSTGRES_USER') or 'factory'
    database = env.get('POSTGRES_DB') or 'video_factory'
    for name in (database, user):
        if not re.fullmatch('[a-z][a-z0-9_]{0,62}', name) or name in ('postgres', 'template0', 'template1'):
            raise SystemExit('Choose a separate local user and database [a-z][a-z0-9_]{0,62}.')
    password = env.get('POSTGRES_PASSWORD')
    if not password or password in ('change_me', 'factory_local_change_me'):
        password = secrets.token_hex(32)
        set_key(config, 'POSTGRES_PASSWORD', password, quote_mode='never')
    if '\n' in password or '\r' in password:
        raise SystemExit('POSTGRES_PASSWORD must be a single line.')
    # psql \gexec executes only emitted statements. Reinstall never resets other users.
    print(sql.SQL(r"""
        SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', {user}, {password})
        WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname={user}) \gexec
        SELECT format('CREATE DATABASE %I OWNER %I', {database}, {user})
        WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname={database}) \gexec
    """).format(user=sql.Literal(user), password=sql.Literal(password),
                database=sql.Literal(database)).as_string())


if __name__ == '__main__':
    main()
