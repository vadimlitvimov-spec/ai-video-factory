"""Enable the owner-approved video pilot after its media checks succeed. Run as root."""
import datetime
import json
import os
from pathlib import Path
import pwd
import sys

sys.path.insert(0, '/opt/video-factory-compute')
from bridge_store import Store

root = Path('/srv/video-factory/projects/compute-pilot-20261020')
qa = json.loads((root/'full-final-qa.json').read_text())
face = json.loads((root/'full-face-result.json').read_text())
assert qa['source_files_unchanged'] and qa['media']['audio'] and qa['narration_correlation'] > .98
assert face['device'] == 'cuda' and face['frames'] >= 1000 and face['bounded_frame_buffer']
owner = pwd.getpwnam('factory')
assert os.geteuid() == 0, 'run activation as root'
os.setegid(owner.pw_gid)
os.seteuid(owner.pw_uid)
store = None
try:
    store = Store('/srv/video-factory/compute-bridge')
    assert not list(store.db.execute("SELECT id FROM jobs WHERE state IN ('queued','claimed','uploaded')")), 'queue busy'
    assert all(store.available(kind) for kind in ['face', 'smooth', 'hyperframes']), 'worker offline'
finally:
    if store is not None:
        store.db.close()
    os.seteuid(0)
    os.setegid(0)

config_path = Path('/etc/video-factory-compute.json')
old = json.loads(config_path.read_text())
assert old['scope_prefixes'] == [str(root)+'/'], 'config changed; inspect before updating'
config = dict(old, scope_prefixes=[str(root)+'/', '/srv/video-factory/projects/own-broll-mode/jobs/'])
staged = config_path.with_suffix('.json.staged')
staged.write_text(json.dumps(config, indent=2)+'\n')
staged.chmod(0o644)
os.replace(staged, config_path)
evidence = {'activated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'before': old, 'after': config, 'voice_regeneration': False, 'new_server_purchased': False}
destination = root/'pilot-activation.json'
destination.write_text(json.dumps(evidence, indent=2)+'\n')
os.chown(destination, owner.pw_uid, owner.pw_gid)
print(json.dumps(evidence), flush=True)
