"""Local and container launchers. No shell expansion, systemd or publishing timers."""
import contextlib
import fcntl
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from runtime_env import CORE, NETWORK, ROOT, SERVICES, setup

PY = sys.executable
SCRIPTS = ROOT / 'scripts'
DATA = Path('/srv/video-factory')
PRIVATE = Path('/var/lib/video-factory')


def prepare():
    """Initialize empty volumes and user-owned directories without resetting user data."""
    from controlroom.production_setup import install_workspaces
    install_workspaces()
    projects = DATA / 'projects'
    net_data = Path(os.getenv('NET_DATA', DATA / 'network'))
    own = Path(os.getenv('OWN_BROLL_ROOT', projects / 'own-broll-mode'))
    for base, children in [
        (DATA, 'backups compute-bridge studio-graphics kinetic-studio skill-studio'),
        (net_data, 'state plans releases logs control'),
        (projects, 'factory-jobs donor-scout/feed voice-bridge stage5'),
        (own, 'inbox/tmp inbox/new jobs queue writer-rag panel responses'),
        (projects / 'carousel-mode', 'inbox/tmp inbox/new jobs photo-packs responses'),
        (PRIVATE, 'writer-rag heygen codex-own-broll claude-own-broll agy-acc-1'),
    ]:
        for directory in children.split():
            (base / directory).mkdir(exist_ok=True, parents=True)
    for path in (os.getenv('NET_SECRETS', PRIVATE / 'network-secrets'),
                 os.getenv('IMAGES_DATA', '/var/lib/video-factory-images')):
        Path(path).mkdir(exist_ok=True, parents=True, mode=0o700)
    for name in ('venv', 'align-venv'):
        link = projects / 'stage5' / name
        if not link.exists() and not link.is_symlink():
            link.symlink_to('/opt/video-factory/venv', target_is_directory=True)
    token = Path(os.getenv('FACTORY_TOKEN_FILE', PRIVATE / 'control-plane.token'))
    if not token.exists():
        token.parent.mkdir(parents=True, exist_ok=True)
        with token.open('x') as out:
            out.write(secrets.token_urlsafe(36) + '\n')
    for service in ('broll-engine', 'carousel-studio'):
        code = SERVICES / service
        for template in (code / 'config').glob('*.example.json'):
            target = code / template.name.replace('.example.json', '.json')
            # In Docker the symlinks are baked into the image, the targets live on a volume.
            if target.is_symlink():
                target = target.resolve()
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as out:
                    out.write(template.read_bytes())
    if not (net_data / 'accounts.json').is_file():
        subprocess.run([PY, NETWORK / 'bin/net', 'accounts', 'init-pilot'], check=True)
    if os.getenv('AUTO_DOWNLOAD_RAG_MODEL', '').lower() in ('true', '1'):
        subprocess.run([SCRIPTS / 'download-rag-model.sh'], check=True)


def login(route='#/own-broll'):
    from controlroom.auth import issue_ticket
    from factory.store import Store
    host = os.getenv('VF_PUBLIC_HOST', '127.0.0.1')
    port = os.getenv('VF_PUBLIC_PORT') or os.getenv('VF_STUDIO_PORT', '8879')
    print(f'http://{host}:{port}/#ticket={issue_ticket(Store())}&next={route}')


def services():
    for name, directory, module, port, path in [
        ('studio', CORE, 'controlroom.api', os.getenv('VF_STUDIO_PORT', '8879'), '/health'),
        ('control-plane', CORE, 'factory.api', os.getenv('VF_API_PORT', '8877'), '/health'),
        ('health', CORE, 'app.health', os.getenv('VF_HEALTH_PORT', '8765'), '/health'),
        ('image-studio', SERVICES / 'image-studio', 'app.main', '8895', '/api/images/health'),
    ]:
        host = os.getenv('VF_BIND_HOST', '127.0.0.1') if name == 'studio' else '127.0.0.1'
        yield name, directory, [PY, '-m', 'uvicorn', module + ':app', '--host', host,
                                '--port', port, '--no-access-log', '--no-proxy-headers'], f'http://127.0.0.1:{port}{path}'
    if os.getenv('VF_START_WORKER') == '1':
        yield 'worker', CORE, [PY, '-m', 'factory.worker', '--name', 'local-1'], None


def identity(pid):
    """Check OS process start time as well as PID, so stale pid files are harmless."""
    try:
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        if fields[0] != 'Z':
            return f'{pid} {fields[19]}'
    except (OSError, IndexError):
        pass
    return None


def tracked(record):
    if record.is_file():
        value = record.read_text().strip()
        pid = value.partition(' ')[0]
        if pid.isdigit() and int(pid) > 1 and value == identity(pid):
            return int(pid)
    return None


def stop(records):
    for record in records:
        pid = tracked(record)
        if pid:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGTERM)
    end = time.monotonic() + 15
    for record in records:
        while tracked(record) and time.monotonic() < end:
            time.sleep(.15)
        if tracked(record):
            print(f'{record.stem} is still stopping. See its log.', file=sys.stderr)
        else:
            record.unlink(missing_ok=True)


def healthy(url):
    if url is None:
        return True
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=2) as response:
            data = json.load(response)
            return data.get('ok') or data.get('status') == 'ok'
    except (ValueError, OSError):
        return False


def doctor():
    """Report concrete local readiness. No keys or paid access are needed."""
    failed = []

    def check(label, result):
        if not result:
            failed.append(label)
        print('[OK]' if result else '[FAIL]', label)

    for binary in ('node', 'npm', 'ffmpeg', 'ffprobe', 'espeak-ng', 'psql', 'yt-dlp'):
        check(binary, shutil.which(binary))
    check('DejaVu Sans', Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf').is_file())
    check('Panel build', (CORE / 'app/controlroom/web-next/index.html').is_file())
    check('Network package', (NETWORK / 'network/cli.py').is_file())
    from controlroom.production_setup import diagnostics
    for label, ok in diagnostics():
        check(label, ok)
    try:
        from factory.store import Store
        import python_multipart
        import controlroom.api
        with Store().tx() as conn:
            conn.execute('SELECT 1 FROM studio_sessions LIMIT 1')
    except Exception as exc:
        check('Panel modules and PostgreSQL schema (' + type(exc).__name__ + ')', False)
    else:
        check('Panel modules and PostgreSQL schema', True)
    for name, _, _, url in services():
        if url:
            check(f'{name} {url}', healthy(url))
    own = Path(os.getenv('OWN_BROLL_ROOT', DATA / 'projects/own-broll-mode'))
    for path in (own / 'inbox/tmp', own / 'inbox/new', own / 'jobs',
                 Path(os.getenv('NET_SECRETS', PRIVATE / 'network-secrets'))):
        check(str(path), path.is_dir() and os.access(path, os.W_OK))
    model = Path(os.getenv('RAG_MODEL_DIR', PRIVATE / 'writer-rag'))
    if not all((model / name).is_file() for name in ('model.onnx', 'tokenizer.json')):
        print('[optional] MiniLM: ./scripts/download-rag-model.sh')
    for name in ('GEMINI_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY',
                 'ELEVENLABS_API_KEY', 'HEYGEN_API_KEY', 'RUNPOD_API_KEY'):
        if not os.getenv(name):
            print('[optional]', name, 'not configured')
    print('Local mode:', os.getenv('VF_LOCAL_MODE'), 'Network dry run:', os.getenv('NET_DRY_RUN'))
    if failed:
        raise SystemExit(f'{len(failed)} check(s) failed.')


def start(folder, foreground):
    ready = folder / 'ready'
    ready.unlink(missing_ok=True)
    prepare()
    subprocess.run([PY, SCRIPTS / 'init-db.py', '--wait', '60'], check=True)
    if os.getenv('VF_START_DISPATCH') == '1':
        print('System dispatcher requires a separate privileged systemd installation. See SETUP.md.')
    if not (CORE / 'app/controlroom/web-next/index.html').is_file():
        raise SystemExit('Missing panel build. Run the installer first.')
    processes = {}
    checks = {}
    try:
        for name, directory, args, url in services():
            record = folder / f'{name}.pid'
            if not tracked(record):
                with (folder / f'{name}.log').open('ab') as log:
                    p = subprocess.Popen(args, cwd=directory, stdin=subprocess.DEVNULL,
                                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                processes[record] = p
                record.write_text(identity(p.pid) or '')
            checks[record] = url
        deadline = time.monotonic() + 60
        pending = checks.copy()
        while pending:
            for record, url in list(pending.items()):
                if not tracked(record) or time.monotonic() > deadline:
                    raise SystemExit(f'Startup failed: check {record.with_suffix(".log")}')
                if healthy(url):
                    del pending[record]
            if pending:
                time.sleep(.5)
        if not all(map(tracked, checks)):
            raise SystemExit(f'A process exited. Check logs in {folder}.')
        print(f'AI Video Factory is ready. Logs: {folder}', flush=True)
        if not foreground:
            login()
            return
        ready.touch()
        print('Use vf-login to get a private login link.', flush=True)
        while True:
            for record, child in processes.items():
                if child.poll() is not None:
                    raise SystemExit(f'{record.stem} exited. Check {record.with_suffix(".log")}')
            time.sleep(1)
    except BaseException:
        ready.unlink(missing_ok=True)
        stop(list(processes))
        raise


def main():
    os.umask(0o077)
    setup()
    command, *args = sys.argv[1:]
    if command == 'login':
        login(*args)
        return
    if command == 'net':
        os.execv(PY, [PY, str(NETWORK / 'bin/net'), *args])
    if command == 'prepare':
        prepare()
        return
    if command == 'doctor':
        doctor()
        return
    if command == 'start' and args == ['--foreground']:
        command = 'serve'
    if command not in ('start', 'stop', 'serve'):
        raise SystemExit('Expected start, stop, serve, prepare, login or net.')
    folder = Path(os.getenv('VF_RUN_DIR', ROOT / '.run'))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if command == 'serve':
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with (folder / 'launcher.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if command == 'stop':
            stop(list(folder.glob('*.pid')))
        else:
            start(folder, command == 'serve')


if __name__ == '__main__':
    main()
