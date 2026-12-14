"""Read-only provider/container startup evidence for exactly one known Pod.

Run with the isolated service's server environment loaded. No mutation route,
database writes, raw provider object, environment, or unfiltered log is emitted.
"""
import argparse
import asyncio
import hashlib
import json
import os
import re
import time

import httpx


def emit(event, **data):
    print(json.dumps({'event': event, 'at': time.time(), **data}), flush=True)


def log_evidence(record):
    """Reduce untrusted logs to a fixed vocabulary; never print their contents."""
    line = str(record.get('line', ''))
    lower = line.lower()
    rules = (
        ('image_fetching', r'still fetching image|pulling image|pulling from|download complete|downloading'),
        ('image_extracting', r'extracting|pull complete'),
        ('container_create', r'create container|creating container|created container'),
        ('container_start', r'start container|starting container|started container'),
        ('container_stop', r'stop container|stopping container|exited'),
        ('cached_model_ready', r'persistent model ready'),
        ('dependencies', r'collecting |installing collected packages|requirement already satisfied'),
        ('comfy_start', r'starting server|comfyui version|starting comfy'),
        ('gateway_start', r'uvicorn running|application startup complete'),
        ('failure', r'error|traceback|exception|failed|no space|oom|out of memory'),
    )
    stages = [name for name, pattern in rules if re.search(pattern, lower)]
    error_terms = [term for term in ('no space left', 'out of memory', 'permission denied',
                   'connection refused', 'timed out', 'image pull', 'not found',
                   'unauthorized', 'manifest unknown', 'runtimeerror', 'traceback') if term in lower]
    progress = re.findall(r'\b\d+(?:\.\d+)?\s?(?:GiB|MiB|GB|MB|kB|%)', line)[:8]
    source = record.get('source') if record.get('source') in ('system', 'container') else 'other'
    ts = str(record.get('ts', ''))
    if not re.fullmatch(r'[0-9TZ:+.\- ]{0,40}', ts):
        ts = None
    return {'source': source, 'timestamp': ts, 'stages': stages or ['unclassified'],
            'error_terms': error_terms, 'progress': progress,
            'line_sha256': hashlib.sha256(line.encode()).hexdigest()[:16]}


async def provider_state(client, pod_id, headers):
    started = time.monotonic()
    try:
        response = await client.get(f'https://api.runpod.io/v2/pods/{pod_id}', headers=headers)
        event = {'http_status': response.status_code, 'elapsed_seconds': round(time.monotonic()-started, 2)}
        if response.status_code == 200:
            pod = response.json()
            event['pod'] = {key: pod.get(key) for key in ('id', 'status', 'cost', 'createdAt', 'lastStatusChange')}
        emit('rest_v2', **event)
    except Exception as error:
        emit('rest_v2_error', kind=type(error).__name__)


async def runtime_state(client, pod_id, headers):
    query = '''query Diagnostic($input: PodFilter) { pod(input: $input) {
      id desiredStatus lastStatusChange createdAt
      runtime { uptimeInSeconds gpus { gpuUtilPercent memoryUtilPercent }
        container { cpuPercent memoryPercent } }
    }}'''
    try:
        response = await client.post('https://api.runpod.io/graphql', headers=headers,
            json={'query': query, 'variables': {'input': {'podId': pod_id}}})
        event = {'http_status': response.status_code}
        if response.status_code == 200:
            payload = response.json()
            event['graphql_error_count'] = len(payload.get('errors', []))
            pod = payload.get('data', {}).get('pod')
            if pod:
                # The query requests no command, env, credentials, registry, ports or IPs.
                event['pod'] = pod
                event['runtime_present'] = pod.get('runtime') is not None
        emit('graphql_runtime', **event)
    except Exception as error:
        emit('graphql_runtime_error', kind=type(error).__name__)


async def log_snapshot(client, pod_id, headers, seconds, source):
    headers = {**headers, 'Accept': 'text/event-stream'}
    received_headers = False
    count = 0
    started = time.monotonic()
    params = {'tail': 80}
    if source != 'both':
        params['source'] = source
    try:
        async with asyncio.timeout(seconds):
            async with client.stream('GET', f'https://api.runpod.io/v2/pods/{pod_id}/logs',
                                     params=params, headers=headers) as response:
                received_headers = True
                emit('logs_headers', source=source, http_status=response.status_code,
                     elapsed_seconds=round(time.monotonic()-started, 2))
                if response.status_code != 200:
                    return
                async for line in response.aiter_lines():
                    if line.startswith('data:') and len(line) < 1024*1024:
                        try:
                            record = json.loads(line[5:])
                        except ValueError:
                            continue
                        if not isinstance(record, dict):
                            continue
                        emit('log_evidence', **log_evidence(record))
                        count += 1
                        if count >= 80:
                            break
    except (httpx.HTTPError, TimeoutError) as error:
        emit('logs_ended', source=source, kind=type(error).__name__, received_headers=received_headers,
             line_count=count, elapsed_seconds=round(time.monotonic()-started, 2),
             interpretation='No headers can mean no matching logs yet; it does not prove a network failure.')


async def gateway_state(client, pod_id):
    try:
        response = await client.get(f'https://{pod_id}-8188.proxy.runpod.net/health',
                  headers={'Authorization': 'Bearer '+os.environ['COMFY_GATEWAY_TOKEN']})
        event = {'http_status': response.status_code}
        if response.status_code == 200:
            payload = response.json()
            event['health'] = {key: payload.get(key) for key in ('ready', 'comfy', 'status') if key in payload}
        emit('gateway', **event)
    except Exception as error:
        emit('gateway_error', kind=type(error).__name__)


async def main(args):
    if not re.fullmatch('[a-z0-9]{8,30}', args.pod_id):
        raise SystemExit('Invalid Pod id')
    headers = {'Authorization': 'Bearer '+os.environ['RUNPOD_API_KEY']}
    async with httpx.AsyncClient(timeout=httpx.Timeout(args.wait, connect=8), trust_env=False,
                                 follow_redirects=False) as client:
        await asyncio.gather(provider_state(client,args.pod_id,headers),
                             runtime_state(client,args.pod_id,headers), gateway_state(client,args.pod_id),
                             log_snapshot(client,args.pod_id,headers,args.wait,args.source))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pod_id')
    parser.add_argument('--wait',type=int,default=20,choices=range(5,46))
    parser.add_argument('--source',choices=('system','container','both'),default='both')
    asyncio.run(main(parser.parse_args()))
