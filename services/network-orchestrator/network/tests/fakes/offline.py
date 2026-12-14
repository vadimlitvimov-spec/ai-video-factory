"""External boundaries for the dry run, keeping production state machines intact.

Owner 2026-10-12: no real publications or Telegram messages during the dry run.
Only fake mode commands and read-only system probes have answers. Attempts at
HTTP, sockets, other processes or real sleeps are recorded even if code catches
the exception. Production state machines and their private functions stay real.
"""
import contextlib
import fnmatch
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import time
import types
import urllib.request
from collections import namedtuple
from pathlib import Path
from unittest import mock

from network import common
from network.tests.fakes import modes


class Offline:
    def __init__(self):
        self.attempts = []
        self.commands = []
        self.stack = contextlib.ExitStack()

    def blocked(self, *args, **kwargs):
        self.attempts.append(repr(args)[:300])
        raise AssertionError('Сухой прогон попытался выйти за поддельные границы')

    def rates(self, *args, **kwargs):
        return [{'limit_id': 'codex', 'window': 'secondary', 'used_percent': 86,
                 'window_minutes': 10080,
                 'resets_at': common.at_msk('2026-10-20', '03:00').timestamp()}]

    def __enter__(self):
        self.module_names = set(sys.modules)
        codex = types.ModuleType('codex_run')
        codex.rate_limits = self.rates
        previous_codex = sys.modules.get('codex_run')
        sys.modules['codex_run'] = codex

        def restore_codex():
            if previous_codex is None:
                sys.modules.pop('codex_run', None)
            else:
                sys.modules['codex_run'] = previous_codex

        self.stack.callback(restore_codex)
        for target in ('socket.create_connection', 'socket.getaddrinfo',
                       'urllib.request.urlopen', 'urllib.request.OpenerDirector.open',
                       'subprocess.Popen', 'os.system', 'os.popen', 'time.sleep'):
            self.stack.enter_context(mock.patch(target, side_effect=self.blocked))
        for name in ('connect', 'connect_ex', 'sendto', 'sendmsg'):
            if hasattr(socket.socket, name):
                self.stack.enter_context(mock.patch.object(socket.socket, name, self.blocked))
        self.stack.enter_context(mock.patch('subprocess.run', side_effect=self.run))
        self.stack.enter_context(mock.patch('subprocess.check_output', side_effect=self.check_output))
        self.stack.enter_context(mock.patch('subprocess.check_call', side_effect=self.check_call))
        usage = namedtuple('DiskUsage', 'total used free')(100 * 1024**3, 90 * 1024**3, 10 * 1024**3)
        self.stack.enter_context(mock.patch('shutil.disk_usage', return_value=usage))
        disk = types.SimpleNamespace(f_frsize=4096, f_bsize=4096,
                                     f_blocks=100 * 1024**3 // 4096,
                                     f_bfree=10 * 1024**3 // 4096,
                                     f_bavail=10 * 1024**3 // 4096)
        self.stack.enter_context(mock.patch('os.statvfs', return_value=disk))
        return self

    def __exit__(self, *args):
        try:
            return self.stack.__exit__(*args)
        finally:
            # Newly imported production modules must not retain our fake bindings.
            added = set(sys.modules) - self.module_names
            for name in sorted(added, key=len, reverse=True):
                if not name.startswith('network.') or name.startswith('network.tests.'):
                    continue
                module = sys.modules.pop(name, None)
                parent_name, _, attribute = name.rpartition('.')
                parent = sys.modules.get(parent_name)
                if parent is not None and getattr(parent, attribute, None) is module:
                    delattr(parent, attribute)

    def systemctl(self, argv):
        units = modes.active_units()
        operation = argv[1] if len(argv) > 1 else ''
        if operation == 'is-active':
            name = argv[-1].removesuffix('.service') + '.service'
            active = name in units
            return (0 if active else 3), ('active\n' if active else 'inactive\n')
        if operation == 'list-units':
            patterns = [arg for arg in argv[2:] if arg.startswith(('carousel-', 'own-broll-'))] or ['*']
            selected = [name for name in units if any(fnmatch.fnmatch(name, p) for p in patterns)]
            return 0, ''.join(f'{name} loaded active running Поддельный заказ\n' for name in selected)
        if operation == 'show':
            name = next((a for a in argv[2:] if a.startswith(('carousel-', 'own-broll-'))), '')
            active = name.removesuffix('.service') + '.service' in units
            state = 'active' if active else 'inactive'
            return 0, state + '\n' if '--value' in argv else f'ActiveState={state}\nSubState=running\n'
        return self.blocked(argv)

    def run(self, args, **kwargs):
        if kwargs.get('shell') or isinstance(args, (str, bytes)):
            return self.blocked(args)
        argv = [str(a) for a in args]
        self.commands.append(argv)
        if not argv:
            return self.blocked(argv)
        executable = Path(argv[0]).name
        code, stderr = 0, ''
        if argv[0] in (str(common.CAROUSEL_BIN), str(common.OBR_BIN)):
            mode = 'carousel' if argv[0] == str(common.CAROUSEL_BIN) else 'own-broll'
            text = kwargs.get('input') or ''
            if isinstance(text, bytes):
                text = text.decode('utf-8')
            environment = kwargs.get('env')
            try:
                with (mock.patch.dict(os.environ, environment, clear=True)
                      if environment is not None else contextlib.nullcontext()):
                    common.reload()
                    value = modes.execute(mode, argv[1:], text)
                stdout = json.dumps(value, ensure_ascii=False) + '\n'
            except (ValueError, OSError, SystemExit) as error:
                code, stdout = 1, json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False)
            finally:
                common.reload()
        elif executable == 'systemctl':
            code, stdout = self.systemctl(argv)
        elif executable == 'df':
            unit = 1 if any(a.startswith('-B') and a[2:] == '1' for a in argv) else 1024
            values = [str(n * 1024**3 // unit) for n in (100, 90, 10)]
            if any('G' in a for a in argv[1:] if a.startswith('-')):
                values = ['100G', '90G', '10G']
            if '--output=size,avail,pcent' in argv:
                stdout = '1B-blocks Avail Use%\n' + values[0] + ' ' + values[2] + ' 90%\n'
            else:
                stdout = 'Filesystem 1K-blocks Used Available Use% Mounted on\n'
                stdout += 'fake ' + ' '.join(values) + ' 90% /srv\n'
        elif (executable in ('runuser', 'python', 'python3') or executable.startswith('python3.')) and (
                'rate_limits' in shlex.join(argv)):
            stdout = json.dumps(self.rates()) + '\n'
        else:
            return self.blocked(argv)
        if not (kwargs.get('text') or kwargs.get('encoding') or kwargs.get('universal_newlines')):
            stdout, stderr = stdout.encode('utf-8'), stderr.encode('utf-8')
        result = subprocess.CompletedProcess(args, code, stdout, stderr)
        if kwargs.get('check') and code:
            raise subprocess.CalledProcessError(code, args, output=stdout, stderr=stderr)
        return result

    def check_output(self, args, **kwargs):
        kwargs.update(check=True, stdout=subprocess.PIPE)
        return self.run(args, **kwargs).stdout

    def check_call(self, args, **kwargs):
        kwargs['check'] = True
        return self.run(args, **kwargs).returncode
