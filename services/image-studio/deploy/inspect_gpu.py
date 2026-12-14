"""Read-only diagnostics with explicit credential redaction."""
import asyncio,json,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from app.settings import Settings
from app.store import Store
from app.runpod import RunPodClient

async def main():
    cfg=Settings(); state=Store(cfg.data).get('gpu',{}); pod_id=state.get('pod_id')
    print(json.dumps({k:v for k,v in state.items()},ensure_ascii=False))
    if not pod_id:return
    rp=RunPodClient(cfg.api_key)
    try:
        pod=await rp.get_pod(pod_id)
        print(json.dumps({k:v for k,v in (pod or {}).items() if k in ('id','status','cost','gpu','image','mounts','lastStatusChange')},ensure_ascii=False))
        async with httpx.AsyncClient(timeout=8) as client:
            try:
                async with client.stream('GET',f'https://api.runpod.io/v2/pods/{pod_id}/logs',params={'tail':35},headers={'Authorization':'Bearer '+cfg.api_key}) as response:
                    print('Log stream HTTP',response.status_code,flush=True)
                    count=0
                    async for line in response.aiter_lines():
                        if line.startswith('data:'):
                            record=json.loads(line[5:]); text=record.get('line','')
                            for secret in (cfg.api_key,cfg.gateway_token):text=text.replace(secret,'[REDACTED]')
                            print(str(record.get('source',''))+': '+text[:1500],flush=True);count+=1
                            if count>=35:break
            except httpx.HTTPError:pass
            try:
                r=await client.get(f'https://{pod_id}-8188.proxy.runpod.net/health',headers={'Authorization':'Bearer '+cfg.gateway_token})
                print('Gateway',r.status_code,r.text[:500])
            except httpx.HTTPError:print('Gateway unavailable during startup')
    finally:await rp.aclose()
asyncio.run(main())
