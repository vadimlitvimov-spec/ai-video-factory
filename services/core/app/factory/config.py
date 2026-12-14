import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    dsn: str = os.environ.get('FACTORY_DSN', 'dbname=video_factory user=factory')
    schema: str = os.environ.get('FACTORY_SCHEMA', 'production')
    root: Path = Path(os.environ.get('FACTORY_JOBS_ROOT', '/srv/video-factory/projects/factory-jobs'))
    profile: Path = Path(os.environ.get('FACTORY_PROFILE', '/opt/video-factory/profiles/donor-adaptation/3.0.0/profile.json'))
    token_file: Path = Path(os.environ.get('FACTORY_TOKEN_FILE', '/var/lib/video-factory/control-plane.token'))
    lease_seconds: int = 90
    codex_limit: int = 2
    media_limit: int = 1
    active_jobs_limit: int = 3


SETTINGS = Settings()
