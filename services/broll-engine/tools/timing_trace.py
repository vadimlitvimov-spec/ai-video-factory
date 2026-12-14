"""Measured server spans and observed stream events. Never records prompts, edits or media data."""
import contextlib
import json
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


def emit(d, row):
    row = dict(row, at=time.time(), utc=datetime.now(timezone.utc).isoformat(timespec='milliseconds'), pid=os.getpid())
    try:
        folder = Path(d)/'logs'
        folder.mkdir(parents=True, exist_ok=True)
        fd = os.open(folder/'timing.jsonl', os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
        try:
            os.write(fd, (json.dumps(row, ensure_ascii=True, separators=(',', ':'))+'\n').encode())
        finally:
            os.close(fd)
    except OSError:
        # Observability must not turn a completed paid/media operation into a failed operation.
        print('timing_trace: measurement could not be saved', file=sys.stderr)


@contextlib.contextmanager
def span(d, kind, name, **fields):
    ident, start = uuid.uuid4().hex, time.monotonic()
    state = {'outcome': 'ok'}
    emit(d, dict(event='start', id=ident, kind=kind, name=name, **fields))
    try:
        yield state
    except BaseException as error:
        state.update(outcome='waiting' if type(error).__name__ == 'Waiting' else 'error', exception=type(error).__name__)
        raise
    finally:
        emit(d, dict(event='end', id=ident, kind=kind, name=name,
                     elapsed_ms=round((time.monotonic()-start)*1000, 3), **state))


class StreamObserver:
    """Tails existing logs without replacing subprocess transport. Timestamps are receipt observations."""
    def __init__(self, d, role, stdout, stderr):
        self.d, self.role = d, role
        self.paths = [Path(stdout.name), Path(stderr.name)]
        self.offsets = {p: p.stat().st_size if p.exists() else 0 for p in self.paths}
        self.pending = {p: b'' for p in self.paths}
        self.terminal_failed = False
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True, name='obr-stream-clock')

    def scan(self, final=False):
        for path in self.paths:
            with path.open('rb') as f:
                f.seek(self.offsets[path]); data = f.read(); self.offsets[path] = f.tell()
            lines = (self.pending[path]+data).split(b'\n')
            self.pending[path] = lines.pop()
            if final and self.pending[path]:
                lines.append(self.pending[path]); self.pending[path] = b''
            for line in lines:
                if len(line) > 65536:
                    emit(self.d, {'event':'stream', 'role':self.role, 'stream_event':'large_event',
                                  'item_type':'not_parsed', 'bytes':len(line), 'clock':'observed_at_server', 'poll_ms':50})
                    continue
                text = line.decode('utf-8', errors='replace')
                if path == self.paths[0]:
                    try:
                        event = json.loads(text)
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    kind = event.get('type')
                    if kind not in {'thread.started', 'turn.started', 'turn.completed', 'turn.failed', 'item.started', 'item.completed', 'error'}:
                        continue
                    if kind in ('turn.started', 'turn.completed'):
                        self.terminal_failed = False
                    elif kind in ('turn.failed', 'error'):
                        self.terminal_failed = True
                    item = event.get('item') or {}
                    item_type = item.get('type') if isinstance(item, dict) else None
                    emit(self.d, {'event':'stream', 'role':self.role, 'stream_event':kind,
                                  'item_type':item_type if item_type in {'agent_message','mcp_tool_call','web_search','reasoning','error'} else 'other',
                                  'item_id':str(item.get('id',''))[:80] if isinstance(item,dict) else '',
                                  'clock':'observed_at_server', 'poll_ms':50})
                elif re.search(r'(?i)reconnect|retrying|at capacity|\b503\b|\b429\b', text):
                    category = 'capacity' if 'at capacity' in text.lower() else ('503' if '503' in text else '429' if '429' in text else 'reconnect')
                    emit(self.d, {'event':'transport_notice', 'role':self.role, 'category':category,
                                  'clock':'observed_at_server', 'poll_ms':50})

    def loop(self):
        while not self.stop.wait(.05):
            try:
                self.scan()
            except OSError:
                pass

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set(); self.thread.join()
        try:
            self.scan(final=True)
        except OSError:
            pass


def model_run(runner, d, role, command, **kwargs):
    with span(d, 'model_attempt', role) as measured:
        with StreamObserver(d, role, kwargs['stdout'], kwargs['stderr']) as observer:
            result = runner(command, **kwargs)
        measured.update(exit=result.returncode, outcome='ok' if result.returncode == 0 and not observer.terminal_failed else 'error')
        return result


def union_seconds(intervals):
    end, total = float('-inf'), 0.
    for a,b in sorted(intervals):
        total += max(0., b-max(a,end)); end=max(end,b)
    return total


def summarize(d):
    path = Path(d)/'logs/timing.jsonl'
    if not path.exists():
        return {'available':False, 'reason':'No measurements; historical call durations cannot be reconstructed.'}
    starts, intervals, groups, notices, observed, bad = {}, {}, {}, [], [], 0
    for line in path.read_text(encoding='utf-8').splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            bad += 1; continue
        if row.get('event') == 'start':
            starts[row['id']] = row
        elif row.get('event') == 'end':
            first = starts.pop(row['id'], None)
            if not first:
                bad += 1; continue
            kind, name = first['kind'], first['name']
            # Exact elapsed uses monotonic clock; wall stamps allow overlap accounting.
            seconds = row['elapsed_ms']/1000
            intervals.setdefault(kind, []).append((first['at'], first['at']+seconds))
            group = groups.setdefault((kind,name), {'kind':kind,'name':name,'calls':0,'errors':0,'reused':0,'seconds_sum':0.,'max_seconds':0.,'queue_ms_sum':0.})
            group['calls']+=1; group['errors']+=row.get('outcome')=='error'
            group['reused']+=row.get('reused') is True
            group['seconds_sum']+=seconds; group['max_seconds']=max(group['max_seconds'], seconds)
            group['queue_ms_sum']+=first.get('queue_ms',0)
        elif row.get('event') == 'transport_notice':
            notices.append(row)
        elif row.get('event') == 'stream':
            observed.append(row)
    for group in groups.values():
        for field in ('seconds_sum','max_seconds','queue_ms_sum'):
            group[field]=round(group[field],3)
    model = intervals.get('model_attempt',[])
    tool = intervals.get('tool',[])
    overlap = union_seconds([(max(a,c),min(b,e)) for a,b in model for c,e in tool if max(a,c)<min(b,e)])
    return {'available':True, 'path':str(path), 'top':sorted(groups.values(),key=lambda x:-x['seconds_sum']),
            'wall_seconds_by_kind':{k:round(union_seconds(v),3) for k,v in intervals.items()},
            'model_attempt_seconds_outside_tools':round(max(0,union_seconds(model)-overlap),3),
            'unfinished_calls':list(starts.values()), 'transport_notices':notices,
            'stream_event_count':len(observed), 'malformed_rows':bad,
            'limits':['Nested and parallel totals must not be added together.',
                      'Time outside tools includes model work, provider/network waits and uninstrumented operations; it is not pure reasoning time.',
                      'Stream notices are timestamped when observed, not when emitted remotely. Missing completion events remain unfinished.']}
