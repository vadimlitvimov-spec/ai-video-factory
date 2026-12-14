"""Run with sudo; token arrives on stdin, never argv/logs. No API mutation."""
import grp
import json
import os
import secrets
import sys
from pathlib import Path

token=sys.stdin.read().strip()
if not token or '\n' in token or not token.isascii(): raise SystemExit('Invalid token input')
path=Path('/etc/video-factory-images/env')
previous={}
if path.exists():
    for line in path.read_text().splitlines():
        if '=' in line and not line.startswith('#'):
            key,value=line.split('=',1)
            if value.startswith('"') and value.endswith('"'):
                value=value[1:-1]
            previous[key]=value
pins=json.loads((Path(__file__).parent/'pins.json').read_text())
previous.update(RUNPOD_API_KEY=token,RUNPOD_VOLUME_ID='vwowh4f872',RUNPOD_REGION='EU-RO-1',
    RUNPOD_GPU_ID='NVIDIA GeForce RTX 5090',RUNPOD_IMAGE=pins['image'],GPU_HOURLY_LIMIT='1.19',
    GPU_COMPUTE_BUDGET='8',GPU_SPENDING_ENABLED='true',GPU_MAX_RUNTIME='7200',
    GPU_STARTUP_TIMEOUT='1800',GPU_JOB_TIMEOUT='900')
previous.pop('GPU_IDLE_TIMEOUT',None)
previous.setdefault('COMFY_GATEWAY_TOKEN',secrets.token_hex(32))
# systemd EnvironmentFile supports quoted values. Values here never contain a quote or newline.
if any('"' in value or '\n' in value for value in previous.values()): raise SystemExit('Unsupported existing environment quoting')
temporary=path.with_suffix('.new')
temporary.write_text(''.join(key+'="'+value+'"\n' for key,value in previous.items()))
os.chmod(temporary,0o640); os.chown(temporary,0,grp.getgrnam('imagegen').gr_gid)
temporary.replace(path)
print('Section server configuration installed; credentials hidden')
