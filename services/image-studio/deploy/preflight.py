import asyncio,json,os,sys
from dataclasses import asdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.runpod import RunPodClient

async def main():
    client=RunPodClient(os.environ['RUNPOD_API_KEY'])
    try:
        volume=await client.get_volume(os.environ['RUNPOD_VOLUME_ID'])
        quote=await client.quote(os.environ['RUNPOD_GPU_ID'],os.environ['RUNPOD_REGION'])
        print(json.dumps({'volume':volume,'quote':asdict(quote)},default=str))
    finally:await client.aclose()
asyncio.run(main())
