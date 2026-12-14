"""Read-only protected runtime receipt; never prints credentials or URLs."""
import asyncio
import json
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from app.settings import Settings
from app.store import Store


async def main():
    cfg=Settings()
    gpu=Store(cfg.data).get('gpu',{})
    if not gpu.get('pod_id'):
        raise SystemExit('No running GPU')
    base=f'https://{gpu["pod_id"]}-8188.proxy.runpod.net'
    async with httpx.AsyncClient(timeout=30,follow_redirects=False) as client:
        public=await client.get(base+'/health')
        if public.status_code not in (401,403):
            raise SystemExit('Gateway authentication check did not pass')
        response=await client.get(base+'/runtime',headers={'Authorization':'Bearer '+cfg.gateway_token})
        response.raise_for_status()
        snapshot=response.json()
    target=cfg.data/'runtime'/'gpu-runtime.json'
    target.write_text(json.dumps(snapshot,indent=2),encoding='utf-8')
    os.chmod(target,0o600)
    print(json.dumps({'authentication_required':True,'bootstrap_status':snapshot.get('bootstrap_status'),
        'versions':snapshot.get('versions'),'models_verified':all(m.get('receipt_matches_file') for m in snapshot.get('models',[])),
        'freeze_omitted_line_count':snapshot.get('freeze_omitted_line_count'),
        'snapshot_saved':str(target)}))


if __name__=='__main__':asyncio.run(main())
