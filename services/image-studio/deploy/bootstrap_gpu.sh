#!/usr/bin/env bash
# The network volume is mounted at /workspace. No secrets are written to it.
set -euo pipefail
umask 077
export IMAGEGEN_ROOT="${IMAGEGEN_ROOT:-/workspace/imagegen}"
mkdir -p "$IMAGEGEN_ROOT"
exec > >(tee -a "$IMAGEGEN_ROOT/bootstrap.log") 2>&1
echo "Image generation environment: starting"
python - <<'PY'
import base64, json, os
from pathlib import Path
root = Path(os.environ['IMAGEGEN_ROOT'])
bundle = json.loads(base64.b64decode(os.environ.pop('IMAGEGEN_BUNDLE_B64'), validate=True))
if set(bundle) != {'gpu_gateway.py', 'pins.json', 'watchdog.py'}:
    raise SystemExit('Invalid deployment bundle')
for name, source in bundle.items():
    if not isinstance(source, str) or len(source) > 300000:
        raise SystemExit('Invalid deployment file')
    temporary = root / (name + '.new')
    temporary.write_text(source, encoding='utf-8')
    temporary.replace(root / name)
PY
unset IMAGEGEN_BUNDLE_B64
python "$IMAGEGEN_ROOT/watchdog.py" &
WATCHDOG_PID=$!
COMFY_PID=""
GATEWAY_PID=""
cleanup() {
  status=$?
  trap - EXIT INT TERM
  if [ -n "$COMFY_PID" ]; then kill "$COMFY_PID" 2>/dev/null || true; fi
  if [ -n "$GATEWAY_PID" ]; then kill "$GATEWAY_PID" 2>/dev/null || true; fi
  if [ "$status" -ne 0 ]; then
    echo "Generation environment failed; deadline watchdog remains active"
    printf '%s' 'failed' > "$IMAGEGEN_ROOT/bootstrap.status"
  fi
  # Do not terminate the independent budget watchdog when setup or ComfyUI fails.
  # It must survive until the control server or its own hard deadline deletes the Pod.
  wait "$WATCHDOG_PID" 2>/dev/null || true
  exit "$status"
}
trap cleanup EXIT INT TERM
printf '%s' 'starting' > "$IMAGEGEN_ROOT/bootstrap.status"

if ! command -v git >/dev/null 2>&1; then
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends git ca-certificates
fi

python - <<'PY'
import json, os, re, subprocess, sys
from pathlib import Path
root = Path(os.environ['IMAGEGEN_ROOT'])
pins = json.loads((root/'pins.json').read_text())
for key, location in [('comfyui',root/'ComfyUI'), ('hunyuan3',root/'ComfyUI/custom_nodes/ComfyUI-HunyuanImage3')]:
    entry = pins[key]
    if not (location/'.git').is_dir():
        if location.exists() and any(location.iterdir()):
            raise SystemExit(f'Unexpected nonempty component directory: {key}')
        subprocess.run(['git','init',str(location)],check=True)
        subprocess.run(['git','-C',str(location),'remote','add','origin',entry['repository']],check=True)
    current = subprocess.run(['git','-C',str(location),'rev-parse','HEAD'],capture_output=True,text=True)
    if current.stdout.strip() != entry['commit']:
        subprocess.run(['git','-C',str(location),'fetch','--depth','1','origin',entry['commit']],check=True)
        subprocess.run(['git','-C',str(location),'checkout','--detach',entry['commit']],check=True)
(root/'requirements-pinned.txt').write_text('\n'.join(pins['python_packages'])+'\n')
lock = pins.get('dependency_lock')
lock_path = root/'requirements-lock.txt'
if lock is not None:
    if not isinstance(lock,dict) or lock.get('schema') != 1 or lock.get('image') != pins['image'] or lock.get('python') != f'{sys.version_info.major}.{sys.version_info.minor}':
        raise SystemExit('Dependency lock does not match the pinned image/Python')
    locked = lock.get('requirements')
    if not isinstance(locked,list) or not 10 <= len(locked) <= 1000 or any(not isinstance(line,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*==[A-Za-z0-9][A-Za-z0-9.!+_-]*',line) for line in locked):
        raise SystemExit('Invalid dependency lock')
    lock_path.write_text('\n'.join(locked)+'\n')
else:
    lock_path.unlink(missing_ok=True)
PY

if [ ! -x "$IMAGEGEN_ROOT/venv/bin/python" ]; then
  python -m venv --system-site-packages "$IMAGEGEN_ROOT/venv"
fi
PYTHON="$IMAGEGEN_ROOT/venv/bin/python"
SIGNATURE=$(python - <<'PY'
import hashlib, os
import json, sys
from pathlib import Path
root=Path(os.environ['IMAGEGEN_ROOT'])
pins=json.loads((root/'pins.json').read_text())
spec={'image':pins['image'],'python':f'{sys.version_info.major}.{sys.version_info.minor}',
      'requirements':pins['python_packages'],'comfy_requirements':(root/'ComfyUI/requirements.txt').read_text()}
print(hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest())
PY
)
cat > "$IMAGEGEN_ROOT/check_environment.py" <<'PY'
# A newly captured transitive lock is metadata, not a reason to reinstall a
# healthy persistent venv. Check actual versions before migrating old markers.
import importlib.metadata, json, os, re, sys
from pathlib import Path
from packaging.requirements import Requirement
root=Path(os.environ['IMAGEGEN_ROOT'])
marker=root/'environment.ready'
if '--require-ready' in sys.argv and (not marker.is_file() or not re.fullmatch(r'[a-f0-9]{64}',marker.read_text().strip())):
    print('0')
    raise SystemExit(0)
pins=json.loads((root/'pins.json').read_text())
requirements=pins['python_packages']+(root/'ComfyUI/requirements.txt').read_text().splitlines()
requirements+=pins.get('dependency_lock',{}).get('requirements',[])
valid=True
for line in requirements:
    line=line.strip()
    if not line or line.startswith('#'):
        continue
    requirement=Requirement(line)
    if requirement.marker and not requirement.marker.evaluate():
        continue
    try:
        version=importlib.metadata.version(requirement.name)
        if requirement.specifier and not requirement.specifier.contains(version,prereleases=True):
            valid=False
            print(f'Dependency version needs repair: {requirement.name}',file=sys.stderr)
    except importlib.metadata.PackageNotFoundError:
        valid=False
        print(f'Missing runtime dependency: {requirement.name}',file=sys.stderr)
print('1' if valid else '0')
PY
ENVIRONMENT_OK=$("$PYTHON" "$IMAGEGEN_ROOT/check_environment.py" --require-ready)
if [ "$ENVIRONMENT_OK" != "1" ]; then
  echo "Installing pinned runtime dependencies"
  rm -f "$IMAGEGEN_ROOT/environment.ready"
  PIP_LOCK=()
  if [ -s "$IMAGEGEN_ROOT/requirements-lock.txt" ]; then
    PIP_LOCK=(-c "$IMAGEGEN_ROOT/requirements-lock.txt")
  fi
  "$PYTHON" -m pip install --disable-pip-version-check 'pip==25.2'
  "$PYTHON" -m pip install --disable-pip-version-check "${PIP_LOCK[@]}" -r "$IMAGEGEN_ROOT/requirements-pinned.txt" -r "$IMAGEGEN_ROOT/ComfyUI/requirements.txt"
  if [ "$("$PYTHON" "$IMAGEGEN_ROOT/check_environment.py")" != "1" ]; then
    echo "Installed environment does not match the pinned dependencies"
    exit 1
  fi
  "$PYTHON" -m pip freeze > "$IMAGEGEN_ROOT/environment.freeze.txt.new"
  mv "$IMAGEGEN_ROOT/environment.freeze.txt.new" "$IMAGEGEN_ROOT/environment.freeze.txt"
else
  echo "Persistent runtime ready: dependency versions match; installation skipped"
fi
printf '%s' "$SIGNATURE" > "$IMAGEGEN_ROOT/environment.ready"

"$PYTHON" - <<'PY'
import torch
if not torch.cuda.is_available():
    raise SystemExit('CUDA GPU is not available')
if tuple(int(x) for x in torch.version.cuda.split('.')[:2]) < (12,8):
    raise SystemExit('CUDA 12.8 or newer is required')
major, minor = torch.cuda.get_device_capability()
if major >= 12 and not any(x.startswith('sm_120') for x in torch.cuda.get_arch_list()):
    raise SystemExit('This runtime does not include Blackwell kernels')
# Force a kernel launch before announcing availability.
x = torch.ones((16,16), device='cuda')
assert (x @ x).sum().item() == 4096
torch.cuda.synchronize()
print('CUDA runtime verified:', torch.__version__, torch.version.cuda, torch.cuda.get_device_name())
PY

echo "Verifying persistent models"
"$PYTHON" - <<'PY'
import concurrent.futures, hashlib, json, os, time, urllib.request
from pathlib import Path
root = Path(os.environ['IMAGEGEN_ROOT'])
pins = json.loads((root/'pins.json').read_text())
models = root/'ComfyUI/models'

def fetch(item):
    target = models/item['destination']
    target.parent.mkdir(parents=True,exist_ok=True)
    receipt = target.with_suffix(target.suffix+'.verified.json')
    if target.exists() and receipt.exists():
        try:
            state=json.loads(receipt.read_text())
            stat=target.stat()
            if state == {'sha256':item['sha256'],'size':stat.st_size,'mtime_ns':stat.st_mtime_ns} and stat.st_size == item['bytes']:
                print('Persistent model ready:',item['name'],flush=True)
                return
        except (ValueError,OSError):
            pass
    def digest(path):
        result=hashlib.sha256()
        with path.open('rb') as file:
            for chunk in iter(lambda:file.read(8*1024*1024),b''):
                result.update(chunk)
        return result.hexdigest()
    if target.exists() and target.stat().st_size == item['bytes'] and digest(target)==item['sha256']:
        pass
    else:
        partial=target.with_suffix(target.suffix+'.part')
        url=f"https://huggingface.co/{item['repository']}/resolve/{item['revision']}/{item['file']}"
        for attempt in range(5):
            try:
                offset=partial.stat().st_size if partial.exists() else 0
                if offset > item['bytes']:
                    partial.unlink()
                    offset=0
                if offset < item['bytes']:
                    request=urllib.request.Request(url,headers={'Range':f'bytes={offset}-'} if offset else {})
                    with urllib.request.urlopen(request,timeout=90) as response:
                        append=offset > 0 and response.status==206
                        with partial.open('ab' if append else 'wb') as output:
                            for chunk in iter(lambda:response.read(4*1024*1024),b''):
                                output.write(chunk)
                                if output.tell() > item['bytes']:
                                    raise ValueError('Model download exceeds expected size')
                if partial.stat().st_size != item['bytes'] or digest(partial) != item['sha256']:
                    partial.unlink(missing_ok=True)
                    raise ValueError('Model checksum mismatch')
                partial.replace(target)
                break
            except Exception as exc:
                if attempt==4:
                    raise RuntimeError(f"Model download failed: {item['name']}") from exc
                time.sleep(min(2**attempt,16))
    stat=target.stat()
    receipt.write_text(json.dumps({'sha256':item['sha256'],'size':stat.st_size,'mtime_ns':stat.st_mtime_ns}))
    print('Verified model:',item['name'],flush=True)

with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    list(pool.map(fetch,pins['models']))
PY

mkdir -p "$IMAGEGEN_ROOT/inputs" "$IMAGEGEN_ROOT/outputs" "$IMAGEGEN_ROOT/user"
echo "Starting protected generation engine"
cd "$IMAGEGEN_ROOT/ComfyUI"
"$PYTHON" main.py --listen 127.0.0.1 --port 8189 --disable-auto-launch \
  --input-directory "$IMAGEGEN_ROOT/inputs" --output-directory "$IMAGEGEN_ROOT/outputs" \
  --user-directory "$IMAGEGEN_ROOT/user" --preview-method none \
  > "$IMAGEGEN_ROOT/comfyui.log" 2>&1 &
COMFY_PID=$!
cd "$IMAGEGEN_ROOT"
"$PYTHON" -m uvicorn gpu_gateway:app --host 0.0.0.0 --port 8188 --no-access-log &
GATEWAY_PID=$!
printf '%s' 'running' > "$IMAGEGEN_ROOT/bootstrap.status"
wait -n "$COMFY_PID" "$GATEWAY_PID"
exit 1
