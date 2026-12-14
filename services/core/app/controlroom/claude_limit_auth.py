"""Private native Claude Code sign-ins for metadata and approved execution accounts.

Native `claude auth login` writes these credentials. Refresh follows the pinned
CLI's OAuth protocol; legacy generation oauth.env files are never read or changed here.
"""
import fcntl
import json
import math
import os
from pathlib import Path
import tempfile
import time
from urllib.request import Request


AUTH_ROOT = Path('/var/lib/video-factory/claude-limit-profiles')
CLIENT_ID = '9d1c250a-e61b-44d9-88ed-5944d1962f5e'
TOKEN_URL = 'https://platform.claude.com/v1/oauth/token'


def credential_path(home):
    if home.name not in {'claude', 'claude-own-broll', 'claude-third'}:
        return None
    return AUTH_ROOT / home.name / '.credentials.json'


def configured(home):
    path = credential_path(home)
    return path is not None and path.exists()


def _read(path):
    if path.is_symlink() or path.stat().st_size > 65536:
        raise ValueError('invalid_credentials_file')
    raw = path.read_bytes()
    data = json.loads(raw)
    oauth = data.get('claudeAiOauth')
    if not isinstance(oauth, dict) or not isinstance(oauth.get('accessToken'), str):
        raise ValueError('invalid_credentials_shape')
    return raw, data, oauth


def _fresh(oauth, margin=60):
    expiry = oauth.get('expiresAt')
    return (isinstance(expiry, (int, float)) and not isinstance(expiry, bool)
            and math.isfinite(expiry) and expiry / 1000 > time.time() + margin)


def _save(path, data, expected):
    # A new interactive sign-in takes precedence over an in-flight refresh.
    if path.read_bytes() != expected:
        return False
    fd, temporary = tempfile.mkstemp(prefix='.refresh-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
        if path.read_bytes() != expected:
            return False
        os.replace(temporary, path)
        return True
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_token(home, opener):
    """Return a valid token, renewing and atomically saving rotated credentials."""
    path = credential_path(home)
    if path is None:
        return None
    try:
        _, _, oauth = _read(path)
        if _fresh(oauth):
            return oauth['accessToken']
        with open(path.parent / '.refresh.lock', 'a', encoding='utf-8') as lock:
            os.chmod(lock.name, 0o600)
            deadline = time.monotonic() + 10
            while True:
                try:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        return oauth['accessToken'] if _fresh(oauth, 0) else None
                    time.sleep(.05)
            raw, data, oauth = _read(path)
            if _fresh(oauth):
                return oauth['accessToken']
            refresh = oauth.get('refreshToken')
            scopes = oauth.get('scopes')
            if not isinstance(refresh, str) or not refresh or not isinstance(scopes, list):
                return oauth['accessToken'] if _fresh(oauth, 0) else None
            if not all(isinstance(scope, str) for scope in scopes):
                return None
            payload = {'grant_type': 'refresh_token', 'refresh_token': refresh,
                       'client_id': oauth.get('clientId') or CLIENT_ID, 'scope': ' '.join(scopes)}
            request = Request(TOKEN_URL, data=json.dumps(payload).encode(), headers={
                'Content-Type': 'application/json', 'Accept': 'application/json',
                'User-Agent': 'claude-code/2.1.303'})
            try:
                with opener.open(request, timeout=8) as response:
                    if response.url != TOKEN_URL:
                        raise ValueError('unexpected_refresh_destination')
                    result = json.loads(response.read(65537))
                access = result.get('access_token')
                expiry = result.get('expires_in')
                if (not isinstance(access, str) or not access or isinstance(expiry, bool)
                        or not isinstance(expiry, (int, float)) or not math.isfinite(expiry)
                        or not 0 < expiry <= 366 * 86400):
                    raise ValueError('invalid_refresh_response')
                replacement = dict(oauth, accessToken=access, expiresAt=int((time.time() + expiry) * 1000))
                rotated = result.get('refresh_token', refresh)
                if not isinstance(rotated, str) or not rotated:
                    raise ValueError('invalid_rotated_token')
                replacement['refreshToken'] = rotated
                if isinstance(result.get('scope'), str):
                    granted = result['scope'].split()
                    if 'user:profile' in scopes and 'user:profile' not in granted:
                        raise ValueError('profile_scope_missing_after_refresh')
                    replacement['scopes'] = granted
                data['claudeAiOauth'] = replacement
                if _save(path, data, raw):
                    return access
                _, _, latest = _read(path)
                return latest['accessToken'] if _fresh(latest, 0) else None
            except Exception:
                # Keep working credentials after a transient refresh failure.
                return oauth['accessToken'] if _fresh(oauth, 0) else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None
