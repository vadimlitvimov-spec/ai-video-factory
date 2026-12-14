"""Job-local cache of successful captures, with output hashes and bounded freshness."""
import copy
import functools
import json
import os
import sys
import time
from pathlib import Path

TTL = 6 * 3600
FIELDS = {'github-page': ('repo', 'name'), 'page-shot': ('url', 'name', 'width', 'theme', 'find'),
          'fetch-url': ('url', 'out', 'purpose')}


def capture(command):
    def decorate(fn):
        @functools.wraps(fn)
        def wrapped(a):
            import fcntl
            ob = sys.modules[fn.__module__]
            d = ob.jobdir(a.slug)
            options = {k: getattr(a, k, None) for k in FIELDS[command]}
            if command == 'github-page':
                options['repo'] = (options['repo'] or '').lower()
                options['name'] = options['name'] or options['repo'].split('/')[-1].replace('.', '-')
            code = [Path(__file__), ob.CODE/'tools/obr.py']
            helper = {'github-page':'github_page.py', 'page-shot':'page_shot.py'}.get(command)
            if helper:
                code.append(ob.CODE/'tools'/helper)
            key = ob.digest({'command': command, 'options': options, 'code': [ob.sha(p) for p in code]})
            folder = d/'logs/asset-cache'
            folder.mkdir(parents=True, exist_ok=True)
            target = folder/(key+'.json')
            # Same output name with different options cannot race. Jobs may capture independent names concurrently.
            destination = command+':'+str(options.get('out') or options.get('name'))
            with (folder/(ob.digest(destination)+'.lock')).open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                record = ob.load(target, {})
                age = time.time()-record.get('saved_at', 0)
                if not getattr(a, 'refresh', False) and 0 <= age <= TTL and record.get('outputs'):
                    try:
                        intact = all(ob.sha(ob.inside(d, p)) == digest for p, digest in record['outputs'].items())
                    except OSError:
                        intact = False
                    if intact:
                        result = copy.deepcopy(record['result'])
                        result['cache'] = {'reused': True, 'age_seconds': round(age, 2), 'ttl_seconds': TTL}
                        return result
                result = fn(a)
                files = []
                if result.get('json'):
                    meta = ob.inside(d, result['json'])
                    files.append(meta)
                    for shot in ob.load(meta).get('shots', {}).values():
                        files += [ob.inside(d, str(meta.parent/shot[k])) for k in ('image', 'marked') if shot.get(k)]
                elif result.get('asset'):
                    files.append(ob.inside(d/'broll', result['asset']['path']))
                if not files or any(not p.is_file() for p in files):
                    raise ob.Fail('Материал создан без полного набора файлов; кэш не записан')
                ob.dump(target, {'saved_at': time.time(), 'result': result,
                                 'outputs': {str(p.relative_to(d)): ob.sha(p) for p in files}})
                result['cache'] = {'reused': False, 'age_seconds': 0, 'ttl_seconds': TTL}
                return result
        return wrapped
    return decorate
